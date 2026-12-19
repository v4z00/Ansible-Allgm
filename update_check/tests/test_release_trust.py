"""Exercise the OpenSSH verification path with temporary signing keys and Git bundles."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "update_check"))
import release_trust as release  # noqa: E402 - Use the verifier from this checkout.
import release_bootstrap  # noqa: E402 - Exercise the bootstrap from this checkout.
import release_policy  # noqa: E402 - Exercise policy provisioning and rotation.
import login_update  # noqa: E402 - Use the login renderer from this checkout.

ORIGIN = "https://github.com/v4z00/ansible-allgm.git"
HOMELAB_ORIGIN = "https://github.com/v4z00/ansible-homelab.git"
HOMELAB_ADDON = "Homelab-Addon"


def command(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, capture_output=True, check=True)  # noqa: S603 - Local test tools and fixtures.


class ReleaseTrustTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(os.umask, os.umask(0o077))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "source"
        self.trust = self.root / "trust"
        self.trust.mkdir(mode=0o700)
        self.key = self.root / "key"
        self.other = self.root / "other"
        for key in (self.key, self.other):
            command("/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key))
        self.git("init", "--quiet", "--template=", str(self.repo), cwd=self.root)
        (self.repo / "VERSION.txt").write_text("1.2.3\n")
        (self.repo / "install.sh").write_text("#!/bin/sh\nexit 99\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Fixture")
        (self.trust / "allowed").write_text("release namespaces=\"git\" " + self.key.with_suffix(".pub").read_text())
        (self.trust / "allowed-test").write_text(
            "staging namespaces=\"git\" " + self.other.with_suffix(".pub").read_text()
        )
        (self.trust / "revoked").touch()
        policy = {
            "schema": 1,
            "generation": 1,
            "modules": {
                "Allgm": {
                    "url": ORIGIN,
                    "stable": {"minimum": "v1.0.0", "allowed_signers": "allowed", "revoked": "revoked"},
                    "staging": {
                        "minimum": "staging/v1.0.0-test.1",
                        "allowed_signers": "allowed-test",
                        "revoked": "revoked",
                    },
                }
            },
        }
        (self.trust / "policy.json").write_text(json.dumps(policy))

    def git(self, *args, cwd=None):
        return command(
            "/usr/bin/git",
            "-c",
            "user.name=Release Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgSign=false",
            *args,
            cwd=cwd or self.repo,
        )

    def sign(self, tag="v1.2.3", key=None, **changes):
        metadata = {
            "schema": "ansible-controller-release-v1",
            "module": "Allgm",
            "origin": ORIGIN,
            "channel": "stable",
            "tag": tag,
        } | changes
        self.git(
            "-c",
            "gpg.format=ssh",
            "-c",
            f"user.signingKey={key or self.key}",
            "tag",
            "-s",
            "-m",
            json.dumps(metadata),
            tag,
        )

    def fetch(self, tag="v1.2.3", *, previous=None, checkout=True, channel="stable"):
        bundle = self.root / "release.bundle"
        bundle.unlink(missing_ok=True)
        self.git("bundle", "create", str(bundle), f"refs/tags/{tag}")
        return release.fetch_release(
            release.Policy(self.trust),
            "Allgm",
            ORIGIN,
            channel,
            self.root / "target",
            controller=self.root / "controller",
            bundle=bundle,
            previous=previous,
            checkout=checkout,
        )

    def test_signed_tag_materializes_exact_commit(self):
        self.sign()
        verified = self.fetch()
        self.assertEqual(self.git("rev-parse", "HEAD").stdout.decode().strip(), verified.commit)
        self.assertEqual("v1.2.3", verified.tag)
        self.assertTrue(verified.fingerprint.startswith("SHA256:"))
        self.assertEqual((self.repo / "install.sh").read_bytes(), (self.root / "target/install.sh").read_bytes())

    def online_fixture(self, key):
        self.sign(key=key)
        tag = "v1.2.3"
        ref = f"refs/tags/{tag}"
        oid = self.git("rev-parse", ref).stdout.strip()
        raw = self.git("cat-file", "tag", ref).stdout
        payload, marker, signature = raw.partition(release.SIGNATURE)
        response = (
            json.dumps(
                {
                    "sha": oid.decode(),
                    "verification": {
                        "verified": True,
                        "payload": payload.decode(),
                        "signature": (marker + signature).decode(),
                    },
                }
            ).encode()
            + b"\n200"
        )
        commands = []
        original_git = release.Git.run
        original_run = subprocess.run

        def metadata(argv, *args, **kwargs):
            if argv[0] == "/usr/bin/curl":
                commands.append("GET tag")
                return subprocess.CompletedProcess(argv, 0, stdout=response, stderr=b"")
            return original_run(argv, *args, **kwargs)

        def git(git_instance, *args, **kwargs):
            commands.append(args[0])
            if args[0] == "ls-remote":
                return subprocess.CompletedProcess(args, 0, stdout=oid + b"\t" + ref.encode() + b"\n", stderr=b"")
            if args[0] == "fetch":
                self.assertEqual(self.git("rev-parse", "HEAD").stdout.decode().strip(), args[-1])
                return original_git(git_instance, *args[:-2], str(self.repo), args[-1], local_bundle=True, **kwargs)
            return original_git(git_instance, *args, **kwargs)

        return commands, patch.object(release.subprocess, "run", metadata), patch.object(release.Git, "run", git)

    def test_online_download_starts_after_signature_verification(self):
        commands, metadata, source = self.online_fixture(self.key)
        with metadata, source:
            release.fetch_release(
                release.Policy(self.trust),
                "Allgm",
                ORIGIN,
                "stable",
                self.root / "target",
                controller=self.root / "controller",
            )
        self.assertLess(commands.index("GET tag"), commands.index("verify-tag"))
        self.assertLess(commands.index("verify-tag"), commands.index("fetch"))

    def test_online_review_verifies_objects_without_checking_out_files(self):
        commands, metadata, source = self.online_fixture(self.key)
        destination = self.root / "review"
        with metadata, source:
            verified = release.fetch_release(
                release.Policy(self.trust),
                "Allgm",
                ORIGIN,
                "stable",
                destination,
                controller=self.root / "controller",
                checkout=False,
                fetch_objects=True,
            )
        self.assertLess(commands.index("verify-tag"), commands.index("fetch"))
        self.assertNotIn("checkout", commands)
        self.assertEqual(self.git("show", f"{verified.commit}:VERSION.txt", cwd=destination).stdout, b"1.2.3\n")
        self.assertEqual(list(destination.iterdir()), [destination / ".git"])

    def test_github_verified_flag_cannot_trigger_unauthorized_download(self):
        commands, metadata, source = self.online_fixture(self.other)
        with metadata, source, self.assertRaisesRegex(release.ReleaseError, "release.signature_untrusted"):
            release.fetch_release(
                release.Policy(self.trust),
                "Allgm",
                ORIGIN,
                "stable",
                self.root / "target",
                controller=self.root / "controller",
            )
        self.assertIn("verify-tag", commands)
        self.assertNotIn("fetch", commands)

    def test_online_login_checks_only_tag_metadata(self):
        commands, metadata, source = self.online_fixture(self.key)
        with metadata, source:
            release.fetch_release(
                release.Policy(self.trust),
                "Allgm",
                ORIGIN,
                "stable",
                self.root / "target",
                controller=self.root / "controller",
                checkout=False,
            )
        self.assertIn("verify-tag", commands)
        self.assertNotIn("fetch", commands)

    def test_login_mode_leaves_worktree_empty(self):
        self.sign()
        self.fetch(checkout=False)
        self.assertFalse((self.root / "target/install.sh").exists())

    def test_tampered_tag_message_is_rejected(self):
        self.sign()
        raw = self.git("cat-file", "tag", "refs/tags/v1.2.3").stdout
        changed = raw.replace(b"\n-----BEGIN SSH SIGNATURE-----", b" \n-----BEGIN SSH SIGNATURE-----")
        result = subprocess.run(
            ["/usr/bin/git", "hash-object", "-t", "tag", "-w", "--stdin"],
            cwd=self.repo,
            input=changed,
            capture_output=True,
            check=True,
        )
        self.git("update-ref", "refs/tags/v1.2.3", result.stdout.decode().strip())
        with self.assertRaisesRegex(release.ReleaseError, "release.signature_untrusted"):
            self.fetch()
        self.assertFalse((self.root / "target/install.sh").exists())

    def test_ref_alias_and_wrong_module_stop_before_checkout(self):
        self.sign(module="Homelab")
        with self.assertRaisesRegex(release.ReleaseError, "release.binding"):
            self.fetch()
        self.git("update-ref", "refs/tags/v1.2.4", "refs/tags/v1.2.3")
        with self.assertRaisesRegex(release.ReleaseError, "release.binding"):
            self.fetch("v1.2.4")
        self.assertFalse((self.root / "target/install.sh").exists())

    def test_unsigned_tag_is_rejected(self):
        self.git("tag", "v1.2.3")
        with self.assertRaisesRegex(release.ReleaseError, "release.signature_missing"):
            self.fetch()

    def test_untrusted_and_revoked_signers_are_rejected(self):
        self.sign(key=self.other)
        with self.assertRaisesRegex(release.ReleaseError, "release.signature_untrusted"):
            self.fetch()
        self.git("tag", "-d", "v1.2.3")
        self.sign()
        (self.trust / "revoked").write_bytes(self.key.with_suffix(".pub").read_bytes())
        (self.root / "target").rename(self.root / "rejected-target")
        with self.assertRaisesRegex(release.ReleaseError, "release.signature_untrusted"):
            self.fetch()

    def test_older_version_and_retag_are_rejected(self):
        self.sign()
        for tag in ("v1.2.3", "v1.2.4"):
            with self.assertRaisesRegex(release.ReleaseError, "release.regression"):
                self.fetch(previous={"tag": tag, "tag_oid": "0" * 40})

    def test_staging_uses_its_own_key_and_version_floor(self):
        tag = "staging/v1.2.3-test.1"
        self.sign(tag, key=self.other, channel="staging")
        with self.assertRaisesRegex(release.ReleaseError, "release.signature_missing"):
            self.fetch(tag)
        self.assertEqual(self.fetch(tag, channel="staging").tag, tag)

    def test_staging_bootstrap_preserves_staging_version_in_receipt(self):
        tag = "staging/v1.2.3-test.1"
        self.sign(tag, key=self.other, channel="staging")
        candidate = self.fetch(tag, channel="staging")
        policy = release.Policy(self.trust)
        controller = self.root / "controller"
        history = release.History(policy, controller, self.root / "state")
        provenance = self.root / "provenance.json"
        release.write_json(provenance, {"generation": policy.generation, "modules": {"Allgm": candidate.record()}})
        layout = {"modules": {"Allgm": {"kind": "base", "version": "1.2.3"}}}
        install = login_update.install
        with (
            patch.dict(install.os.environ, ANSIBLE_VERIFIED_RELEASES=str(provenance)),
            patch.object(release, "Policy", return_value=policy),
            patch.object(release, "History", return_value=history),
        ):
            _, _, branch = install.verified_releases(controller, layout, {"Allgm": self.root / "target"})
        self.assertEqual("staging", branch)
        self.assertEqual("s1.2.3", layout["modules"]["Allgm"]["version"])

    def test_rollback_holds_cron_and_keeps_version_floor(self):
        self.sign()
        installed = self.fetch()
        policy = release.Policy(self.trust)
        controller = self.root / "controller"
        state = self.root / "state"
        history = release.History(policy, controller, state)
        history.store([installed])
        history.hold_rollback([installed])
        history = release.History(policy, controller, state)
        self.assertEqual(installed.record(), history.previous("stable", "Allgm"))
        self.assertTrue(history.blocks_auto([installed]))
        history.clear_rollback_hold([installed])
        self.assertFalse(release.History(policy, controller, state).blocks_auto([installed]))

    def history(self):
        return release.History(release.Policy(self.trust), self.root / "controller", self.root / "state")

    @staticmethod
    def candidate(tag, digit, module="Allgm", channel="stable"):
        return release.Release(module, channel, ORIGIN, tag, digit * 40, digit * 40, "SHA256:fixture")

    def test_sequential_rollbacks_keep_every_withdrawn_release_blocked(self):
        newest, middle = self.candidate("v1.3.0", "3"), self.candidate("v1.2.0", "2")
        self.history().store([newest])
        self.history().hold_rollback([newest])
        self.history().hold_rollback([middle])
        history = self.history()
        self.assertTrue(history.blocks_auto([newest]))
        self.assertTrue(history.blocks_auto([middle]))
        self.assertFalse(history.blocks_auto([self.candidate("v1.4.0", "4")]))
        # An older checker compares only this value with the newest published release.
        self.assertEqual({"Allgm": newest.tag_oid}, history.data["rollback"])

    def test_rollback_of_another_module_keeps_existing_blocks(self):
        first, second = self.candidate("v1.3.0", "3"), self.candidate("v2.0.0", "5", module="Extra")
        self.history().hold_rollback([first])
        self.history().hold_rollback([second])
        self.assertTrue(self.history().blocks_auto([first]))
        self.assertTrue(self.history().blocks_auto([second]))

    def test_legacy_rollback_state_is_honored_and_extended(self):
        newest, middle = self.candidate("v1.3.0", "3"), self.candidate("v1.2.0", "2")
        self.history().store([newest])
        path = self.history().path
        state = json.loads(path.read_text()) | {"rollback": {"Allgm": newest.tag_oid}}
        release.write_json(path, state)
        self.assertTrue(self.history().blocks_auto([newest]))
        self.history().hold_rollback([middle])
        self.assertTrue(self.history().blocks_auto([newest]))
        # An older checker replaces its own field, while retaining unknown fields.
        state = json.loads(path.read_text()) | {"rollback": {"Allgm": middle.tag_oid}}
        release.write_json(path, state)
        self.assertTrue(self.history().blocks_auto([newest]))

    def test_manual_apply_lifts_only_the_applied_release(self):
        newest, middle = self.candidate("v1.3.0", "3"), self.candidate("v1.2.0", "2")
        self.history().store([newest])
        self.history().hold_rollback([newest])
        self.history().hold_rollback([middle])
        preview = self.candidate("staging/v1.4.0-test.1", "6", channel="staging")
        self.history().clear_rollback_hold([preview])
        self.assertTrue(self.history().blocks_auto([newest]))
        self.history().clear_rollback_hold([newest])
        self.assertFalse(self.history().blocks_auto([newest]))
        self.assertTrue(self.history().blocks_auto([middle]))
        self.history().clear_rollback_hold([middle])
        self.assertEqual(({}, {}), tuple(self.history().data[key] for key in ("rollback", "rollback_blocks")))

    def test_damaged_rollback_state_is_rejected(self):
        self.history().store([self.candidate("v1.3.0", "3")])
        path = self.history().path
        original = json.loads(path.read_text())
        for damage in (
            {"rollback": []},
            {"rollback": {"Allgm": 1}},
            {"rollback_blocks": {"Allgm": "3" * 40}},
            {"rollback_blocks": {"Allgm": ["invalid"]}},
        ):
            with self.subTest(damage=damage):
                release.write_json(path, original | damage)
                with self.assertRaisesRegex(release.ReleaseError, "release.policy"):
                    self.history()

    def verify_provenance(self, candidate):
        """Run the installer check which follows acquisition of the controller lock."""
        install = login_update.install
        provenance = self.root / "provenance.json"
        release.write_json(provenance, {"generation": 1, "modules": {"Allgm": candidate.record()}})
        layout = {"modules": {"Allgm": {"kind": "base", "version": "1.2.3"}}}
        with (
            patch.dict(install.os.environ, ANSIBLE_VERIFIED_RELEASES=str(provenance)),
            patch.object(release, "Policy", return_value=release.Policy(self.trust)),
            patch.object(release, "History", return_value=self.history()),
        ):
            return install.verified_releases(self.root / "controller", layout, {"Allgm": self.root / "target"})

    def test_installer_rechecks_history_changed_after_bootstrap(self):
        self.sign()
        candidate = self.fetch()
        self.verify_provenance(candidate)
        for tag, digit in (("v1.3.0", "3"), (candidate.tag, "4")):
            with self.subTest(tag=tag):
                # A concurrent installation finished between the bootstrap check and the lock.
                self.history().store([self.candidate(tag, digit)])
                with self.assertRaisesRegex(release.ReleaseError, "release.regression"):
                    self.verify_provenance(candidate)

    def test_installer_rechecks_policy_floor_and_origin(self):
        self.sign()
        candidate = self.fetch()
        path = self.trust / "policy.json"
        policy = json.loads(path.read_text())
        policy["modules"]["Allgm"]["stable"]["minimum"] = "v1.2.4"
        path.write_text(json.dumps(policy))
        with self.assertRaisesRegex(release.ReleaseError, "release.regression"):
            self.verify_provenance(candidate)
        policy["modules"]["Allgm"]["url"] = "https://github.com/example/other.git"
        path.write_text(json.dumps(policy))
        with self.assertRaisesRegex(release.ReleaseError, "release.policy"):
            self.verify_provenance(candidate)

    def test_installer_rollback_blocks_the_withdrawn_release(self):
        install = login_update.install
        newest, older = self.candidate("v1.3.0", "3"), self.candidate("v1.2.0", "2")
        controller = self.root / "controller"
        controller.mkdir()
        receipt = controller / install.RECEIPT

        def record(candidate):
            module = {"kind": "base", "version": candidate.tag[1:], "release": candidate.record()}
            release.write_json(receipt, {"schema": 2, "files": {}, "owners": {}, "modules": {"Allgm": module}})

        record(newest)
        with (
            patch.object(release, "Policy", return_value=release.Policy(self.trust)),
            patch.object(release, "History", return_value=self.history()),
            patch.object(install, "rollback_controller", side_effect=lambda *_: record(older)),
        ):
            install.rollback_release(controller, "backup")
        self.assertTrue(self.history().blocks_auto([newest]))
        self.assertFalse(self.history().blocks_auto([older]))
        self.assertEqual(newest.record(), self.history().previous("stable", "Allgm"))

    def test_existing_large_receipt_recovers_signed_history(self):
        self.sign()
        verified = self.fetch()
        controller = self.root / "controller"
        controller.mkdir()
        receipt = controller / ".controller-install.json"
        release.write_json(
            receipt,
            {
                "modules": {"Allgm": {"version": "1.2.3", "release": verified.record()}},
                "files": {f"roles/fixture/tasks/task-{index:04d}.yml": "a" * 64 for index in range(3500)},
            },
        )
        self.assertGreater(receipt.stat().st_size, 256 * 1024)
        history = release.History(release.Policy(self.trust), controller, self.root / "state")
        self.assertEqual(verified.record(), history.previous("stable", "Allgm"))

    def test_login_notice_is_red_and_manually_actionable(self):
        for lang, headline in (("de", "Controller-Updates verfügbar"), ("en", "Controller updates available")):
            login_update.configure(lang=lang)
            lines = login_update.notice(Path("/root/ansible"), {"Allgm": "1.2.3", "Homelab": "2.0.0"}).splitlines()
            self.assertTrue(lines[0].startswith("\033[31m" + headline))
            self.assertIn("Allgm 1.2.3, Homelab 2.0.0", lines[0])
            self.assertTrue(lines[1].endswith("update-check --remote"))
            self.assertTrue(lines[2].endswith("update-check --apply\033[0m"))
        login_update.configure(lang="de")

    def test_login_checks_only_installed_modules_and_ignores_noninteractive(self):
        controller = self.root / "controller"
        controller.mkdir()
        receipt = controller / ".controller-install.json"
        receipt.write_text(
            json.dumps(
                {
                    "modules": {"Allgm": {"version": "1.0.0"}},
                    "files": {f"roles/fixture/tasks/task-{index:04d}.yml": "a" * 64 for index in range(3500)},
                }
            )
        )
        versions = controller / "versions.txt"
        versions.write_text(f"Allgm|1.0.0|{ORIGIN}|\n# addon=SSS\nSSS|0.0.0|https://github.com/v4z00/sss.git|\n")
        receipt.chmod(0o600)
        versions.chmod(0o600)
        state = self.root / "state"
        state.mkdir(mode=0o700)
        policy = release.Policy(self.trust)
        history = release.History(policy, controller, state)
        self.sign()
        verified = self.fetch()
        with patch.object(release, "fetch_release", return_value=verified) as fetch:
            self.assertEqual({"Allgm": "1.2.3"}, login_update.known_releases(controller, policy, history))
            self.assertEqual({"Allgm": "1.2.3"}, login_update.known_releases(controller, policy, history))
            fetch.assert_called_once()
            self.assertFalse(fetch.call_args.kwargs["checkout"])
        with patch.object(sys.stdin, "isatty", return_value=False), patch.object(release, "Policy") as trust_policy:
            login_update.main()
            trust_policy.assert_not_called()

    def test_bootstrap_stops_at_invalid_overlay_manifest_before_installer(self):
        url = "https://github.com/v4z00/ansible-homelab.git"
        path = self.trust / "policy.json"
        policy = json.loads(path.read_text())
        policy["modules"]["Homelab"] = policy["modules"]["Allgm"] | {"url": url}
        path.write_text(json.dumps(policy))
        releases = {
            "Allgm": self.candidate("v1.3.0", "3"),
            "Homelab": self.candidate("v2.0.0", "5", module="Homelab"),
        }
        args = SimpleNamespace(
            profile="Homelab", staging=False, addon_url=[], addon_token_file=[], token_file="", bundle=[]
        )
        calls = []

        def run(argv, **kwargs):
            calls.append((argv, kwargs["cwd"]))
            if "Homelab" in argv:
                raise subprocess.CalledProcessError(2, argv)

        with (
            patch.object(release, "fetch_release", side_effect=lambda _policy, name, *_, **__: releases[name]),
            patch.object(release_bootstrap.subprocess, "run", run),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            release_bootstrap.invoke_installer(
                args, release.Policy(self.trust), self.history(), self.root / "controller", self.root
            )
        verifier = str(self.root / "Allgm/update_check/staging_manifest.py")
        self.assertEqual(
            [(["verify", name, item.commit], self.root / name, verifier) for name, item in releases.items()],
            [(argv[-3:], cwd, argv[-4]) for argv, cwd in calls],
        )

    def test_bad_addon_stops_bootstrap_before_any_payload_program(self):
        self.sign()
        bundle = self.root / "base.bundle"
        self.git("bundle", "create", str(bundle), "refs/tags/v1.2.3")
        addon_url = "https://github.com/v4z00/test-addon.git"
        policy_path = self.trust / "policy.json"
        policy_data = json.loads(policy_path.read_bytes())
        policy_data["modules"]["Extra"] = policy_data["modules"]["Allgm"] | {"url": addon_url}
        policy_path.write_text(json.dumps(policy_data))
        self.git("tag", "-d", "v1.2.3")
        self.sign(key=self.other, module="Extra", origin=addon_url)
        addon_bundle = self.root / "extra.bundle"
        self.git("bundle", "create", str(addon_bundle), "refs/tags/v1.2.3")
        args = SimpleNamespace(
            profile="Allgm",
            staging=False,
            addon_url=[f"Extra={addon_url}"],
            addon_token_file=[],
            token_file="",
            bundle=[f"Allgm={bundle}", f"Extra={addon_bundle}"],
        )
        controller = self.root / "controller"
        scratch = self.root / "bootstrap"
        scratch.mkdir()
        policy = release.Policy(self.trust)
        history = release.History(policy, controller, self.root / "state")
        with patch.object(release_bootstrap, "subprocess") as execution:
            with self.assertRaisesRegex(release.ReleaseError, "release.signature_untrusted"):
                release_bootstrap.invoke_installer(args, policy, history, controller, scratch)
            execution.run.assert_not_called()
        self.assertFalse(controller.exists())

    def test_publisher_bootstrap_confirms_once_and_separates_channels(self):
        publishers = self.root / "publishers"
        publishers.mkdir()
        (publishers / "stable.pub").write_bytes(self.key.with_suffix(".pub").read_bytes())
        (publishers / "staging.pub").write_bytes(self.other.with_suffix(".pub").read_bytes())
        (publishers / "sources.json").write_text(json.dumps({"Allgm": {"url": ORIGIN, "floor": "1.0.0"}}))
        (publishers / "sources.json").chmod(0o660)
        directory = self.root / "first-trust"
        prompts = []
        authorize = lambda prompt: prompts.append(prompt) or True  # noqa: E731 - Record interactions in this fixture.
        policy = release_policy.load_or_provision(directory, publishers=publishers, approve=authorize)
        release_policy.load_or_provision(directory, publishers=publishers, approve=authorize)
        self.assertEqual(len(prompts), 1)
        for channel in release_policy.CHANNELS:
            self.assertIn(f"{channel}: SHA256:", prompts[0])
        self.assertNotEqual(policy.rule("Allgm", ORIGIN, "stable")[0], policy.rule("Allgm", ORIGIN, "staging")[0])

    def test_addon_trust_uses_signed_catalog_or_a_single_new_publisher_confirmation(self):
        policy = release.Policy(self.trust)
        sss = "https://github.com/v4z00/ansible-sss.git"
        with patch.object(release_policy, "confirm", side_effect=AssertionError):
            policy = release_policy.authorize_addon(
                policy, "SSS", sss, "stable", signed_catalog={"SSS": {"url": sss, "floor": "0.1.0"}}
            )
        self.assertEqual(policy.rule("SSS", sss, "stable")[0], policy.rule("Allgm", ORIGIN, "stable")[0])
        prompts = []
        extra = "https://github.com/v4z00/ansible-extra.git"
        for _ in range(2):
            policy = release_policy.authorize_addon(
                policy,
                "Extra",
                extra,
                "stable",
                key_path=self.other.with_suffix(".pub"),
                approve=lambda prompt: prompts.append(prompt) or True,
            )
        self.assertEqual(len(prompts), 1)
        self.assertIn("SHA256:", prompts[0])

    def test_homelab_addon_enrollment_reuses_only_the_existing_channel_rules_for_its_source(self):
        catalog = json.loads((ROOT / "tools/release-publishers/sources.json").read_bytes())
        path = self.trust / "policy.json"
        data = release.load_json(path)
        data["modules"]["Homelab"] = release_policy.first_party_rules(catalog["Homelab"])
        for channel in release_policy.CHANNELS:
            original_signers = data["modules"]["Allgm"][channel]["allowed_signers"]
            predecessor_signers = f"homelab-{channel}"
            (self.trust / predecessor_signers).write_bytes((self.trust / original_signers).read_bytes())
            data["modules"]["Homelab"][channel]["allowed_signers"] = predecessor_signers
        with (self.trust / "allowed-test").open("a") as signers:
            signers.write('extra namespaces="git" ' + self.key.with_suffix(".pub").read_text())
        path.write_text(json.dumps(data))
        policy = release.Policy(self.trust)
        original = path.read_bytes()
        wrong_url = "https://github.com/v4z00/ansible-other.git"
        with self.assertRaisesRegex(release.ReleaseError, "release.policy"):
            release_policy.authorize_addon(policy, HOMELAB_ADDON, wrong_url, "stable", signed_catalog=catalog)
        self.assertEqual(path.read_bytes(), original)
        enrolled = policy
        for channel, floor, fingerprint in (
            ("stable", "v1.0.0", "SHA256:" + "A" * 43),
            ("staging", "staging/v1.0.0-test.1", "SHA256:" + "B" * 43),
        ):
            expected = catalog[HOMELAB_ADDON]["predecessor"][channel]
            verified = []

            def verify(current, module, reference, *, verified=verified, channel=channel, fingerprint=fingerprint):
                verified.append((module, reference))
                if module == HOMELAB_ADDON:
                    self.assertEqual(current.data["modules"][module][channel]["fingerprint"], fingerprint)
                return SimpleNamespace(fingerprint=fingerprint)

            enrolled = release_policy.authorize_addon(
                enrolled,
                HOMELAB_ADDON,
                HOMELAB_ORIGIN,
                channel,
                signed_catalog=catalog,
                approve=lambda _: self.fail("A known source needs no new key confirmation"),
                verify=verify,
            )
            self.assertEqual(verified, [("Homelab", (expected["tag"], expected["oid"])), (HOMELAB_ADDON, None)])
            old_signers, old_revoked, old_floor = policy.rule("Homelab", HOMELAB_ORIGIN, channel)
            signers, revoked, minimum = enrolled.rule("Homelab", HOMELAB_ORIGIN, channel)
            self.assertEqual(
                (signers.read_bytes(), revoked, minimum), (old_signers.read_bytes(), old_revoked, old_floor)
            )
            signers, revoked, minimum = enrolled.rule(HOMELAB_ADDON, HOMELAB_ORIGIN, channel)
            self.assertEqual(
                (signers.read_bytes(), revoked, minimum),
                (
                    old_signers.read_bytes(),
                    None,
                    release.tag_version(channel, floor),
                ),
            )
            with self.assertRaisesRegex(release.ReleaseError, "release.policy"):
                enrolled.rule(HOMELAB_ADDON, wrong_url, channel)

    def test_add_to_installed_verifies_homelab_addon_binding_without_a_new_key(self):
        catalog_path = self.repo / "tools/release-publishers/sources.json"
        catalog_path.parent.mkdir(parents=True)
        self.sign("v0.5.12", module="Homelab", origin=HOMELAB_ORIGIN)
        old_ref = "refs/tags/v0.5.12"
        catalog = json.loads((ROOT / "tools/release-publishers/sources.json").read_bytes())
        catalog[HOMELAB_ADDON]["predecessor"]["stable"]["oid"] = self.git("rev-parse", old_ref).stdout.decode().strip()
        catalog_path.write_text(json.dumps(catalog))
        policy_path = self.trust / "policy.json"
        data = release.load_json(policy_path)
        data["modules"]["Homelab"] = release_policy.first_party_rules(catalog["Homelab"])
        data["modules"]["Homelab"]["stable"].update(allowed_signers="allowed")
        data["modules"]["Homelab"]["staging"].update(allowed_signers="allowed-test")
        # Both keys are valid SSH signers, so a signature-policy check alone cannot distinguish them.
        with (self.trust / "allowed").open("a") as signers:
            signers.write('second namespaces="git" ' + self.other.with_suffix(".pub").read_text())
        policy_path.write_text(json.dumps(data))
        self.git("add", "tools/release-publishers/sources.json")
        self.git("commit", "-qm", "Include the first-party publisher catalog")
        self.sign()
        bundle = self.root / "allgm.bundle"
        self.git("bundle", "create", str(bundle), "refs/tags/v1.2.3")
        old_allgm = self.fetch()
        controller = self.root / "controller"
        controller.mkdir()
        (controller / ".controller-install.json").write_text(
            json.dumps(
                {
                    "modules": {"Allgm": {"kind": "base", "release": old_allgm.record()}},
                }
            )
        )
        (controller / "versions.txt").write_text(f"Allgm|1.2.3|{ORIGIN}|\n")
        (self.repo / "VERSION.txt").write_text("1.0.0\n")
        self.git("commit", "-qam", "Add-on version")
        addon_bundle = self.root / "addon.bundle"
        self.sign("v1.0.0", module="Homelab", origin=HOMELAB_ORIGIN)
        self.git("bundle", "create", str(addon_bundle), old_ref, "refs/tags/v1.0.0")
        args = SimpleNamespace(
            addon_url=[f"{HOMELAB_ADDON}={HOMELAB_ORIGIN}"],
            addon_token_file=[],
            publisher_key=[],
            token_file="",
            bundle=[f"Allgm={bundle}", f"{HOMELAB_ADDON}={addon_bundle}"],
            lang="en",
            apply=None,
            skip_runtime=True,
        )
        policy = release.Policy(self.trust)
        release_bootstrap.add_to_installed(args, policy, controller)
        history = release.History(policy, controller, self.root / "state")
        wrong = self.root / "wrong"
        wrong.mkdir()
        with (
            patch.object(release_bootstrap, "subprocess") as execution,
            self.assertRaisesRegex(release.ReleaseError, "release.binding"),
        ):
            release_bootstrap.invoke_installer(args, policy, history, controller, wrong)
        execution.run.assert_not_called()

        self.git("tag", "-d", "v1.0.0")
        self.sign("v1.0.0", key=self.other, module=HOMELAB_ADDON, origin=HOMELAB_ORIGIN)
        addon_bundle.unlink()
        self.git("bundle", "create", str(addon_bundle), old_ref, "refs/tags/v1.0.0")
        for registered in (False, True):
            with self.subTest(registered=registered):
                if registered:
                    data["modules"][HOMELAB_ADDON] = {
                        "url": HOMELAB_ORIGIN,
                        "stable": {**data["modules"]["Homelab"]["stable"], "minimum": "v1.0.0"},
                    }
                    policy_path.write_text(json.dumps(data))
                before = {p.name: p.read_bytes() for p in self.trust.iterdir()}
                failed = self.root / f"different-key-{registered}"
                failed.mkdir()
                with (
                    patch.object(release_bootstrap, "subprocess") as execution,
                    self.assertRaisesRegex(release.ReleaseError, "release.publisher_changed"),
                ):
                    release_bootstrap.invoke_installer(args, policy, history, controller, failed)
                execution.run.assert_not_called()
                self.assertEqual({p.name: p.read_bytes() for p in self.trust.iterdir()}, before)

        self.git("tag", "-d", "v1.0.0")
        self.sign("v1.0.0", module=HOMELAB_ADDON, origin=HOMELAB_ORIGIN)
        addon_bundle.unlink()
        self.git("bundle", "create", str(addon_bundle), old_ref, "refs/tags/v1.0.0")
        candidate = self.root / "candidate"
        candidate.mkdir()
        with patch.object(release_bootstrap, "subprocess") as execution:
            release_bootstrap.invoke_installer(args, policy, history, controller, candidate)
        argv = execution.run.call_args.args[0]
        self.assertIn("--update", argv)
        self.assertNotIn("--apply", argv)
        self.assertIn(f"{HOMELAB_ADDON}={HOMELAB_ORIGIN}", argv)
        evidence = release.load_json(candidate / "verified-releases.json")
        self.assertEqual(evidence["modules"][HOMELAB_ADDON]["fingerprint"], old_allgm.fingerprint)
        self.assertEqual(evidence["modules"][HOMELAB_ADDON]["tag"], "v1.0.0")
        self.assertEqual(
            release.Policy(self.trust).data["modules"][HOMELAB_ADDON]["stable"]["fingerprint"], old_allgm.fingerprint
        )

    def test_rotation_requires_both_old_channel_signatures_and_unchanged_files(self):
        source = self.root / "rotation"
        source.mkdir(mode=0o700)
        for name in ("policy.json", "allowed", "allowed-test", "revoked"):
            (source / name).write_bytes((self.trust / name).read_bytes())
            (source / name).chmod(0o600)
        policy_path = source / "policy.json"
        data = json.loads(policy_path.read_bytes())
        data["generation"] = 2
        policy_path.write_text(json.dumps(data))
        manifest = source / "rotation.json"
        manifest.write_text(
            json.dumps(
                {
                    "schema": "ansible-controller-release-policy-v1",
                    "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in source.iterdir()},
                }
            )
        )
        manifest.chmod(0o600)
        for channel, key in (("stable", self.key), ("staging", self.other)):
            command("/usr/bin/ssh-keygen", "-Y", "sign", "-f", str(key), "-n", "git", str(manifest))
            (source / "rotation.json.sig").rename(source / f"{channel}.sig")
            (source / f"{channel}.sig").chmod(0o600)
        policy = release.Policy(self.trust)
        policy_path.write_text("{}")
        with self.assertRaisesRegex(ValueError, "signed manifest"):
            release_policy.rotate(policy, source)
        policy_path.write_text(json.dumps(data))
        rotated = release_policy.rotate(policy, source)
        self.assertEqual(rotated.generation, 2)
        with self.assertRaisesRegex(ValueError, "must increase"):
            release_policy.rotate(rotated, source)


if __name__ == "__main__":
    unittest.main()
