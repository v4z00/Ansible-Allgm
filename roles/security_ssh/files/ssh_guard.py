#!/usr/bin/python3
"""Guard an sshd configuration change with a snapshot and a systemd rollback timer.

Order: plan, arm, (Ansible edits the files), verify, reload, commit.
Until commit succeeds, the timer restores the snapshot. sshd is only reloaded.
A start is issued solely when sshd is already down. It is never restarted.
"""

import argparse
import contextlib
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import uuid

SERVICE = "ssh.service"
SOCKET = "ssh.socket"
TIMER = "ansible-ssh-rollback.timer"
# Documentation address (RFC 5737): selects the global settings, not a site Match block.
PROBE = {"user": "ssh-guard-probe", "host": "192.0.2.1", "addr": "192.0.2.1"}


class GuardError(Exception):
    """The change must not proceed."""


def parse_connection(value):
    """Split SSH_CONNECTION into client address/port and server address/port."""
    fields = value.split()
    if len(fields) != 4 or not (fields[1].isdigit() and fields[3].isdigit()):
        raise GuardError("SSH_CONNECTION is missing or invalid: a direct SSH connection is required")
    return {"addr": fields[0], "port": int(fields[1]), "laddr": fields[2], "lport": int(fields[3])}


def normalize(address):
    """Compare IP addresses by value. Keep anything else unchanged."""
    try:
        parsed = ipaddress.ip_address(address.strip("[]"))
    except ValueError:
        return address
    return str(getattr(parsed, "ipv4_mapped", None) or parsed)


def split_listener(value):
    """Split the address:port form printed by sshd -T."""
    address, port = value.split()[0].rsplit(":", 1)
    return normalize(address), int(port)


def is_wildcard(address):
    return address in ("0.0.0.0", "::")  # noqa: S104 - compares a value, binds nothing.


def covers(listeners, laddr, lport):
    """Return whether a listener accepts the address and port used by management."""
    laddr = normalize(laddr)
    family = "::" if ":" in laddr else "0.0.0.0"  # noqa: S104 - compares a value, binds nothing.
    return any(port == lport and address in (laddr, family) for address, port in listeners)


def choose_listeners(connection, extra, local, current, socket_active):
    """Select ListenAddress values without using the controller-side (NAT) address."""
    local = {normalize(item) for item in local}
    extra = [normalize(item) for item in extra]
    foreign = [item for item in extra if item not in local]
    if foreign:
        raise GuardError("additional listen addresses are not local: " + ", ".join(foreign))
    if socket_active:
        # A reload does not move listeners owned by ssh.socket. Keep the configured set.
        explicit = sorted({address for address, _port in current if not is_wildcard(address)})
        if set(extra) - set(explicit):
            raise GuardError("ssh.socket owns the listeners: changing ListenAddress needs a separate maintenance step")
        return explicit
    observed = normalize(connection["laddr"])
    if observed not in local or ipaddress.ip_address(observed).is_loopback:
        if extra:
            raise GuardError("management arrives on %s, which cannot be kept as a listener" % observed)
        return []
    return list(dict.fromkeys([observed] + extra))


class Guard:
    def __init__(
        self,
        state="/var/lib/ansible-ssh-guard",
        files=("/etc/ssh/sshd_config", "/etc/ssh/sshd_config.d/00-managed-hardening.conf"),
        sshd=("/usr/sbin/sshd",),
        settle=2.0,
    ):
        self.state = Path(state)
        self.files = [Path(item) for item in files]
        self.sshd = list(sshd)
        self.settle = settle
        self.pending = self.state / "pending"
        self.reverted = self.state / "rolled-back"

    def run(self, *command, check=True):
        # Fixed executables and separate arguments, no shell.
        result = subprocess.run(command, capture_output=True, text=True)  # noqa: S603
        if check and result.returncode:
            raise GuardError("%s failed: %s" % (" ".join(command), (result.stderr or result.stdout).strip()))
        return result

    def systemctl(self, *arguments, check=True):
        return self.run("/usr/bin/systemctl", *arguments, check=check)

    def prop(self, unit, name):
        return self.systemctl("show", "--property", name, unit).stdout.strip().partition("=")[2]

    def is_active(self, unit):
        return self.systemctl("is-active", "--quiet", unit, check=False).returncode == 0

    @contextlib.contextmanager
    def lock(self):
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.state / "lock").open("w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def effective(self, connection, user=None):
        """Read the effective configuration for one connection."""
        spec = dict(PROBE, laddr=connection["laddr"], lport=connection["lport"])
        if user:
            spec.update(user=user, host=connection["addr"], addr=connection["addr"])
        test = ",".join("%s=%s" % item for item in spec.items())
        options = {}
        for line in self.run(*self.sshd, "-T", "-C", test).stdout.splitlines():
            key, _, value = line.partition(" ")
            options.setdefault(key.lower(), []).append(value.strip())
        return options

    def listeners(self, connection):
        return [split_listener(item) for item in self.effective(connection).get("listenaddress", [])]

    def transaction(self, directory):
        try:
            return json.loads((directory / "meta.json").read_text())
        except FileNotFoundError:
            return None

    def require_pending(self, token):
        meta = self.transaction(self.pending)
        if not meta or meta["id"] != token:
            raise GuardError("this change is no longer pending: the rollback timer may have fired")
        return meta

    def plan(self, connection, extra, local):
        return choose_listeners(connection, extra, local, self.listeners(connection), self.is_active(SOCKET))

    def arm(self, connection):
        with self.lock():
            if self.pending.exists():
                raise GuardError("an unconfirmed SSH change is pending: wait for the timer or run the rollback command")
            if not self.is_active(SERVICE):
                raise GuardError("%s is not active" % SERVICE)
            if self.prop(SERVICE, "KillMode") != "process":
                raise GuardError("%s does not use KillMode=process: sessions might not survive" % SERVICE)
            self.run(*self.sshd, "-t")
            listeners = self.listeners(connection)
            if not covers(listeners, connection["laddr"], connection["lport"]):
                raise GuardError("the configuration on disk does not cover this connection: no safe rollback target")

            staged = self.state / "staged"
            shutil.rmtree(staged, ignore_errors=True)
            staged.mkdir(mode=0o700)
            meta = {"id": uuid.uuid4().hex, "files": [], "listeners": sorted(set(listeners))}
            for index, path in enumerate(self.files):
                if path.is_symlink():
                    raise GuardError("refusing to manage the symlink %s" % path)
                entry = {"path": str(path), "exists": path.exists()}
                if entry["exists"]:
                    stat = path.stat()
                    entry.update(uid=stat.st_uid, gid=stat.st_gid, mode=stat.st_mode & 0o7777)
                    self.store(staged / str(index), path.read_bytes())
                meta["files"].append(entry)
            self.store(staged / "meta.json", json.dumps(meta).encode())

            # Publish the snapshot only with a running timer. Nothing has been edited yet.
            try:
                self.systemctl("stop", TIMER)
                self.systemctl("enable", TIMER)
                self.systemctl("start", TIMER)
                if self.prop(TIMER, "SubState") != "waiting":
                    raise GuardError("the rollback timer is not waiting")
                os.rename(staged, self.pending)
                self.sync(self.state)
            except (GuardError, OSError):
                self.systemctl("disable", "--now", TIMER, check=False)
                raise
            shutil.rmtree(self.reverted, ignore_errors=True)
            return meta["id"]

    def verify(self, token, connection, user, expected):
        """Check syntax, managed values and access before sshd reads the new files."""
        with self.lock():
            self.check_candidate(self.require_pending(token), connection, user, expected)

    def check_candidate(self, meta, connection, user, expected):
        self.run(*self.sshd, "-t")
        options = self.effective(connection)
        aliases = {"without-password": "prohibit-password"}
        errors = []
        for key, wanted in expected.items():
            actual = options.get(key.lower(), ["<missing>"])[0].lower()
            wanted = str(wanted).lower()
            if aliases.get(actual, actual) != aliases.get(wanted, wanted):
                errors.append("%s is %s, expected %s" % (key, actual, wanted))

        access = self.effective(connection, user)
        if user == "root" and access.get("permitrootlogin", ["no"])[0] in ("no", "forced-commands-only"):
            errors.append("the management user root could no longer log in")
        if "yes" not in (
            access.get("pubkeyauthentication", ["no"])[0],
            access.get("passwordauthentication", ["no"])[0],
        ):
            errors.append("no supported authentication method remains for the management user")

        listeners = sorted({split_listener(item) for item in options.get("listenaddress", [])})
        if not covers(listeners, connection["laddr"], connection["lport"]):
            errors.append("no listener covers the management connection")
        if self.is_active(SOCKET) and listeners != [tuple(item) for item in meta["listeners"]]:
            errors.append("the listeners changed although ssh.socket owns them")
        if errors:
            raise GuardError("; ".join(errors))

    def check_bindable(self, connection, local):
        allowed = {normalize(item) for item in local}
        foreign = sorted(
            {
                address
                for address, _port in self.listeners(connection)
                if address not in allowed and not is_wildcard(address) and not ipaddress.ip_address(address).is_loopback
            }
        )
        if foreign:
            raise GuardError("effective ListenAddress is not local: " + ", ".join(foreign))

    def banner(self, connection):
        """Read the server banner. Do not authenticate."""
        try:
            with socket.create_connection((connection["laddr"], connection["lport"]), timeout=1) as client:
                return client.recv(4) == b"SSH-"
        except OSError:
            return False

    def reload(self, token, connection):
        with self.lock():
            self.require_pending(token)
            before = self.prop(SERVICE, "MainPID")
            self.systemctl("reload", SERVICE)
            # A failed bind ends sshd shortly after the reload command has returned.
            time.sleep(self.settle)
            if not self.is_active(SERVICE) or self.prop(SERVICE, "MainPID") != before:
                raise GuardError("sshd did not survive the reload")
            if not self.banner(connection):
                raise GuardError("sshd does not answer on the management address")

    def commit(self, token, before, independent):
        """Disarm only for an SSH connection that differs from every earlier one."""
        new = parse_connection(independent)
        for item in before:
            old = parse_connection(item)
            if (old["addr"], old["port"]) == (new["addr"], new["port"]):
                raise GuardError("the reconnect reused an existing SSH connection")
        with self.lock():
            self.require_pending(token)
            shutil.rmtree(self.state / "committed", ignore_errors=True)
            # After this rename a late timer run finds nothing to restore.
            os.rename(self.pending, self.state / "committed")
            self.sync(self.state)
            self.systemctl("disable", "--now", TIMER)
            shutil.rmtree(self.state / "committed", ignore_errors=True)

    def rollback(self, token=None):
        """Restore the snapshot. Keep it and the timer enabled if this fails."""
        with self.lock():
            source = self.pending
            meta = self.transaction(source)
            if token and (not meta or meta["id"] != token):
                # The timer fired first. Undo edits made after it as well.
                source = self.reverted
                meta = self.transaction(source)
                if not meta or meta["id"] != token:
                    raise GuardError("no snapshot exists for this change")
            if not meta:
                return False
            for index, entry in enumerate(meta["files"]):
                path = Path(entry["path"])
                if entry["exists"]:
                    temporary = path.with_name(path.name + ".ansible-rollback")
                    self.store(temporary, (source / str(index)).read_bytes())
                    os.chown(temporary, entry["uid"], entry["gid"])
                    os.chmod(temporary, entry["mode"])
                    os.replace(temporary, path)
                elif path.exists():
                    path.unlink()
                if path.parent.is_dir():
                    self.sync(path.parent)
            if self.is_active(SERVICE):
                self.run(*self.sshd, "-t")
                try:
                    self.systemctl("reload", SERVICE)
                except GuardError:
                    if self.is_active(SERVICE):
                        raise
                time.sleep(self.settle)
            if not self.is_active(SERVICE):
                # Debian's ssh.service creates /run/sshd before ExecStartPre
                # runs sshd -t. An offline test here can fail on the missing directory.
                self.systemctl("reset-failed", SERVICE, check=False)
                self.systemctl("start", SERVICE)
                if not self.is_active(SERVICE):
                    raise GuardError("sshd did not become active after restoring the snapshot")
            if source == self.pending:
                shutil.rmtree(self.reverted, ignore_errors=True)
                os.rename(self.pending, self.reverted)
                self.sync(self.state)
            self.systemctl("disable", "--now", TIMER)
            return True

    @staticmethod
    def store(path, content):
        descriptor = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())

    @staticmethod
    def sync(directory):
        descriptor = os.open(str(directory), os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def main(arguments=None, guard=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "arm", "verify", "reload", "commit", "rollback"))
    parser.add_argument("--connection", default="", help="SSH_CONNECTION of the management session")
    parser.add_argument("--id", help="transaction ID printed by arm")
    parser.add_argument("--user", help="management login user")
    parser.add_argument("--extra", type=json.loads, default=[], help="JSON list of additional listen addresses")
    parser.add_argument("--local", type=json.loads, default=[], help="JSON list of local addresses")
    parser.add_argument("--expect", type=json.loads, default={}, help="JSON object of effective sshd options")
    parser.add_argument("--after", default="", help="SSH_CONNECTION read again after the reload")
    parser.add_argument("--independent", default="", help="SSH_CONNECTION of the separate reconnect")
    options = parser.parse_args(arguments)
    guard = guard or Guard()
    if options.action in ("verify", "reload", "commit") and not options.id:
        parser.error("--id is required")
    if options.action == "verify" and not options.user:
        parser.error("--user is required")
    try:
        if options.action == "rollback":
            print("restored" if guard.rollback(options.id) else "nothing pending")
            return 0
        connection = parse_connection(options.connection)
        if options.action == "plan":
            print(json.dumps(guard.plan(connection, options.extra, options.local)))
        elif options.action == "arm":
            print(guard.arm(connection))
        elif options.action == "verify":
            guard.verify(options.id, connection, options.user, options.expect)
            guard.check_bindable(connection, options.local)
        elif options.action == "reload":
            guard.reload(options.id, connection)
        else:
            guard.commit(options.id, [options.connection, options.after], options.independent)
    except (GuardError, OSError, ValueError) as error:
        print("ssh-guard: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
