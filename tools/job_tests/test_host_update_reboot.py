"""The unattended host update starter never reboots and reports pending reboots."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
PLAYBOOK = ROOT / 'playbooks/maintenance/update_hosts.yaml'

# Stub: resolve the requested host for --list-hosts, record every call and
# emulate the playbook writing the pending reboot report.
ANSIBLE_STUB = r'''#!/bin/sh
printf '%s\n' "$*" >> "$TRACE"
case "$*" in
  *--list-hosts*) printf '  play #1:\n    pattern: all\n    hosts (1):\n      fixture\n'; exit 0 ;;
esac
report=$(printf '%s' "$*" | sed -n 's/.*"host_updates_reboot_report": "\([^"]*\)".*/\1/p')
if [ -n "$report" ] && [ -n "${PENDING:-}" ]; then
  printf 'Neustart ausstehend (reboot-required, nicht automatisch ausgefuehrt): %s\n' "$PENDING" > "$report"
fi
exit "${PLAY_EXIT:-0}"
'''


class HostUpdateStarter(unittest.TestCase):
    def run_starter(self, pending='', play_exit=0, notify=True):
        temporary = tempfile.TemporaryDirectory(prefix='host-update-reboot-')
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        (root / 'scripts').mkdir()
        shutil.copyfile(ROOT / 'scripts/run_host_updates.sh', root / 'scripts/run_host_updates.sh')
        (root / 'lib/control').mkdir(parents=True)
        shutil.copyfile(ROOT / 'lib/control/helpers.sh', root / 'lib/control/helpers.sh')
        for rel in ('playbooks/maintenance/update_hosts.yaml', 'playbooks/maintenance/notify.yml', 'ansible.cfg'):
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        if notify:
            (root / 'config').mkdir()
            # No database key: the jobs callback is disabled, only notify_operations is read.
            (root / 'config/script_jobs_controller.json').write_text(json.dumps({'notify_operations': True}))
        fake = root / 'bin'
        fake.mkdir()
        (fake / 'ansible-playbook').write_text(ANSIBLE_STUB)
        (fake / 'flock').write_text('#!/bin/sh\nexit 0\n')
        for file in fake.iterdir():
            file.chmod(0o700)
        trace = root / 'trace'
        env = dict(
            os.environ,
            PATH=str(fake) + os.pathsep + str(Path(sys.executable).parent) + os.pathsep + os.environ['PATH'],
            TRACE=str(trace),
            PENDING=pending,
            PLAY_EXIT=str(play_exit),
            SCRIPT_JOBS_CALLBACK='0',
        )
        # Capture the notification text before helpers.sh removes it.
        notify_copy = root / 'notification-copy'
        (fake / 'ansible-playbook').write_text(
            ANSIBLE_STUB.replace(
                'case "$*" in',
                'case "$*" in\n  *notify.yml*) f=$(printf "%s" "$*" | sed -n "s/.*notification_file=//p"); '
                'cat "$f" > "' + str(notify_copy) + '"; exit 0 ;;',
                1,
            )
        )
        result = subprocess.run(
            ['bash', str(root / 'scripts/run_host_updates.sh'), '--limit', 'fixture'],
            env=env,
            capture_output=True,
            text=True,
        )
        calls = trace.read_text().splitlines() if trace.exists() else []
        notice = notify_copy.read_text() if notify_copy.exists() else ''
        return result, calls, notice, root

    def update_call(self, calls):
        runs = [c for c in calls if 'update_hosts.yaml' in c and '--list-hosts' not in c]
        self.assertEqual(len(runs), 1, calls)
        return runs[0]

    def test_starter_forces_reboot_off(self):
        result, calls, _notice, _root = self.run_starter()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        call = self.update_call(calls)
        self.assertIn('"host_updates_reboot": false', call)
        self.assertNotIn('"host_updates_reboot": true', call)
        self.assertNotIn('"host_updates_reboot": true', (ROOT / 'scripts/run_host_updates.sh').read_text())

    def test_pending_reboot_is_reported_not_executed(self):
        result, calls, notice, root = self.run_starter(pending='fixture')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('Neustart ausstehend', result.stdout)
        self.assertIn('fixture', result.stdout)
        self.assertIn('Neustart ausstehend', notice)
        self.assertIn('✅', notice)
        # The temporary report is removed after the run.
        self.assertEqual(list((root / 'logs').glob('host-updates-reboot.*')), [])

    def test_failed_update_keeps_exit_code_and_report(self):
        result, _calls, notice, _root = self.run_starter(pending='fixture', play_exit=4)
        self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
        self.assertIn('❌', notice)
        self.assertIn('Neustart ausstehend', notice)

    def test_no_pending_reboot_adds_no_note(self):
        _result, _calls, notice, _root = self.run_starter()
        self.assertNotIn('Neustart', notice)


class HostUpdatePlaybook(unittest.TestCase):
    def setUp(self):
        self.play = yaml.safe_load(PLAYBOOK.read_text())[0]
        self.tasks = {task['name']: task for task in self.play['tasks']}

    def test_marker_check_is_unconditional(self):
        task = self.tasks['Check for a pending reboot']
        self.assertNotIn('when', task)
        self.assertEqual(task['ansible.builtin.stat']['path'], '/var/run/reboot-required')

    def test_only_reboot_task_requires_explicit_true(self):
        reboots = [t for t in self.play['tasks'] if 'ansible.builtin.reboot' in t]
        self.assertEqual(len(reboots), 1)
        conditions = reboots[0]['when']
        self.assertIn('host_updates_reboot | default(false) | bool', conditions)
        self.assertIn('not ansible_check_mode', conditions)
        self.assertNotIn('block', json.dumps(self.play['tasks']))

    def test_report_is_written_locally_without_privileges(self):
        task = self.tasks['Write the pending reboot report for the launcher']
        self.assertEqual(task['delegate_to'], 'localhost')
        self.assertIs(task['become'], False)
        self.assertIs(task['run_once'], True)
        self.assertEqual(task['ansible.builtin.copy']['mode'], '0600')


if __name__ == '__main__':
    unittest.main(verbosity=2)
