"""Host updates never reboot and report pending reboots, whatever host_updates_reboot says."""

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
REPORT_LINE = 'Neustart ausstehend (reboot-required, nicht automatisch ausgefuehrt): '
REBOOT_MODULES = {'reboot', 'ansible.builtin.reboot', 'ansible.legacy.reboot', 'community.general.shutdown'}

# Stub: resolve the requested host for --list-hosts, record every call, capture the
# notice and emulate the playbook writing the pending reboot report.
ANSIBLE_STUB = r'''#!/bin/sh
printf '%s\n' "$*" >> "$TRACE"
case "$*" in
  *notify.yml*) f=$(printf "%s" "$*" | sed -n "s/.*notification_file=//p"); cat "$f" > "$NOTICE"; exit 0 ;;
  *--list-hosts*) printf '  play #1:\n    pattern: all\n    hosts (1):\n      fixture\n'; exit 0 ;;
esac
report=$(printf '%s' "$*" | sed -n 's/.*"host_updates_reboot_report": "\([^"]*\)".*/\1/p')
if [ -n "$report" ] && [ -n "${PENDING:-}" ]; then
  printf 'Neustart ausstehend (reboot-required, nicht automatisch ausgefuehrt): %s\n' "$PENDING" > "$report"
fi
exit "${PLAY_EXIT:-0}"
'''


def tasks(play):
    for section in ('pre_tasks', 'tasks', 'post_tasks', 'handlers'):
        for task in play.get(section, []):
            yield task
            for nested in ('block', 'rescue', 'always'):
                yield from task.get(nested, [])


class HostUpdateStarter(unittest.TestCase):
    def run_starter(self, pending='', play_exit=0):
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
        (root / 'config').mkdir()
        # No database key: the jobs callback stays off, only notify_operations is read.
        (root / 'config/script_jobs_controller.json').write_text(json.dumps({'notify_operations': True}))
        fake = root / 'bin'
        fake.mkdir()
        (fake / 'ansible-playbook').write_text(ANSIBLE_STUB)
        (fake / 'flock').write_text('#!/bin/sh\nexit 0\n')
        for file in fake.iterdir():
            file.chmod(0o700)
        trace, notice = root / 'trace', root / 'notice'
        env = dict(
            os.environ,
            PATH=str(fake) + os.pathsep + str(Path(sys.executable).parent) + os.pathsep + os.environ['PATH'],
            TRACE=str(trace),
            NOTICE=str(notice),
            PENDING=pending,
            PLAY_EXIT=str(play_exit),
            SCRIPT_JOBS_CALLBACK='0',
        )
        result = subprocess.run(
            ['bash', str(root / 'scripts/run_host_updates.sh'), '--limit', 'fixture'],
            env=env,
            capture_output=True,
            text=True,
        )
        calls = trace.read_text().splitlines() if trace.exists() else []
        return result, calls, notice.read_text() if notice.exists() else '', root

    def update_call(self, calls):
        runs = [c for c in calls if 'update_hosts.yaml' in c and '--list-hosts' not in c]
        self.assertEqual(len(runs), 1, calls)
        return runs[0]

    def test_starter_passes_only_the_report_path(self):
        result, calls, _notice, _root = self.run_starter()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        call = self.update_call(calls)
        self.assertIn('"host_updates_reboot_report": "', call)
        self.assertNotIn('"host_updates_reboot":', call)

    def test_pending_reboot_is_reported_with_a_real_line_break(self):
        result, _calls, notice, root = self.run_starter(pending='fixture')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(REPORT_LINE + 'fixture\n', result.stdout)
        self.assertTrue(notice.endswith(REPORT_LINE + 'fixture\n'), repr(notice))
        self.assertNotIn('\\n', notice)
        self.assertIn('Status: ✅ ERFOLGREICH', notice)
        self.assertEqual(list((root / 'logs').glob('host-updates-reboot.*')), [])

    def test_failed_update_keeps_exit_code_and_report(self):
        result, _calls, notice, _root = self.run_starter(pending='fixture', play_exit=4)
        self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
        self.assertIn('Status: ❌ FEHLERHAFT (Exit 4)', notice)
        self.assertIn(REPORT_LINE + 'fixture', notice)

    def test_no_pending_reboot_adds_no_note(self):
        _result, _calls, notice, _root = self.run_starter()
        self.assertNotIn('Neustart', notice)
        self.assertTrue(notice.startswith('Systemupdate: fixture\nStatus: '), repr(notice))

    def test_shared_helper_stays_untouched(self):
        # Profiles hash lib/control/helpers.sh in their descriptions; keep the starter change local.
        self.assertNotIn('CONTROL_NOTIFICATION_APPENDIX', (ROOT / 'lib/control/helpers.sh').read_text())


class HostUpdatePlaybook(unittest.TestCase):
    def setUp(self):
        self.plays = yaml.safe_load(PLAYBOOK.read_text())

    def test_no_reboot_path_exists(self):
        for play in self.plays:
            self.assertNotIn('serial', play)
            self.assertNotIn('any_errors_fatal', play)
            for task in tasks(play):
                self.assertFalse(REBOOT_MODULES & task.keys(), task.get('name'))
                text = json.dumps(task)
                for word in ('shutdown -r', 'systemctl reboot', '/sbin/reboot'):
                    self.assertNotIn(word, text)

    def test_marker_check_and_report_are_unconditional(self):
        named = {task['name']: task for task in tasks(self.plays[0])}
        self.assertNotIn('when', named['Check for a pending reboot'])
        report = named['Report a pending reboot without restarting']
        self.assertNotIn('host_updates_reboot ', json.dumps(report['when']))
        writer = named['Write the pending reboot report for the launcher']
        self.assertEqual((writer['delegate_to'], writer['become'], writer['run_once']), ('localhost', False, True))
        self.assertEqual(writer['ansible.builtin.copy']['mode'], '0600')
        self.assertNotIn('host_updates_reboot ', json.dumps(writer['when']))


@unittest.skipUnless(os.environ.get('ANSIBLE_JOBS_INTEGRATION') == '1', 'explicit local Ansible integration')
class HostUpdateAnsible(unittest.TestCase):
    """Run the starter and real Ansible locally with only apt, facts and marker state mocked."""

    def test_group_vars_cannot_trigger_a_reboot_and_report_has_a_line_break(self):
        self.run_starter('needs,ready', REPORT_LINE + 'needs\n')

    def test_all_hosts_without_marker_complete_successfully(self):
        self.run_starter('ready', '')

    def run_starter(self, limit, expected_report):
        binary = Path(sys.executable).parent / 'ansible-playbook'
        if not binary.is_file():
            self.skipTest('ansible-playbook from the test interpreter is required')
        with tempfile.TemporaryDirectory(prefix='host-update-ansible-') as temporary:
            root = Path(temporary).resolve()
            (root / 'group_vars').mkdir()
            (root / 'group_vars/all_linux_systems.yml').write_text('host_updates_reboot: true\n')
            (root / 'hosts.ini').write_text(
                '[all_linux_systems]\nneeds\nready\n[all:vars]\nansible_connection=local\n'
                f'ansible_become=false\nansible_python_interpreter={sys.executable}\n'
            )
            (root / 'ansible.cfg').write_text(
                f'[defaults]\ninventory={root / "hosts.ini"}\nlocal_tmp={root / "tmp"}\nremote_tmp={root / "tmp"}\n'
            )
            plays = yaml.safe_load(PLAYBOOK.read_text())
            plays[0]['become'] = False
            plays[0]['pre_tasks'][1] = {
                'name': 'Fixture facts',
                'ansible.builtin.set_fact': {'ansible_facts': {'os_family': 'Debian'}},
                'tags': ['always'],
            }
            for task in plays[0]['tasks']:
                if 'ansible.builtin.apt' in task:
                    task.pop('ansible.builtin.apt')
                    task['ansible.builtin.debug'] = {'msg': 'APT_STUB'}
                if 'ansible.builtin.stat' in task:
                    task.pop('ansible.builtin.stat')
                    task.pop('register')
                    task['ansible.builtin.set_fact'] = {
                        'host_update_reboot_required': {'stat': {'exists': '{{ inventory_hostname == "needs" }}'}}
                    }
            playbook = root / 'playbooks/maintenance/update_hosts.yaml'
            playbook.parent.mkdir(parents=True)
            playbook.write_text(yaml.safe_dump(plays, sort_keys=False))
            notice = root / 'notice'
            playbook.with_name('notify.yml').write_text(
                yaml.safe_dump(
                    [
                        {
                            'hosts': 'localhost',
                            'connection': 'local',
                            'gather_facts': False,
                            'tasks': [
                                {'ansible.builtin.copy': {'src': '{{ notification_file }}', 'dest': str(notice)}}
                            ],
                        }
                    ]
                )
            )
            for rel in ('scripts/run_host_updates.sh', 'lib/control/helpers.sh'):
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / rel, target)
            (root / 'config').mkdir()
            (root / 'config/script_jobs_controller.json').write_text('{"notify_operations": true}\n')
            flock = root / 'flock'
            flock.write_text('#!/bin/sh\nexit 0\n')
            flock.chmod(0o700)
            result = subprocess.run(
                ['bash', 'scripts/run_host_updates.sh', '--limit', limit],
                cwd=root,
                env=dict(
                    os.environ,
                    PATH=os.pathsep.join((str(root), str(binary.parent), os.environ['PATH'])),
                    SCRIPT_JOBS_CALLBACK='0',
                ),
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('host_updates_reboot ist gesetzt, wird aber ignoriert', result.stdout)
            self.assertNotIn('NEUSTART AUSSTEHEND auf ready', result.stdout)
            self.assertIn('ERFOLGREICH', notice.read_text())
            self.assertEqual(
                [line + '\n' for line in notice.read_text().splitlines() if line.startswith(REPORT_LINE)],
                expected_report.splitlines(keepends=True),
            )
            if expected_report:
                self.assertIn('NEUSTART AUSSTEHEND auf needs', result.stdout)
                self.assertIn(expected_report, result.stdout)
            else:
                self.assertNotIn('NEUSTART AUSSTEHEND', result.stdout)
            self.assertEqual(list((root / 'logs').glob('host-updates-reboot.*')), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
