#!/usr/bin/env python3
"""Configure and accept the supported first-run profile of a new Allgm controller."""

import argparse
from contextlib import contextmanager
import fcntl
import getpass
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
import warnings

import yaml

from controller_i18n import configure, tr

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "artifacts/script-library/lib/python")]
import controller_transaction as transaction  # noqa: E402
from notify_config import ConfigurationError, ROUTE_DEFAULTS, resolve  # noqa: E402

SETTINGS = "group_vars/all/settings.yml"
SECRETS = "group_vars/all/secrets.yml"  # noqa: S105
INVENTORY = "inventory/10_static.yml"
STATE = ".local/first-run/state.json"
RECEIPT = ".controller-install.json"
FILES = (SETTINGS, INVENTORY, SECRETS)
EXAMPLES = {
    SETTINGS: "settings.yml.example",
    INVENTORY: "inventory.yml.example",
    "group_vars/all/access.yml": "access.yml.example",
    "inventory_config.yml": "inventory_config.yml.example",
    "ansible.cfg": "ansible.cfg.example",
}
HOST = "first-run-linux"
NAME = r"[A-Za-z0-9][A-Za-z0-9_.-]*"
ADDRESS = r"[A-Za-z0-9][A-Za-z0-9.:-]*"
CONFIG_DIRS = {
    "group_vars": {"all"},
    "group_vars/all": {"settings.yml", "access.yml", "secrets.yml"},
    "host_vars": set(),
    "inventory": {"10_static.yml", "group_vars", "host_vars"},
}


class FirstRunError(ValueError):
    pass


def fail(key):
    raise FirstRunError(tr("first_run." + key))


def text(key):
    return tr("first_run." + key)


def ask(key, valid, *, secret=False):
    if secret:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            value = getpass.getpass(text(key) + ": ")
    else:
        value = input(text(key) + ": ").strip()
    if (
        not value
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
        or any(mark in value for mark in ("{{", "{%", "{#"))
        or not valid(value)
    ):
        fail("invalid_input")
    return value


def confirm(key):
    return input(text(key) + " [yes/no]: ").strip() == "yes"


def named(value):
    return re.fullmatch(NAME, value) is not None


def https(value):
    url = urlsplit(value)
    return (
        url.scheme == "https"
        and url.hostname
        and url.path in ("", "/")
        and url.username is None
        and not (url.query or url.fragment)
    )


def receiver(value):
    url = urlsplit("//" + value)
    return url.netloc == value and url.hostname and url.port and not (url.username or url.password)


def absolute(value):
    return Path(value).is_absolute() and ".." not in Path(value).parts


def safe(root, rel):
    path = root
    for part in Path(rel).parts:
        path /= part
        if path.is_symlink():
            fail("existing")
    return path


def check_layout(root, *, resuming):
    for rel, names in CONFIG_DIRS.items():
        if {path.name for path in safe(root, rel).iterdir()} - names:
            fail("existing")
    for name in ("group_vars", "host_vars"):
        link = root / "inventory" / name
        if not link.is_symlink() or os.readlink(link) != f"../{name}":
            fail("existing")
    if any(
        os.path.lexists(root / rel)
        for rel in ("inventory.yml", ".local/controller-settings.yml", "config/script_jobs_controller.json")
    ):
        fail("existing")
    for file, example in EXAMPLES.items():
        if resuming and file in FILES:
            continue
        start = safe(root, f"examples/first_run/{example}").read_text()
        current = safe(root, file).read_text()
        if file == SETTINGS:
            current = re.sub(r"^controller_lang: (en|de)$", "controller_lang: de", current, flags=re.MULTILINE)
        if transaction.state(safe(root, file))[1] != 0o600 or current != start:
            fail("existing")
    if not resuming and os.path.lexists(root / SECRETS):
        fail("existing")


def signed_base(root):
    path = safe(root, RECEIPT)
    if not path.is_file():
        fail("signed_required")
    receipt = json.loads(path.read_text())
    modules = receipt.get("modules", {})
    if (
        receipt.get("schema") != 2
        or receipt.get("profile") != "Allgm"
        or set(modules) != {"Allgm"}
        or receipt.get("verification") == "unverified"
        or modules["Allgm"].get("release", {}).get("channel") not in {"stable", "staging"}
    ):
        fail("signed_required")


def plan(root):
    settings = yaml.safe_load(safe(root, SETTINGS).read_text())
    secrets = {}
    selected = {}
    inventory = {
        "all": {
            "hosts": {},
            "children": {"controller_smoke": {"hosts": {"controller-smoke": {"ansible_connection": "local"}}}},
        }
    }
    if confirm("choose_checkmk"):
        address = ask("host", lambda value: re.fullmatch(ADDRESS, value) is not None)
        checkmk_name = ask("checkmk_host", named)
        folder = ask(
            "folder",
            lambda value: (
                re.fullmatch(r"/(?:[A-Za-z0-9_.-]+/)*[A-Za-z0-9_.-]*", value) is not None
                and ".." not in Path(value).parts
            ),
        )
        host = {
            "ansible_host": address,
            "ansible_connection": "ssh",
            "checkmk_hostname": checkmk_name,
            "checkmk_target_folder": folder,
        }
        inventory["all"]["hosts"][HOST] = host
        for group in ("all_linux_systems", "checkmk_managed_hosts", "checkmk_inventory_hosts"):
            inventory["all"]["children"][group] = {"hosts": {HOST: {}}}
        user = ask("ssh_user", named)
        settings["managed_host_access"] = {HOST: {"user": user, "become": user != "root"}}
        settings.update(
            checkmk_server_url=ask("checkmk_url", https),
            checkmk_server=ask("receiver", receiver),
            checkmk_site=ask("site", named),
            checkmk_artifact_ssh=ask(
                "site_ssh", lambda value: re.fullmatch(r"[A-Za-z0-9_.@:-]+", value) is not None and value[0].isalnum()
            ),
            checkmk_api_user=ask("api_user", named),
            checkmk_registration_user=ask("registration_user", named),
            checkmk_default_folder=folder,
            checkmk_folders=[],
            checkmk_enable_base_plugins=False,
            checkmk_linux_plugins=[],
            checkmk_backup_mode=ask("site_mode", lambda value: value in {"native", "docker"}),
        )
        if settings["checkmk_backup_mode"] == "docker":
            settings["checkmk_container_name"] = ask("container", named)
        settings.pop("checkmk_agent_version", None)
        settings.pop("checkmk_download_base_url", None)
        for key in ("checkmk_api_password", "checkmk_registration_password"):
            secrets[key] = ask(key, bool, secret=True)
        settings["features"]["checkmk"] = True
        selected["checkmk"] = [settings["checkmk_server_url"], settings["checkmk_site"], checkmk_name, address, folder]
    if confirm("choose_backup"):
        settings.update(
            controller_backup_target=ask("mount", absolute),
            controller_backup_target_source=ask("mount_source", lambda value: "@" not in value),
            controller_backup_target_fstype=ask("mount_type", named),
            controller_backup_retention_enabled=False,
        )
        selected["backup"] = [
            settings["controller_backup_target"],
            settings["controller_backup_target_source"],
            settings["controller_backup_target_fstype"],
        ]
    if confirm("choose_notify"):
        url = ask("notify_url", https)
        topic = ask("topic", named)
        secrets["notification_channels"] = {
            "mail": {"enabled": False},
            "telegram": {"enabled": False},
            "ntfy": {"enabled": True, "server_url": url, "topic": topic, "token": ask("token", bool, secret=True)},
        }
        settings["notification_routes"] = dict.fromkeys(ROUTE_DEFAULTS, ["ntfy"])
        try:
            resolve(settings | secrets, ROUTE_DEFAULTS)
        except ConfigurationError:
            fail("invalid_input")
        selected["notify"] = [url, topic]
    return settings, inventory, secrets, selected


@contextmanager
def locked(root):
    lock = root.parent / f".{root.name}.controller-lock"
    with os.fdopen(os.open(lock, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR | os.O_NONBLOCK, 0o600), "r+") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            fail("existing")
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fail("locked")
        yield


def save_state(root, state):
    target = safe(root, STATE)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        source = Path(tmp) / "state"
        source.write_text(json.dumps(state))
        transaction.replace(target, source)


def configure_new(root, journal):
    baseline = {rel: (root / rel).read_bytes() for rel in FILES if (root / rel).exists()}
    settings, inventory, secrets, selected = plan(root)
    for key, values in selected.items():
        print(text("choose_" + key) + ":", " | ".join(values))
    if not confirm("write"):
        fail("cancelled")
    check_layout(root, resuming=False)
    journal.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=journal) as tmp:
        draft = Path(tmp)
        originals, pending = {}, {}
        for rel, content in zip(FILES, (settings, inventory, secrets), strict=True):
            if rel in baseline:
                originals[rel] = draft / (Path(rel).name + ".original")
                originals[rel].write_bytes(baseline[rel])
            if rel != SECRETS or secrets:
                pending[rel] = draft / Path(rel).name
                pending[rel].write_text(yaml.safe_dump(content, sort_keys=False, allow_unicode=True))
        state = {
            "selected": selected,
            "progress": {},
            "files": {rel: transaction.state(pending.get(rel)) for rel in FILES},
            "release": transaction.state(safe(root, RECEIPT)),
        }
        pending[STATE] = draft / "state"
        pending[STATE].write_text(json.dumps(state))
        transaction.apply(root, journal, pending, originals, safe)
    return state


def control(root, *args, error, env=None):
    inherited = {key: value for key, value in os.environ.items() if not key.startswith("ANSIBLE_")}
    # Use the signed controller's fixed entry point and the checked project inventory.
    result = subprocess.run(  # noqa: S603
        [str(root / "bin/control"), *args],
        cwd=root,
        env=dict(
            inherited,
            ANSIBLE_NOCOLOR="1",
            ANSIBLE_STDOUT_CALLBACK="default",
            ANSIBLE_DEBUG="False",
            ANSIBLE_DISPLAY_ARGS_TO_STDOUT="False",
            ANSIBLE_VERBOSITY="0",
            ANSIBLE_HOST_KEY_CHECKING="True",
            SCRIPT_JOBS_CALLBACK="0",
            ALLGM_SUPPRESS_CHECKMK_NOTICE="1",
        )
        | (env or {}),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        check=False,
    )
    if result.returncode:
        fail(error)
    return result.stdout


def checkmk(root):
    args = ("checkmk", "--inventory", str(root / "inventory"), "--limit", f"localhost,{HOST}")
    control(root, *args, "--check", error="checkmk_failed")
    if not confirm("checkmk_apply"):
        fail("cancelled")
    output = control(root, *args, error="checkmk_failed")
    task = "TASK [checkmk_agent : Verify the exact enrolled host and UUID with mutual TLS from the Checkmk site]"
    if task not in output or not re.search(rf"^ok: \[{HOST}\]", output.split(task, 1)[1].split("TASK [", 1)[0], re.M):
        fail("checkmk_failed")


def backup(root, state, selected):
    target, source, fstype = selected
    mount = ("--target", target, "--source", source, "--fstype", fstype)
    control(root, "controller-backup", *mount, "--retention-preview", error="backup_failed")
    if not confirm("backup_apply"):
        fail("cancelled")
    state["progress"]["backup"] = "pending"
    save_state(root, state)
    with tempfile.TemporaryDirectory(dir=safe(root, ".local/first-run")) as tmp:
        work = Path(tmp)
        project, home, system, restore = (work / name for name in ("project", "home", "system", "restore"))
        for path in (project / "config", home, system, restore):
            path.mkdir(parents=True)
        fixture = b'{"allgm_first_run":"backup-restore"}\n'
        (project / "config" / "first-run.json").write_bytes(fixture)
        output = control(
            root,
            "controller-backup",
            *mount,
            "--project",
            str(project),
            "--system-root",
            str(system),
            error="backup_failed",
            env={"HOME": str(home)},
        )
        name = re.search(r"^Controller-Sicherung erstellt: (controller-backup-[0-9TZ-]+[0-9a-f]{8}) ", output, re.M)
        digest = re.search(r"^Manifest-SHA256: ([0-9a-f]{64})$", output, re.M)
        if not name or not digest:
            fail("backup_failed")
        args = (
            "controller-restore",
            str(Path(target) / name[1]),
            "--project",
            str(restore),
            "--system-root",
            str(system),
            "--category",
            "settings",
            "--manifest-sha256",
            digest[1],
        )
        control(root, *args, error="backup_failed", env={"HOME": str(home)})
        control(root, *args, "--apply", error="backup_failed", env={"HOME": str(home)})
        recovered = restore / "config" / "first-run.json"
        if not recovered.is_file() or recovered.read_bytes() != fixture:
            fail("backup_failed")
        print(text("backup_saved"), name[1])


def acceptance(root, state):
    failures = False
    for key, selected in state["selected"].items():
        progress = state["progress"]
        if progress.get(key) == "done":
            print(text(key + "_ok"))
            continue
        print(text("choose_" + key) + ":", " | ".join(selected))
        try:
            if key == "checkmk":
                checkmk(root)
            elif key == "backup":
                if progress.get(key) == "pending" and not confirm("backup_retry"):
                    fail("backup_pending")
                backup(root, state, selected)
            else:
                if progress.get(key) != "pending" or not confirm("notify_received"):
                    if not confirm("notify_retry" if progress.get(key) == "pending" else "notify_send"):
                        fail("notify_pending")
                    progress[key] = "pending"
                    save_state(root, state)
                    control(root, "notify-test", "--channel", "ntfy", "--route", "backup", error="notify_failed")
                    if not confirm("notify_received"):
                        fail("notify_pending")
        except FirstRunError as error:
            print(error, file=sys.stderr)
            failures = True
        else:
            progress[key] = "done"
            save_state(root, state)
            print(text(key + "_ok"))
    return not failures


def run(root, accept):
    signed_base(root)
    with locked(root):
        journal = safe(root, ".local/first-run")
        state_path = safe(root, STATE)
        for parent in (root, journal.parent, journal):
            if parent.exists() and (parent.stat().st_uid != os.geteuid() or parent.stat().st_mode & 0o022):
                fail("existing")
        if journal.exists():
            transaction.recover(root, journal, safe)
        check_layout(root, resuming=state_path.exists())
        if state_path.exists():
            state = json.loads(state_path.read_text())
            if state["release"] != transaction.state(safe(root, RECEIPT)) or state["files"] != {
                rel: transaction.state(safe(root, rel)) for rel in FILES
            }:
                fail("existing")
        else:
            if accept:
                fail("configure_first")
            control(root, "update-check", "--check", "--offline", error="release_check")
            state = configure_new(root, journal)
        control(root, "doctor", error="doctor_failed")
        print(text("doctor_ok"))
        if accept:
            return 0 if acceptance(root, state) else 1
        if state["selected"]:
            print(text("next"))
        return 0


def main():
    configure(ROOT)
    parser = argparse.ArgumentParser(description=text("help"))
    parser.add_argument("--accept", action="store_true", help=text("accept_help"))
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if not sys.stdin.isatty():
            fail("terminal")
        return run(ROOT, args.accept)
    except FirstRunError as error:
        print(error, file=sys.stderr)
    except (EOFError, KeyboardInterrupt):
        print(text("cancelled"), file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, getpass.GetPassWarning, yaml.YAMLError):
        print(text("failed"), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
