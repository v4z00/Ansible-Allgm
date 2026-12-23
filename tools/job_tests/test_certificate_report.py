from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import sys
from threading import Thread

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import pytest
import yaml

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "scripts"))
import certificate_report as report  # noqa: E402
import certificate_report_probe as probe  # noqa: E402

NOW = datetime(2026, 12, 23, tzinfo=UTC)


def certificate(subject, *, issuer=None, key=None, before=-30, after=365, is_ca=False):
    private = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, subject)])
    builder = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(issuer.subject if issuer else name)
        .public_key(private.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(NOW + timedelta(days=before))
        .not_valid_after(NOW + timedelta(days=after))
        .add_extension(x509.BasicConstraints(ca=is_ca, path_length=None), critical=True)
    )
    if not is_ca:
        builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName(subject)]), critical=False)
    return builder.sign(key or private, hashes.SHA256()), private


def save(path, *objects, encoding=serialization.Encoding.PEM):
    path.write_bytes(b"".join(obj.public_bytes(encoding) for obj in objects))
    return str(path)


def controller(**values):
    return {"localhost": {"_report_platform": "controller", "group_names": [], **values}}


def rows(hosts, previous=None, *, include_skips=False):
    results = report.collect(PROJECT, hosts, NOW.timestamp(), previous or {})
    return results if include_skips else [row for row in results if row["state"] != "skip"]


@pytest.mark.parametrize(
    ("before", "after", "state"),
    [(-30, 45, "ok"), (-30, 18, "warn"), (-30, 4, "crit"), (-30, -1, "crit"), (1, 45, "crit")],
)
def test_certificate_dates(tmp_path, before, after, state):
    cert, _ = certificate("web.example", before=before, after=after)
    path = save(tmp_path / "web.cer", cert, encoding=serialization.Encoding.DER)
    [row] = rows(controller(certificate_report_files=[path]))
    assert row["state"] == state
    assert row["data"] == {
        "location": path,
        "expires": (NOW + timedelta(days=after)).timestamp(),
        "days": after,
    }


def test_root_and_intermediate_lifetimes_and_apache_scope(tmp_path, monkeypatch):
    root, key = certificate("root", is_ca=True, after=150)
    intermediate, intermediate_key = certificate("intermediate", issuer=root, key=key, is_ca=True, after=20)
    leaf, _ = certificate("web.example", issuer=intermediate, key=intermediate_key, after=60)
    root_path = save(tmp_path / "root.pem", root)
    bundle = save(tmp_path / "apache.pem", leaf, intermediate)
    hosts = controller(certificate_report_files=[{"path": root_path, "kind": "root"}])
    hosts["web"] = {
        "_report_platform": "linux",
        "group_names": ["checkmk_webserver_hosts"],
        "apache_certificate_target": bundle,
        "certificate_report_apache_ca_file": root_path,
        "certificate_report_apache_tls_name": "web.example",
    }

    def fake_transport(_project, plans, now):
        return {"web": {entry["id"]: probe.probe(entry, now) for entry in plans[1].checks}}

    monkeypatch.setattr(report, "remote_observations", fake_transport)
    root_row, apache_row = rows(hosts)
    assert (root_row["state"], root_row["data"]["days"]) == ("warn", 150)
    assert (apache_row["state"], apache_row["data"]["days"]) == ("warn", 20)
    assert apache_row["data"]["command"] == "bin/control apache-certificate --limit web"


def test_crl_pem_der_validity_copy_and_hint(tmp_path, monkeypatch):
    ca, key = certificate("root", is_ca=True)
    root_path = save(tmp_path / "root.pem", ca)
    folder = tmp_path / "crl"
    folder.mkdir()
    crl = (
        x509.CertificateRevocationListBuilder()
        .issuer_name(ca.subject)
        .last_update(NOW - timedelta(days=1))
        .next_update(NOW + timedelta(days=4))
        .sign(key, hashes.SHA256())
    )
    save(folder / "root.crl.pem", crl)
    save(folder / "root.crl", crl, encoding=serialization.Encoding.DER)
    hosts = controller(ca_dir=str(tmp_path), pki_root_ca_source=root_path)
    hosts["crl-web"] = {
        "_report_platform": "linux",
        "group_names": ["crl_distribution_hosts"],
        "crl_docker_target_dir": str(folder) + "/",
        "ca_dir": str(tmp_path),
        "pki_root_ca_source": root_path,
    }

    def fake_transport(_project, plans, now):
        return {"crl-web": {entry["id"]: probe.probe(entry, now) for entry in plans[1].checks}}

    monkeypatch.setattr(report, "remote_observations", fake_transport)
    results = [row for row in rows(hosts) if row["name"].startswith("Root-CRL")]
    assert len(results) == 3
    assert all(row["state"] == "warn" and row["data"]["days"] == 4 for row in results)
    assert all(row["data"]["command"] == "bin/control crl-renew --limit localhost,crl-web" for row in results)
    stale = (
        x509.CertificateRevocationListBuilder()
        .issuer_name(ca.subject)
        .last_update(NOW - timedelta(days=3))
        .next_update(NOW - timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    save(folder / "root.crl", stale, encoding=serialization.Encoding.DER)
    result = next(row for row in rows(hosts) if row["name"] == "Root-CRL Quelle (DER)")
    assert result["state"] == "crit"
    assert "abgelaufen" in result["message"] and "weicht" in result["message"]


def test_unreadable_mixed_key_and_unreachable_is_partial(tmp_path, monkeypatch):
    cert, key = certificate("web.example")
    valid = save(tmp_path / "web.pem", cert)
    disguised = tmp_path / "mixed.pem"
    disguised.write_bytes(
        Path(valid).read_bytes()
        + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    assert probe.probe({"kind": "cert", "location": str(disguised)}, NOW.timestamp()) == {"problem": "unreadable"}
    hosts = controller(certificate_report_files=[valid, str(disguised)])
    hosts["down"] = {
        "_report_platform": "linux",
        "group_names": [],
        "certificate_report_files": [valid],
    }
    monkeypatch.setattr(report, "remote_observations", lambda *_args: {})
    previous = {"down": [{"name": "certificate_report_files 1 · Datei", "data": {"location": valid, "expires": 42}}]}
    good, unreadable, down = rows(hosts, previous)
    assert [good["state"], unreadable["state"], down["state"]] == ["ok", "error", "error"]
    assert down["data"]["expires"] is None and down["data"]["last_known_expires"] == 42
    assert "Ansible-Kanal" in down["message"]


@contextmanager
def serve_tls(tmp_path, leaf, key, *, smtp=False):
    cert_path = save(tmp_path / "endpoint.pem", leaf)
    key_path = tmp_path / "fixture.key"
    key_path.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_path, key_path)
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(4)

        def listen():
            with suppress(OSError), server.accept()[0] as raw:
                raw.settimeout(4)
                if smtp:
                    with raw.makefile("rb") as stream:
                        raw.sendall(b"220 loopback ESMTP\r\n")
                        assert stream.readline().upper().startswith(b"EHLO ")
                        raw.sendall(b"250-loopback\r\n250 STARTTLS\r\n")
                        assert stream.readline().upper().strip() == b"STARTTLS"
                        raw.sendall(b"220 Ready to start TLS\r\n")
                with context.wrap_socket(raw, server_side=True) as secure:
                    secure.recv(1)

        thread = Thread(target=listen, daemon=True)
        thread.start()
        try:
            yield server.getsockname()[1]
        finally:
            thread.join(5)


@pytest.mark.parametrize(
    ("smtp", "dns", "state"),
    [(False, "web.example", "ok"), (False, "bad.example", "crit"), (True, "web.example", "ok")],
)
def test_live_tls_hostname_and_smtp_starttls(tmp_path, monkeypatch, smtp, dns, state):
    root, key = certificate("root", is_ca=True)
    leaf, leaf_key = certificate("web.example", issuer=root, key=key)
    trust = save(tmp_path / "ca.pem", root)
    with serve_tls(tmp_path, leaf, leaf_key, smtp=smtp) as number:
        if smtp:
            values = {
                "_report_platform": "linux",
                "group_names": [],
                "features": {"postfix": True},
                "postfix_relay_host": "127.0.0.1",
                "postfix_relay_port": number,
                "postfix_relay_tls_name": dns,
            }

            def fake_transport(_project, plans, now):
                check = {**plans[0].checks[0], "ca_file": trust}
                return {"mail": {check["id"]: probe.probe(check, now)}}

            monkeypatch.setattr(report, "remote_observations", fake_transport)
            [row] = rows({"mail": values})
        else:
            [row] = rows(
                controller(
                    certificate_report_https_endpoints=[
                        {"host": "127.0.0.1", "port": number, "tls_name": dns, "ca_file": trust},
                    ]
                )
            )
    assert row["state"] == state
    assert row["data"]["days"] == 365


def test_windows_listener_and_trust_rows_independent(tmp_path, monkeypatch):
    leaf, _ = certificate("windows.example")
    observed = probe.encode([leaf.public_bytes(serialization.Encoding.DER)])
    hosts = {
        "win": {
            "_report_platform": "windows",
            "group_names": [],
            "windows_script_signing": {
                "enabled": True,
                "public_certificate_src": save(tmp_path / "public.cer", leaf),
            },
        }
    }

    def fake_transport(_project, plans, _now):
        listener, _, publisher = [check for check in plans[0].checks if check["kind"] != "skip"]
        return {
            "win": {
                "connection_name": "windows.example",
                "connection_port": 5986,
                "observations": {
                    listener["id"]: {
                        "listeners": [
                            {
                                "hostname": "windows.example",
                                "port": "5986",
                                "enabled": True,
                                "objects": observed,
                                "chain_valid": True,
                            },
                        ]
                    },
                    publisher["id"]: {"objects": observed, "publisher_trusted": False},
                },
            }
        }

    real_probe = probe.probe
    monkeypatch.setattr(report, "remote_observations", fake_transport)
    monkeypatch.setattr(
        probe,
        "probe",
        lambda check, now: {"objects": observed, "verify": 0} if check["kind"] == "https" else real_probe(check, now),
    )
    listener, tls, source, publisher = rows(hosts)
    assert listener["state"] == tls["state"] == "ok"
    assert source["state"] == publisher["state"] == "crit"
    assert "TrustedPublisher" in publisher["message"]


@pytest.fixture
def windows_result_depth():
    [play] = yaml.safe_load((PROJECT / "playbooks/pki/certificate_report_read.yml").read_text())
    [module] = [
        task["ansible.windows.win_powershell"]
        for block in play["tasks"]
        for task in block.get("block", [])
        if "ansible.windows.win_powershell" in task
    ]
    return module.get("depth", 2)


def test_windows_result_depth_preserves_listener_chain(windows_result_depth):
    # Result map, check map, listeners array, listener map, objects array.
    assert type(windows_result_depth) is int and windows_result_depth >= 4


def test_installed_windows_converter_preserves_listener_chain(tmp_path, windows_result_depth):
    pwsh = shutil.which("pwsh")
    module = os.environ.get("CERTIFICATE_REPORT_WIN_POWERSHELL_MODULE")
    if not pwsh or not module:
        pytest.skip("requires pwsh and CERTIFICATE_REPORT_WIN_POWERSHELL_MODULE pointing to the installed module")

    issuer, issuer_key = certificate("fixture root", is_ca=True)
    leaf, _ = certificate("listener.example", issuer=issuer, key=issuer_key)
    chain = probe.encode([cert.public_bytes(serialization.Encoding.DER) for cert in (leaf, issuer)])
    script = tmp_path / "convert-listener.ps1"
    script.write_text(
        """
param([string]$Module, [int]$Depth, [string]$Leaf, [string]$Issuer)
$ErrorActionPreference = 'Stop'
$tokens = $errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($Module, [ref]$tokens, [ref]$errors)
$convert = $ast.Find({
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and
        $node.Name -eq 'Convert-OutputObject'
}, $true)
if ($errors -or -not $convert) { throw 'Cannot load Convert-OutputObject from the installed module.' }
. ([scriptblock]::Create($convert.Extent.Text))
$result = @{'0' = @{listeners = @(@{enabled = $true; objects = @($Leaf, $Issuer)})}}
@{
    old = Convert-OutputObject -InputObject $result -Depth 2
    fixed = Convert-OutputObject -InputObject $result -Depth $Depth
} | ConvertTo-Json -Depth 10 -Compress
""".lstrip()
    )
    converted = json.loads(
        subprocess.check_output(
            [pwsh, "-NoProfile", "-NonInteractive", "-File", str(script), module, str(windows_result_depth), *chain],
            text=True,
            timeout=30,
        )
    )
    assert isinstance(converted["old"]["0"]["listeners"][0], str)
    assert converted["fixed"]["0"]["listeners"][0] == {"enabled": True, "objects": chain}


def test_unreachable_tls_keeps_other_results(tmp_path):
    cert, _ = certificate("web.example")
    path = save(tmp_path / "web.cer", cert)
    with socket.socket() as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        number = unavailable.getsockname()[1]
        good, bad = rows(
            controller(
                certificate_report_files=[path],
                certificate_report_https_endpoints=[f"https://127.0.0.1:{number}"],
            )
        )
    assert good["state"] == "ok"
    assert bad["state"] == "error" and bad["data"]["expires"] is None


def test_explicit_private_paths_are_never_passed_to_probe(tmp_path, monkeypatch):
    private = str(tmp_path / "misnamed.pem")

    def refuse_probe(*_args):
        pytest.fail("known private path was passed to certificate probe")

    monkeypatch.setattr(probe, "probe", refuse_probe)
    [row] = rows(controller(apache_private_key_source=private, certificate_report_files=[private]))
    assert row["state"] == "error"
    assert private not in str(row)


def test_components_skip_before_contact_and_invalid_configuration_stays_local(tmp_path, monkeypatch):
    cert, _ = certificate("web.example")
    valid = save(tmp_path / "web.cer", cert)
    hosts = controller(
        features={"checkmk": False},
        checkmk_server_url={"malformed": True},
        checkmk_download_base_url="https://disabled.example",
        certificate_report_checkmk_receiver_ca_file="/disabled.pem",
    )
    hosts.update(
        {
            "excluded": {
                "_report_platform": "linux",
                "group_names": [],
                "checkmk_exclude": "{{ omit_monitoring }}",
                "omit_monitoring": True,
                "features": {"checkmk": {}, "postfix": False},
                "postfix_relay_host": "disabled.example",
            },
            "appliance": {
                "_report_platform": "linux",
                "group_names": ["opnsense_firewall"],
                "features": {"postfix": True},
                "postfix_relay_host": "appliance.example",
            },
            "broken": {
                "_report_platform": "linux",
                "group_names": [],
                "features": {"postfix": "{{ nonexistent_variable }}"},
                "certificate_report_files": [
                    {"path": valid, "controller": ["invalid"]},
                    {"path": valid, "controller": True},
                ],
            },
        }
    )
    real_probe = probe.probe
    contacted = []

    def local_probe(check, now):
        contacted.append(check["location"])
        return real_probe(check, now)

    def transport(_project, plans, _now):
        assert all(check["where"] != "remote" for plan in plans for check in plan.checks)
        return {}

    monkeypatch.setattr(probe, "probe", local_probe)
    monkeypatch.setattr(report, "remote_observations", transport)
    results = rows(hosts, include_skips=True)
    assert contacted == [valid]
    named = {(row["host"], row["name"]): row for row in results}
    for key in (("localhost", "Checkmk"), ("excluded", "Checkmk"), ("excluded", "Postfix"), ("appliance", "Postfix")):
        assert named[key]["state"] == "skip"
    assert named["broken", "Postfix · features.postfix"]["state"] == "error"
    assert named["broken", "certificate_report_files 1 · Datei"]["state"] == "error"
    assert named["broken", "certificate_report_files 2 · Datei"]["state"] == "ok"


def test_postfix_role_defaults_with_raw_inventory_vars():
    values = {
        "_report_platform": "linux",
        "group_names": [],
        "features": {"postfix": "{{ site_features.relay }}"},
        "site_features": {"relay": True},
        "relay_name": "relay.example",
        "relay_port": 587,
        "postfix_relay_host": "{{ relay_name }}",
        "postfix_relay_port": "{{ relay_port }}",
        "postfix_relay_tls_name": "{{ postfix_relay_host }}",
    }
    [plan] = report.make_plans({"mail": values}, {"mail": set()})
    [check] = plan.checks
    assert check["tls_name"] == check["address"] == "relay.example"
    assert check["port"] == 587 and check["ca_file"] == report.SYSTEM_CA
    del values["postfix_relay_tls_name"]
    [plan] = report.make_plans({"mail": values}, {"mail": set()})
    assert plan.checks[0]["tls_name"] == "relay.example"
    del values["postfix_relay_port"]
    [plan] = report.make_plans({"mail": values}, {"mail": set()})
    assert plan.checks[0]["kind"] == "configuration"


def test_controller_only_crl_has_no_distribution(tmp_path):
    hosts = controller(ca_dir=str(tmp_path))
    [plan] = report.make_plans(
        hosts, {"localhost": {"crl_distribution_hosts"}, "unselected": {"crl_distribution_hosts"}}
    )
    checks = [check for check in plan.checks if check["kind"] == "crl"]
    assert len(checks) == 2
    assert all(
        "Quelle" in check["name"] and check["command"] == "bin/control crl-renew --limit localhost" for check in checks
    )


def test_malformed_observations_do_not_hide_other_check_results(tmp_path, monkeypatch):
    cert, _ = certificate("host.example")
    path = save(tmp_path / "public.pem", cert)
    objects = probe.encode([cert.public_bytes(serialization.Encoding.DER)])
    hosts = {
        "broken": {"_report_platform": "linux", "group_names": [], "certificate_report_files": [path] * 4},
        "next": {"_report_platform": "linux", "group_names": [], "certificate_report_files": [path]},
    }

    def fake_transport(_project, plans, _now):
        keys = [check["id"] for check in plans[0].checks if check["where"] == "remote"]
        return {
            "broken": dict(zip(keys, [None, {"verify": []}, {"objects": {}}, {"objects": objects}], strict=True)),
            "next": {"observations": ["bad envelope"]},
        }

    monkeypatch.setattr(report, "remote_observations", fake_transport)
    results = rows(hosts, {"broken": 123})
    assert [row["state"] for row in results] == ["error", "error", "error", "ok", "error"]
    assert all("Messdaten" in row["message"] for row in results if row["state"] == "error")
