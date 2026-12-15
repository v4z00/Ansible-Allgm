"""Regression tests for the handoff from the piped script to the local installer."""

from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import pipe_install  # noqa: E402 - Use the installer from this checkout.
import rollout  # noqa: E402 - Use the updater from this checkout.


class PipeInstallTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.target = root / "controller"
        self.base = root / "source/Allgm"
        self.base.mkdir(parents=True)
        for attr, val in (("TARGET", self.target), ("BASE", self.base)):
            replacement = patch.object(pipe_install, attr, val)
            replacement.start()
            self.addCleanup(replacement.stop)

    def test_fresh_language_suggestion_and_override(self):
        choose = pipe_install.installer.first_install_language
        with patch.dict(os.environ, {"LANG": "en_US.UTF-8", "LC_MESSAGES": "en", "LC_ALL": "de_DE.UTF-8"}):
            with patch("builtins.open", side_effect=[StringIO("invalid\n\n"), StringIO()]):
                self.assertEqual(choose(None), "de")
            with patch("builtins.open", side_effect=AssertionError("unexpected terminal access")):
                self.assertEqual(choose("en"), "en")
                self.assertEqual(choose(None, interactive=False), "de")

    def provenance(self):
        return patch.dict(os.environ, ANSIBLE_VERIFIED_RELEASES="/fixture/verified-releases.json")

    def test_overlay_is_data_for_one_base_installer(self):
        calls = []

        def run(argv, **kwargs):
            calls.append(("install", argv, kwargs["env"]))

        with (
            self.provenance(),
            patch.object(pipe_install, "verify_checkout", lambda repo, name: calls.append(("verify", name))),
            patch.object(
                pipe_install.github_https, "clone_main", lambda url, repo, *_: calls.append(("clone", repo.name))
            ),
            patch.object(subprocess, "run", run),
        ):
            pipe_install.install("Homelab", "", None, lang="en")
        self.assertEqual(calls[:-1], [("verify", "Allgm"), ("clone", "Ansible-Homelab"), ("verify", "Homelab")])
        _, argv, env = calls[-1]
        self.assertEqual(
            argv, [str(self.base / "bin/install-controller"), "--target", str(self.target), "--lang", "en"]
        )
        self.assertEqual(env["ANSIBLE_STAGING_SOURCE"], str(self.base.parent / "Ansible-Homelab"))
        self.assertEqual(env["ANSIBLE_STAGING_OVERLAY"], "Homelab")

    def test_unverified_overlay_stops_before_download_token_or_execution(self):
        with (
            patch.dict(os.environ),
            patch.object(pipe_install, "verify_checkout") as verify,
            patch.object(pipe_install.github_https, "clone_main") as clone,
            patch.object(pipe_install, "save_token") as save,
            patch.object(subprocess, "run") as run,
        ):
            os.environ.pop("ANSIBLE_VERIFIED_RELEASES", None)
            with self.assertRaisesRegex(pipe_install.installer.release_trust.ReleaseError, "release.install"):
                pipe_install.install("ExampleOverlay", "/fixture/input", "/fixture/output")
        for action in (verify, clone, save, run):
            action.assert_not_called()
        self.assertFalse(self.target.exists())

    def test_invalid_overlay_never_starts_installer_or_persists_token(self):
        with (
            self.provenance(),
            patch.object(pipe_install, "verify_checkout", side_effect=[None, ValueError("SHA-256")]),
            patch.object(pipe_install.github_https, "clone_main"),
            patch.object(pipe_install, "save_token") as save,
            patch.object(subprocess, "run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                pipe_install.install("ExampleOverlay", "/fixture/input", "/fixture/output")
            save.assert_not_called()
            run.assert_not_called()
            self.assertFalse(self.target.exists())

    def test_existing_unmanaged_controller_is_preserved(self):
        self.target.mkdir()
        existing = self.target / "operator-file"
        existing.write_text("lokal\n")
        with patch.object(subprocess, "run") as run, self.assertRaisesRegex(ValueError, "--update"):
            pipe_install.install("Allgm", "", None)
        run.assert_not_called()
        self.assertEqual(existing.read_text(), "lokal\n")


class CheckoutVerificationTest(unittest.TestCase):
    """The pipe, bootstrap and update paths share one check of the working tree."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name).resolve() / "ExampleOverlay"
        self.files = {
            "VERSION.txt": "1.0.0\n",
            "controller-overlay.json": "{}\n",
            "roles/example/tasks/main.yml": "---\n",
            "bin/example": "#!/bin/sh\nexit 0\n",
            "examples/example/settings.example.yml": "---\n",
        }
        for rel, content in self.files.items():
            path = self.repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        (self.repo / "bin/example").chmod(0o755)
        self.git("init", "--quiet", "--template=")
        self.git("add", ".")
        manifest = pipe_install.staging_manifest
        seal = manifest.create(self.repo, "ExampleOverlay", ":index")
        (self.repo / manifest.MANIFEST).write_text(json.dumps(seal))
        self.git("add", ".")
        self.git("commit", "-qm", "Fixture")

    def git(self, *args):
        config = ("user.name=Fixture", "user.email=test@example.invalid", "commit.gpgSign=false")
        options = [part for value in (*config, "core.hooksPath=/dev/null") for part in ("-c", value)]
        subprocess.run(["git", *options, *args], cwd=self.repo, capture_output=True, check=True)  # noqa: S603, S607

    def assert_rejected(self, rel):
        for verify in (pipe_install.verify_checkout, rollout.checkout):
            with self.subTest(verify=verify.__module__), self.assertRaisesRegex(ValueError, rel):
                verify(self.repo, "ExampleOverlay")
        installer = pipe_install.installer
        original = installer.verify_checkout

        def overlay_only(repo, name):
            if repo == self.repo:
                original(repo, name)

        with (
            patch.object(installer, "verify_checkout", overlay_only),
            self.assertRaisesRegex(ValueError, rel),
        ):
            installer.local_sources(self.repo, "ExampleOverlay", {}, verified=True)

    def test_clean_checkout_is_accepted(self):
        entries = pipe_install.installer.verify_checkout(self.repo, "ExampleOverlay")
        self.assertIn("roles/example/tasks/main.yml", entries)
        _, files = rollout.checkout(self.repo, "ExampleOverlay")
        self.assertEqual({"roles/example/tasks/main.yml", "bin/example"}, set(files))

    def test_changed_content_is_rejected(self):
        for rel in ("roles/example/tasks/main.yml", "examples/example/settings.example.yml"):
            (self.repo / rel).write_text("changed: true\n")
            self.assert_rejected(rel)
            (self.repo / rel).write_text(self.files[rel])

    def test_changed_executable_bit_is_rejected(self):
        (self.repo / "bin/example").chmod(0o644)
        self.assert_rejected("bin/example")

    def test_untracked_code_is_rejected(self):
        (self.repo / "roles/example/tasks/extra.yml").write_text("---\n")
        self.assert_rejected("roles/example/tasks/extra.yml")

    def test_linked_code_is_rejected(self):
        path = self.repo / "roles/example/tasks/main.yml"
        path.rename(self.repo.parent / "outside.yml")
        path.symlink_to(self.repo.parent / "outside.yml")
        self.assert_rejected("roles/example/tasks/main.yml")


if __name__ == "__main__":
    unittest.main()
