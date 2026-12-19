"""End-to-end controller composition using isolated, SHA-sealed Git fixtures."""

import hashlib
import json
import os
import runpy
from pathlib import Path
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from release_fixture import substitute_release_transport
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE / "update_check"))
import staging_manifest  # noqa: E402 - Resolve checkout-local imports after setting up the module search path.

sys.path.insert(0, str(BASE / "tools"))
import pipe_install  # noqa: E402 - Resolve checkout-local imports after setting up the module search path.

URLS = {
    "Allgm": "https://github.com/example/base.git",
    "Homelab": "https://github.com/example/profile.git",
    "SSS": "https://github.com/example/Quorum.git",
    "Reports": "https://github.com/v4z00/Reports.git",
}
SSS_PATH = "playbooks/security/sss/setup.yml"
PASSIVE = "Other|7.0.0|https://github.com/example/never-fetched.git|/not-a-token"


def write(root, rel, content):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content, indent=2) + "\n")
    return path


def git(repo, *args):
    return subprocess.run(
        [
            "git",
            "-C",
            repo,
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
        env=dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull),
    ).stdout


def commit(repo, name, *, sealed=True):
    git(repo, "add", "-A")
    if sealed:
        if (repo / "controller-addon.json").is_file():
            # Independently seal every tracked file, including unmounted documentation.
            entries = {}
            for record in git(repo, "ls-files", "--stage", "-z").rstrip("\0").split("\0"):
                attrs, rel = record.split("\t")
                if rel != "SHA256SUMS.json":
                    entries[rel] = {
                        "mode": "0755" if attrs.startswith("100755 ") else "0644",
                        "sha256": hashlib.sha256((repo / rel).read_bytes()).hexdigest(),
                    }
            data = {"schema": 1, "profile": name, "files": entries}
        else:
            data = staging_manifest.create(repo, name, ":index")
        write(repo, "SHA256SUMS.json", data)
        git(repo, "add", "SHA256SUMS.json")
    git(repo, "commit", "-qm", "Synthetic release")


def branches(repo, name, payload):
    commit(repo, name)
    git(repo, "switch", "-qc", "staging")
    with (repo / payload).open("a") as stream:
        stream.write("# staging\n")
    commit(repo, name)
    git(repo, "switch", "-q", "main")


def snapshot(root):
    """Compare contents, links and modes, including state and any backups."""
    result = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            value = os.readlink(path)
        elif path.is_file():
            value = hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            continue
        result[path.relative_to(root).as_posix()] = (stat.S_IMODE(path.lstat().st_mode), value)
    return result


class AddonTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.target = self.work / "controller"
        self.marker = self.target / "versions.txt"
        self.receipt = self.target / ".controller-install.json"
        self.repos = {name: self.work / name for name in URLS}
        shim = self.work / "bin"
        shim.mkdir()
        cases = "\n".join(
            f"    {shlex.quote(url)}) arg={shlex.quote(str(self.repos[name]))} ;;" for name, url in URLS.items()
        )
        write(
            shim,
            "git",
            "#!/bin/bash\na=()\nfor arg in \"$@\"; do\n  case \"$arg\" in\n"
            + cases
            + "\n    https://*) exit 90 ;;\n  esac\n  a+=(\"$arg\")\ndone\n"
            + "GIT_ALLOW_PROTOCOL=file exec "
            + shlex.quote(shutil.which("git"))
            + ' "${a[@]}"\n',
        ).chmod(0o755)
        write(shim, "python3", "#!/bin/sh\nexec " + shlex.quote(sys.executable) + ' "$@"\n').chmod(0o755)
        self.env = dict(
            os.environ,
            HOME=str(self.work),
            PATH=str(shim) + os.pathsep + os.defpath,
            CONTROLLER_PYTHON=sys.executable,
            PYTHONDONTWRITEBYTECODE="1",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
        )
        for name, repo in self.repos.items():
            repo.mkdir()
            git(repo, "init", "-qb", "main")
            git(repo, "remote", "add", "origin", URLS[name])
        self.make_base()

    def make_base(self):
        repo = self.repos["Allgm"]
        control = "bin/control.d/update-check.json"
        required = json.loads((BASE / control).read_text())["commands"][0]["requires"]
        files = {
            control,
            "bin/control",
            "bin/install-controller",
            "bin/control.d/update-check.sh",
            "controller-base.json",
            "lib/controller_environment.sh",
            "scripts/control_runtime.py",
            "scripts/controller_i18n.py",
            "lib/control/i18n.sh",
            *(p.relative_to(BASE).as_posix() for p in (BASE / "lib/i18n").rglob("*.json")),
            *required,
        }
        for folder in ("tools", "update_check"):
            files.update(p.relative_to(BASE).as_posix() for p in (BASE / folder).glob("*.py"))
        for rel in files:
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(BASE / rel, repo / rel)
        substitute_release_transport(repo, self.work / "release-state")
        # Existing profile tests represent the pre-cutover controller.
        metadata = json.loads((repo / "controller-base.json").read_text())
        write(repo, "controller-base.json", metadata | {"addon_contract": 1})
        write(repo, "VERSION.txt", "1.0.0\n")
        write(repo, "update_check/settings_contract.json", {"fields": []})
        write(repo, "update_check/settings_catalog.json", {"fields": {}})
        write(repo, "scripts/feature_catalog.json", {"features": {"baseline": {}}})
        write(repo, "update_check/release.json", {"feature_defaults": {}, "manifests": []})
        write(
            repo, "update_check/legacy_sss.json", {"schema": 1, "module": "SSS", "feature": "sss", "files": [SSS_PATH]}
        )
        for name in (
            "ansible.cfg.example",
            "inventory.yml.example",
            "inventory_config.yml.example",
            "settings.yml.example",
            "access.yml.example",
        ):
            write(repo, "examples/first_run/" + name, "features: {}\n" if name.startswith("settings.") else "{}\n")
        write(repo, "scripts/base.sh", "# base\n")
        branches(repo, "Allgm", "scripts/base.sh")

    def make_profile(self):
        repo = self.repos["Homelab"]
        write(repo, "VERSION.txt", "2.0.0\n")
        write(repo, "controller-overlay.json", {"schema": 1, "profile": "Homelab", "replaces": ["scripts/base.sh"]})
        write(repo, "scripts/base.sh", "# profile\n")
        branches(repo, "Homelab", "scripts/base.sh")

    def make_addon(self, name, *, prefix=None, command=None):
        repo = self.repos[name]
        short = name.lower()
        descriptor = {
            "schema": 1,
            "kind": "addon",
            "name": name,
            "mount_prefix": prefix or ("playbooks/security/sss" if name == "SSS" else "roles/monthly_summary"),
            "payload": ["setup.yml"],
            "exports": {
                "integration/command.json": f"bin/control.d/{short}.json",
                "integration/run.sh": f"bin/control.d/{short}.sh",
            },
            "replaces": [],
        }
        write(repo, "controller-addon.json", descriptor)
        write(repo, "VERSION.txt", "3.0.0\n")
        write(repo, "setup.yml", "---\n[]\n")
        write(repo, "integration/run.sh", "#!/bin/sh\nexit 0\n").chmod(0o755)
        write(
            repo,
            "integration/command.json",
            {
                "schema": 1,
                "commands": [
                    {
                        "name": command or short,
                        "description": name,
                        "handler": f"bin/control.d/{short}.sh",
                        "aliases": [],
                    }
                ],
            },
        )
        write(repo, "README.md", "# Standalone usage\n")
        branches(repo, name, "setup.yml")
        return descriptor

    def invoke(self, args, *, env=None, success=True):
        result = subprocess.run(
            args, env=env or self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=45
        )
        self.assertEqual(result.returncode == 0, success, f"{args}\n{result.stderr}\n{result.stdout}")
        return result.stdout

    def install(self, *names, profile=False, success=True):
        args = [
            self.repos["Allgm"] / "bin/install-controller",
            "--target",
            self.target,
            "--skip-runtime",
            "--unverified-local-checkout",
        ]
        for name in names:
            args.extend(["--addon", self.repos[name], "--addon-url", name + "=" + URLS[name]])
        env = self.env.copy()
        if profile:
            env.update(ANSIBLE_STAGING_SOURCE=str(self.repos["Homelab"]), ANSIBLE_STAGING_OVERLAY="Homelab")
        return self.invoke(args, env=env, success=success)

    def test_requires_provenance_by_default(self):
        result = subprocess.run(
            [self.repos["Allgm"] / "bin/install-controller", "--target", self.target, "--skip-runtime", "--lang", "en"],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=45,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("release_bootstrap.py", result.stderr)
        self.assertFalse(self.target.exists())

    def test_development_install_warns_and_records_unverified(self):
        result = subprocess.run(
            [
                self.repos["Allgm"] / "bin/install-controller",
                "--target",
                self.target,
                "--skip-runtime",
                "--unverified-local-checkout",
                "--lang",
                "en",
            ],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=45,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("unverified local checkout", result.stderr)
        self.assertEqual(json.loads(self.receipt.read_text())["verification"], "unverified")
        check = subprocess.run(
            [self.target / "bin/control", "--lang", "en", "update-check", "--versions"],
            cwd=self.target,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=25,
        )
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertIn("unverified local checkout", check.stderr)

    def test_export_code_needs_no_install_provenance(self):
        self.invoke([self.repos["Allgm"] / "bin/install-controller", "--target", self.target, "--export-code"])
        self.assertTrue((self.target / "bin/control").is_file())
        self.assertFalse(self.receipt.exists())

    def test_catalog_references_are_installed_and_updated_without_replacing_local_examples(self):
        repo = self.repos["Allgm"]
        documents = {}
        examples = {}
        for name in ("group_vars__all__host_credentials.example.md", "group_vars__all__settings.md"):
            rel = "descriptions/configurations/" + name
            text = (BASE / rel).read_text()
            doc = json.loads(re.search(r"^```json\n(.*?)\n```$", text, re.M | re.S)[1])
            documents[rel] = doc
            self.assertEqual(set(doc["sources"]), set(doc["source_hashes"]))
            for ref in doc["sources"]:
                self.assertTrue(ref.startswith("descriptions/reference/"), ref)
                example = ref.replace("descriptions/reference/", "examples/", 1)
                content = (BASE / example).read_bytes()
                self.assertEqual((BASE / ref).read_bytes(), content)
                examples[example] = content
                path = repo / example
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
        commit(repo, "Allgm")
        installed = {}
        for mode in ("missing", "modified"):
            target = self.work / mode
            command = [repo / "bin/install-controller", "--target", target, "--unverified-local-checkout"]
            self.invoke([*command, "--skip-runtime"])
            for rel, content in examples.items():
                if mode == "missing":
                    (target / rel).unlink()
                else:
                    (target / rel).write_bytes(content + b"\n# Local example retained by updates\n")
            installed[mode] = (target, command, snapshot(target / "examples"))

        for rel, doc in documents.items():
            write(repo, rel, (BASE / rel).read_text())
            for ref in doc["sources"]:
                path = repo / ref
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((BASE / ref).read_bytes())
        commit(repo, "Allgm")
        self.install()
        for mode, (target, command, local_examples) in installed.items():
            with self.subTest(mode=mode):
                preview = self.invoke([*command, "--update"])
                self.assertNotIn("examples/", preview)
                token = re.search(r"--apply ([0-9a-f]{64})", preview)[1]
                self.invoke([*command, "--update", "--apply", token])
                self.assertEqual(snapshot(target / "examples"), local_examples)

        for target in (self.target, *(target for target, _, _ in installed.values())):
            with self.subTest(target=target.name):
                receipt = json.loads((target / ".controller-install.json").read_text())
                for rel, doc in documents.items():
                    self.assertEqual((target / rel).read_bytes(), (BASE / rel).read_bytes())
                    for ref, digest in doc["source_hashes"].items():
                        self.assertEqual(hashlib.sha256((target / ref).read_bytes()).hexdigest(), digest)
                        self.assertEqual(receipt["files"][ref], digest)
                        self.assertEqual(receipt["owners"][ref], "Allgm")

    def test_checkout_update_retires_only_attested_profile_wheel_and_rolls_back(self):
        self.make_profile()
        profile = self.repos["Homelab"]
        base = self.repos["Allgm"]
        git(base, "switch", "-q", "staging")
        git(profile, "switch", "-q", "staging")
        wheels = "roles/nxts3/files/wheels/"
        old = wheels + "nxts3-1.2.8-py3-none-any.whl"
        new = wheels + "nxts3-1.2.9-py3-none-any.whl"
        foreign = wheels + "site-1.2.8-py3-none-any.whl"
        write(profile, old, "managed wheel").chmod(0o640)
        commit(profile, "Homelab")
        self.install(profile=True)
        self.assertEqual(json.loads(self.receipt.read_text())["owners"][old], "Homelab")
        write(self.target, foreign, "site wheel")
        installed = self.target / old
        original = installed.read_bytes()
        before = snapshot(self.target)

        git(profile, "rm", old)
        write(profile, new, "new wheel")
        write(profile, "VERSION.txt", "2.0.1\n")
        commit(profile, "Homelab")
        env = self.env | {"ANSIBLE_STAGING_SOURCE": str(profile), "ANSIBLE_STAGING_OVERLAY": "Homelab"}
        update = [
            base / "bin/install-controller",
            "--target",
            self.target,
            "--unverified-local-checkout",
            "--update",
        ]
        preview = self.invoke(update, env=env)
        self.assertIn(f"ENTFERNEN {old}", preview)
        self.assertNotIn(foreign, preview)
        token = re.search(r"--apply ([0-9a-f]{64})", preview)[1]
        apply = [*update, "--apply", token]
        # A local edit after preview must block even an otherwise valid approved plan.
        for path, content in (
            (installed, b"locally modified wheel"),
            (self.target / new, b"site-owned wheel at the candidate path"),
            (self.target / new, (profile / new).read_bytes()),
        ):
            with self.subTest(path=path.name, content=content):
                path.write_bytes(content)
                local_before = snapshot(self.target)
                for command in (update, apply):
                    result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=45)
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                    self.assertIn(path.relative_to(self.target).as_posix(), result.stderr)
                    self.assertNotIn("--apply ", result.stdout)
                    self.assertEqual(snapshot(self.target), local_before)
                    self.assertFalse((self.target / ".local/controller-updates").exists())
                if path == installed:
                    installed.write_bytes(original)
                else:
                    path.unlink()

        self.assertEqual(snapshot(self.target), before)
        self.invoke(apply, env=env)
        self.assertFalse(installed.exists())
        self.assertIn("0 Codepfade", self.invoke(update, env=env))
        (backup,) = (self.target / ".local/controller-updates").iterdir()
        plan = json.loads((backup / "plan.json").read_text())
        self.assertEqual(plan["files"][old]["before"], hashlib.sha256(original).hexdigest())
        self.assertIsNone(plan["files"][old]["after"])
        self.assertEqual((backup / old).read_bytes(), original)
        self.assertEqual(stat.S_IMODE((backup / old).stat().st_mode), before[old][0])
        self.assertNotIn(foreign, plan["files"])
        installed.write_bytes(b"recreated locally after update")
        self.check("--rollback", backup.name, success=False)
        self.assertEqual(installed.read_bytes(), b"recreated locally after update")
        installed.unlink()
        self.check("--rollback", backup.name)
        after = snapshot(self.target)
        self.assertEqual({rel: row for rel, row in after.items() if not rel.startswith(".local/")}, before)

    def register(self, name):
        with self.marker.open("a") as stream:
            stream.write(f"# addon={name}\n{name}|3.0.0|{URLS[name]}|\n")

    def versions(self):
        return self.invoke([self.target / "bin/control", "module-versions"]).splitlines()

    def check(self, *args, success=True):
        return self.invoke([self.target / "bin/control", "update-check", *args], success=success)

    def assert_blocked(self):
        before = snapshot(self.target)
        result = self.check("--auto", success=False)
        self.assertEqual(snapshot(self.target), before)
        return result

    def test_base_only_and_unknown_rows(self):
        self.install()
        with self.marker.open("a") as stream:
            stream.write("# local note\n" + PASSIVE + "\n")
        preview = json.loads(self.check("--remote", "--json"))
        self.assertEqual(preview["versions"], {"Allgm": "1.0.0"})
        self.check("--auto")
        self.assertEqual(self.versions(), ["Allgm 1.0.0", "Other 7.0.0"])
        self.assertIn("# local note\n" + PASSIVE + "\n", self.marker.read_text())
        self.assertFalse((self.target / SSS_PATH).exists())

    def test_pipe_installer_forwards_two_addons_to_verified_checkout(self):
        args = ["--addon", "SSS=" + URLS["SSS"], "--addon", "Reports=" + URLS["Reports"]]
        # Exercise stdin and the public Bash option parser without requiring root.
        shell = subprocess.run(
            ["bash", "-s", "--", *args, "--help"],
            input=(BASE / "install.sh").read_text(),
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("--addon", shell.stdout)
        self.make_addon("SSS")
        self.make_addon("Reports")
        launch = subprocess.run

        def code_only(argv, *positional, **kwargs):
            # Skip the OS/venv preparation on the machine running this test.
            if argv[0] == str(self.repos["Allgm"] / "bin/install-controller"):
                argv = [*argv, "--skip-runtime", "--unverified-local-checkout"]
            return launch(argv, *positional, **kwargs)

        with (
            patch.object(pipe_install, "BASE", self.repos["Allgm"]),
            patch.object(pipe_install, "TARGET", self.target),
            patch.dict(os.environ, self.env, clear=True),
            patch.object(subprocess, "run", code_only),
        ):
            pipe_install.install("Allgm", "", None, [args[1], args[3]])
        self.assertCountEqual(self.versions(), ["Allgm 1.0.0", "SSS 3.0.0", "Reports 3.0.0"])
        self.assertTrue((self.target / SSS_PATH).is_file())

    def test_install_single_addon_then_round_trip(self):
        self.make_addon("SSS")
        self.install("SSS")
        self.round_trip(["SSS"], "allgm")

    def test_install_profile_with_two_addons_then_round_trip(self):
        self.make_addon("SSS")
        self.make_addon("Reports")
        self.make_profile()
        self.install("SSS", "Reports", profile=True)
        self.round_trip(["SSS", "Reports"], "homelab")
        self.assertEqual((self.target / "scripts/base.sh").read_text(), "# profile\n")

    def test_homelab_0_5_12_holds_then_migrates_with_1_1_12_and_rolls_back(self):
        self.make_profile()
        base, home = self.repos["Allgm"], self.repos["Homelab"]
        write(base, "VERSION.txt", "1.1.11\n")
        commit(base, "Allgm")
        write(home, "VERSION.txt", "0.5.12\n")
        policy = json.loads((home / "controller-overlay.json").read_text())
        contract = "update_check/settings_contract.json"
        policy["replaces"].append(contract)
        write(home, "controller-overlay.json", policy)
        write(home, contract, {"fields": [{"key": "features.retired", "type": "boolean"}]})
        old_job = "roles/openwrt_operations/tasks/main.yml"
        write(home, old_job, "---\n[]\n")
        commit(home, "Homelab")
        self.install(profile=True)
        self.check("--auto")
        settings = write(
            self.target,
            "group_vars/all/settings.yml",
            "# site settings\nfeatures:\n  retired: true\n  keep: false\nsite_name: private-fixture\n",
        )
        settings.chmod(0o600)
        local = write(self.target, "host_vars/local.yml", "# untouched local data\n")
        original = snapshot(self.target)

        write(base, "VERSION.txt", "1.1.12\n")
        metadata = json.loads((base / "controller-base.json").read_text())
        write(
            base,
            "controller-base.json",
            metadata
            | {
                "addon_contract": 2,
                "legacy_homelab_settings": {
                    "base_commit": git(base, "rev-parse", "HEAD").strip(),
                    "overlay_commit": git(home, "rev-parse", "HEAD").strip(),
                    "overlay_contract_sha256": hashlib.sha256((home / contract).read_bytes()).hexdigest(),
                    "keys": ["features.retired"],
                },
            },
        )
        commit(base, "Allgm")
        result = subprocess.run(
            [self.target / "bin/control", "update-check", "--remote"],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=45,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("needs a compatible signed Homelab add-on", result.stderr)
        self.assertEqual(snapshot(self.target), original)

        git(home, "rm", "controller-overlay.json", "scripts/base.sh", contract, old_job)
        write(home, "VERSION.txt", "0.5.13\n")
        write(home, "setup.yml", "---\n[]\n")
        write(
            home,
            "controller-addon.json",
            {
                "schema": 1,
                "kind": "addon",
                "name": "Homelab",
                "requires_controller": "1.1.12",
                "mount_prefix": "playbooks/homelab",
                "payload": ["setup.yml"],
                "replaces": [],
                "legacy_homelab": {"retire_settings": ["features.retired"]},
            },
        )
        commit(home, "Homelab")
        self.check("--auto", success=False)
        self.assertEqual(snapshot(self.target), original)
        catalog = "scripts/feature_catalog.json"
        original_catalog = (base / catalog).read_text()
        write(base, catalog, {"features": {"baseline": {}, "retired": {}}})
        commit(base, "Allgm")
        still_active = subprocess.run(
            [self.target / "bin/control", "update-check", "--remote"],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=45,
        )
        self.assertNotEqual(still_active.returncode, 0)
        self.assertIn("is unmanaged or still in use", still_active.stderr)
        self.assertEqual(snapshot(self.target), original)
        write(base, catalog, original_catalog)
        commit(base, "Allgm")
        preview = json.loads(self.check("--remote", "--json"))
        self.assertEqual(preview["versions"], {"Allgm": "1.1.12", "Homelab": "0.5.13"})
        self.assertEqual(preview["retired_settings"], ["features.retired"])
        self.assertNotIn("private-fixture", json.dumps(preview))
        self.assertEqual(snapshot(self.target), original)
        applied = json.loads(self.check("--apply", "--json"))
        self.assertTrue(applied["applied"])
        receipt = json.loads(self.receipt.read_text())
        self.assertEqual(receipt["profile"], "allgm")
        self.assertEqual(receipt["modules"]["Homelab"]["kind"], "addon")
        self.assertNotIn("group_vars/all/settings.yml", receipt["files"])
        self.assertIn("# addon=Homelab", self.marker.read_text())
        self.assertEqual((self.target / "scripts/base.sh").read_text(), "# base\n")
        self.assertFalse((self.target / old_job).exists())
        self.assertTrue((self.target / "playbooks/homelab/setup.yml").is_file())
        self.assertEqual(
            settings.read_text(), "# site settings\nfeatures:\n  keep: false\nsite_name: private-fixture\n"
        )
        self.assertEqual(local.read_text(), "# untouched local data\n")
        backup = max((self.target / ".local/controller-updates").iterdir()).name
        self.check("--rollback", backup)
        self.assertEqual(
            {name: value for name, value in snapshot(self.target).items() if not name.startswith(".local/")},
            {name: value for name, value in original.items() if not name.startswith(".local/")},
        )
        provenance = write(self.work, "verified-releases.json", {"generation": 1, "modules": preview["releases"]})
        provenance.chmod(0o600)
        # This is the command the independently provisioned older bootstrap
        # invokes once it has verified both tags with --addon-url, not --profile.
        command = [
            base / "bin/install-controller",
            "--target",
            self.target,
            "--update",
            "--addon",
            home,
            "--addon-url",
            "Homelab=" + URLS["Homelab"],
        ]
        env = self.env | {"ANSIBLE_VERIFIED_RELEASES": str(provenance)}
        installer_preview = self.invoke(command, env=env)
        self.assertIn("Retired Homelab setting: features.retired", installer_preview)
        self.assertNotIn("private-fixture", installer_preview)
        token = re.search(r"--apply ([0-9a-f]{64})", installer_preview)[1]
        self.invoke([*command, "--apply", token], env=env)
        self.assertEqual(json.loads(self.receipt.read_text())["modules"]["Homelab"]["kind"], "addon")

    def round_trip(self, names, profile):
        with self.marker.open("a") as stream:
            stream.write("# local note\n" + PASSIVE + "\n")
        expectations = {name: "3.0.0" for name in names}
        expectations["Allgm"] = "1.0.0"
        if profile == "homelab":
            expectations["Homelab"] = "2.0.0"
        receipt = json.loads(self.receipt.read_text())
        self.assertEqual((receipt["schema"], receipt["profile"]), (2, profile))
        self.assertEqual(receipt["owners"][SSS_PATH], "SSS")
        self.assertEqual(set(receipt["modules"]), set(expectations))
        if profile == "homelab":
            self.assertEqual(receipt["owners"]["scripts/base.sh"], "Homelab")
        for name, version in expectations.items():
            module = receipt["modules"][name]
            self.assertEqual(module["version"], version)
            self.assertEqual(module["commit"], git(self.repos[name], "rev-parse", "HEAD").strip())
        self.assertFalse((self.target / "playbooks/security/sss/README.md").exists())
        marker = self.marker.read_bytes()
        receipt_bytes = self.receipt.read_bytes()
        preview = json.loads(self.check("--staging", "--json"))
        self.assertFalse(preview["applied"])
        self.assertEqual(preview["versions"], {n: "s" + v for n, v in expectations.items()})
        self.assertEqual(self.marker.read_bytes(), marker)
        self.check("--staging", "--apply")
        self.assertIn("# staging", (self.target / SSS_PATH).read_text())
        self.assertCountEqual(self.versions(), [f"{n} s{v}" for n, v in expectations.items()] + ["Other 7.0.0"])
        self.assertIn("# local note\n" + PASSIVE + "\n", self.marker.read_text())
        for name in names:
            self.assertIn(URLS[name], self.marker.read_text())
        backup = max((self.target / ".local/controller-updates").iterdir()).name
        self.check("--rollback", backup)
        self.assertEqual(self.receipt.read_bytes(), receipt_bytes)
        self.assertEqual(self.marker.read_bytes(), marker)
        self.assertNotIn("# staging", (self.target / SSS_PATH).read_text())
        self.check("--staging", "--apply")
        self.check("--auto")
        self.assertEqual(json.loads(self.check("--remote", "--json"))["changes"], [])
        self.assertEqual((self.target / SSS_PATH).read_text(), "---\n[]\n")

    def test_malformed_registration_and_failed_hash_leave_everything_intact(self):
        self.install()
        self.make_addon("SSS")
        self.register("SSS")
        repo = self.repos["SSS"]
        marker = self.marker.read_text()
        self.marker.write_text(marker + "# addon=sss\n")
        self.assert_blocked()
        self.marker.write_text(marker)
        write(repo, "README.md", "undeclared change to standalone documentation\n")
        commit(repo, "SSS", sealed=False)
        self.assert_blocked()

    def test_collision_with_even_identical_addon_payload_is_blocked(self):
        self.make_addon("SSS")
        self.install("SSS")
        self.make_addon("Reports", prefix="playbooks/security/sss")
        self.register("Reports")
        self.assert_blocked()

    def test_duplicate_registry_command_is_blocked(self):
        self.install()
        self.make_addon("SSS", command="update-check")
        self.register("SSS")
        self.assert_blocked()

    def test_registered_local_copy_blocks_new_addon_without_changing_its_approval(self):
        self.install()
        self.make_addon("SSS")
        self.register("SSS")
        local = self.target.with_name(self.target.name + "-local")
        pin = "a" * 32
        write(self.target, ".local/local-extension-id", pin + "\n")
        code = write(local, "code/" + SSS_PATH, "---\n# manuell-integriert: ja\n# bereinigung: behalten\n[]\n")
        digest = hashlib.sha256(code.read_bytes()).hexdigest()
        write(
            local, "register.json", {"schema": 2, "id": pin, "files": {SSS_PATH: {"sha256": digest, "cleanup": "keep"}}}
        )
        local_before = snapshot(local)
        result = json.loads(self.check("--remote", "--json", success=False))
        self.assertEqual(result["local_extensions"]["status"], "OK")
        self.assertEqual(result["local_conflicts"], [SSS_PATH])
        self.assert_blocked()
        self.assertEqual(snapshot(local), local_before)

    def test_checkout_installer_preserves_legacy_register_until_explicit_migration(self):
        self.install()
        local = self.target.with_name(self.target.name + "-local")
        pin = "b" * 32
        write(self.target, ".local/local-extension-id", pin + "\n")
        name = "roles/site_task/tasks/main.yml"
        file = write(local, "code/" + name, "---\n# manuell-integriert: ja\n# bereinigung: behalten\n[]\n")
        write(
            local,
            "register.json",
            {
                "schema": 1,
                "id": pin,
                "files": {name: {"sha256": hashlib.sha256(file.read_bytes()).hexdigest(), "cleanup": "behalten"}},
            },
        )
        before = snapshot(self.target), snapshot(local)
        repo = self.repos["Allgm"]
        cmd = [repo / "bin/install-controller", "--target", self.target, "--unverified-local-checkout"]
        for option in ("--skip-runtime", "--update"):
            self.invoke([*cmd, option], success=False)
            self.assertEqual((snapshot(self.target), snapshot(local)), before)
        migrator = [sys.executable, repo / "tools/migrate_local_extensions.py", "--controller", self.target]
        self.invoke([*migrator, "--apply"])
        self.invoke([*cmd, "--update"])
        after = snapshot(self.target), snapshot(local)
        for rel in (name, "roles/site_task/defaults/main.yml"):
            candidate = write(repo, rel, "---\n{}\n")
            self.invoke([*cmd, "--update"], success=False)
            self.assertEqual((snapshot(self.target), snapshot(local)), after)
            candidate.unlink()
        meta = json.loads((repo / "controller-base.json").read_text())
        meta.pop("local_extension_schema")
        write(repo, "controller-base.json", meta)
        self.invoke([*cmd, "--update"], success=False)
        self.assertEqual((snapshot(self.target), snapshot(local)), after)

    def test_fresh_install_rejects_alias_collision_before_writing_controller(self):
        self.make_addon("SSS")
        repo = self.repos["SSS"]
        source = "integration/command.json"
        entry = json.loads((repo / source).read_text())
        entry["commands"][0]["aliases"] = [{"name": "update-check", "args": []}]
        write(repo, source, entry)
        commit(repo, "SSS")
        self.install("SSS", success=False)
        self.assertFalse(self.target.exists())

    def test_installed_addon_blocks_incompatible_target_branch(self):
        self.make_addon("SSS")
        self.install("SSS")
        repo = self.repos["Allgm"]
        git(repo, "switch", "-q", "staging")
        meta = json.loads((repo / "controller-base.json").read_text())
        del meta["addon_contract"]
        write(repo, "controller-base.json", meta)
        commit(repo, "Allgm")
        before = snapshot(self.target)
        self.check("--staging", "--apply", success=False)
        self.assertEqual(snapshot(self.target), before)

    def test_missing_remote_branch_aborts_entire_multi_module_preview_and_apply(self):
        self.make_addon("SSS")
        self.make_addon("Reports")
        self.install("SSS", "Reports")
        git(self.repos["Reports"], "branch", "-D", "staging")
        before = snapshot(self.target)
        for mode in (["--staging"], ["--staging", "--apply"]):
            with self.subTest(mode=mode):
                self.check(*mode, success=False)
                self.assertEqual(snapshot(self.target), before)

    def test_unsafe_descriptor_is_rejected_before_writing(self):
        self.install()
        descriptor = self.make_addon("SSS")
        self.register("SSS")
        repo = self.repos["SSS"]
        for overrides in (
            {"mount_prefix": "../controller"},
            {"replaces": ["bin/control"]},
            {"exports": {"integration/run.sh": "group_vars/all/settings.yml"}},
            {"exports": {"integration/run.sh": "bin/control.d/update-check.sh"}},
            {"mount_prefix": "playbooks/security/../override"},
            {"name": "sss"},
        ):
            with self.subTest(overrides=overrides):
                write(repo, "controller-addon.json", {**descriptor, **overrides})
                commit(repo, "SSS")
                self.assert_blocked()

    def test_addon_mounts_owned_settings_features_hooks_and_menu_without_collisions(self):
        desc = self.make_addon("Reports")
        repo = self.repos["Reports"]
        integrated = {
            **desc,
            "settings": {
                "contract": [{"key": "report_title", "type": "string", "required": False}],
                "catalog": {"report_title": {"description": "A report title."}},
            },
            "features": {"reports": {"description": "Optional reporting."}},
            "check_hooks": {"dns": ["reports"]},
            "menu_entries": [{"command": "reports", "label": "Run reports"}],
            "requires_controller": "1.0.0",
        }
        write(repo, "controller-addon.json", {**integrated, "features": {"baseline": {}}})
        commit(repo, "Reports")
        self.install("Reports", success=False)
        write(repo, "controller-addon.json", {**integrated, "requires_controller": "9.0.0"})
        commit(repo, "Reports")
        self.install("Reports", success=False)
        write(repo, "controller-addon.json", integrated)
        commit(repo, "Reports")
        self.install("Reports")
        receipt = json.loads(self.receipt.read_text())
        self.assertEqual(receipt["owners"]["scripts/addon_extensions/Reports.json"], "Reports")
        helper = [sys.executable, self.target / "scripts/addon_extensions.py"]
        self.assertEqual(self.invoke([*helper, "dns"]).strip(), "reports")
        self.assertEqual(self.invoke([*helper, "menu"]).strip(), "reports\tRun reports")
        write(self.target, "scripts/addon_extensions/Reports.json", {"name": "Reports"})
        self.invoke([*helper, "dns"], success=False)

    def test_ci_review_warns_about_replacements_automation_and_unverified_sources(self):
        helpers = runpy.run_path(str(BASE / "tools/update_check/security_balance_review.py"))
        notices = list(
            helpers["warnings_for"](
                ["roles/example/tasks/main.yml"],
                "--- a/roles/example/tasks/main.yml\n+++ b/roles/example/tasks/main.yml\n"
                "-    - name: Discover approved site\n+      ansible.builtin.get_url:\n",
                {"fields": []},
                {"fields": [{"key": "site_source", "required": True}]},
                ["roles/example/tasks/main.yml"],
            )
        )
        self.assertEqual(len(notices), 4)
        self.assertIn("signed Homelab", notices[0][1])
        self.assertIn("New required setting site_source", notices[-1][1])

    def test_receipted_addon_must_not_be_silently_unregistered(self):
        self.make_addon("SSS")
        self.install("SSS")
        self.marker.write_text(
            "\n".join(line for line in self.marker.read_text().splitlines() if line.strip() != "# addon=SSS") + "\n"
        )
        self.assert_blocked()

    def test_legacy_migration_requires_consent_and_preserves_local_files(self):
        self.install()
        self.make_addon("SSS")
        old = write(self.target, SSS_PATH, "# old managed version\n")
        extra = write(self.target, "playbooks/security/sss/operator.txt", "keep\n")
        settings = write(self.target, "group_vars/all/settings.yml", "features:\n  sss: true\n")
        fresh = json.loads(self.receipt.read_text())
        legacy = {k: fresh[k] for k in ("profile", "files")}
        legacy.update(schema=1, source="main")
        legacy["files"][SSS_PATH] = hashlib.sha256(old.read_bytes()).hexdigest()
        write(self.target, ".controller-install.json", legacy)
        self.assert_blocked()
        self.register("SSS")
        old.write_text("# edited locally\n")
        self.assert_blocked()
        old.write_text("# old managed version\n")
        before = (self.receipt.read_bytes(), self.marker.read_bytes())
        self.check("--apply")
        self.assertEqual(old.read_text(), "---\n[]\n")
        self.assertEqual(json.loads(self.receipt.read_text())["owners"][SSS_PATH], "SSS")
        self.assertEqual(extra.read_text(), "keep\n")
        self.assertEqual(settings.read_text(), "features:\n  sss: true\n")
        backup = max((self.target / ".local/controller-updates").iterdir()).name
        self.check("--rollback", backup)
        self.assertEqual(old.read_text(), "# old managed version\n")
        self.assertEqual((self.receipt.read_bytes(), self.marker.read_bytes()), before)
        self.assertEqual(extra.read_text(), "keep\n")

    def test_unmanaged_file_at_addon_destination_is_a_conflict(self):
        self.install()
        self.make_addon("SSS")
        self.register("SSS")
        write(self.target, SSS_PATH, "# site-specific\n")
        self.assert_blocked()

    @unittest.skipUnless(
        os.environ.get("CONTROLLER_TEST_ADDON_REPO"), "set CONTROLLER_TEST_ADDON_REPO to test the SSS staging checkout"
    )
    def test_actual_sss_staging_in_synthetic_controller(self):
        repo = self.repos["SSS"]
        source = Path(os.environ["CONTROLLER_TEST_ADDON_REPO"]).resolve()
        git(repo, "fetch", "--no-tags", str(source), "refs/heads/staging:refs/heads/staging")
        git(repo, "switch", "staging")
        self.make_profile()
        self.install("SSS", profile=True)
        self.assertEqual((self.target / SSS_PATH).read_bytes(), (repo / "setup.yml").read_bytes())
        self.assertEqual(
            json.loads(self.receipt.read_text())["modules"]["SSS"]["commit"],
            git(source, "rev-parse", "staging").strip(),
        )
        self.assertEqual(
            json.loads(self.check("--staging", "--json"))["versions"]["SSS"],
            "s" + (repo / "VERSION.txt").read_text().strip(),
        )

    @unittest.skipUnless(
        os.environ.get("CONTROLLER_TEST_REPO_DIR"), "set CONTROLLER_TEST_REPO_DIR for the stable migration chain"
    )
    def test_legacy_verifiers_cover_historical_bridge_commits(self):
        source = Path(os.environ["CONTROLLER_TEST_REPO_DIR"]).resolve() / "Ansible-Allgm"
        self.load_full_snapshot("Allgm", "f5be1ec9331357dd60bd8f385ec6a0d874ea60d4")
        verifier = self.work / "prior-verifier.py"
        relative = "update_check/staging_manifest.py"
        verifier.write_bytes((self.repos["Allgm"] / relative).read_bytes())
        # These archived bridge commits predate signed releases.
        refs = (
            "5fd77a75b6d089f063dccc675f50d07b074925c8",
            "c7d2d7cbd881a7387d2fa424c10dfabc48a3fd41",
            "760166ebd9fd0b933b17307c6ace6855719c0652",
            "72cf9e3423fccc7d289e29e6016c4550405bd156",
        )
        for ref in refs:
            subprocess.run(
                [sys.executable, verifier, "verify", "Allgm", ref], cwd=source, check=True, capture_output=True
            )
            verifier.write_bytes(subprocess.check_output(["git", "-C", source, "show", f"{ref}:{relative}"]))

    def load_full_snapshot(self, name, ref="staging", destination="main"):
        # Pull only committed trees from explicitly provided local repositories.
        source = Path(os.environ["CONTROLLER_TEST_REPO_DIR"]).resolve() / ("Ansible-" + name)
        repo = self.repos[name]
        git(repo, "fetch", "--no-tags", str(source), ref)
        git(repo, "switch", "-qC", destination, "FETCH_HEAD")
        return git(repo, "rev-parse", "HEAD").strip()

    def load_staging_fixture(self, name, destination="main"):
        ref = self.load_full_snapshot(name, "refs/remotes/origin/staging", destination)
        if name != "Allgm":
            return ref
        # Reuse the transport fixture in the disposable full snapshot. The
        # release-trust suite checks authentic tag objects separately.
        repo = self.repos[name]
        substitute_release_transport(repo, self.work / "release-state")
        commit(repo, name)
        return git(repo, "rev-parse", "HEAD").strip()

    @unittest.skipUnless(
        os.environ.get("CONTROLLER_TEST_REPO_DIR"),
        "set CONTROLLER_TEST_REPO_DIR to test the complete sealed sibling repositories",
    )
    def test_full_profile_and_addon_snapshot(self):
        revisions = {}
        for name in ("Allgm", "Homelab", "SSS"):
            revisions[name] = self.load_staging_fixture(name)
            git(self.repos[name], "branch", "-f", "staging", "main")
        home = self.repos["Homelab"]
        sss = self.repos["SSS"]
        self.invoke(
            [
                home / "install-controller",
                "--allgm",
                self.repos["Allgm"],
                "--target",
                self.target,
                "--skip-runtime",
                "--unverified-local-checkout",
                "--addon",
                sss,
                "--addon-url",
                "SSS=" + URLS["SSS"],
            ]
        )
        for path in (SSS_PATH, "bin/control.d/sss.json", "descriptions/commands/sss.md"):
            self.assertTrue((self.target / path).is_file())
        self.assertEqual((self.target / SSS_PATH).read_bytes(), (sss / "setup.yml").read_bytes())
        self.assertEqual(json.loads(self.receipt.read_text())["owners"][SSS_PATH], "SSS")
        audit = json.loads(self.check("--only", "addon-sss", "--json"))
        self.assertEqual([(c["id"], c["status"]) for c in audit["extensions"]], [("addon-sss", "OK")])
        preview = json.loads(self.check("--staging", "--json"))
        self.assertEqual(set(preview["versions"]), set(revisions))
        self.assertFalse(preview["applied"])
        receipt, versions = self.receipt.read_bytes(), self.marker.read_bytes()
        self.check("--staging", "--apply")
        modules = json.loads(self.receipt.read_text())["modules"]
        self.assertEqual({n: m["commit"] for n, m in modules.items()}, revisions)
        post_update = json.loads(self.check("--only", "addon-sss", "--json"))["extensions"]
        self.assertEqual(post_update[0]["verified_version"], preview["versions"]["SSS"])
        self.assertCountEqual(self.versions(), [f"{n} {v}" for n, v in preview["versions"].items()])
        backup = max((self.target / ".local/controller-updates").iterdir()).name
        self.check("--rollback", backup)
        self.assertEqual((self.receipt.read_bytes(), self.marker.read_bytes()), (receipt, versions))

    @unittest.skipUnless(
        os.environ.get("CONTROLLER_TEST_REPO_DIR") and os.environ.get("CONTROLLER_TEST_PRE_ADDON_REF"),
        "set CONTROLLER_TEST_REPO_DIR and CONTROLLER_TEST_PRE_ADDON_REF for downgrade coverage",
    )
    def test_full_base_downgrade_then_run_previous_checker(self):
        self.load_staging_fixture("Allgm", destination="staging")
        self.install()
        stage_only = {"tools/controller_addons.py", "tools/controller_transaction.py", "update_check/legacy_sss.json"}
        self.assertTrue(stage_only <= json.loads(self.receipt.read_text())["files"].keys())
        repo = self.repos["Allgm"]
        self.load_full_snapshot("Allgm", ref=os.environ["CONTROLLER_TEST_PRE_ADDON_REF"])
        self.assertNotIn("addon_contract", json.loads((repo / "controller-base.json").read_text()))
        self.check("--auto")
        self.assertEqual(
            (self.target / "update_check/rollout.py").read_bytes(), (repo / "update_check/rollout.py").read_bytes()
        )
        old_preview = json.loads(self.check("--remote", "--json"))
        self.assertEqual(old_preview["versions"], {"Allgm": (repo / "VERSION.txt").read_text().strip()})
        for path in stage_only:
            self.assertFalse((self.target / path).exists(), path)

        # The verified new checkout can migrate the old controller without making its legacy
        # checker load the new contract. Roll back with the now-installed new checker.
        git(repo, "switch", "-q", "staging")
        self.invoke([sys.executable, repo / "update_check/rollout.py", "--staging", "--apply", "--root", self.target])
        self.assertTrue((self.target / "lib/i18n/status_codes.json").is_file())
        backup = max((self.target / ".local/controller-updates").iterdir()).name
        result = self.check("--lang=en", "--rollback", backup)
        self.assertIn("Controller code restored", result)
        self.assertFalse((self.target / "lib/i18n/status_codes.json").exists())
        self.assertEqual(json.loads(self.check("--remote", "--json"))["versions"], old_preview["versions"])

    @unittest.skipUnless(
        os.environ.get("CONTROLLER_TEST_REPO_DIR"),
        "set CONTROLLER_TEST_REPO_DIR to exercise the previous register format",
    )
    def test_registered_site_can_migrate_and_return_to_previous_controller(self):
        # This pre-add-on checker writes a schema-1 register. Its installer predates signed release provenance.
        previous = "4acc9046afd019062f285b478d263a9746afbe50"
        self.load_full_snapshot("Allgm", previous)
        self.invoke([self.repos["Allgm"] / "bin/install-controller", "--target", self.target, "--skip-runtime"])
        receipt_before = self.receipt.read_bytes()
        package = self.work / "approved-package"
        name = "scripts/site-only.sh"
        source = write(
            package, "code/" + name, "#!/bin/sh\n# manuell-integriert: ja\n# bereinigung: behalten\nexit 0\n"
        )
        old = [sys.executable, self.target / "tools/local_extension.py", "--controller", self.target]
        self.invoke([*old, "approve", package, name, hashlib.sha256(source.read_bytes()).hexdigest()])
        self.invoke([*old, "install", package])
        site = self.target.with_name(self.target.name + "-local")
        before = (site / "register.json").read_bytes()
        code_before = snapshot(site / "code")
        self.assertEqual(json.loads(before)["schema"], 1)

        self.load_staging_fixture("Allgm", destination="staging")
        repo = self.repos["Allgm"]
        checker = [sys.executable, repo / "update_check/check.py", "--root", self.target]
        migrate = [sys.executable, repo / "tools/migrate_local_extensions.py", "--controller", self.target]
        report = json.loads(self.invoke([*checker, "--staging", "--apply", "--json"], success=False))
        self.assertEqual(report["local_extensions"]["status"], "MIGRATION_REQUIRED")
        self.assertEqual(self.receipt.read_bytes(), receipt_before)
        self.invoke([*migrate, "--check"])
        self.invoke([*migrate, "--apply"])
        (backup,) = site.glob("register.json.schema1.*.bak")
        self.assertEqual(backup.read_bytes(), before)
        self.invoke([*checker, "--staging", "--apply"])
        self.assertEqual(json.loads(self.check("--only", "local", "--json"))["local_extensions"]["status"], "OK")
        controller_backup = max((self.target / ".local/controller-updates").iterdir()).name
        installed = self.receipt.read_bytes()
        self.check("--rollback", controller_backup, success=False)
        self.assertEqual(self.receipt.read_bytes(), installed)
        self.invoke([*migrate, "--rollback", backup])
        self.check("--rollback", controller_backup)
        self.assertEqual(self.receipt.read_bytes(), receipt_before)
        self.assertEqual((site / "register.json").read_bytes(), before)
        self.assertEqual(snapshot(site / "code"), code_before)
        self.assertEqual(json.loads(self.check("--only", "local", "--json"))["local_extensions"]["status"], "OK")
