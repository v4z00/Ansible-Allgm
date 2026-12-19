"""Postfix relay TLS balance: verification inherits tls_validate_certs_default.

Synthetic fixtures only: a throwaway CA, certificates for *.example.invalid and
a STARTTLS listener on 127.0.0.1. No production relay is contacted.
"""

import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest

from jinja2 import Environment, StrictUndefined
import yaml


ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "roles/postfix"
RELAY_NAME = "relay.example.invalid"
SECRET = "fixture-relay-secret"
ANSIBLE_PLAYBOOK = Path(sys.executable).with_name("ansible-playbook")
OPENSSL = shutil.which("openssl")


def ansible_bool(value):
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on", "y", "t"}
    return bool(value)


def jinja():
    env = Environment(undefined=StrictUndefined)
    env.filters["bool"] = ansible_bool
    env.tests["match"] = lambda value, pattern: re.match(pattern, str(value)) is not None
    return env


def defaults():
    return yaml.safe_load((ROLE / "defaults/main.yml").read_text())


def render_default(name, **context):
    return jinja().from_string(defaults()[name]).render(**context).strip()


def render_main_cf(**overrides):
    context = dict(
        ansible_fqdn="host.example.invalid",
        postfix_mail_domain="example.invalid",
        postfix_relay_host=RELAY_NAME,
        postfix_relay_port=587,
        postfix_relay_auth_enabled=True,
        postfix_relay_ca_src="",
        postfix_relay_tls_name=RELAY_NAME,
    )
    context.update(overrides)
    return jinja().from_string((ROLE / "templates/main.cf.j2").read_text()).render(**context)


class VerificationSwitchTest(unittest.TestCase):
    def test_relay_switch_inherits_the_site_default(self):
        cases = (
            ({}, True),
            ({"tls_validate_certs_default": True}, True),
            ({"tls_validate_certs_default": False}, False),
            ({"tls_validate_certs": {}}, True),
            ({"tls_validate_certs": {"postfix_relay": False}}, False),
            ({"tls_validate_certs": {"postfix_relay": True}, "tls_validate_certs_default": False}, True),
            ({"tls_validate_certs": {"postfix_relay": False}, "tls_validate_certs_default": True}, False),
            ({"tls_validate_certs": {"checkmk_managed_host": False}}, True),
        )
        for context, expected in cases:
            with self.subTest(context=context):
                self.assertEqual(ansible_bool(render_default("postfix_relay_verify_certs", **context)), expected)

    def test_trust_bundle_is_system_unless_overridden(self):
        self.assertEqual(
            render_default("postfix_relay_tls_cafile", postfix_relay_ca_src=""),
            "/etc/ssl/certs/ca-certificates.crt",
        )
        self.assertEqual(
            render_default("postfix_relay_tls_cafile", postfix_relay_ca_src="/srv/ctl/relay-ca.pem"),
            "/etc/postfix/relay-ca.pem",
        )


class ValidationTest(unittest.TestCase):
    def conditions(self):
        tasks = yaml.safe_load((ROLE / "tasks/configure.yml").read_text())
        task = next(t for t in tasks if t["name"] == "Validate peer verification settings")
        env = jinja()
        label = task["vars"]["postfix_dns_label"]
        pattern = env.from_string(task["vars"]["postfix_dns_name_pattern"]).render(postfix_dns_label=label)
        return [env.compile_expression(expr) for expr in task["ansible.builtin.assert"]["that"]], pattern

    def test_ip_authorized_relay_no_longer_requires_a_ca_override(self):
        conditions, pattern = self.conditions()
        base = dict(
            postfix_relay_host=RELAY_NAME,
            postfix_relay_tls_name=RELAY_NAME,
            postfix_relay_port=587,
            postfix_dns_name_pattern=pattern,
            postfix_relay_verify_certs=True,
        )
        cases = (
            (dict(postfix_relay_auth_enabled=False, postfix_relay_ca_src=""), True),
            (dict(postfix_relay_auth_enabled=True, postfix_relay_ca_src=""), True),
            (dict(postfix_relay_auth_enabled=False, postfix_relay_ca_src="/srv/ctl/relay-ca.pem"), True),
            (dict(postfix_relay_auth_enabled=False, postfix_relay_ca_src="relative/ca.pem"), False),
        )
        for values, accepted in cases:
            with self.subTest(values=values):
                self.assertEqual(all(c(**base, **values) for c in conditions), accepted)

    def test_probe_runs_after_ca_install_and_before_main_cf(self):
        tasks = yaml.safe_load((ROLE / "tasks/configure.yml").read_text())
        names = [t["name"] for t in tasks]
        probe = names.index("Verify the relay certificate before configuring Postfix")
        self.assertLess(names.index("Install the relay CA certificate"), probe)
        self.assertLess(probe, names.index("Deploy Postfix main.cf"))
        task = tasks[probe]
        # Static import: role tags and --tags runs keep the probe.
        self.assertEqual(task["ansible.builtin.import_tasks"], "verify_relay_tls.yml")
        self.assertEqual(task["when"], "postfix_relay_verify_certs | bool")


class TemplateModesTest(unittest.TestCase):
    def test_verified_modes_pin_name_and_trust(self):
        for auth, ca_src, cafile in (
            (True, "", "/etc/ssl/certs/ca-certificates.crt"),
            (False, "", "/etc/ssl/certs/ca-certificates.crt"),
            (False, "/srv/ctl/relay-ca.pem", "/etc/postfix/relay-ca.pem"),
        ):
            with self.subTest(auth=auth, ca_src=ca_src):
                config = render_main_cf(
                    postfix_relay_auth_enabled=auth, postfix_relay_ca_src=ca_src, postfix_relay_verify_certs=True
                )
                self.assertIn("smtp_tls_security_level = secure", config)
                self.assertIn(f"smtp_tls_CAfile = {cafile}", config)
                self.assertIn(f"smtp_tls_secure_cert_match = {RELAY_NAME}", config)
                self.assertIn("tls_append_default_CA = no", config)
                self.assertEqual("smtp_sasl_password_maps" in config, auth)

    def test_unverified_mode_still_requires_encryption(self):
        for ca_src in ("", "/srv/ctl/relay-ca.pem"):
            with self.subTest(ca_src=ca_src):
                config = render_main_cf(
                    postfix_relay_auth_enabled=False, postfix_relay_ca_src=ca_src, postfix_relay_verify_certs=False
                )
                self.assertIn("smtp_tls_security_level = encrypt", config)
                self.assertNotIn("smtp_tls_security_level = secure", config)
                self.assertNotIn("smtp_tls_secure_cert_match", config)
                self.assertNotIn("smtp_tls_CAfile", config)
                self.assertNotRegex(config, r"smtp_tls_security_level = (none|may)\b")

    def test_template_alone_defaults_to_verification(self):
        self.assertIn("smtp_tls_security_level = secure", render_main_cf())


def openssl(*args, cwd):
    subprocess.run([OPENSSL, *args], cwd=cwd, check=True, capture_output=True, timeout=60)


def make_pki(directory):
    """Two independent synthetic CAs and leaf certificates signed by the first."""
    for ca in ("ca", "other-ca"):
        openssl(
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "2",
            "-subj",
            f"/CN=Fixture {ca}",
            "-keyout",
            f"{ca}.key",
            "-out",
            f"{ca}.pem",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
            "-addext",
            "keyUsage=critical,keyCertSign",
            cwd=directory,
        )
    for leaf, name in (("relay", RELAY_NAME), ("wrong", "other.example.invalid")):
        openssl(
            "req",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-subj",
            f"/CN={name}",
            "-keyout",
            f"{leaf}.key",
            "-out",
            f"{leaf}.csr",
            cwd=directory,
        )
        (directory / f"{leaf}.ext").write_text(f"subjectAltName=DNS:{name}\nextendedKeyUsage=serverAuth\n")
        openssl(
            "x509",
            "-req",
            "-in",
            f"{leaf}.csr",
            "-CA",
            "ca.pem",
            "-CAkey",
            "ca.key",
            "-CAcreateserial",
            "-days",
            "2",
            "-extfile",
            f"{leaf}.ext",
            "-out",
            f"{leaf}.pem",
            cwd=directory,
        )


class StartTlsRelay:
    """Minimal SMTP STARTTLS listener; records commands sent after the handshake."""

    def __init__(self, certfile, keyfile):
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(certfile, keyfile)
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.after_tls = []
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn, contextlib.suppress(OSError, ssl.SSLError):
                self.session(conn)

    def session(self, conn):
        conn.settimeout(10)
        reader = conn.makefile("rb")
        conn.sendall(b"220 relay.example.invalid ESMTP fixture\r\n")
        while line := reader.readline():
            verb = line.strip().upper()
            if verb.startswith((b"EHLO", b"HELO")):
                conn.sendall(b"250-relay.example.invalid\r\n250 STARTTLS\r\n")
            elif verb == b"STARTTLS":
                conn.sendall(b"220 ready\r\n")
                tls = self.context.wrap_socket(conn, server_side=True)
                tls_reader = tls.makefile("rb")
                while tls_line := tls_reader.readline():
                    self.after_tls.append(tls_line.decode(errors="replace").strip())
                    if tls_line.strip().upper() == b"QUIT":
                        tls.sendall(b"221 bye\r\n")
                        return
                    tls.sendall(b"502 fixture\r\n")
                return
            elif verb == b"QUIT":
                conn.sendall(b"221 bye\r\n")
                return
            else:
                conn.sendall(b"502 fixture\r\n")

    def close(self):
        self.sock.close()


@unittest.skipUnless(ANSIBLE_PLAYBOOK.exists() and OPENSSL, "ansible-playbook and openssl are required")
class RelayProbeTest(unittest.TestCase):
    """Runs the role's real probe tasks against local synthetic relays."""

    @classmethod
    def setUpClass(cls):
        cls.workspace = TemporaryDirectory()
        cls.root = Path(cls.workspace.name)
        cls.pki = cls.root / "pki"
        cls.pki.mkdir()
        make_pki(cls.pki)
        cls.relays = {
            "valid": StartTlsRelay(cls.pki / "relay.pem", cls.pki / "relay.key"),
            "wrong_name": StartTlsRelay(cls.pki / "wrong.pem", cls.pki / "wrong.key"),
        }

    @classmethod
    def tearDownClass(cls):
        for relay in cls.relays.values():
            relay.close()
        cls.workspace.cleanup()

    def run_probe(self, relay, cafile, *, check=False, ca_src="/srv/ctl/relay-ca.pem", env_extra=None):
        relay.after_tls.clear()
        variables = dict(
            postfix_relay_host="127.0.0.1",
            postfix_relay_port=relay.port,
            postfix_relay_tls_name=RELAY_NAME,
            postfix_relay_ca_src=ca_src,
            postfix_relay_tls_cafile=str(cafile),
            postfix_relay_auth_enabled=True,
            postfix_relay_user="fixture-user",
            postfix_relay_password=SECRET,
        )
        playbook = self.root / "probe.yml"
        playbook.write_text(
            json.dumps(
                [
                    {
                        "hosts": "localhost",
                        "gather_facts": False,
                        "tasks": [
                            {"ansible.builtin.include_role": {"name": "postfix", "tasks_from": "verify_relay_tls"}}
                        ],
                    }
                ]
            )
        )
        extra = self.root / "vars.json"
        extra.write_text(json.dumps(variables))
        env = {
            "PATH": os.pathsep.join((str(Path(OPENSSL).parent), str(ANSIBLE_PLAYBOOK.parent), os.defpath)),
            "HOME": str(self.root),
            "ANSIBLE_HOME": str(self.root / ".ansible"),
            "ANSIBLE_LOCAL_TEMP": str(self.root / ".ansible/tmp"),
            "ANSIBLE_ROLES_PATH": str(ROOT / "roles"),
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_PYTHON_INTERPRETER": sys.executable,
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        env.update(env_extra or {})
        command = [str(ANSIBLE_PLAYBOOK), "-i", "localhost,", "-c", "local", "-e", f"@{extra}", str(playbook)]
        if check:
            command.append("--check")
        result = subprocess.run(command, cwd=self.root, env=env, capture_output=True, text=True, timeout=120)
        return result, result.stdout + result.stderr

    def test_trusted_override_and_matching_name_pass_without_credentials(self):
        result, output = self.run_probe(self.relays["valid"], self.pki / "ca.pem")
        self.assertEqual(result.returncode, 0, output)
        self.assertIn(f"Relay certificate verified for {RELAY_NAME}", output)
        # Nothing but an optional QUIT reaches the relay after the handshake.
        self.assertLessEqual(set(self.relays["valid"].after_tls), {"QUIT"})
        self.assertNotIn(SECRET, output)

    def test_wrong_name_fails_with_reason(self):
        result, output = self.run_probe(self.relays["wrong_name"], self.pki / "ca.pem")
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("Relay certificate check failed", output)
        self.assertRegex(output, r"(?i)hostname mismatch")
        self.assertNotIn(SECRET, output)
        self.assertEqual(self.relays["wrong_name"].after_tls, [])

    def test_untrusted_ca_fails_with_reason(self):
        result, output = self.run_probe(self.relays["valid"], self.pki / "other-ca.pem")
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("Relay certificate check failed", output)
        self.assertRegex(output, r"(?i)unable to get local issuer certificate|certificate verify failed")
        self.assertNotIn(SECRET, output)
        self.assertEqual(self.relays["valid"].after_tls, [])

    def test_system_bundle_mode_uses_only_the_given_bundle(self):
        # System-trust mode with a bundle lacking the issuer fails, even when the
        # controller environment would otherwise point OpenSSL at the fixture CA.
        result, output = self.run_probe(
            self.relays["valid"],
            self.pki / "other-ca.pem",
            ca_src="",
            env_extra={"SSL_CERT_FILE": str(self.pki / "ca.pem"), "SSL_CERT_DIR": str(self.pki)},
        )
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("trust system CA bundle", output)
        result, output = self.run_probe(self.relays["valid"], self.pki / "ca.pem", ca_src="")
        self.assertEqual(result.returncode, 0, output)

    def test_unreachable_relay_fails_with_reason(self):
        closed = socket.create_server(("127.0.0.1", 0))
        port = closed.getsockname()[1]
        closed.close()

        class Gone:
            after_tls = []

        Gone.port = port
        result, output = self.run_probe(Gone, self.pki / "ca.pem")
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("Relay certificate check failed", output)
        self.assertRegex(output, r"(?i)connect")

    def test_check_mode_probes_existing_bundle_and_skips_missing_one(self):
        result, output = self.run_probe(self.relays["wrong_name"], self.pki / "ca.pem", check=True)
        self.assertNotEqual(result.returncode, 0, output)
        result, output = self.run_probe(self.relays["wrong_name"], self.root / "missing.pem", check=True)
        self.assertEqual(result.returncode, 0, output)
        self.assertNotIn("Relay certificate check failed", output)


if __name__ == "__main__":
    unittest.main()
