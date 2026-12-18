"""Exercise the SSH rollback transaction with temporary files and simulated services."""

import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "roles/security_ssh"
LOCAL = "192.0.2.10"
CONNECTION = "198.51.100.7 50001 192.0.2.10 22"
SECOND = "198.51.100.7 50002 192.0.2.10 22"
BASE = "Port 22\nPermitRootLogin yes\nPubkeyAuthentication yes\nPasswordAuthentication yes\n"

# Minimal sshd -t/-T: first value wins, one level of Include, no Match support.
FAKE_SSHD = r'''
import glob, pathlib, sys
if not (pathlib.Path(sys.argv[1]).parents[2] / "run/sshd").is_dir():
    sys.exit("Missing privilege separation directory: /run/sshd")
options, listeners = {}, []
def read(path):
    for line in pathlib.Path(path).read_text().splitlines():
        key, _, value = line.strip().partition(" ")
        key = key.lower()
        if not key or key.startswith("#"):
            continue
        if key == "broken":
            sys.exit("syntax error")
        if key == "include":
            for item in sorted(glob.glob(value)):
                read(item)
        elif key == "listenaddress":
            listeners.append(value)
        else:
            options.setdefault(key, value)
read(sys.argv[1])
if "-T" in sys.argv:
    for item in options.items():
        print("%s %s" % item)
    for item in listeners or ["0.0.0.0", "[::]"]:
        print("listenaddress %s:%s" % (item, options.get("port", "22")))
'''

# Simulated systemd state in a JSON file, so separate processes share it.
HARNESS = r'''
import importlib.util, json, pathlib, subprocess
spec = importlib.util.spec_from_file_location("ssh_guard", SOURCE)
ssh_guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ssh_guard)

class FakeGuard(ssh_guard.Guard):
    def __init__(self, root, sshd):
        self.root = pathlib.Path(root)
        etc = self.root / "etc/ssh"
        super().__init__(
            self.root / "state",
            (etc / "sshd_config", etc / "sshd_config.d/00-managed-hardening.conf"),
            sshd,
            settle=0,
        )
        self.world_file = self.root / "world.json"

    def world(self, **changes):
        data = json.loads(self.world_file.read_text())
        data.update(changes)
        self.world_file.write_text(json.dumps(data))
        return data

    def banner(self, connection):
        return self.world()["banner"]

    def systemctl(self, *arguments, check=True):
        world = self.world()
        code, output = 0, ""
        action, unit = arguments[0], arguments[-1]
        if action == "is-active":
            code = 0 if world["active"].get(unit) else 3
        elif action == "show":
            name = arguments[2]
            output = "%s=%s" % (name, world["timer"] if name == "SubState" else world[name])
        else:
            edited = (self.root / "etc/ssh/sshd_config.d/00-managed-hardening.conf").exists()
            world["log"].append([" ".join(arguments), edited])
            if unit == ssh_guard.TIMER:
                if action == "start":
                    world["timer"] = "waiting" if world["timer_works"] else "dead"
                elif action in ("stop", "disable"):
                    world["timer"] = "dead"
            elif action == "reload":
                if world["reload_kills"]:
                    world["active"][ssh_guard.SERVICE] = False
                    world["reload_kills"] = False
                    (self.root / "run/sshd").rmdir()
                    code = 1
            elif action == "start":
                runtime = self.root / "run/sshd"
                runtime.mkdir(exist_ok=True)
                code = self.run(*self.sshd, "-t", check=False).returncode
                world["active"][ssh_guard.SERVICE] = code == 0
                if code:
                    runtime.rmdir()
            self.world(**world)
        if check and code:
            raise ssh_guard.GuardError("systemctl failed")
        return subprocess.CompletedProcess(arguments, code, output, "")
'''


def load_harness():
    namespace = {"SOURCE": str(ROLE / "files/ssh_guard.py"), "__name__": "ssh_guard_harness"}
    exec(compile(HARNESS, "harness", "exec"), namespace)
    return namespace["FakeGuard"], namespace["ssh_guard"]


FakeGuard, ssh_guard = load_harness()


class Fixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.etc = self.root / "etc/ssh"
        (self.etc / "sshd_config.d").mkdir(parents=True)
        (self.root / "run/sshd").mkdir(parents=True)
        self.config = self.etc / "sshd_config"
        self.dropin = self.etc / "sshd_config.d/00-managed-hardening.conf"
        self.original = "Include %s/sshd_config.d/*.conf\n%s" % (self.etc, BASE)
        self.config.write_text(self.original)
        self.config.chmod(0o640)
        fake = self.root / "fake_sshd.py"
        fake.write_text(FAKE_SSHD)
        self.sshd = [sys.executable, str(fake), str(self.config)]
        (self.root / "world.json").write_text(
            json.dumps(
                {
                    "active": {"ssh.service": True},
                    "MainPID": "100",
                    "KillMode": "process",
                    "timer": "dead",
                    "timer_works": True,
                    "reload_kills": False,
                    "banner": True,
                    "log": [],
                }
            )
        )
        self.guard = FakeGuard(self.root, self.sshd)
        self.connection = ssh_guard.parse_connection(CONNECTION)

    def commands(self):
        return [entry[0] for entry in self.guard.world()["log"]]

    def assert_no_restart(self):
        self.assertFalse([item for item in self.commands() if "restart" in item])

    def assert_original(self):
        self.assertEqual(self.config.read_text(), self.original)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o640)
        self.assertFalse(self.dropin.exists())


class ListenerTest(unittest.TestCase):
    wildcard = [("0.0.0.0", 22), ("::", 22)]

    def choose(self, connection=CONNECTION, extra=(), local=(LOCAL, "192.0.2.11"), current=None, owned=False):
        return ssh_guard.choose_listeners(
            ssh_guard.parse_connection(connection), extra, local, current or self.wildcard, owned
        )

    def test_address_seen_by_the_target_is_used(self):
        self.assertEqual(self.choose(), [LOCAL])
        self.assertEqual(self.choose(extra=["192.0.2.11", LOCAL]), [LOCAL, "192.0.2.11"])
        self.assertEqual(self.choose("198.51.100.7 5 ::ffff:192.0.2.10 22"), [LOCAL])

    def test_unusable_addresses_are_never_rendered(self):
        for server in ("203.0.113.5", "127.0.0.1", "fe80::1%eth0"):
            connection = "198.51.100.7 5 %s 22" % server
            with self.subTest(server=server):
                self.assertEqual(self.choose(connection, local=[LOCAL, "127.0.0.1"]), [])
                with self.assertRaises(ssh_guard.GuardError):
                    self.choose(connection, extra=[LOCAL])
        with self.assertRaises(ssh_guard.GuardError):
            self.choose(extra=["203.0.113.5"])

    def test_socket_activation_keeps_the_configured_listeners(self):
        self.assertEqual(self.choose(owned=True), [])
        self.assertEqual(self.choose(owned=True, current=[(LOCAL, 22)]), [LOCAL])
        with self.assertRaises(ssh_guard.GuardError):
            self.choose(owned=True, extra=["192.0.2.11"])

    def test_missing_ssh_connection_is_rejected(self):
        for value in ("", "a b c", "198.51.100.7 x 192.0.2.10 22"):
            with self.subTest(value=value), self.assertRaises(ssh_guard.GuardError):
                ssh_guard.parse_connection(value)

    def test_wildcard_covers_only_its_own_family(self):
        self.assertTrue(ssh_guard.covers([("0.0.0.0", 22)], LOCAL, 22))
        self.assertFalse(ssh_guard.covers([("::", 22)], LOCAL, 22))
        self.assertFalse(ssh_guard.covers([("0.0.0.0", 2222)], LOCAL, 22))


class GuardTest(Fixture):
    expected = {"permitrootlogin": "prohibit-password", "passwordauthentication": "no"}

    def change(self, text="PermitRootLogin without-password\nPasswordAuthentication no\n"):
        token = self.guard.arm(self.connection)
        self.dropin.write_text(text)
        return token

    def verify(self, token, expected=None, user="root"):
        self.guard.verify(token, self.connection, user, self.expected if expected is None else expected)

    def test_confirmed_change_is_kept_and_disarmed(self):
        token = self.change()
        self.assertEqual(self.guard.world()["timer"], "waiting")
        self.verify(token)
        self.guard.reload(token, self.connection)
        self.assertEqual(self.guard.world()["timer"], "waiting")
        self.guard.commit(token, [CONNECTION, CONNECTION], SECOND)
        self.assertEqual(self.guard.world()["timer"], "dead")
        self.assertFalse(self.guard.rollback())
        self.assertTrue(self.dropin.exists())
        self.assertEqual([c for c in self.commands() if "ssh.service" in c], ["reload ssh.service"])

    def test_reused_connection_does_not_disarm(self):
        token = self.change()
        for before, after in (([CONNECTION, SECOND], SECOND), ([SECOND, CONNECTION], SECOND), ([CONNECTION], "")):
            with self.subTest(before=before, after=after), self.assertRaises(ssh_guard.GuardError):
                self.guard.commit(token, before, after)
        self.assertEqual(self.guard.world()["timer"], "waiting")

    def test_timer_restores_files_and_removes_new_ones(self):
        self.change()
        self.config.write_text("Broken yes\n")
        self.assertTrue(self.guard.rollback())
        self.assert_original()
        self.assertEqual(self.guard.world()["timer"], "dead")
        self.assert_no_restart()

    def test_existing_dropin_is_restored(self):
        self.dropin.write_text("MaxSessions 3\n")
        self.change()
        self.guard.rollback()
        self.assertEqual(self.dropin.read_text(), "MaxSessions 3\n")

    def test_expired_change_cannot_continue_and_late_edits_are_undone(self):
        token = self.change()
        self.guard.rollback()
        self.dropin.write_text("PermitRootLogin no\n")
        for action in (
            lambda: self.verify(token),
            lambda: self.guard.reload(token, self.connection),
            lambda: self.guard.commit(token, [CONNECTION], SECOND),
        ):
            with self.assertRaises(ssh_guard.GuardError):
                action()
        self.assertTrue(self.guard.rollback(token))
        self.assert_original()

    def test_foreign_transaction_is_not_rolled_back(self):
        self.change()
        with self.assertRaises(ssh_guard.GuardError):
            self.guard.rollback("other")
        self.assertTrue(self.guard.pending.exists())

    def test_second_change_waits_for_the_pending_one(self):
        self.change()
        with self.assertRaises(ssh_guard.GuardError):
            self.guard.arm(self.connection)

    def test_arm_fails_before_a_snapshot_without_safe_preconditions(self):
        cases = (
            {"timer_works": False},
            {"KillMode": "control-group"},
            {"active": {}},
        )
        initial = self.guard.world()
        for case in cases:
            with self.subTest(case=case):
                self.guard.world(**{**initial, **case})
                with self.assertRaises(ssh_guard.GuardError):
                    self.guard.arm(self.connection)
                self.assertFalse(self.guard.pending.exists())
                self.assertEqual(self.guard.world()["timer"], "dead")
        self.guard.world(**initial)
        self.config.write_text(BASE + "ListenAddress 203.0.113.5\n")
        with self.assertRaisesRegex(ssh_guard.GuardError, "rollback target"):
            self.guard.arm(self.connection)

    def test_unsafe_candidates_are_rejected_before_reload(self):
        token = self.change()
        for text in (
            "Broken yes\n",
            "PasswordAuthentication yes\n",
            "PermitRootLogin no\nPasswordAuthentication no\n",
            "PermitRootLogin prohibit-password\nPasswordAuthentication no\nPubkeyAuthentication no\n",
            "PermitRootLogin prohibit-password\nPasswordAuthentication no\nListenAddress 192.0.2.11\n",
            "PermitRootLogin prohibit-password\nPasswordAuthentication no\nPort 2222\n",
        ):
            self.dropin.write_text(text)
            with self.subTest(text=text), self.assertRaises(ssh_guard.GuardError):
                self.verify(token)
        self.dropin.write_text("PermitRootLogin no\n")
        with self.assertRaisesRegex(ssh_guard.GuardError, "root could no longer"):
            self.verify(token, expected={})
        self.verify(token, expected={}, user="admin")
        self.assertNotIn("reload ssh.service", self.commands())

    def test_nat_listener_is_rejected_even_next_to_a_valid_one(self):
        self.dropin.write_text("ListenAddress 192.0.2.10\nListenAddress 203.0.113.5\n")
        with self.assertRaisesRegex(ssh_guard.GuardError, "203.0.113.5"):
            self.guard.check_bindable(self.connection, [LOCAL])
        self.guard.check_bindable(self.connection, [LOCAL, "203.0.113.5"])

    def test_listener_change_is_rejected_with_socket_activation(self):
        self.guard.world(active={"ssh.service": True, "ssh.socket": True})
        token = self.change("ListenAddress 192.0.2.10\n")
        with self.assertRaisesRegex(ssh_guard.GuardError, "ssh.socket"):
            self.verify(token, expected={})

    def test_dead_or_silent_sshd_is_recovered(self):
        for problem in ({"reload_kills": True}, {"banner": False}):
            with self.subTest(problem=problem):
                token = self.change()
                self.guard.world(**problem)
                with self.assertRaises(ssh_guard.GuardError):
                    self.guard.reload(token, self.connection)
                if problem.get("reload_kills"):
                    self.assertFalse((self.root / "run/sshd").exists())
                self.assertTrue(self.guard.rollback(token))
                self.assert_original()
                self.assertTrue(self.guard.is_active("ssh.service"))
                self.assertEqual(self.guard.world()["timer"], "dead")
        self.assert_no_restart()

    def test_failed_rollback_reload_recovers_service_that_died(self):
        token = self.change()
        self.guard.world(reload_kills=True)
        self.assertTrue(self.guard.rollback(token))
        self.assert_original()
        self.assertTrue(self.guard.is_active("ssh.service"))
        self.assertEqual(self.guard.world()["timer"], "dead")
        self.assert_no_restart()

    def test_failed_rollback_stays_pending_and_armed(self):
        self.change()
        (self.etc / "sshd_config.d/99-other.conf").write_text("Broken yes\n")
        with self.assertRaises(ssh_guard.GuardError):
            self.guard.rollback()
        self.assertTrue(self.guard.pending.exists())
        self.assertEqual(self.guard.world()["timer"], "waiting")

    def test_failed_recovery_start_stays_pending_and_armed(self):
        token = self.change()
        self.guard.world(reload_kills=True)
        with self.assertRaises(ssh_guard.GuardError):
            self.guard.reload(token, self.connection)
        (self.etc / "sshd_config.d/99-other.conf").write_text("Broken yes\n")
        with self.assertRaises(ssh_guard.GuardError):
            self.guard.rollback(token)
        self.assertIn("start ssh.service", self.commands())
        self.assertFalse(self.guard.is_active("ssh.service"))
        self.assertTrue(self.guard.pending.exists())
        self.assertEqual(self.guard.world()["timer"], "waiting")
        self.assert_no_restart()

    def test_symlinked_configuration_is_rejected(self):
        target = self.root / "elsewhere.conf"
        target.write_text("MaxSessions 3\n")
        self.dropin.symlink_to(target)
        with self.assertRaisesRegex(ssh_guard.GuardError, "symlink"):
            self.guard.arm(self.connection)

    def test_banner_requires_an_ssh_server(self):
        for answer, expected in ((b"SSH-2.0-test\r\n", True), (b"HTTP", False)):
            with self.subTest(answer=answer), socket.create_server(("127.0.0.1", 0)) as server:

                def serve(listener=server, payload=answer):
                    client, _ = listener.accept()
                    with client:
                        client.sendall(payload)

                thread = threading.Thread(target=serve)
                thread.start()
                target = {"laddr": "127.0.0.1", "lport": server.getsockname()[1]}
                self.assertIs(ssh_guard.Guard.banner(self.guard, target), expected)
                thread.join()

    @unittest.skipUnless(Path("/usr/sbin/sshd").exists() and shutil.which("ssh-keygen"), "OpenSSH server required")
    def test_real_sshd_output_is_understood(self):
        key = self.root / "host_key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
        # Only prints the configuration of the temporary file. No daemon is started.
        self.guard.sshd = ["/usr/sbin/sshd", "-f", str(self.config), "-h", str(key)]
        self.dropin.write_text(
            "ListenAddress 192.0.2.10\nListenAddress 2001:db8::1\n"
            "Match User rescue\n PubkeyAuthentication no\nMatch all\n"
        )
        try:
            self.guard.run(*self.guard.sshd, "-t")
        except ssh_guard.GuardError as error:
            if "privilege separation" in str(error).lower():
                self.skipTest(str(error))
            raise
        self.assertEqual(sorted(self.guard.listeners(self.connection)), [(LOCAL, 22), ("2001:db8::1", 22)])
        self.assertEqual(self.guard.effective(self.connection)["pubkeyauthentication"], ["yes"])
        self.assertEqual(self.guard.effective(self.connection, "rescue")["pubkeyauthentication"], ["no"])


# Runs the remote command locally. ControlPath=none selects a new client port.
FAKE_SSH = r'''#!{python}
import os, subprocess, sys
root = {root!r}
arguments = sys.argv[1:]
if "-V" in arguments:
    sys.exit(0)
separate = "ControlPath=none" in arguments
with open(root + "/ssh.log", "a") as log:
    log.write(("separate" if separate else "regular") + "\n")
mode = open(root + "/ssh.mode").read()
if separate and mode == "refuse":
    print("Connection refused", file=sys.stderr)
    sys.exit(255)
if separate and mode == "drop":
    open(root + "/ssh.mode", "w").write("down")
    sys.exit(255)
if mode == "down":
    sys.exit(255)
port = "50002" if separate and mode != "shared" else "50001"
environment = dict(os.environ, SSH_CONNECTION="198.51.100.7 " + port + " 192.0.2.10 22")
sys.exit(subprocess.run(["/bin/sh", "-c", arguments[-1]], env=environment).returncode)
'''


@unittest.skipUnless(shutil.which("ansible-playbook"), "ansible-playbook required")
class RoleTest(Fixture):
    """Run the real role. Only paths, ownership and the systemd module are replaced."""

    def setUp(self):
        super().setUp()
        self.role = self.root / "roles/security_ssh"
        shutil.copytree(ROLE, self.role)
        units = self.root / "units"
        units.mkdir()
        tasks = (self.role / "tasks/main.yml").read_text()
        for old, new in (
            ("/etc/ssh", str(self.etc)),
            ("/etc/systemd/system", str(units)),
            ("/usr/bin/python3", sys.executable),
            ("owner: root", "owner: '%d'" % os.getuid()),
            ("group: root", "group: '%d'" % os.getgid()),
            ("ansible.builtin.systemd:\n    daemon_reload: true", "ansible.builtin.debug:\n    msg: reload units"),
        ):
            self.assertIn(old, tasks)
            tasks = tasks.replace(old, new)
        self.assertNotIn("ansible.builtin.systemd:", tasks)
        (self.role / "tasks/main.yml").write_text(tasks)
        (self.role / "files/ssh_guard.py").write_text(
            "import sys\nSOURCE = %r\n%s\nsys.exit(ssh_guard.main(guard=FakeGuard(%r, %r)))\n"
            % (str(ROLE / "files/ssh_guard.py"), HARNESS, str(self.root), self.sshd)
        )
        ssh = self.root / "ssh"
        ssh.write_text(FAKE_SSH.replace("{python}", sys.executable).replace("{root!r}", repr(str(self.root))))
        ssh.chmod(0o755)

    def play(self, mode="normal", *arguments, inventory="fixture,", **overrides):
        (self.root / "ssh.mode").write_text(mode)
        variables = {
            "ansible_host": "203.0.113.5",
            "ansible_python_interpreter": sys.executable,
            "ansible_ssh_executable": str(self.root / "ssh"),
            # Never start the real transfer programs: the fixture address must not be contacted.
            "ansible_ssh_transfer_method": "piped",
            "ansible_sftp_executable": "/usr/bin/false",
            "ansible_scp_executable": "/usr/bin/false",
            "ansible_pipelining": True,
            "ansible_remote_tmp": str(self.root / "remote-tmp"),
            "ansible_all_ipv4_addresses": [LOCAL],
            "ansible_all_ipv6_addresses": [],
            "ansible_auth_mode": "key_only",
            "site_id": "test",
            "ssh_guard_path": str(self.root / "guard"),
            "ssh_max_auth_tries": 3,
            "ssh_max_sessions": 10,
            "ssh_allow_tcp_forwarding": False,
            "ssh_permit_root_login": "yes",
            "ssh_client_alive_interval": 300,
            "ssh_client_alive_count_max": 2,
            "ssh_breakglass_excluded_hosts": [],
            "ssh_tcp_forwarding_hosts": [],
            **overrides,
        }
        play = [{"hosts": "all", "gather_facts": False, "roles": ["security_ssh"]}]
        (self.root / "play.json").write_text(json.dumps(play))
        (self.root / "ansible.cfg").write_text("[defaults]\n")
        environment = dict(
            os.environ,
            ANSIBLE_CONFIG=str(self.root / "ansible.cfg"),
            ANSIBLE_HOME=str(self.root / "ansible-home"),
            ANSIBLE_LOCAL_TEMP=str(self.root / "local-tmp"),
            ANSIBLE_ROLES_PATH=str(self.root / "roles"),
            ANSIBLE_NOCOLOR="1",
        )
        command = ["ansible-playbook", "-i", inventory, "play.json", "-e", json.dumps(variables), *arguments]
        result = subprocess.run(command, cwd=self.root, env=environment, capture_output=True, text=True, timeout=120)
        return result.returncode, result.stdout + result.stderr

    def test_forwarding_group_passes_guard(self):
        (self.root / "hosts.ini").write_text("[ssh_tcp_forwarding]\nfixture\n")
        code, output = self.play(inventory="hosts.ini")
        self.assertEqual(code, 0, output)
        self.assertIn("\nAllowTcpForwarding yes\n", self.dropin.read_text())
        self.assertFalse(self.guard.pending.exists())
        self.assert_no_restart()

    def test_nat_host_is_hardened_then_unchanged(self):
        code, output = self.play()
        self.assertEqual(code, 0, output)
        rendered = self.dropin.read_text()
        self.assertIn("\nAllowTcpForwarding no\n", rendered)
        self.assertIn("ListenAddress %s\n" % LOCAL, rendered)
        self.assertNotIn("203.0.113.5", rendered)
        self.assertIn("separate", (self.root / "ssh.log").read_text())
        world = self.guard.world()
        self.assertEqual(world["timer"], "dead")
        self.assertFalse(self.guard.pending.exists())
        started = [edited for command, edited in world["log"] if command.startswith("start ansible-ssh-rollback")]
        self.assertEqual(started, [False], "the timer must start before the first edit")
        self.assertEqual(self.commands().count("reload ssh.service"), 1)
        self.assert_no_restart()

        code, output = self.play()
        self.assertEqual(code, 0, output)
        self.assertIn("changed=0", output)
        self.assertEqual(self.commands().count("reload ssh.service"), 1)

    def test_failed_or_shared_reconnect_rolls_back_at_once(self):
        for mode in ("refuse", "shared"):
            with self.subTest(mode=mode):
                code, output = self.play(mode)
                self.assertNotEqual(code, 0, output)
                self.assertEqual(self.config.read_text(), self.original)
                self.assertFalse(self.dropin.exists())
                self.assertEqual(self.guard.world()["timer"], "dead")
        self.assert_no_restart()

    def test_lost_host_leaves_the_timer_armed(self):
        code, output = self.play("drop")
        self.assertNotEqual(code, 0, output)
        self.assertTrue(self.dropin.exists())
        self.assertEqual(self.guard.world()["timer"], "waiting")
        self.assertTrue(self.guard.rollback())
        self.assertFalse(self.dropin.exists())

    def test_lockout_is_rejected_without_reload(self):
        (self.etc / "sshd_config.d/00-aaa.conf").write_text("PubkeyAuthentication no\n")
        code, output = self.play()
        self.assertNotEqual(code, 0, output)
        self.assertIn("pubkeyauthentication is no, expected yes", output)
        self.assertFalse(self.dropin.exists())
        # The only reload belongs to the rollback.
        self.assertEqual(self.commands().count("reload ssh.service"), 1)

    def test_all_authentication_modes_match_the_expected_values(self):
        for mode in ("password_all", "password_users_only", "key_only"):
            with self.subTest(mode=mode):
                code, output = self.play(ansible_auth_mode=mode)
                self.assertEqual(code, 0, output)

    def test_check_mode_changes_nothing(self):
        code, output = self.play("normal", "--check")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.config.read_text(), self.original)
        self.assertFalse(self.dropin.exists())
        self.assertEqual(self.commands(), [])

    def test_non_ssh_connection_stops_before_changes(self):
        code, output = self.play(ansible_connection="local")
        self.assertNotEqual(code, 0, output)
        self.assertFalse((self.root / "guard").exists())


class HandlerTest(unittest.TestCase):
    def test_ssh_handlers_never_restart(self):
        for role in ("security_ssh", "motd", "bootstrap_ssh"):
            text = (ROOT / "roles" / role / "handlers/main.yml").read_text()
            with self.subTest(role=role):
                self.assertIn("state: reloaded", text)
                self.assertNotIn("state: restarted", text)


if __name__ == "__main__":
    unittest.main()
