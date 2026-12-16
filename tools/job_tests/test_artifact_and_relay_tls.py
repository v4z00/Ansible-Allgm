import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from jinja2 import Environment, StrictUndefined
from jinja2.nativetypes import NativeEnvironment
import yaml


ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = {
    "check-mk-agent.deb": "check-mk-agent_2.5.0p20-1_all.deb",
    "plugins/mk_apt": "plugins/mk_apt",
    "check_mk_agent.msi": "windows/check_mk_agent.msi",
    "windows/plugins/check.ps1": "windows/plugins/check.ps1",
}


class CheckmkDownloadsTest(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        scripts = self.root / "scripts"
        scripts.mkdir()
        self.script = scripts / "download_checkmk_artifacts.sh"
        shutil.copy2(ROOT / "scripts" / self.script.name, self.script)
        self.settings_path = self.root / "group_vars/all/settings.yml"
        self.settings_path.parent.mkdir(parents=True)
        self.destination = self.root / "artifacts/checkmk"
        self.requests = self.root / "requests"
        # A local executable substitutes for curl and rejects any invocation
        # that could bypass TLS verification or permit non-HTTPS redirects.
        curl = scripts / "curl"
        curl.write_text(
            """#!/bin/sh
exec python3 -c '
import json
from pathlib import Path
import sys

args = sys.argv[1:]
assert args[0] == "--disable"
assert "--insecure" not in args and "-k" not in args
assert args[args.index("--proto") + 1] == "=https"
assert args[args.index("--proto-redir") + 1] == "=https"
url = args[args.index("--url") + 1]
with Path("requests").open("a") as log:
    print(json.dumps(url), file=log)
Path(args[args.index("--output") + 1]).write_text(url.split("/agents/")[-1])
' "$@"
""",
            encoding="utf-8",
        )
        curl.chmod(0o700)
        self.settings = {
            "checkmk_download_base_url": "https://checkmk.example.invalid/agents",
            "checkmk_agent_version": "2.5.0p20",
            "checkmk_linux_plugins": ["mk_apt"],
            "checkmk_windows_plugins": ["check.ps1"],
            "checkmk_artifact_sha256": {
                name: hashlib.sha256(source.encode()).hexdigest() for name, source in ARTIFACTS.items()
            },
        }

    def download(self, *args, **env):
        self.settings_path.write_text(yaml.safe_dump(self.settings), encoding="utf-8")
        path = os.pathsep.join((str(self.script.parent), str(Path(sys.executable).parent), os.defpath))
        return subprocess.run(
            ["/bin/bash", str(self.script), *args],
            env={"PATH": path, **env},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_both_platforms_publish_only_verified_files(self):
        result = self.download("--platform", "all")
        self.assertEqual(result.returncode, 0, result.stderr)
        for name, source in ARTIFACTS.items():
            self.assertEqual((self.destination / name).read_text(), source)
        self.assertEqual(
            [json.loads(url) for url in self.requests.read_text().splitlines()],
            [f"https://checkmk.example.invalid/agents/{source}" for source in ARTIFACTS.values()],
        )

    def test_mismatch_preserves_existing_artifacts_and_cleans_staging(self):
        self.destination.mkdir(parents=True)
        previous = self.destination / "check-mk-agent.deb"
        previous.write_text("existing package")
        self.settings["checkmk_artifact_sha256"]["windows/plugins/check.ps1"] = "0" * 64
        result = self.download("--platform", "all")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("checksum mismatch: windows/plugins/check.ps1", result.stderr)
        self.assertEqual(list(self.destination.iterdir()), [previous])
        self.assertEqual(previous.read_text(), "existing package")

    def test_missing_pin_is_rejected_before_fetching_any_file(self):
        del self.settings["checkmk_artifact_sha256"]["plugins/mk_apt"]
        result = self.download()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("plugins/mk_apt", result.stderr)
        self.assertFalse(self.requests.exists())

    def test_http_and_disabled_verification_are_rejected_before_fetching(self):
        for overrides, env in (
            ({"checkmk_download_base_url": "http://checkmk.example.invalid/agents"}, {}),
            ({"tls_validate_certs_default": False}, {}),
            ({"tls_validate_certs": {"checkmk_agent_download": False}}, {}),
            ({}, {"CHECKMK_DOWNLOAD_INSECURE": "1"}),
        ):
            with self.subTest(settings=overrides, env=env):
                settings = self.settings.copy()
                self.settings.update(overrides)
                result = self.download(**env)
                self.settings = settings
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.requests.exists())


class PostfixValidationTest(unittest.TestCase):
    def test_public_and_private_ca_templates_verify_the_relay_name(self):
        jinja = Environment(undefined=StrictUndefined)
        jinja.filters["bool"] = bool
        template = jinja.from_string((ROOT / "roles/postfix/templates/main.cf.j2").read_text())
        for auth, custom_ca, expected_path in (
            (True, "", "/etc/ssl/certs/ca-certificates.crt"),
            (True, "/path/to/relay-ca.pem", "/etc/postfix/relay-ca.pem"),
            (False, "/path/to/relay-ca.pem", "/etc/postfix/relay-ca.pem"),
        ):
            with self.subTest(auth=auth, custom_ca=custom_ca):
                config = template.render(
                    ansible_fqdn="host.example.invalid",
                    postfix_mail_domain="example.invalid",
                    postfix_relay_host="relay.example.invalid",
                    postfix_relay_port=587,
                    postfix_relay_auth_enabled=auth,
                    postfix_relay_ca_src=custom_ca,
                    postfix_relay_tls_name="mail.example.invalid",
                )
                self.assertIn("smtp_tls_security_level = secure", config)
                self.assertIn("smtp_tls_secure_cert_match = mail.example.invalid", config)
                self.assertIn(f"smtp_tls_CAfile = {expected_path}", config)
                self.assertIn("tls_append_default_CA = no", config)
                self.assertNotIn("smtp_tls_enforce_peername", config)
                self.assertEqual("smtp_sasl_password_maps" in config, auth)


class CheckmkRegistrationTest(unittest.TestCase):
    def test_only_one_exact_registered_site_and_hostname_is_accepted(self):
        source = ROOT / "roles/checkmk_agent/tasks/verify_registration.yml"
        match, verify = yaml.safe_load(source.read_text())
        jinja = NativeEnvironment(undefined=StrictUndefined)
        matcher = jinja.from_string(match["ansible.builtin.set_fact"]["checkmk_site_connections"])
        conditions = [jinja.compile_expression(expr) for expr in verify["ansible.builtin.assert"]["that"]]
        connection = {
            "site_id": "receiver.example.invalid/mysite",
            "remote": {"status": "Registered", "hostname": "monitor-host"},
        }
        cases = (
            ([connection], True),
            ([], False),
            ([connection, connection], False),
            ([dict(connection, site_id="receiver.example.invalid/mysite-other")], False),
            ([dict(connection, remote={"status": "Registered", "hostname": "monitor-host-other"})], False),
            ([dict(connection, remote={"status": "Pending", "hostname": "monitor-host"})], False),
        )
        for connections, accepted in cases:
            with self.subTest(connections=connections):
                matches = matcher.render(
                    checkmk_registration_state={"connections": connections},
                    checkmk_registration_site_ids=[connection["site_id"]],
                )
                self.assertEqual(
                    all(
                        condition(checkmk_site_connections=matches, cmk_hostname="monitor-host")
                        for condition in conditions
                    ),
                    accepted,
                )


if __name__ == "__main__":
    unittest.main()
