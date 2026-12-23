"""Read public PKI objects on a POSIX target; run without third-party modules."""

import base64
import ipaddress
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory


MAX_FILE = 2 * 1024 * 1024
PEM = re.compile(rb"-----BEGIN (CERTIFICATE|X509 CRL)-----\s+([A-Za-z0-9+/=\r\n]+)-----END \1-----")
PUBLIC_SUFFIXES = {".crt", ".cer", ".cert", ".pem", ".der", ".crl"}


def der_field(data, start, tag):
    if start + 2 > len(data) or data[start] != tag:
        raise ValueError
    size = data[start + 1]
    head = start + 2
    if size >= 128:
        count = size & 127
        if not 1 <= count <= 4 or head + count > len(data):
            raise ValueError
        size = int.from_bytes(data[head : head + count], "big")
        head += count
    if not size or head + size > len(data):
        raise ValueError
    return head, head + size


def public_der(data):
    """Only allow the signed X.509 certificate/CRL envelope; no key or PFX envelopes."""
    head, end = der_field(data, 0, 0x30)
    _, cursor = der_field(data, head, 0x30)
    _, cursor = der_field(data, cursor, 0x30)
    _, cursor = der_field(data, cursor, 0x03)
    if cursor != end or end != len(data):
        raise ValueError
    return data


def public_path(value):
    path = Path(value)
    if (
        not path.is_absolute()
        or path.suffix.lower() not in PUBLIC_SUFFIXES
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ValueError
    return path


def file_objects(value, label=b"CERTIFICATE"):
    path = public_path(value)
    # Accept only regular public-file paths; links to keys or outside the selected
    # path are not candidates. No FIFOs, devices or multi-linked files.
    if path.resolve(strict=True) != path:
        raise ValueError
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 < info.st_size <= MAX_FILE:
            raise ValueError
        data = stream.read(MAX_FILE + 1)
        if len(data) != info.st_size:
            raise ValueError
    if data.startswith(b"\x30"):
        return [public_der(data)]
    blocks = list(PEM.finditer(data))
    if not blocks or PEM.sub(b"", data).strip() or any(block[1] != label for block in blocks):
        raise ValueError
    return [pem_der(block) for block in blocks]


def pem_der(block):
    return public_der(base64.b64decode(b"".join(block[2].split()), validate=True))


def pem(data):
    return b"-----BEGIN CERTIFICATE-----\n" + base64.encodebytes(data) + b"-----END CERTIFICATE-----\n"


def encode(objects):
    return [base64.b64encode(data).decode("ascii") for data in objects]


def openssl(args):
    return subprocess.run(  # noqa: S603
        ["openssl", *args],  # noqa: S607 - system OpenSSL from the runtime PATH
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=12,
    )


def identity_args(name):
    if not name:
        return []
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return ["-verify_hostname", name]
    return ["-verify_ip", name]


def trust_args(check, temp):
    if not check.get("ca_file"):
        return []
    ca = temp / "trust.pem"
    ca.write_bytes(b"".join(map(pem, file_objects(check["ca_file"]))))
    return ["-CAfile", str(ca), "-no-CApath", "-no-CAstore"]


def verify_file(check, objects, now, temp):
    leaf = temp / "leaf.pem"
    leaf.write_bytes(pem(objects[0]))
    args = ["verify", "-attime", str(int(now)), *trust_args(check, temp)]
    if check["kind"] == "server":
        args += ["-purpose", "sslserver", *identity_args(check.get("tls_name"))]
        if len(objects) > 1:
            chain = temp / "chain.pem"
            chain.write_bytes(b"".join(map(pem, objects[1:])))
            args += ["-untrusted", str(chain)]
    result = openssl([*args, str(leaf)])
    if result.returncode:
        match = re.search(rb"error (\d+) at \d+ depth", result.stderr)
        return {"verify": int(match[1])} if match else {"problem": "verification"}
    return {"verify": 0}


def tls(check, now, temp):
    host = check["address"]
    connect = f"[{host}]:{check['port']}" if ":" in host else f"{host}:{check['port']}"
    args = ["s_client", "-connect", connect, "-showcerts", "-attime", str(int(now))]
    args += trust_args(check, temp) + identity_args(check["tls_name"])
    if check["kind"] == "smtp":
        args += ["-4", "-starttls", "smtp", "-noservername"]
    elif identity_args(check["tls_name"])[0] == "-verify_hostname":
        args += ["-servername", check["tls_name"]]
    else:
        args += ["-noservername"]
    # Without verify_return_error OpenSSL still supplies the public chain when
    # verification fails. No application request, login or session reuse follows.
    result = openssl(args)
    _, heading, output = result.stdout.partition(b"Certificate chain\n")
    chain_section, delimiter, _ = output.partition(b"---\nServer certificate")
    chain = [pem_der(block) for block in PEM.finditer(chain_section) if block[1] == b"CERTIFICATE"]
    if not chain:
        return {"problem": "endpoint"}
    if result.returncode or not heading or not delimiter:
        return {"objects": encode(chain), "problem": "handshake"}
    # Verify the exact presented chain independently of any text sent by the peer.
    verified = verify_file({**check, "kind": "server"}, chain, now, temp)
    return {"objects": encode(chain), **verified}


def probe(check, now):
    kind = check["kind"]
    try:
        if kind in {"https", "smtp", "server", "installed_root"}:
            with TemporaryDirectory(prefix="certificate-probe-") as directory:
                temp = Path(directory)
                if kind in {"https", "smtp"}:
                    return tls(check, now, temp)
                objects = file_objects(check["location"])
                if check.get("chain_file"):
                    objects += file_objects(check["chain_file"])
                return {"objects": encode(objects), **verify_file(check, objects, now, temp)}
        label = b"X509 CRL" if kind == "crl" else b"CERTIFICATE"
        return {"objects": encode(file_objects(check["location"], label))}
    except subprocess.TimeoutExpired:
        return {"problem": "timeout"}
    except (OSError, RuntimeError, ValueError):
        return {"problem": "unreadable"}


if __name__ == "__main__":
    payload = json.load(sys.stdin)
    print(json.dumps({entry["id"]: probe(entry, payload["now"]) for entry in payload["checks"]}))
