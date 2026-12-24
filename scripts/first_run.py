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
import shlex
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
import warnings

import yaml

from controller_i18n import configure, tr

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "update_check"), str(ROOT / "artifacts/script-library/lib/python")]
import controller_transaction as transaction  # noqa: E402
import controller_addons  # noqa: E402
import controller_backup  # noqa: E402
import controller_shell  # noqa: E402
from notify_config import ConfigurationError, ROUTE_DEFAULTS, resolve  # noqa: E402
from release_trust import Release, canonical_url, tag_version  # noqa: E402
from trusted_source import SourceError, ssh_config_options, ssh_destination  # noqa: E402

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


def fail(message):
    raise FirstRunError(message)


def labels():
    return {
        "checkmk": tr("first_run.choose_checkmk"),
        "backup": tr("first_run.choose_backup"),
        "notify": tr("first_run.choose_notify"),
    }


def ask(prompt, valid, *, secret=False, default=None):
    if secret:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            value = getpass.getpass(prompt + ": ")
    else:
        value = input(prompt + ": ").strip()
    if not value and default is not None:
        return default
    if (
        not value
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
        or any(mark in value for mark in ("{{", "{%", "{#"))
        or not valid(value)
    ):
        fail(tr("first_run.invalid_input"))
    return value


def confirm(prompt):
    return input(prompt + " [yes/no]: ").strip() == "yes"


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


def ssh_port(value):
    return bool(re.fullmatch(r"[0-9]{1,5}", value)) and 1 <= int(value) <= 65535


def site_ssh(value):
    try:
        return bool(ssh_destination(value))
    except SourceError:
        return False


def safe(root, rel):
    path = root
    for part in Path(rel).parts:
        path /= part
        if path.is_symlink():
            fail(tr("first_run.existing"))
    return path


def check_layout(root, *, resuming):
    for rel, names in CONFIG_DIRS.items():
        if {path.name for path in safe(root, rel).iterdir()} - names:
            fail(tr("first_run.existing"))
    for name in ("group_vars", "host_vars"):
        link = root / "inventory" / name
        if not link.is_symlink() or os.readlink(link) != f"../{name}":
            fail(tr("first_run.existing"))
    if any(
        os.path.lexists(root / rel)
        for rel in ("inventory.yml", ".local/controller-settings.yml", "config/script_jobs_controller.json")
    ):
        fail(tr("first_run.existing"))
    for file, example in EXAMPLES.items():
        if resuming and file in FILES:
            continue
        start = safe(root, f"examples/first_run/{example}").read_text()
        current = safe(root, file).read_text()
        if file == SETTINGS:
            current = re.sub(r"^controller_lang: (en|de)$", "controller_lang: de", current, flags=re.MULTILINE)
        if transaction.state(safe(root, file))[1] != 0o600 or current != start:
            fail(tr("first_run.existing"))
    if not resuming and os.path.lexists(root / SECRETS):
        fail(tr("first_run.existing"))


def signed_base(root):
    path = safe(root, RECEIPT)
    try:
        receipt = controller_addons.receipt(path)
        # The installer uses a lowercase profile ID and the distinct release module ID.
        if (
            receipt.get("schema") == 2
            and receipt.get("profile") == "allgm"
            and set(receipt["modules"]) == {"Allgm"}
            and "verification" not in receipt
        ):
            base = receipt["modules"]["Allgm"]
            release = Release.from_record("Allgm", base["release"])
            staging = release.channel == "staging"
            version = ".".join(map(str, tag_version(release.channel, release.tag)[:3]))
            if (
                base["kind"] == "base"
                and base["commit"] == release.commit
                and base["version"] == ("s" + version if staging else version)
                and receipt["source"] == ("staging" if staging else "main")
                and canonical_url(release.url) == "https://github.com/v4z00/ansible-allgm.git"
                and re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", release.fingerprint)
            ):
                return
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    fail(tr("first_run.signed_required"))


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
    if confirm(tr("first_run.choose_checkmk")):
        address = ask(tr("first_run.host"), lambda value: re.fullmatch(ADDRESS, value) is not None)
        checkmk_name = ask(tr("first_run.checkmk_host"), named)
        folder = ask(
            tr("first_run.folder"),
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
        user = ask(tr("first_run.ssh_user"), named)
        port = int(ask(tr("first_run.ssh_port"), ssh_port, default="22"))
        config = ask(tr("first_run.ssh_config"), absolute, default="")
        try:
            config_args = ssh_config_options(config)
        except (OSError, SourceError):
            fail(tr("first_run.ssh_config_error"))
        if config_args:
            host["ansible_ssh_common_args"] = shlex.join(config_args)
            host["ansible_ssh_transfer_method"] = "piped"
        settings["managed_host_access"] = {HOST: {"user": user, "port": port, "become": user != "root"}}
        settings.update(
            checkmk_server_url=ask(tr("first_run.checkmk_url"), https),
            checkmk_server=ask(tr("first_run.receiver"), receiver),
            checkmk_site=ask(tr("first_run.site"), named),
            checkmk_artifact_ssh=ask(tr("first_run.site_ssh"), site_ssh),
            checkmk_artifact_ssh_config=config,
            checkmk_api_user=ask(tr("first_run.api_user"), named),
            checkmk_registration_user=ask(tr("first_run.registration_user"), named),
            checkmk_default_folder=folder,
            checkmk_folders=[],
            checkmk_enable_base_plugins=False,
            checkmk_linux_plugins=[],
            checkmk_backup_mode=ask(tr("first_run.site_mode"), lambda value: value in {"native", "docker"}),
        )
        if settings["checkmk_backup_mode"] == "docker":
            settings["checkmk_container_name"] = ask(tr("first_run.container"), named)
        settings.pop("checkmk_agent_version", None)
        settings.pop("checkmk_download_base_url", None)
        secrets["checkmk_api_password"] = ask(tr("first_run.checkmk_api_password"), bool, secret=True)
        secrets["checkmk_registration_password"] = ask(tr("first_run.checkmk_registration_password"), bool, secret=True)
        settings["features"]["checkmk"] = True
        selected["checkmk"] = [settings["checkmk_server_url"], settings["checkmk_site"], checkmk_name, address, folder]
    if confirm(tr("first_run.choose_backup")):
        settings.update(
            controller_backup_target=ask(tr("first_run.mount"), absolute),
            controller_backup_target_source=ask(tr("first_run.mount_source"), lambda value: "@" not in value),
            controller_backup_target_fstype=ask(tr("first_run.mount_type"), named),
            controller_backup_retention_enabled=False,
        )
        selected["backup"] = [
            settings["controller_backup_target"],
            settings["controller_backup_target_source"],
            settings["controller_backup_target_fstype"],
        ]
    if confirm(tr("first_run.choose_notify")):
        url = ask(tr("first_run.notify_url"), https)
        topic = ask(tr("first_run.topic"), named)
        secrets["notification_channels"] = {
            "mail": {"enabled": False},
            "telegram": {"enabled": False},
            "ntfy": {
                "enabled": True,
                "server_url": url,
                "topic": topic,
                "token": ask(tr("first_run.token"), bool, secret=True),
            },
        }
        settings["notification_routes"] = dict.fromkeys(ROUTE_DEFAULTS, ["ntfy"])
        try:
            resolve(settings | secrets, ROUTE_DEFAULTS)
        except ConfigurationError:
            fail(tr("first_run.invalid_input"))
        selected["notify"] = [url, topic]
    return settings, inventory, secrets, selected


@contextmanager
def locked(root):
    lock = root.parent / f".{root.name}.controller-lock"
    with os.fdopen(os.open(lock, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR | os.O_NONBLOCK, 0o600), "r+") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            fail(tr("first_run.existing"))
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fail(tr("first_run.locked"))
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
        print(labels()[key] + ":", " | ".join(values))
    if not confirm(tr("first_run.write")):
        fail(tr("first_run.cancelled"))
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
    error = tr("first_run.checkmk_failed")
    env = {
        "ANSIBLE_SSH_ARGS": (
            "-oStrictHostKeyChecking=yes -oBatchMode=yes -oUpdateHostKeys=no -oVerifyHostKeyDNS=no "
            "-oKnownHostsCommand=none -oControlPath=none -oClearAllForwardings=yes"
        )
    }
    control(root, *args, "--check", error=error, env=env)
    if not confirm(tr("first_run.checkmk_apply")):
        fail(tr("first_run.cancelled"))
    output = control(root, *args, error=error, env=env)
    if not pull_verified(output):
        fail(error)


def pull_verified(output):
    title = "checkmk_agent : Verify the exact enrolled host and UUID with mutual TLS from the Checkmk site"
    tasks = re.split(r"^(?:TASK \[|PLAY RECAP\b)", output, flags=re.M)
    matches = [task for task in tasks[1:] if task.startswith(title + "]")]
    if len(matches) != 1:
        return False
    results = [line for line in matches[0].splitlines()[1:] if re.match(r"^(ok|changed|fatal|failed|skipping):", line)]
    return (
        len(results) == 1
        and re.fullmatch(rf"ok: \[{HOST} -> localhost(?:\s*\((?:127\.0\.0\.1|::1)\))?\]\s*", results[0]) is not None
    )


def backup(root, state, selected):
    target, source, fstype = selected
    error = tr("first_run.backup_failed")
    try:
        with controller_backup.open_target(target, source, fstype, read_only=True):
            pass
    except (OSError, controller_backup.BackupError):
        fail(error)
    if not confirm(tr("first_run.backup_apply")):
        fail(tr("first_run.cancelled"))
    state["progress"]["backup"] = "pending"
    save_state(root, state)
    with tempfile.TemporaryDirectory(dir=safe(root, ".local/first-run")) as tmp:
        work = Path(tmp)
        project, home, system, restore = (work / name for name in ("project", "home", "system", "restore"))
        for path in (project / "config", home, system, restore):
            path.mkdir(parents=True)
        fixture = b'{"allgm_first_run":"backup-restore"}\n'
        with (project / "config" / "first-run.json").open("xb") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(fixture)
        layout = {"project": project, "home": home, "system": system}
        try:
            digest = controller_backup.acceptance_roundtrip(
                target, source, fstype, layout, layout | {"project": restore}
            )
        except (OSError, controller_backup.BackupError):
            fail(error)
        recovered = restore / "config" / "first-run.json"
        if (
            not recovered.is_file()
            or recovered.read_bytes() != fixture
            or stat.S_IMODE(recovered.stat().st_mode) != 0o600
        ):
            fail(error)
        print(tr("first_run.backup_saved"), digest)


def acceptance(root, state):
    failures = False
    done = {
        "checkmk": tr("first_run.checkmk_ok"),
        "backup": tr("first_run.backup_ok"),
        "notify": tr("first_run.notify_ok"),
    }
    for key, selected in state["selected"].items():
        progress = state["progress"]
        if progress.get(key) == "done":
            print(done[key])
            continue
        print(labels()[key] + ":", " | ".join(selected))
        try:
            if key == "checkmk":
                checkmk(root)
            elif key == "backup":
                if progress.get(key) == "pending" and not confirm(tr("first_run.backup_retry")):
                    fail(tr("first_run.backup_pending"))
                backup(root, state, selected)
            else:
                if progress.get(key) != "pending" or not confirm(tr("first_run.notify_received")):
                    prompt = (
                        tr("first_run.notify_retry") if progress.get(key) == "pending" else tr("first_run.notify_send")
                    )
                    if not confirm(prompt):
                        fail(tr("first_run.notify_pending"))
                    progress[key] = "pending"
                    save_state(root, state)
                    control(
                        root,
                        "notify-test",
                        "--channel",
                        "ntfy",
                        "--route",
                        "backup",
                        error=tr("first_run.notify_failed"),
                    )
                    if not confirm(tr("first_run.notify_received")):
                        fail(tr("first_run.notify_pending"))
        except FirstRunError as error:
            print(error, file=sys.stderr)
            failures = True
        else:
            progress[key] = "done"
            save_state(root, state)
            print(done[key])
    return not failures


def run(root, accept):
    with locked(root):
        signed_base(root)
        journal = safe(root, ".local/first-run")
        state_path = safe(root, STATE)
        for parent in (root, journal.parent, journal):
            if parent.exists() and (parent.stat().st_uid != os.geteuid() or parent.stat().st_mode & 0o022):
                fail(tr("first_run.existing"))
        if journal.exists():
            transaction.recover(root, journal, safe)
        check_layout(root, resuming=state_path.exists())
        if state_path.exists():
            state = json.loads(state_path.read_text())
            if state["release"] != transaction.state(safe(root, RECEIPT)) or state["files"] != {
                rel: transaction.state(safe(root, rel)) for rel in FILES
            }:
                fail(tr("first_run.existing"))
        else:
            if accept:
                fail(tr("first_run.configure_first"))
            control(root, "update-check", "--check", "--offline", error=tr("first_run.release_check"))
            state = configure_new(root, journal)
        control(root, "doctor", error=tr("first_run.doctor_failed"))
        print(tr("first_run.doctor_ok"))
        controller_shell.install(root)
        if accept:
            return 0 if acceptance(root, state) else 1
        if state["selected"]:
            print(tr("first_run.next"))
        return 0


def main():
    configure(ROOT)
    parser = argparse.ArgumentParser(description=tr("first_run.help"))
    parser.add_argument("--accept", action="store_true", help=tr("first_run.accept_help"))
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if not sys.stdin.isatty():
            fail(tr("first_run.terminal"))
        return run(ROOT, args.accept)
    except FirstRunError as error:
        print(error, file=sys.stderr)
    except (EOFError, KeyboardInterrupt):
        print(tr("first_run.cancelled"), file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, getpass.GetPassWarning, yaml.YAMLError):
        print(tr("first_run.failed"), file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
