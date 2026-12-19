import hashlib
import json
import os
from pathlib import Path
import shutil
import shlex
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
        shutil.copy2(ROOT / "scripts/checkmk_artifacts.py", scripts)
        shutil.copy2(ROOT / "scripts/trusted_source.py", scripts)
        self.settings_path = self.root / "group_vars/all/settings.yml"
        self.settings_path.parent.mkdir(parents=True)
        self.destination = self.root / "artifacts/checkmk"
        self.requests = self.root / "requests"
        # A local executable substitutes for curl and records per-task TLS settings.
        curl = scripts / "curl"
        curl.write_text(
            """#!/bin/sh
exec python3 -c '
import json
from pathlib import Path
import sys

args = sys.argv[1:]
assert args[0] == "--disable"
assert "-k" not in args
assert args[args.index("--proto") + 1] == "=https"
assert args[args.index("--proto-redir") + 1] == "=https"
url = args[args.index("--url") + 1]
with Path("requests").open("a") as log:
    print(json.dumps(url), file=log)
if "--insecure" in args:
    with Path("unverified-requests").open("a") as log:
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

    def test_http_and_legacy_tls_override_are_rejected_before_fetching(self):
        for overrides, env in (
            ({"checkmk_download_base_url": "http://checkmk.example.invalid/agents"}, {}),
            ({}, {"CHECKMK_DOWNLOAD_INSECURE": "1"}),
        ):
            with self.subTest(settings=overrides, env=env):
                settings = self.settings.copy()
                self.settings.update(overrides)
                result = self.download(**env)
                self.settings = settings
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.requests.exists())

    def test_transport_overrides_are_per_task_and_never_waive_the_sha256(self):
        self.settings["tls_validate_certs_default"] = False
        self.settings["tls_validate_certs"] = {"checkmk_plugin_download": True}
        self.settings["checkmk_artifact_sha256"]["check_mk_agent.msi"] = "0" * 64
        result = self.download("--platform", "windows")
        self.assertIn("checksum mismatch: check_mk_agent.msi", result.stderr)
        requests = self.root / "unverified-requests"
        self.assertEqual(len(requests.read_text().splitlines()), 1)
        self.settings["checkmk_artifact_sha256"]["check_mk_agent.msi"] = hashlib.sha256(
            ARTIFACTS["check_mk_agent.msi"].encode()
        ).hexdigest()
        result = self.download("--platform", "windows")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("check.ps1", requests.read_text())

    def prepare_site(self):
        self.settings.update(
            checkmk_artifact_ssh="root@192.0.2.10",
            checkmk_server="192.0.2.10:8000",
            checkmk_site="example",
            checkmk_backup_mode="docker",
            checkmk_container_name="fixture",
            checkmk_enable_base_plugins=False,
            checkmk_artifact_sha256={},
        )
        defaults = self.root / "roles/checkmk_agent/defaults/main.yml"
        defaults.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / "roles/checkmk_agent/defaults/main.yml", defaults)
        ssh = self.script.parent / "ssh"
        ssh.write_text(
            """#!/bin/sh
exec python3 -c '
from pathlib import Path
import shlex
import subprocess
import sys

args = sys.argv[1:]
assert "-oStrictHostKeyChecking=yes" in args
assert "-oBatchMode=yes" in args
assert "-p" not in args and "-F" not in args
assert args[-2] == "root@192.0.2.10"
if Path("reject-host-key").exists():
    sys.exit("Host key verification failed.")
command = shlex.split(args[-1])
if command[0] == "docker":
    assert command[:4] == ["docker", "exec", "-i", "fixture"]
    command = command[4:]
assert command[:4] == ["bash", "-s", "--", "example"] and len(command) > 4
with Path("ssh-requests").open("a") as log:
    print(shlex.join(args), file=log)
script = sys.stdin.read().replace("/omd/sites/", str(Path("site").resolve()) + "/")
sys.exit(subprocess.run(command, input=script, text=True, check=False).returncode)
' "$@"
""",
            encoding="utf-8",
        )
        ssh.chmod(0o700)
        sha256sum = self.script.parent / "sha256sum"
        sha256sum.write_text(
            """#!/bin/sh
exec python3 -c 'import hashlib, sys; print(hashlib.file_digest(sys.stdin.buffer, "sha256").hexdigest() + "  -")'
""",
            encoding="utf-8",
        )
        sha256sum.chmod(0o700)
        self.site = self.root / "site/example/share/check_mk/agents"
        self.site.mkdir(parents=True)
        for source in ARTIFACTS.values():
            path = self.site / source
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source)
        arm_deb = self.site / "check-mk-agent_2.5.0p20-1_arm64.deb"
        arm_deb.write_text(arm_deb.name)
        (self.site / "check-mk-agent-2.5.0p20-1.noarch.rpm").write_text("different archive")

    def test_auto_refresh_ignores_stale_version_and_reuses_verified_downloads(self):
        self.prepare_site()
        # Docker discovery sees generic Debian, Windows, and both plugin sets.
        result = self.download("--platform", "all")
        self.assertEqual(result.returncode, 0, result.stderr)
        original = self.requests.read_text()
        self.assertEqual(original.count("https://checkmk.example.invalid/agents/"), 4)
        self.assertIn("docker exec -i fixture", (self.root / "ssh-requests").read_text())
        result = self.download("--platform", "all")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.requests.read_text(), original)
        # After an OMD upgrade, an obsolete static checkmk_agent_version does
        # not pin a site whose DEB hash is automatic.
        old_deb = self.site / ARTIFACTS["check-mk-agent.deb"]
        new_deb = old_deb.with_name("check-mk-agent_2.5.0p21-1_all.deb")
        old_deb.unlink()
        new_deb.write_text(new_deb.name)
        self.settings["checkmk_backup_mode"] = "native"
        result = self.download("--platform", "all")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.destination / "check-mk-agent.deb").read_text(), new_deb.name)
        self.assertEqual(len(self.requests.read_text().splitlines()), 5)
        last_ssh = (self.root / "ssh-requests").read_text().splitlines()[-1]
        self.assertNotIn("docker", shlex.split(last_ssh)[-1])

    def test_hostkey_failure_ambiguous_site_and_mismatch_preserve_previous_set(self):
        self.prepare_site()
        result = self.download("--platform", "all")
        self.assertEqual(result.returncode, 0, result.stderr)
        original = self.requests.read_text()
        rejected = self.root / "reject-host-key"
        rejected.touch()
        result = self.download("--platform", "all")
        self.assertIn("Host key verification failed", result.stderr)
        self.assertEqual(self.requests.read_text(), original)
        rejected.unlink()
        other = self.site / "check-mk-agent_2.5.0p99-1_all.deb"
        other.write_text(other.name)
        result = self.download("--platform", "all")
        self.assertIn("Expected exactly one versioned Checkmk Debian package", result.stderr)
        self.assertEqual(self.requests.read_text(), original)
        other.unlink()
        (self.site / "windows/plugins/check.ps1").write_text("changed on trusted site only")
        result = self.download("--platform", "all")
        self.assertIn("checksum mismatch: windows/plugins/check.ps1", result.stderr)
        self.assertEqual((self.destination / "windows/plugins/check.ps1").read_text(), "windows/plugins/check.ps1")

    def test_derives_known_ssh_ip_without_the_receiver_port(self):
        self.prepare_site()
        del self.settings["checkmk_artifact_ssh"]
        ssh = self.script.parent / "ssh"
        ssh.write_text(ssh.read_text().replace('== "root@192.0.2.10"', '== "192.0.2.10"'))
        result = self.download()
        self.assertEqual(result.returncode, 0, result.stderr)
        (self.root / "reject-host-key").touch()
        result = self.download()
        self.assertIn("Host key verification failed", result.stderr)

    def test_explicit_deb_pin_and_version_override_automatic_selection(self):
        self.prepare_site()
        versioned = ARTIFACTS["check-mk-agent.deb"]
        self.settings["checkmk_artifact_sha256"] = {
            "check-mk-agent.deb": hashlib.sha256(versioned.encode()).hexdigest(),
        }
        new_deb = self.site / "check-mk-agent_2.5.0p21-1_all.deb"
        new_deb.write_text(new_deb.name)
        result = self.download()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.destination / "check-mk-agent.deb").read_text(), versioned)
        self.assertNotIn("check-mk-agent", (self.root / "ssh-requests").read_text())

    def test_role_preflight_uses_effective_variables_for_linux_and_windows(self):
        ansible_playbook = Path(sys.executable).with_name("ansible-playbook")
        if not ansible_playbook.is_file():
            self.skipTest("ansible-playbook is not installed")
        self.prepare_site()
        tasks = self.root / "roles/checkmk_agent/tasks"
        tasks.mkdir()
        role_tasks = yaml.safe_load((ROOT / "roles/checkmk_agent/tasks/managed.yml").read_text())
        boundary = next(i for i, task in enumerate(role_tasks) if task["name"] == "Set the Checkmk hostname")
        (tasks / "main.yml").write_text(yaml.safe_dump(role_tasks[:boundary]))
        shutil.copyfile(ROOT / "roles/checkmk_agent/tasks/verify_artifacts.yml", tasks / "verify_artifacts.yml")
        overrides = {
            # Use plugin groups and host-specific extra plugins together.
            "checkmk_enable_base_plugins": True,
            "checkmk_linux_base_plugins": [{"name": "mk_apt", "interval": 3600}],
            "checkmk_linux_plugins": ["extra"],
            "checkmk_registration_user": "fixture",
            "checkmk_api_user": "fixture",
            "checkmk_api_password": "fixture",
            "checkmk_default_folder": "/fixture",
            "ansible_host": "localhost",
            "checkmk_server_url": "https://checkmk.example.invalid",
        }
        (self.site / "plugins/extra").write_text("plugins/extra")
        playbook = self.root / "fixture.yml"
        for family, arch, expected_keys in (
            ("Debian", "x86_64", ["check-mk-agent.deb", "plugins/mk_apt", "plugins/extra"]),
            ("Debian", "aarch64", ["check-mk-agent.deb", "plugins/mk_apt", "plugins/extra"]),
            ("Windows", "64-bit", ["check_mk_agent.msi", "windows/plugins/check.ps1"]),
        ):
            playbook.write_text(
                yaml.safe_dump(
                    [
                        {
                            "hosts": "localhost",
                            "connection": "local",
                            "gather_facts": False,
                            "vars": {
                                **self.settings,
                                **overrides,
                                "ansible_facts": {"os_family": family, "architecture": arch},
                                "expected_keys": expected_keys,
                            },
                            "roles": ["checkmk_agent"],
                            "tasks": [
                                {
                                    "name": "Check the selected artifact set",
                                    "ansible.builtin.assert": {
                                        "that": (
                                            "checkmk_agent_resolved_artifacts.paths.keys() | sort"
                                            " == expected_keys | sort"
                                        )
                                    },
                                }
                            ],
                        }
                    ]
                )
            )
            path = os.pathsep.join((str(self.script.parent), str(ansible_playbook.parent), os.defpath))
            result = subprocess.run(
                [str(ansible_playbook), "-i", "localhost,", str(playbook)],
                cwd=self.root,
                env={
                    "PATH": path,
                    "ANSIBLE_HOME": str(self.root / ".ansible"),
                    "ANSIBLE_NOCOLOR": "1",
                    "PYTHONDONTWRITEBYTECODE": "1",
                },
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("_arm64.deb", self.requests.read_text())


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
