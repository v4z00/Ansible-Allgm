"""Controller schedules through the shared script_jobs cron tasks.

Synthetic only: a fake crontab binary stores crontabs in a temporary directory,
bin/control is a stub, and no real cron daemon or controller is touched.
"""

import getpass
from datetime import date
import importlib.util
import json
import os
from pathlib import Path
import shutil
import shlex
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

import controller_schedules as cs  # noqa: E402

guard_spec = importlib.util.spec_from_file_location('job_cron_guard', ROOT / 'scripts/job_cron_guard.py')
guard = importlib.util.module_from_spec(guard_spec)
guard_spec.loader.exec_module(guard)

ANSIBLE_PLAYBOOK = Path(sys.executable).with_name('ansible-playbook')
PLAYBOOK = 'playbooks/maintenance/manage_controller_schedules.yml'
PROJECT = '/srv/controller'
DB = '/var/lib/script-jobs/jobs.sqlite3'
PY = '/usr/bin/python3'
CRON = {'minute': '0', 'hour': '4', 'weekday': '0'}
APPROVAL = {
    'target': 'test-device',
    'reason': 'Synthetic maintenance',
    'interruption': '2 minutes',
    'manual_steps': 'Unlock storage',
}
ADDON_JOB = {'name': 'addon-job', 'command': 'fixture-maintenance', 'cron': CRON}
DUAL_POLICY = {'modes': ['approval', 'automatic'], 'default': 'approval'}
SUMMARY_LINE = (
    '#Ansible: script-jobs-summary\n30 8 * * * /srv/controller/bin/control dns-check >> /var/log/s.log 2>&1\n'
)
FOREIGN_LINE = '# hand-written\n15 2 * * * /usr/local/bin/foreign-backup --quiet\n'
LEGACY = 'cd /root/ansible && /root/ansible/bin/control inventory-check --check >> /root/ansible/logs/inv.log 2>&1'


def render(entries):
    commands = {entry['command']: {} for entry in entries if 'command' in entry}
    commands['schedules'] = {'schedule_policy': 'disabled'}
    return cs.render(entries, PROJECT, DB, PY, (commands, {}, None))


class RenderTest(unittest.TestCase):
    def test_approval_requires_all_four_fields_and_cannot_adopt_an_execution(self):
        approval = dict(ADDON_JOB, mode='approval', approval=APPROVAL)
        for field in APPROVAL:
            with self.subTest(field=field):
                result = render([dict(approval, approval={**APPROVAL, field: ''})])
                self.assertEqual(result['present'], [])
                self.assertIn('approval requires', result['failed'][0]['reason'])
        result = render([dict(approval, legacy_command='/srv/controller/bin/control fixture-maintenance')])
        self.assertIn('never adopts', result['failed'][0]['reason'])

    def test_calendar_rule_uses_last_weekday_not_day_of_month_cron_or(self):
        result = render([dict(ADDON_JOB, cron=dict(CRON, month_week='last'))])
        (item,) = result['present']
        self.assertEqual(item['cron']['day'], '*')
        self.assertEqual(item['cron']['weekday'], '0')
        self.assertIn('--last-weekday 0', item['command_line'])
        for day in (date(2026, 2, 22), date(2026, 5, 31), date(2026, 12, 27)):
            self.assertTrue(cs.last_weekday(day, 0), day)
        for day in (date(2026, 2, 15), date(2026, 5, 24), date(2026, 12, 28)):
            self.assertFalse(cs.last_weekday(day, 0), day)
        for overrides in ({'weekday': '0,1'}, {'day': '25-31'}, {'hour': '*'}, {'special_time': 'daily'}):
            cron = dict(CRON, month_week='last', **overrides)
            self.assertTrue(render([dict(ADDON_JOB, cron=cron)])['failed'])

    def test_entry_becomes_a_script_jobs_cron_item(self):
        result = render([{'name': 'inv', 'command': 'inventory-check', 'args': ['--check'], 'cron': CRON}])
        self.assertEqual(result['failed'], [])
        (item,) = result['present']
        self.assertEqual(item['name'], 'controller:inv')
        self.assertEqual(item['script'], 'inventory-check')
        self.assertEqual(item['cron'], {'minute': '0', 'hour': '4', 'day': '*', 'month': '*', 'weekday': '0'})
        ticket = cs.policy_ticket(
            'controller.inv', 'inventory-check', ['--check'], 'automatic', cs.schedule_policy(None)
        )
        self.assertEqual(
            item['command_line'],
            f'umask 077; cd /srv/controller && CONTROLLER_SCHEDULE_POLICY={ticket} '
            '/usr/bin/python3 /srv/controller/artifacts/script-library/bin/script-jobs'
            ' --db /var/lib/script-jobs/jobs.sqlite3 run --job controller.inv'
            ' --program /srv/controller/bin/control --category general -- inventory-check --check'
            ' >> /var/lib/script-jobs/controller-schedules.log 2>&1',
        )

    def test_invalid_entries_are_rejected_individually(self):
        cases = {
            'free-job': {'job': '/srv/controller/bin/control ping', 'cron': CRON},
            'self': {'command': 'schedules', 'cron': CRON},
            'extra-vars': {'command': 'updates', 'args': ['-e', 'x=1'], 'cron': CRON},
            'extra-vars-long': {'command': 'updates', 'args': ['--extra-vars=x=1'], 'cron': CRON},
            'install-long': {'command': 'updates', 'args': ['--install=yes'], 'cron': CRON},
            'shell-arg': {'command': 'ping', 'args': ['a;b'], 'cron': CRON},
            'percent': {'command': 'ping', 'args': ['%d'], 'cron': CRON},
            'at-boot': {'command': 'ping', 'cron': {'special_time': 'reboot'}},
            'no-weekday': {'command': 'ping', 'cron': {'minute': '0', 'hour': '4'}},
            'bad-hour': {'command': 'ping', 'cron': {'minute': '0', 'hour': '24', 'weekday': '*'}},
            'unknown-key': {'command': 'ping', 'cron': CRON, 'shell': True},
            'legacy-shell': {
                'command': 'inventory-check',
                'cron': CRON,
                'legacy_command': '/usr/bin/test "$(date +\\%d)" -le 7 && /root/ansible/bin/control inventory-check',
            },
            'legacy-other-args': {'command': 'inventory-check', 'cron': CRON, 'legacy_command': LEGACY},
            'legacy-absent': {'state': 'absent', 'legacy_command': LEGACY},
        }
        entries = [dict(value, name=name) for name, value in cases.items()]
        entries.append({'name': 'fine', 'command': 'ping', 'cron': CRON})
        result = render(entries)
        reasons = {failure['job']: failure['reason'] for failure in result['failed']}
        self.assertEqual(sorted(reasons), sorted('controller:' + name for name in cases))
        self.assertEqual([item['label'] for item in result['present']], ['fine'])
        self.assertIn('legacy_command', reasons['controller:free-job'])
        self.assertIn('not schedulable', reasons['controller:self'])

    def test_exact_plain_legacy_command_is_accepted(self):
        entry = {'name': 'inv', 'command': 'inventory-check', 'args': ['--check'], 'cron': CRON}
        result = render([dict(entry, legacy_command=LEGACY)])
        self.assertEqual(result['failed'], [])
        self.assertEqual(result['present'][0]['legacy_command'], LEGACY)

    def test_same_command_twice_and_duplicate_names_are_rejected(self):
        entry = {'name': 'a', 'command': 'ping', 'cron': CRON}
        result = render(
            [entry, dict(entry, name='b'), {'name': 'c', 'state': 'absent'}, {'name': 'c', 'state': 'absent'}]
        )
        self.assertEqual(
            sorted(f['job'] for f in result['failed']), ['controller:a', 'controller:b', 'controller:c', 'controller:c']
        )


class GuardTest(unittest.TestCase):
    """The shared guard drops an adopted line together with its own old marker."""

    def test_legacy_marker_is_removed_with_its_line(self):
        text = FOREIGN_LINE + '#Ansible: inv\n0 4 * * 0 ' + LEGACY + '\n' + SUMMARY_LINE
        cleaned, count = guard.plan(text, 'controller:inv', 'inventory-check', LEGACY)
        self.assertEqual(count, 1)
        self.assertEqual(cleaned, FOREIGN_LINE + SUMMARY_LINE)

    def test_unmarked_legacy_line_keeps_surrounding_comments(self):
        text = '# keep me\n\n0 4 * * 0 ' + LEGACY + '\n'
        self.assertEqual(guard.plan(text, 'controller:inv', 'inventory-check', LEGACY), ('# keep me\n\n', 1))

    def test_other_invocations_conflict(self):
        for text in (SUMMARY_LINE, '0 1 * * * /x/bin/control dns-check\n'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                guard.plan(text, 'controller:dns', 'dns-check')
        own = '#Ansible: script-jobs:controller:dns\n0 4 * * 0 /x/bin/control dns-check\n'
        self.assertEqual(guard.plan(own, 'controller:dns', 'dns-check')[1], 0)

    def test_exact_legacy_command_cannot_remove_a_foreign_marker_or_reactivate_reboot(self):
        for prefix in ('#Ansible: Other job\n0 4 * * 0 ', '#Ansible: script-jobs:other\n0 4 * * 0 ', '@reboot '):
            with self.subTest(prefix=prefix), self.assertRaises(guard.CronError):
                guard.plan(prefix + LEGACY + '\n', 'controller:inv', 'inventory-check', LEGACY)


class SharedImplementationTest(unittest.TestCase):
    def test_playbook_writes_cron_only_through_script_jobs_tasks(self):
        text = (ROOT / PLAYBOOK).read_text()
        self.assertNotIn('ansible.builtin.cron', text)
        plays = yaml.safe_load(text)
        tasks = [t for t in plays[0]['tasks'] if 'ansible.builtin.include_role' in t]
        self.assertEqual(
            [t['ansible.builtin.include_role'] for t in tasks],
            [{'name': 'script_jobs', 'tasks_from': name} for name in ('cron_apply', 'cron_guard', 'cron_apply')],
        )


FAKE_CRONTAB = r'''#!/usr/bin/env python3
import os, sys
from pathlib import Path
args = sys.argv[1:]
user = os.environ.get('FAKE_CRON_USER', 'root')
if args[:1] == ['-u']:
    user, args = args[1], args[2:]
store = Path(os.environ['FAKE_CRON_DIR']) / user
if args == ['-l']:
    if not store.exists():
        print('no crontab for ' + user, file=sys.stderr)
        sys.exit(1)
    sys.stdout.write(store.read_text())
elif len(args) == 1:
    with open(os.environ['FAKE_CRON_WRITES'], 'a') as log:
        log.write('write attempted\n')
    text = sys.stdin.read() if args[0] == '-' else Path(args[0]).read_text()
    marker = os.environ.get('FAKE_CRON_FAIL_MARKER')
    if marker and '#Ansible: ' + marker + '\n' in text:
        sys.exit(42)
    if os.environ.get('FAKE_CRON_KEEP') and os.environ['FAKE_CRON_KEEP'] not in text:
        sys.exit(43)
    store.write_text(text)
else:
    sys.exit(2)
'''

FAKE_CONTROL = '''#!/usr/bin/env bash
set -euo pipefail
printf '%s\\n' "$*" >> "$(dirname "$0")/../calls.log"
sleep "${FAKE_CONTROL_SLEEP:-0}"
'''


@unittest.skipUnless(ANSIBLE_PLAYBOOK.exists(), 'ansible-playbook required')
class PlaybookTest(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.tmp = Path(workspace.name)
        self.project = self.tmp / 'project'
        for relative in (
            PLAYBOOK,
            'scripts/controller_schedules.py',
            'scripts/job_cron_guard.py',
            'scripts/control_runtime.py',
            'scripts/controller_i18n.py',
            'scripts/controller_local_settings.py',
            'lib/ansible_plugins/vars/controller_local_settings.py',
            'bin/control.d/schedules.json',
            'bin/control.d/schedules.sh',
            'lib/control/helpers.sh',
            'lib/controller_environment.sh',
        ):
            (self.project / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / relative, self.project / relative)
        shutil.copytree(
            ROOT / 'artifacts/script-library',
            self.project / 'artifacts/script-library',
            ignore=shutil.ignore_patterns('__pycache__'),
        )
        shutil.copytree(ROOT / 'lib/i18n', self.project / 'lib/i18n')
        control = self.project / 'bin/control'
        control.write_text(FAKE_CONTROL)
        control.chmod(0o700)
        self.settings = self.project / 'group_vars/all/settings.yml'
        self.settings.parent.mkdir(parents=True)
        self.settings.write_text('features: {schedules: true}\n')
        base_commands = ('inventory-check', 'syntax', 'dns-check', 'device-reboot')
        for command in base_commands:
            self.write_command(command, 'approval' if command == 'device-reboot' else None)
        self.write_command('fixture-maintenance', 'approval')
        (self.project / '.controller-install.json').write_text(
            json.dumps(
                {
                    'owners': {
                        **{f'bin/control.d/{name}.json': 'Allgm' for name in base_commands},
                        'bin/control.d/fixture-maintenance.json': 'Fixture',
                    },
                }
            )
        )
        self.fakebin = self.tmp / 'fakebin'
        self.fakebin.mkdir()
        python = self.fakebin / 'python3'
        python.write_text('#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' "$@"\n')
        python.chmod(0o700)
        (self.fakebin / 'crontab').write_text(FAKE_CRONTAB)
        (self.fakebin / 'crontab').chmod(0o700)
        self.crondir = self.tmp / 'cron'
        self.crondir.mkdir()
        self.db = self.tmp / 'state/jobs.sqlite3'
        self.user = getpass.getuser()
        self.env = {
            'PATH': os.pathsep.join((str(self.fakebin), str(ANSIBLE_PLAYBOOK.parent), '/usr/bin', '/bin')),
            'HOME': str(self.tmp),
            'ANSIBLE_HOME': str(self.tmp / '.ansible'),
            'ANSIBLE_LOCAL_TEMP': str(self.tmp / '.ansible/tmp'),
            'ANSIBLE_ROLES_PATH': str(ROOT / 'roles'),
            'ANSIBLE_NOCOLOR': '1',
            'ANSIBLE_PYTHON_INTERPRETER': sys.executable,
            'PYTHONDONTWRITEBYTECODE': '1',
            'FAKE_CRON_DIR': str(self.crondir),
            'FAKE_CRON_USER': self.user,
            'FAKE_CRON_WRITES': str(self.tmp / 'cron-writes.log'),
        }

    def write_command(self, command, policy=None, aliases=()):
        entry = {
            'name': command,
            'handler': 'bin/control.d/fixture-handler.sh',
            'aliases': list(aliases),
        }
        if policy:
            entry['schedule_policy'] = policy
        directory = self.project / 'bin/control.d'
        (directory / f'{command}.json').write_text(json.dumps({'schema': 1, 'commands': [entry]}))
        (directory / 'fixture-handler.sh').write_text('printf "handler started\\n"\n')

    @property
    def crontab(self):
        path = self.crondir / self.user
        return path.read_text() if path.exists() else ''

    @crontab.setter
    def crontab(self, text):
        (self.crondir / self.user).write_text(text)

    def run_playbook(self, entries, *, features=True, check=False, fail_marker=None, keep=None, scope=None):
        extra = self.tmp / 'vars.json'
        extra.write_text(
            json.dumps(
                {
                    'features': {'schedules': features},
                    'controller_schedules': [dict(e, user=self.user) for e in entries],
                    'controller_schedules_database': str(self.db),
                }
            )
        )
        command = [str(ANSIBLE_PLAYBOOK), '-i', 'localhost,', '-e', f'@{extra}', str(self.project / PLAYBOOK)]
        if check:
            command.append('--check')
        env = dict(self.env)
        if scope:
            env['CONTROLLER_SCHEDULES_SCOPE'] = scope
        if fail_marker:
            env['FAKE_CRON_FAIL_MARKER'] = fail_marker
        if keep:
            env['FAKE_CRON_KEEP'] = keep
        result = subprocess.run(command, cwd=self.tmp, env=env, capture_output=True, text=True, timeout=240)
        return result, result.stdout + result.stderr

    def managed_job(self, name):
        lines = self.crontab.splitlines()
        index = lines.index('#Ansible: script-jobs:controller:' + name)
        return lines[index + 1].split(None, 5)[5]

    def entries(self):
        return [
            {'name': 'inv', 'command': 'inventory-check', 'args': ['--check'], 'cron': CRON, 'legacy_command': LEGACY},
            {'name': 'syntax', 'command': 'syntax', 'cron': {'special_time': 'daily'}},
            {'name': 'dns', 'command': 'dns-check', 'cron': CRON},
        ]

    def test_adopts_exact_legacy_isolates_conflicts_and_keeps_foreign_lines(self):
        self.crontab = FOREIGN_LINE + SUMMARY_LINE + '#Ansible: inv\n0 4 * * 0 ' + LEGACY + '\n'
        before = self.crontab
        result, output = self.run_playbook(self.entries(), check=True)
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn('A10 · Cron controller:dns: Cron conflict', output)
        self.assertFalse(self.db.exists(), output)
        self.assertFalse((self.tmp / 'cron-writes.log').exists(), output)
        self.assertEqual(self.crontab, before, output)

        result, output = self.run_playbook(self.entries())
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn('A10 · Cron controller:dns: Cron conflict', output)
        crontab = self.crontab
        self.assertIn(FOREIGN_LINE, crontab)
        self.assertIn(SUMMARY_LINE, crontab)
        self.assertNotIn('#Ansible: inv\n', crontab)
        self.assertNotIn(LEGACY, crontab)
        self.assertIn('#Ansible: script-jobs:controller:inv\n0 4 * * 0 ', crontab)
        self.assertIn('#Ansible: script-jobs:controller:syntax\n@daily ', crontab)
        self.assertNotIn('script-jobs:controller:dns', crontab)

        result, output = self.run_playbook(self.entries()[:2])
        self.assertEqual(result.returncode, 0, output)
        self.assertRegex(output, r'localhost\s+: ok=\d+\s+changed=0 ')
        self.assertEqual(self.crontab, crontab)

    def test_write_failure_keeps_the_legacy_job_and_other_entries_continue(self):
        self.crontab = FOREIGN_LINE + '#Ansible: inv\n0 4 * * 0 ' + LEGACY + '\n'
        result, output = self.run_playbook(self.entries()[:2], fail_marker='script-jobs:controller:inv')
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn('A10 · Cron controller:inv: Could not write', output)
        crontab = self.crontab
        self.assertIn('#Ansible: inv\n0 4 * * 0 ' + LEGACY + '\n', crontab)
        self.assertNotIn('script-jobs:controller:inv', crontab)
        self.assertIn('#Ansible: script-jobs:controller:syntax\n@daily ', crontab)
        self.assertIn(FOREIGN_LINE, crontab)

    def test_failed_legacy_removal_restores_a_preexisting_managed_job(self):
        previous = (
            '#Ansible: script-jobs:controller:inv\n5 5 * * 0 /srv/controller/bin/control inventory-check --check\n'
        )
        original = FOREIGN_LINE + previous + '#Ansible: inv\n0 4 * * 0 ' + LEGACY + '\n'
        self.crontab = original
        result, output = self.run_playbook(self.entries()[:1], keep=LEGACY)
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn('previous crontab restored', output)
        self.assertEqual(self.crontab, original)

    def write_local(self, entries):
        local = self.project / '.local/controller-settings.yml'
        local.parent.mkdir(mode=0o700, exist_ok=True)
        local.write_text(json.dumps({'schema': 1, 'controller_schedules': [dict(e, user=self.user) for e in entries]}))
        local.chmod(0o600)

    def test_local_only_plans_named_local_schedules_and_reports_inventory_entries(self):
        legacy = {'name': 'old-free', 'job': '/srv/controller/bin/control dns-check'}
        self.write_local([{'name': 'nightly-syntax', 'command': 'syntax', 'cron': CRON}])
        self.crontab = FOREIGN_LINE + '#Ansible: inv\n0 4 * * 0 ' + LEGACY + '\n'
        before = self.crontab
        result, output = self.run_playbook([legacy, self.entries()[0]], scope='local', check=True)
        self.assertEqual(result.returncode, 0, output)
        self.assertEqual(self.crontab, before, output)
        result, output = self.run_playbook([legacy, self.entries()[0]], scope='local')
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('Local-only run: 2 controller_schedules entries were not planned', output)
        self.assertIn('controller:old-free, controller:inv', output)
        self.assertNotIn('Free shell', output)
        crontab = self.crontab
        self.assertIn('#Ansible: script-jobs:controller:nightly-syntax\n0 4 * * 0 ', crontab)
        self.assertIn('#Ansible: inv\n0 4 * * 0 ' + LEGACY + '\n', crontab)
        self.assertIn(FOREIGN_LINE, crontab)
        self.assertNotIn('script-jobs:controller:inv', crontab)

        # The normal run plans both lists and keeps reporting the free job line.
        result, output = self.run_playbook([legacy, self.entries()[0]])
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn('A10 · Cron controller:old-free: Free shell', output)
        self.assertIn('#Ansible: script-jobs:controller:inv\n', self.crontab)
        self.assertIn('#Ansible: script-jobs:controller:nightly-syntax\n', self.crontab)

    def test_local_schedule_name_shared_with_the_inventory_is_refused(self):
        self.write_local([dict(self.entries()[1], name='inv')])
        result, output = self.run_playbook([self.entries()[0]], scope='local')
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn('A10 · Cron controller:inv: Schedule name is also defined', output)
        self.assertNotIn('script-jobs:controller', self.crontab)

    def test_rename_and_removal_use_the_shared_task(self):
        result, output = self.run_playbook([self.entries()[1]])
        self.assertEqual(result.returncode, 0, output)
        renamed = [{'name': 'syntax', 'state': 'absent'}, dict(self.entries()[1], name='syntax-daily')]
        result, output = self.run_playbook(renamed)
        self.assertEqual(result.returncode, 0, output)
        self.assertNotIn('script-jobs:controller:syntax\n', self.crontab)
        self.assertIn('#Ansible: script-jobs:controller:syntax-daily\n', self.crontab)
        result, output = self.run_playbook([{'name': 'syntax-daily', 'state': 'absent'}])
        self.assertEqual(result.returncode, 0, output)
        self.assertNotIn('script-jobs:controller', self.crontab)

    def test_written_job_runs_once_through_the_job_lock(self):
        entry = {'name': 'syntax', 'command': 'syntax', 'args': ['--check'], 'cron': CRON}
        result, output = self.run_playbook([entry])
        self.assertEqual(result.returncode, 0, output)
        job = self.managed_job('syntax')
        env = dict(self.env, FAKE_CONTROL_SLEEP='2')
        first = subprocess.Popen(['/bin/sh', '-c', job], env=env)
        time.sleep(0.8)
        second = subprocess.run(['/bin/sh', '-c', job], env=env, timeout=30, check=False)
        self.assertEqual(first.wait(timeout=30), 0)
        self.assertEqual(second.returncode, 75)
        self.assertEqual((self.project / 'calls.log').read_text(), 'syntax --check\n')
        rows = sqlite3.connect(self.db).execute('SELECT job, status FROM runs').fetchall()
        self.assertEqual(rows, [('controller.syntax', 'success')])

    def test_disabled_feature_and_rejected_entries_change_nothing(self):
        self.crontab = FOREIGN_LINE
        result, output = self.run_playbook([self.entries()[1]], features=False)
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('features.schedules', output)
        self.assertEqual(self.crontab, FOREIGN_LINE)
        self.assertFalse(self.db.exists())
        self.assertFalse((self.tmp / 'cron-writes.log').exists())
        result, output = self.run_playbook(
            [{'name': 'ap', 'command': 'device-reboot', 'cron': CRON, 'mode': 'automatic'}]
        )
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn('A10 · Cron controller:ap: Scheduling policy does not permit', output)
        self.assertEqual(self.crontab, FOREIGN_LINE)

    def test_addon_policy_is_checked_when_scheduling_and_before_running(self):
        runtime = [sys.executable, str(self.project / 'scripts/control_runtime.py'), ADDON_JOB['command']]
        env = dict(self.env, HM_JOB_NAME='controller.addon-job', HM_JOB_MANAGED='1')
        for policy in (None, 'approval'):
            self.write_command(ADDON_JOB['command'], policy)
            result, output = self.run_playbook([dict(ADDON_JOB, mode='automatic')], check=True)
            self.assertNotEqual(result.returncode, 0, output)
            run = subprocess.run(runtime, env=env, capture_output=True, text=True)
            self.assertNotEqual(run.returncode, 0, run.stderr)
            self.assertNotIn('handler started', run.stdout)
        self.write_command(ADDON_JOB['command'], 'automatic')
        result, output = self.run_playbook([ADDON_JOB])
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('bin/control --category general -- fixture-maintenance', self.managed_job('addon-job'))
        run = subprocess.run(runtime, env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('handler started', run.stdout)

    def test_runner_accepts_the_schedule_switch_from_the_private_supplement(self):
        self.write_command(ADDON_JOB['command'], 'automatic')
        result, output = self.run_playbook([ADDON_JOB])
        self.assertEqual(result.returncode, 0, output)
        runtime = [sys.executable, str(self.project / 'scripts/control_runtime.py'), ADDON_JOB['command']]
        env = dict(self.env, HM_JOB_NAME='controller.addon-job', HM_JOB_MANAGED='1')
        self.settings.write_text('features: {}\n')
        run = subprocess.run(runtime, env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertNotIn('handler started', run.stdout)
        self.write_local([])
        local = self.project / '.local/controller-settings.yml'
        local.write_text(json.dumps({'schema': 1, 'features': {'schedules': True}}))
        run = subprocess.run(runtime, env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('handler started', run.stdout)
        self.settings.write_text('features: {schedules: false}\n')
        run = subprocess.run(runtime, env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIn('features.schedules', run.stderr)
        self.assertNotIn('handler started', run.stdout)

    def test_calendar_cron_calls_only_the_stub_with_explicit_mode_and_current_policy(self):
        control = self.project / 'bin/control'
        shutil.copy2(ROOT / 'bin/control', control)
        clock = self.tmp / 'sitecustomize.py'
        clock.write_text(
            'import datetime, os\n'
            'class Clock(datetime.datetime):\n'
            ' @classmethod\n'
            ' def now(cls, tz=None):\n'
            '  return cls.combine(datetime.date.fromisoformat(os.environ["FIXTURE_DAY"]), datetime.time(4), '
            'tzinfo=tz or datetime.UTC)\n'
            'datetime.datetime = Clock\n'
        )
        command = 'fixture-maintenance'
        aliases = [{'name': 'fixture-restart', 'args': []}]
        self.write_command(command, DUAL_POLICY, aliases)
        calls = self.project / 'calls.log'
        handler = self.project / 'bin/control.d/fixture-handler.sh'
        handler.write_text('test "$CONTROL_SCHEDULE_AUTOMATIC" = 1\nprintf "%s\\n" "$*" >> calls.log\n')
        entry = dict(ADDON_JOB, cron=dict(CRON, month_week='last'), args=['--restart-fixture'])

        def execute(day):
            return subprocess.run(
                ['/bin/sh', '-c', self.managed_job('addon-job')],
                env=dict(self.env, PYTHONPATH=str(self.tmp), FIXTURE_DAY=day),
                check=False,
                timeout=30,
            ).returncode

        for selected in (command, 'fixture-restart'):
            with self.subTest(selected=selected):
                result, output = self.run_playbook([dict(entry, command=selected, mode='automatic')])
                self.assertEqual(result.returncode, 0, output)
                self.assertEqual(execute('2026-12-20'), 0)
                self.assertFalse(calls.exists())
                self.assertEqual(execute('2026-12-27'), 0)
                self.assertEqual(calls.read_text().splitlines(), ['--restart-fixture'])
                if selected != command:
                    self.write_command(command, DUAL_POLICY, [{'name': selected, 'args': ['--extra-vars=x=1']}])
                    self.assertNotEqual(execute('2026-12-27'), 0)
                    self.assertEqual(calls.read_text().splitlines(), ['--restart-fixture'])
                self.write_command(command, 'automatic', aliases)
                handler.write_text('printf "unexpected" >> calls.log\n')
                self.assertNotEqual(execute('2026-12-27'), 0)
                self.assertEqual(calls.read_text().splitlines(), ['--restart-fixture'])
                self.write_command(command, DUAL_POLICY, aliases)
                handler.write_text('test "$CONTROL_SCHEDULE_AUTOMATIC" = 1\nprintf "%s\\n" "$*" >> calls.log\n')
                calls.unlink()
                result, output = self.run_playbook([dict(entry, command=selected)])
                self.assertEqual(result.returncode, 0, output)
                self.assertEqual(execute('2026-12-20'), 0)
                self.assertEqual(execute('2026-12-27'), 0)
                self.assertFalse(calls.exists())
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM runs WHERE status='warning'").fetchone()[0], 2)

    def test_aliases_cannot_schedule_twice_or_smuggle_forbidden_arguments(self):
        aliases = [
            {'name': 'fixture-restart', 'args': []},
            {'name': 'fixture-extra', 'args': ['-eignore=1']},
        ]
        self.write_command(ADDON_JOB['command'], DUAL_POLICY, aliases)
        auto = dict(ADDON_JOB, mode='automatic')
        duplicate = dict(auto, command='fixture-restart', name='duplicate')
        unsafe = dict(auto, command='fixture-extra', name='unsafe', mode='approval')
        result, output = self.run_playbook([auto, duplicate, unsafe], check=True)
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn('Same command is also scheduled', output)
        self.assertIn('Inventory overrides', output)
        self.assertFalse((self.tmp / 'cron-writes.log').exists())
        self.crontab = FOREIGN_LINE + '0 4 * * 0 /root/ansible/bin/control fixture-restart\n'
        result, output = self.run_playbook([auto], check=True)
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn('Cron conflict', output)

    def test_approval_reminds_only_and_leaves_existing_cron_untouched(self):
        legacy = '#Ansible: foreign\n0 4 * * 0 /srv/controller/bin/control fixture-maintenance\n'
        self.crontab = FOREIGN_LINE + legacy
        entry = dict(ADDON_JOB, mode='approval', approval=APPROVAL)
        result, output = self.run_playbook([entry], check=True)
        self.assertEqual(result.returncode, 0, output)
        self.assertFalse(self.db.parent.exists())
        self.assertFalse((self.tmp / 'cron-writes.log').exists())
        result, output = self.run_playbook([entry])
        self.assertEqual(result.returncode, 0, output)
        self.assertTrue(self.crontab.startswith(FOREIGN_LINE + legacy))
        job = self.managed_job('addon-job')
        self.assertNotIn('bin/control ', job)
        self.assertNotIn('fixture-maintenance', job)
        self.assertNotIn(APPROVAL['target'], job)
        run = subprocess.run(['/bin/sh', '-c', job], env=self.env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.settings.write_text('features: {schedules: false}\n')
        run = subprocess.run(['/bin/sh', '-c', job], env=self.env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        with sqlite3.connect(self.db) as db:
            [(status, summary)] = db.execute("SELECT status,summary FROM runs WHERE job='controller.addon-job'")
        self.assertEqual(status, 'warning')
        self.assertIn('nichts ausgeführt', summary)
        for value in APPROVAL.values():
            self.assertIn(value, summary)


if __name__ == '__main__':
    unittest.main()
