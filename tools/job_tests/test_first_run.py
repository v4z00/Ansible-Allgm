import json
from contextlib import nullcontext
import os
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import first_run  # noqa: E402


def installer_receipt(channel="staging"):
    staging = channel == "staging"
    return {
        "schema": 2,
        "profile": "allgm",
        "source": "staging" if staging else "main",
        "files": {"VERSION.txt": "c" * 64},
        "owners": {"VERSION.txt": "Allgm"},
        "modules": {
            "Allgm": {
                "kind": "base",
                "commit": "a" * 40,
                "version": "s1.3.0" if staging else "1.3.0",
                "release": {
                    "tag": "staging/v1.3.0-test.4" if staging else "v1.3.0",
                    "tag_oid": "b" * 40,
                    "commit": "a" * 40,
                    "fingerprint": "SHA256:" + "C" * 43,
                    "url": "https://github.com/v4z00/ansible-allgm.git",
                    "channel": channel,
                },
            }
        },
    }


@pytest.fixture
def fresh(tmp_path):
    previous = os.umask(0o077)
    root = tmp_path / "controller"
    try:
        shutil.copytree(ROOT / "examples/first_run", root / "examples/first_run")
        for path, example in first_run.EXAMPLES.items():
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / "examples/first_run" / example, target)
        (root / "host_vars").mkdir()
        for name in ("host_vars", "group_vars"):
            (root / "inventory" / name).symlink_to(f"../{name}")
        (root / first_run.RECEIPT).write_text(json.dumps(installer_receipt()))
        yield root
    finally:
        os.umask(previous)


def snapshot(root):
    return {path: (root / path).read_bytes() for path in first_run.EXAMPLES}


@pytest.mark.parametrize("channel", ["stable", "staging"])
def test_abort_and_resume_do_not_rewrite_files(fresh, channel):
    receipt = fresh / first_run.RECEIPT
    receipt.write_text(json.dumps(installer_receipt(channel)))
    unchanged_receipt = receipt.read_bytes()
    before = snapshot(fresh)
    with (
        patch.object(first_run, "control", return_value=""),
        patch.object(first_run, "confirm", return_value=False),
        pytest.raises(first_run.FirstRunError),
    ):
        first_run.run(fresh, False)
    assert before == snapshot(fresh)
    assert not (fresh / ".local").exists()
    with (
        patch.object(first_run, "control", return_value="") as control,
        patch.object(first_run, "confirm", side_effect=[False, False, False, True]),
    ):
        assert first_run.run(fresh, False) == 0
        assert [call.args[1] for call in control.call_args_list] == ["update-check", "doctor"]
    new = snapshot(fresh)
    assert not (fresh / first_run.SECRETS).exists()
    assert "linux01" not in new[first_run.INVENTORY].decode()
    with patch.object(first_run, "control", return_value="") as control:
        assert first_run.run(fresh, True) == 0
        assert [call.args[1] for call in control.call_args_list] == ["doctor"]
    assert snapshot(fresh) == new
    assert receipt.read_bytes() == unchanged_receipt


@pytest.mark.parametrize(
    "change",
    [
        {"schema": 1},
        {"profile": "homelab"},
        {"verification": "unverified"},
        {"source": "main"},
        {"owners": {"VERSION.txt": "Foreign"}},
        {"modules": {}},
    ],
)
def test_non_base_or_unverified_receipt_stops_before_dialog(fresh, change):
    (fresh / first_run.RECEIPT).write_text(json.dumps(installer_receipt() | change))
    with patch.object(first_run, "control") as control, patch.object(first_run, "plan") as plan:
        with pytest.raises(first_run.FirstRunError):
            first_run.run(fresh, False)
        control.assert_not_called()
        plan.assert_not_called()
    assert not (fresh / first_run.STATE).exists()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("url", "https://github.com/example/ansible-allgm.git"),
        ("channel", "stable"),
        ("tag_oid", "malformed"),
        ("commit", "d" * 40),
        ("fingerprint", ""),
    ],
)
def test_inconsistent_release_record_is_rejected(fresh, field, value):
    data = installer_receipt()
    data["modules"]["Allgm"]["release"][field] = value
    (fresh / first_run.RECEIPT).write_text(json.dumps(data))
    with pytest.raises(first_run.FirstRunError):
        first_run.signed_base(fresh)


@pytest.mark.parametrize("kind", ["profile", "addon"])
def test_additional_installed_modules_are_rejected(fresh, kind):
    data = installer_receipt()
    data["modules"]["Other"] = {"kind": kind, "version": "1.0.0"}
    (fresh / first_run.RECEIPT).write_text(json.dumps(data))
    with pytest.raises(first_run.FirstRunError):
        first_run.signed_base(fresh)


def test_missing_or_symlinked_receipt_is_rejected(fresh):
    receipt = fresh / first_run.RECEIPT
    content = receipt.read_bytes()
    receipt.unlink()
    with pytest.raises(first_run.FirstRunError):
        first_run.signed_base(fresh)
    other = fresh.parent / "other-receipt.json"
    other.write_bytes(content)
    receipt.symlink_to(other)
    with pytest.raises(first_run.FirstRunError):
        first_run.signed_base(fresh)


@pytest.mark.parametrize("relative", ["host_vars/foreign.yml", "inventory/20_other.yml", "inventory.yml"])
def test_foreign_inventory_layout_is_refused_before_dialog(fresh, relative):
    (fresh / relative).write_text("{}\n")
    with (
        patch.object(first_run, "control") as control,
        patch.object(first_run, "plan") as plan,
        pytest.raises(first_run.FirstRunError),
    ):
        first_run.run(fresh, False)
    control.assert_not_called()
    plan.assert_not_called()


def test_failed_doctor_can_resume_without_reapplying_plan(fresh):
    def control(_root, command, *_args, error):
        if command == "doctor":
            raise first_run.FirstRunError(error)

    before = (fresh / first_run.RECEIPT).read_bytes()
    with (
        patch.object(first_run, "control", side_effect=control),
        patch.object(first_run, "confirm", side_effect=[False, False, False, True]),
        pytest.raises(first_run.FirstRunError),
    ):
        first_run.run(fresh, False)
    planned = snapshot(fresh)
    with patch.object(first_run, "confirm") as confirm, patch.object(first_run, "control") as retry:
        assert first_run.run(fresh, False) == 0
        confirm.assert_not_called()
        assert [call.args[1] for call in retry.call_args_list] == ["doctor"]
    assert snapshot(fresh) == planned
    assert (fresh / first_run.RECEIPT).read_bytes() == before


def test_refuse_existing_and_changed_user_files(fresh):
    settings = fresh / first_run.SETTINGS
    original = settings.read_bytes()
    settings.write_bytes(original + b"\n# work in progress\n")
    with patch.object(first_run, "control") as control, pytest.raises(first_run.FirstRunError):
        first_run.run(fresh, False)
    control.assert_not_called()
    assert settings.read_bytes().endswith(b"# work in progress\n")
    settings.write_bytes(original)
    with (
        patch.object(first_run, "control"),
        patch.object(first_run, "confirm", side_effect=[False, False, False, True]),
    ):
        assert first_run.run(fresh, False) == 0
    (fresh / first_run.INVENTORY).write_text("all: {}\n")
    with patch.object(first_run, "control") as control, pytest.raises(first_run.FirstRunError):
        first_run.run(fresh, True)
    control.assert_not_called()
    assert (fresh / first_run.INVENTORY).read_text() == "all: {}\n"


def test_notification_requires_explicit_send_and_acknowledgement(fresh, capsys):
    with (
        patch.object(first_run, "control", return_value=""),
        patch.object(first_run, "confirm", side_effect=[False, False, True, True]),
        patch.object(first_run, "ask", side_effect=["https://ntfy.example.invalid", "test-topic", "tk_testfixture"]),
    ):
        assert first_run.run(fresh, False) == 0
    secret = fresh / first_run.SECRETS
    assert secret.stat().st_mode & 0o777 == 0o600
    assert yaml.safe_load(secret.read_text())["notification_channels"]["ntfy"]["token"] == "tk_testfixture"
    assert "tk_testfixture" not in capsys.readouterr().out
    with patch.object(first_run, "control", return_value="") as control:
        with patch.object(first_run, "confirm", return_value=False):
            assert first_run.run(fresh, True) == 1
        assert [call.args[1] for call in control.call_args_list] == ["doctor"]
        control.reset_mock()
        with patch.object(first_run, "confirm", side_effect=[True, False]):
            assert first_run.run(fresh, True) == 1
        assert [call.args[1] for call in control.call_args_list] == ["doctor", "notify-test"]
        control.reset_mock()
        with patch.object(first_run, "confirm", return_value=True):
            assert first_run.run(fresh, True) == 0
        assert [call.args[1] for call in control.call_args_list] == ["doctor"]


def test_checkmk_requires_pull_proof_not_just_success(fresh):
    with (
        patch.object(first_run, "control", return_value="PLAY RECAP"),
        patch.object(first_run, "confirm", return_value=True),
        pytest.raises(first_run.FirstRunError),
    ):
        first_run.checkmk(fresh)
    output = (
        "TASK [checkmk_agent : Verify the exact enrolled host and UUID with mutual TLS from the Checkmk site] ***\n"
        f"ok: [{first_run.HOST} -> localhost]\n\nPLAY RECAP ***\n"
    )
    with (
        patch.object(first_run, "control", side_effect=["preview", output]) as control,
        patch.object(first_run, "confirm", return_value=True),
    ):
        first_run.checkmk(fresh)
    assert control.call_args_list[0].args[-1] == "--check"
    assert control.call_args_list[1].args[-1] == f"localhost,{first_run.HOST}"


@pytest.mark.parametrize(
    ("result", "valid"),
    [
        ("ok: [first-run-linux -> localhost (127.0.0.1)]", True),
        ("ok: [first-run-linux]", False),
        ("ok: [first-run-linux -> remote]", False),
        ("ok: [first-run-linux -> localhost (192.0.2.1)]", False),
        ("ok: [another-agent -> localhost]", False),
        ("skipping: [first-run-linux -> localhost]", False),
        ("fatal: [first-run-linux -> localhost]: FAILED!", False),
        ("ok: [first-run-linux -> localhost]\nfatal: [first-run-linux -> localhost]: FAILED!", False),
    ],
)
def test_mtls_callback_exact_task_and_delegation(result, valid):
    task = "TASK [checkmk_agent : Verify the exact enrolled host and UUID with mutual TLS from the Checkmk site] ***\n"
    assert first_run.pull_verified(task + result + "\nTASK [unrelated] ***\n") is valid
    assert not first_run.pull_verified(task + "TASK [unrelated] ***\n" + result)


@pytest.mark.parametrize("value", ["0", "65536", "2222/tcp", "+2222", "２２２２", ""])
def test_invalid_agent_port(value):
    assert not first_run.ssh_port(value)


def test_private_ssh_config_for_site_and_agent(fresh, tmp_path):
    config = tmp_path / "ssh configuration"
    config.write_text("Host site-test\n  Port 2222\n")
    config.chmod(0o600)
    with (
        patch.object(first_run, "confirm", side_effect=[True, False, False]),
        patch.object(
            first_run,
            "ask",
            side_effect=[
                "192.0.2.12",
                "agent-test",
                "/",
                "automation",
                "2222",
                str(config),
                "https://checkmk.example.invalid",
                "checkmk.example.invalid:8000",
                "testsite",
                "site-test",
                "api",
                "register",
                "native",
                "fixture-api",
                "fixture-register",
            ],
        ),
    ):
        settings, inventory, _, _ = first_run.plan(fresh)
    host = inventory["all"]["hosts"][first_run.HOST]
    assert first_run.shlex.split(host["ansible_ssh_common_args"]) == ["-F", str(config)]
    assert host["ansible_ssh_transfer_method"] == "piped"
    assert settings["checkmk_artifact_ssh_config"] == str(config)
    assert first_run.ssh_config_options(str(config)) == ["-F", str(config)]
    config.chmod(0o622)
    with pytest.raises(first_run.SourceError):
        first_run.ssh_config_options(str(config))


def test_checkmk_and_backup_plan_uses_existing_schema(fresh):
    with (
        patch.object(first_run, "control", return_value=""),
        patch.object(first_run, "confirm", side_effect=[True, True, False, True]),
        patch.object(
            first_run,
            "ask",
            side_effect=[
                "192.0.2.12",
                "agent-test",
                "/",
                "automation",
                "2222",
                "",
                "https://checkmk.example.invalid",
                "checkmk.example.invalid:8000",
                "testsite",
                "testsite-ssh",
                "api",
                "register",
                "native",
                "fixture-api",
                "fixture-register",
                "/mnt/test",
                "test-mount",
                "tmpfs",
            ],
        ),
    ):
        assert first_run.run(fresh, False) == 0
    settings = yaml.safe_load((fresh / first_run.SETTINGS).read_text())
    inventory = yaml.safe_load((fresh / first_run.INVENTORY).read_text())
    assert settings["features"]["checkmk"] is True
    assert settings["checkmk_folders"] == []
    assert "checkmk_agent_version" not in settings
    assert settings["controller_backup_retention_enabled"] is False
    assert settings["controller_backup_target"] == "/mnt/test"
    assert settings["managed_host_access"][first_run.HOST] == {"user": "automation", "port": 2222, "become": True}
    assert list(inventory["all"]["children"]["checkmk_managed_hosts"]["hosts"]) == [first_run.HOST]
    assert yaml.safe_load((fresh / first_run.SECRETS).read_text())["checkmk_api_password"] == "fixture-api"


def test_backup_attempt_is_journaled_before_writing_and_requires_review(fresh):
    with (
        patch.object(first_run, "control", return_value=""),
        patch.object(first_run, "confirm", side_effect=[False, True, False, True]),
        patch.object(first_run, "ask", side_effect=["/mnt/test", "test-mount", "tmpfs"]),
    ):
        assert first_run.run(fresh, False) == 0

    def fail_write(*_args):
        assert json.loads((fresh / first_run.STATE).read_text())["progress"]["backup"] == "pending"
        raise first_run.controller_backup.BackupError("fixture interrupted")

    with (
        patch.object(first_run, "control"),
        patch.object(first_run.controller_backup, "open_target", return_value=nullcontext()),
        patch.object(first_run.controller_backup, "acceptance_roundtrip", side_effect=fail_write),
        patch.object(first_run, "confirm", return_value=True),
    ):
        assert first_run.run(fresh, True) == 1
    with (
        patch.object(first_run, "control", return_value="") as control,
        patch.object(first_run, "confirm", return_value=False),
    ):
        assert first_run.run(fresh, True) == 1
        assert [call.args[1] for call in control.call_args_list] == ["doctor"]


def test_acceptance_really_validates_mount_and_leaves_existing_artifacts(tmp_path, monkeypatch):
    fixture = os.environ.get("ALLGM_TEST_BACKUP_MOUNT")
    if not fixture:
        pytest.skip("disposable Linux tmpfs supplied by Ubuntu CI")
    mount = Path(fixture)
    backup = first_run.controller_backup
    layout = {key: tmp_path / key for key in ("project", "home", "system")}
    restore = layout | {"project": tmp_path / "restored"}
    for path in (*layout.values(), restore["project"]):
        path.mkdir(mode=0o700)
    data = layout["project"] / "config/first-run.json"
    data.parent.mkdir(mode=0o700)
    data.write_bytes(b'{"synthetic":true}\n')
    data.chmod(0o600)
    with first_run.tempfile.TemporaryDirectory(prefix="unrelated-fixture-", dir=mount) as tmp:
        sentinel = Path(tmp) / "manifest.json"
        sentinel.write_bytes(b"unrelated")
        before = set(mount.iterdir())
        marker = mount / ".mount_ok"
        marker_before = marker.stat() if marker.exists() else None
        for path, source, fstype in (
            (tmp, "allgm-fixture", "tmpfs"),
            (fixture, "wrong", "tmpfs"),
            (fixture, "allgm-fixture", "wrong"),
        ):
            with pytest.raises(backup.BackupError):
                backup.acceptance_roundtrip(path, source, fstype, layout, restore)
        digest = backup.acceptance_roundtrip(fixture, "allgm-fixture", "tmpfs", layout, restore)
        assert backup.valid_hash(digest)
        assert (restore["project"] / "config/first-run.json").read_bytes() == data.read_bytes()
        assert set(mount.iterdir()) == before

        def interrupted(*args, **kwargs):
            raise KeyboardInterrupt

        monkeypatch.setattr(backup, "restore_contents", interrupted)
        with pytest.raises(KeyboardInterrupt):
            backup.acceptance_roundtrip(fixture, "allgm-fixture", "tmpfs", layout, restore)
        assert set(mount.iterdir()) == before
        assert sentinel.read_bytes() == b"unrelated"
        assert (marker.stat() if marker.exists() else None) == marker_before
