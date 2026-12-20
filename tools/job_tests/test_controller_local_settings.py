"""Private additive controller settings (.local/controller-settings.yml).

Synthetic data only. Covers validation, conflicts, value leaks, CLI feature
gates, Ansible playbooks (including an add-on playbook path), controller
backup/restore, schedules, update check, feature audit and update preservation.
"""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'update_check'), str(ROOT / 'tools')]

import controller_local_settings as cls  # noqa: E402
import controller_schedules as cs  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tcb = load('_local_settings_backup_fixture', ROOT / 'tools/job_tests/test_controller_backup.py')
cb = tcb.cb
ANSIBLE_PLAYBOOK = Path(sys.executable).with_name('ansible-playbook')
ANSIBLE_INVENTORY = Path(sys.executable).with_name('ansible-inventory')
MARKER = 'SYNTHETIC-PRIVATE-MARKER-4c1d'
SOURCE = f'//nas.example.invalid/{MARKER}'
USE_CASE = f"""\
schema: 1
features:
  backup: true
  schedules: true
settings:
  backup_root: /mnt/backup
  backup_target_source: '{SOURCE}'
  backup_target_fstype: cifs
  backup_smb_group_access: true
  backup_retention:
    bond-monitor: {{days: 14, weeks: 4, months: 6}}
  controller_backup_target: /mnt/controller-backup
  controller_backup_target_source: '{SOURCE}'
  controller_backup_target_fstype: cifs
  controller_backup_smb_group_access: true
  controller_backup_retention: {{days: 7, weeks: 4, months: 3}}
hosts:
  bond01:
    host_backup_paths:
      bond-monitor: [/etc/bond-{MARKER}]
controller_schedules:
  - name: linux-backup
    command: backup
    args: [--limit, all_linux_systems]
    cron: {{minute: '0', hour: '23', weekday: '*'}}
  - name: controller-backup
    command: controller-backup
    args: [--rotate]
    cron: {{minute: '0', hour: '3', weekday: '*'}}
"""


def write(path, text, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)
    return path


class Project(unittest.TestCase):
    """A synthetic controller project with settings.yml and an optional supplement."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / 'controller'
        write(self.root / 'group_vars/all/settings.yml', 'controller_lang: de\nfeatures: {docker: true}\n')
        (self.root / '.local').mkdir(mode=0o700)
        cls._CACHE.clear()

    def local(self, text=USE_CASE, mode=0o600):
        return write(self.root / cls.RELATIVE, text, mode)

    def assert_rejected(self, text, *, mode=0o600, contains=None):
        self.local(text, mode)
        with self.assertRaises(cls.LocalSettingsError) as caught:
            cls.load(self.root)
        message = str(caught.exception)
        self.assertNotIn(MARKER, message)
        self.assertTrue(message.startswith(cls.RELATIVE))
        if contains:
            self.assertIn(contains, message)
        return message


class Validation(Project):
    def test_missing_file_keeps_previous_behaviour(self):
        self.assertIsNone(cls.load(self.root))
        values, local = cls.effective_globals(self.root)
        self.assertIsNone(local)
        self.assertEqual(values['features'], {'docker': True})
        shutil.rmtree(self.root / '.local')
        self.assertIsNone(cls.load(self.root))
        # Ansible may create .local for its home with a group-writable umask; without the
        # supplement nothing is checked or refused.
        (self.root / '.local/ansible').mkdir(parents=True)
        (self.root / '.local').chmod(0o2770)
        self.assertIsNone(cls.load(self.root))
        self.assertEqual(cls.effective_globals(self.root)[0]['features'], {'docker': True})

    def test_use_case_is_accepted_and_merged_additively(self):
        self.local()
        values, local = cls.effective_globals(self.root)
        self.assertEqual(values['features'], {'docker': True, 'backup': True, 'schedules': True})
        self.assertEqual(values['backup_target_source'], SOURCE)
        self.assertEqual(local['hosts'], {'bond01': {'host_backup_paths': {'bond-monitor': [f'/etc/bond-{MARKER}']}}})
        self.assertEqual(
            [entry['name'] for entry in local['controller_schedules']], ['linux-backup', 'controller-backup']
        )

    def test_invalid_documents_are_refused_without_values_or_excerpts(self):
        cases = {
            'vault tag': f'schema: 1\nsettings:\n  backup_root: !vault |\n    {MARKER}\n',
            'unsafe tag': f'schema: 1\nsettings:\n  backup_target_source: !unsafe "{MARKER}"\n',
            'alias': f'schema: 1\nsettings:\n  backup_root: &a /{MARKER}\n  controller_backup_target: *a\n',
            'duplicate': f'schema: 1\nsettings:\n  backup_root: /a\n  backup_root: /{MARKER}\n',
            'syntax': f'schema: 1\nsettings:\n  backup_target_source: "{MARKER}\n',
            'schema': f'schema: 2\nsettings: {{backup_root: /{MARKER}}}\n',
            'section': f'schema: 1\nextra_vars: {{x: {MARKER}}}\n',
            'unknown setting': f'schema: 1\nsettings: {{ansible_password: {MARKER}}}\n',
            'free shell': f'schema: 1\nsettings: {{backup_root: "{{{{ lookup(\'pipe\', \'{MARKER}\') }}}}"}}\n',
            'relative path': f'schema: 1\nsettings: {{backup_root: {MARKER}}}\n',
            'multi-line': f'schema: 1\nsettings: {{backup_target_source: "a\\n{MARKER}"}}\n',
            'string flag': f'schema: 1\nfeatures: {{backup: "{MARKER}"}}\n',
            'policy': f'schema: 1\nsettings: {{controller_backup_retention: {{days: "{MARKER}"}}}}\n',
            'list shape': f'schema: 1\nsettings: {{host_backup_kinds: [cron, cron, {MARKER}]}}\n',
            'schedule name': f'schema: 1\ncontroller_schedules: [{{name: "{MARKER} x"}}]\n',
            'schedule twice': 'schema: 1\ncontroller_schedules: [{name: a}, {name: a}]\n',
            'timestamp': f'schema: 1\nsettings: {{backup_target_source: 2026-12-19}}\n# {MARKER}\n',
            'vault file': f'$ANSIBLE_VAULT;1.1;AES256\n{MARKER}\n',
        }
        for name, text in cases.items():
            with self.subTest(name):
                self.assert_rejected(text)

    def test_file_must_be_private_regular_and_not_linked(self):
        self.assert_rejected(USE_CASE, mode=0o640, contains='privat')
        self.assert_rejected(USE_CASE, mode=0o604, contains='privat')
        target = write(self.tmp / 'elsewhere.yml', USE_CASE)
        (self.root / cls.RELATIVE).unlink()
        (self.root / cls.RELATIVE).symlink_to(target)
        with self.assertRaises(cls.LocalSettingsError):
            cls.load(self.root)
        (self.root / cls.RELATIVE).unlink()
        os.link(target, self.root / cls.RELATIVE)
        with self.assertRaises(cls.LocalSettingsError):
            cls.load(self.root)
        (self.root / cls.RELATIVE).unlink()
        shutil.rmtree(self.root / '.local')
        (self.tmp / 'shared').mkdir(mode=0o700)
        write(self.tmp / 'shared/controller-settings.yml', USE_CASE)
        (self.root / '.local').symlink_to(self.tmp / 'shared', target_is_directory=True)
        with self.assertRaises(cls.LocalSettingsError):
            cls.load(self.root)
        (self.root / '.local').unlink()
        (self.root / '.local').mkdir(mode=0o700)
        (self.root / '.local').chmod(0o777)
        self.local()
        with self.assertRaises(cls.LocalSettingsError):
            cls.load(self.root)

    def test_size_limit(self):
        self.assert_rejected('schema: 1\n# ' + 'x' * cls.LIMIT + '\n', contains='64 KiB')


class Conflicts(Project):
    def contributions(self, base, text):
        self.local(text)
        return cls.contributions(base, cls.load(self.root))

    def test_existing_feature_or_setting_is_never_replaced(self):
        with self.assertRaises(cls.LocalSettingsError) as caught:
            self.contributions({'features': {'backup': False}}, 'schema: 1\nfeatures: {backup: true}\n')
        self.assertEqual(caught.exception.key, 'features.backup')
        with self.assertRaises(cls.LocalSettingsError) as caught:
            self.contributions({'features': '{{ x }}'}, 'schema: 1\nfeatures: {backup: true}\n')
        self.assertEqual(caught.exception.key, 'features')
        with self.assertRaises(cls.LocalSettingsError) as caught:
            self.contributions({'backup_root': '/inventory'}, 'schema: 1\nsettings: {backup_root: /local}\n')
        self.assertEqual(caught.exception.key, 'backup_root')
        with self.assertRaises(cls.LocalSettingsError):
            self.contributions({'host_backup_kinds': ['cron']}, 'schema: 1\nsettings: {host_backup_kinds: [fstab]}\n')
        with self.assertRaises(cls.LocalSettingsError) as caught:
            self.contributions(
                {'host_backup_paths': {'cron': None}}, 'schema: 1\nsettings: {host_backup_paths: {cron: [/etc]}}\n'
            )
        self.assertEqual(caught.exception.key, 'host_backup_paths.cron')
        with self.assertRaises(cls.LocalSettingsError):
            self.contributions(
                {'controller_backup_retention': {'days': 1, 'weeks': 0, 'months': 0}},
                'schema: 1\nsettings: {controller_backup_retention: {days: 2, weeks: 0, months: 0}}\n',
            )

    def test_missing_keys_of_listed_mappings_are_added(self):
        result = self.contributions(
            {'features': {'docker': True}, 'host_backup_paths': {'cron': None}},
            'schema: 1\nfeatures: {backup: true}\nsettings: {host_backup_paths: {bond-monitor: [/etc/bond]}}\n',
        )
        self.assertEqual(result['features'], {'docker': True, 'backup': True})
        self.assertEqual(result['host_backup_paths'], {'cron': None, 'bond-monitor': ['/etc/bond']})

    def test_group_vars_files_and_schedule_names_are_checked(self):
        write(self.root / 'group_vars/all/backup.yml', 'backup_root: /inventory\n')
        self.local()
        with self.assertRaises(cls.LocalSettingsError) as caught:
            cls.effective_globals(self.root)
        self.assertEqual(caught.exception.key, 'backup_root')
        (self.root / 'group_vars/all/backup.yml').unlink()
        write(self.root / 'group_vars/all/schedules.yml', 'controller_schedules: [{name: linux-backup}]\n')
        report = io.StringIO()
        with contextlib.redirect_stdout(report), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cls.main(['--root', str(self.root), 'check']), 2)
        self.assertEqual(json.loads(report.getvalue())['schedule_conflicts'], ['linux-backup'])
        (self.root / 'group_vars/all/schedules.yml').unlink()
        # Existing group and host maps receive missing entries; scalars and overlaps are refused.
        write(self.root / 'group_vars/linux/f.yml', 'features: {docker: false, ssh: true}\n')
        write(self.root / 'host_vars/bond01.yml', 'host_backup_paths: {cron: null}\n')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cls.main(['--root', str(self.root), 'check']), 0)
        write(self.root / 'host_vars/bond01.yml', 'host_backup_paths: {bond-monitor: [/x]}\n')
        errors = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
            self.assertEqual(cls.main(['--root', str(self.root), 'check']), 2)
        self.assertIn('host_backup_paths.bond-monitor', errors.getvalue())
        write(self.root / 'host_vars/bond01.yml', 'backup_root: /elsewhere\n')
        errors = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
            self.assertEqual(cls.main(['--root', str(self.root), 'check']), 2)
        self.assertIn('backup_root', errors.getvalue())
        self.assertNotIn(MARKER, errors.getvalue())


class CliFeatureGate(Project):
    def setUp(self):
        super().setUp()
        import control_runtime

        self.runtime = control_runtime
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(control_runtime, 'ROOT', self.root))
        control_runtime.inventory_globals.cache_clear()
        self.addCleanup(control_runtime.inventory_globals.cache_clear)
        write(self.root / 'bin/handler.sh', '', 0o700)

    def state(self, feature, **extra):
        self.runtime.inventory_globals.cache_clear()
        return self.runtime.command_state({'handler': 'bin/handler.sh', 'feature': feature, **extra})

    def test_group_writable_local_directory_without_supplement_changes_nothing(self):
        (self.root / '.local').chmod(0o2770)
        self.assertEqual(self.state('docker')[0], 'ready')
        self.assertEqual(self.state('backup')[0], 'skip')
        self.local()
        status, reason = self.state('docker')
        self.assertEqual(status, 'error')
        self.assertIn('.local', reason)

    def test_supplement_enables_missing_switches_only(self):
        self.assertEqual(self.state('backup')[0], 'skip')
        self.local()
        self.assertEqual(self.state('backup')[0], 'ready')
        self.assertEqual(self.state('docker')[0], 'ready')
        self.assertEqual(self.state('unknown')[0], 'skip')
        write(self.root / 'group_vars/all/settings.yml', 'features: {docker: true, backup: false}\n')
        status, reason = self.state('docker')
        self.assertEqual(status, 'error')
        self.assertIn('features.backup', reason)
        self.assertNotIn(MARKER, reason)

    def test_other_settings_files_keep_their_previous_behaviour(self):
        write(self.root / 'config/other.yml', 'features: {}\n')
        self.local()
        status, _ = self.state('backup', settings='config/other.yml')
        self.assertEqual(status, 'skip')


def controller_env(tmp):
    return {
        'PATH': os.pathsep.join((str(ANSIBLE_PLAYBOOK.parent), '/usr/bin', '/bin', '/usr/sbin', '/sbin')),
        'HOME': str(tmp),
        'LANG': 'C.UTF-8',
        'ANSIBLE_NOCOLOR': '1',
        'ANSIBLE_PYTHON_INTERPRETER': sys.executable,
        'TMPDIR': str(tmp),
        'PYTHONDONTWRITEBYTECODE': '1',
    }


def plain(value):
    if isinstance(value, dict):
        if set(value) == {'__ansible_unsafe'}:
            return value['__ansible_unsafe']
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [plain(item) for item in value]
    return value


INVENTORY = {
    'all': {
        'vars': {'ansible_connection': 'local', 'inventory_note': 'inventory-all'},
        'children': {
            'all_linux_systems': {
                'vars': {'group_note': 'inventory-group'},
                'children': {
                    'web': {'hosts': {'h1': {'host_note': 'inventory-host'}, 'h2': {}}},
                    'db': {'hosts': {'h3': {}}},
                },
            },
            'routers': {'hosts': {'r1': {}}},
        },
    }
}


@unittest.skipUnless(ANSIBLE_PLAYBOOK.exists(), 'ansible-playbook required')
class AnsiblePlugin(Project):
    """The vars plugin compared with ansible.builtin.host_group_vars."""

    def setUp(self):
        super().setUp()
        for relative in (
            'lib/controller_environment.sh',
            'lib/ansible_plugins/vars/controller_local_settings.py',
            'scripts/controller_local_settings.py',
        ):
            (self.root / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / relative, self.root / relative)
        (self.root / 'inventory').mkdir()
        (self.root / 'inventory/group_vars').symlink_to('../group_vars', target_is_directory=True)
        (self.root / 'inventory/host_vars').symlink_to('../host_vars', target_is_directory=True)
        write(self.root / 'inventory/10_static.yml', json.dumps(INVENTORY))
        # Several existing levels define features and maps that must survive unchanged.
        write(self.root / 'group_vars/all/settings.yml', 'controller_lang: de\nfeatures: {docker: true}\n')
        write(self.root / 'group_vars/all/more.yml', 'shared_list: [a, b]\nshared_map: {x: 1}\n')
        write(self.root / 'group_vars/all_linux_systems.yml', 'features: {docker: false, ssh: true}\nlinux_only: 1\n')
        write(self.root / 'group_vars/web/a.yml', 'features: {web: true}\nhost_backup_paths: {web: [/srv/web]}\n')
        write(self.root / 'group_vars/web/b.yml', 'web_port: 8080\n')
        write(self.root / 'group_vars/db.yaml', 'db_engine: pg\n')
        write(self.root / 'host_vars/h1.yml', 'features: {docker: true, web: false}\nhost_only: yes\n')
        write(self.root / 'host_vars/h3/main.yml', 'host_backup_paths: {db: [/srv/db]}\n')
        write(self.root / 'host_vars/r1.json', json.dumps({'router_mode': 'edge'}))
        write(
            self.root / 'ansible.cfg',
            f'[defaults]\ninventory = inventory\nhome = {self.tmp}/ansible-home\nlocal_tmp = {self.tmp}/ansible-tmp\n',
        )
        self.playbook = write(
            self.root / 'addons/Fixture/playbooks/show.yml',
            '- hosts: all_linux_systems\n  gather_facts: false\n  tasks:\n'
            '    - name: Use supplemented values without printing them\n'
            '      ansible.builtin.assert:\n        that:\n          - features.backup | bool\n'
            '          - backup_root is defined and backup_target_source is defined\n'
            '        quiet: true\n',
        )

    def bash(self, *command, environment=True):
        script = 'ROOT_DIR=$1; shift; '
        if environment:
            script += 'source "$ROOT_DIR/lib/controller_environment.sh"; '
        script += 'exec "$@"'
        env = controller_env(self.tmp) | {'ANSIBLE_CONFIG': str(self.root / 'ansible.cfg')}
        return subprocess.run(
            ['bash', '-c', script, '_', str(self.root), *command],
            cwd=self.root,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
        )

    def hostvars(self, environment=True):
        result = self.bash(str(ANSIBLE_INVENTORY), '--list', environment=environment)
        self.assertEqual(result.returncode, 0, result.stderr)
        # Supplemented strings are never trusted as templates; inventory --list marks them.
        return plain(json.loads(result.stdout)['_meta']['hostvars'])

    def test_without_file_the_result_equals_host_group_vars(self):
        builtin = self.hostvars(environment=False)
        self.assertEqual(self.hostvars(), builtin)
        # Also when .local is group-writable, as Ansible may create it for its home.
        (self.root / '.local').chmod(0o2770)
        self.assertEqual(self.hostvars(), builtin)
        (self.root / '.local').chmod(0o700)
        self.assertEqual(builtin['h1']['features'], {'docker': True, 'web': False})
        self.assertEqual(builtin['h2']['features'], {'web': True})
        self.assertEqual(builtin['h3']['features'], {'docker': False, 'ssh': True})
        self.assertEqual(builtin['r1']['features'], {'docker': True})
        # A file that supplements no variables changes nothing either.
        self.local('schema: 1\ncontroller_schedules: [{name: x, command: syntax, cron: {special_time: daily}}]\n')
        self.assertEqual(self.hostvars(), builtin)

    def test_supplement_keeps_every_existing_group_and_host_value(self):
        builtin = self.hostvars(environment=False)
        self.local(
            'schema: 1\nfeatures: {backup: true, schedules: true}\n'
            f'settings:\n  backup_root: /mnt/{MARKER}\n  host_backup_paths: {{config: [/etc/app]}}\n'
            'hosts:\n  h2:\n'
            f'    host_backup_paths: {{bond-monitor: [/etc/bond-{MARKER}]}}\n'
            '    host_backup_kinds: [web, bond-monitor]\n'
        )
        effective = self.hostvars()
        added = {'backup': True, 'schedules': True}
        for host, before in builtin.items():
            after = effective[host]
            with self.subTest(host=host):
                self.assertEqual(after['features'], before['features'] | added)
                self.assertEqual(after['backup_root'], f'/mnt/{MARKER}')
                expected_paths = (before.get('host_backup_paths') or {}) | {'config': ['/etc/app']}
                if host == 'h2':
                    expected_paths |= {'bond-monitor': [f'/etc/bond-{MARKER}']}
                    self.assertEqual(after['host_backup_kinds'], ['web', 'bond-monitor'])
                self.assertEqual(after['host_backup_paths'], expected_paths)
                untouched = set(before) - {'features', 'host_backup_paths'}
                self.assertEqual({key: after[key] for key in untouched}, {key: before[key] for key in untouched})
                new = {'backup_root', 'host_backup_paths', 'host_backup_kinds'} - set(before)
                self.assertEqual(set(after) - set(before), new & set(after))

    def test_overlaps_stop_the_run_with_key_names_only(self):
        cases = {
            'all': ('group_vars/all/x.yml', 'features: {backup: false}\n', 'features.backup'),
            'group feature': ('group_vars/db/x.yml', 'features: {backup: false}\n', 'features.backup'),
            'group scalar': ('group_vars/web/x.yml', f'backup_root: /{MARKER}-other\n', 'backup_root'),
            'host map entry': ('host_vars/h3/x.yml', f'host_backup_paths: {{config: [/{MARKER}]}}\n', 'config'),
            'host kinds': ('host_vars/h2.yml', 'host_backup_kinds: [web]\n', 'host_backup_kinds'),
            'inventory group': (
                'inventory/20_extra.yml',
                'all:\n  children:\n    db:\n      vars: {features: {db: true}}\n',
                'features',
            ),
            'playbook group_vars': (
                'addons/Fixture/playbooks/group_vars/all.yml',
                'features: {backup: false}\n',
                'features',
            ),
        }
        self.local(
            'schema: 1\nfeatures: {backup: true}\n'
            f'settings:\n  backup_root: /mnt/{MARKER}\n  host_backup_paths: {{config: [/etc/{MARKER}]}}\n'
            'hosts:\n  h2: {host_backup_kinds: [web]}\n'
        )
        for name, (relative, text, key) in cases.items():
            with self.subTest(name):
                path = write(self.root / relative, text)
                try:
                    result = self.bash(str(ANSIBLE_PLAYBOOK), str(self.playbook), '-vvvv')
                finally:
                    path.unlink()
                output = result.stdout + result.stderr
                self.assertNotEqual(result.returncode, 0, output)
                self.assertIn(key, output)
                self.assertIn(cls.RELATIVE, output)
                self.assertNotIn(MARKER, output)

    def test_addon_playbook_uses_values_without_printing_them_even_verbose(self):
        self.local(USE_CASE)
        result = self.bash(str(ANSIBLE_PLAYBOOK), str(self.playbook), '-vvvv')
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertNotIn(MARKER, output)
        self.assertNotIn('nas.example.invalid', output)
        env = self.bash('env')
        self.assertEqual(env.returncode, 0)
        self.assertIn('ANSIBLE_VARS_ENABLED=controller_local_settings', env.stdout)
        self.assertNotIn(MARKER, env.stdout)

    def test_invalid_supplement_stops_without_excerpt(self):
        self.local(f'schema: 1\nsettings: {{backup_target_source: "{MARKER}\n')
        result = self.bash(str(ANSIBLE_PLAYBOOK), str(self.playbook), '-vvvv')
        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Ungültiges YAML', output)
        self.assertNotIn(MARKER, output)

    def test_existing_vars_plugin_setting_is_kept(self):
        write(
            self.root / 'ansible.cfg',
            (self.root / 'ansible.cfg').read_text() + 'vars_plugins_enabled = a, host_group_vars, b\n',
        )
        result = subprocess.run(
            [
                'bash',
                '-c',
                'ROOT_DIR=$1; source "$1/lib/controller_environment.sh"; printf "%s" "$ANSIBLE_VARS_ENABLED"',
                '_',
                str(self.root),
            ],
            capture_output=True,
            text=True,
            env={'PATH': '/usr/bin:/bin'},
            check=True,
        )
        self.assertEqual(result.stdout, 'a,controller_local_settings,b')


FAKE_CHECKER = """import json, os, sys
from pathlib import Path
base = Path(__file__).resolve().parents[2]
args = sys.argv[1:]
with open(base / 'checker-argv.jsonl', 'a') as log:
    log.write(json.dumps(args) + '\\n')
if args[:1] == ['--mount-fd']:
    args = args[2:]
args = [a for a in args if a not in ('--read-only', '--smb-group-access')]
target = json.loads(sys.stdin.read())
expected = json.loads((base / 'expected-target.json').read_text())
sys.exit(0 if args == ['--target-stdin'] and target == expected and not (base / 'fail-mount').exists() else 1)
"""
FIXTURE_ADDON = {
    'schema': 1,
    'commands': [
        {
            'name': 'fixture-addon',
            'description': 'Synthetic add-on playbook using supplemented settings',
            'handler': 'bin/control.d/fixture-addon.sh',
            'feature': 'backup',
            'requires': ['lib/control/helpers.sh'],
        }
    ],
}


@unittest.skipUnless(ANSIBLE_PLAYBOOK.exists(), 'ansible-playbook required')
class ControllerLeaks(Project):
    """End to end through bin/control in a synthetic installed controller."""

    def setUp(self):
        super().setUp()
        ignore = shutil.ignore_patterns('__pycache__', '.ruff_cache', '.ansible', 'tests', '*.pyc')
        for name in ('bin', 'lib', 'scripts', 'playbooks', 'roles', 'artifacts', 'config'):
            shutil.copytree(ROOT / name, self.root / name, ignore=ignore, dirs_exist_ok=True, symlinks=True)
        shutil.copytree(ROOT / 'tools/callbacks', self.root / 'tools/callbacks', ignore=ignore)
        shutil.copy2(ROOT / 'VERSION.txt', self.root / 'VERSION.txt')
        self.storage = self.tmp / f'mnt-{MARKER}'
        self.storage.mkdir()
        self.sources = self.tmp / f'etc-{MARKER}'
        write(self.sources / 'app/app.conf', 'synthetic\n')
        write(self.sources / 'bond/bond.conf', 'synthetic\n')
        self.library = self.tmp / 'library'
        write(self.library / 'bin/backup-target-check', FAKE_CHECKER, 0o700)
        source = f'fixture:/{MARKER}'
        write(
            self.tmp / 'expected-target.json',
            json.dumps({'path': str(self.storage), 'source': source, 'fstype': 'fixturefs'}),
        )
        (self.root / 'inventory').mkdir()
        (self.root / 'host_vars').mkdir()
        (self.root / 'inventory/group_vars').symlink_to('../group_vars', target_is_directory=True)
        (self.root / 'inventory/host_vars').symlink_to('../host_vars', target_is_directory=True)
        write(
            self.root / 'inventory/10_static.yml',
            json.dumps(
                {
                    'all': {
                        'vars': {
                            'ansible_connection': 'local',
                            'ansible_become': False,
                            'ansible_python_interpreter': sys.executable,
                            'backup_remote_python': sys.executable,
                            'backup_controller_library_root': str(self.library),
                        },
                        'children': {'all_linux_systems': {'hosts': {'linux01': {}, 'bond01': {}}}},
                    }
                }
            ),
        )
        write(
            self.root / 'ansible.cfg',
            f'[defaults]\ninventory = inventory\nroles_path = roles\nhome = {self.tmp}/ansible-home\n'
            f'local_tmp = {self.tmp}/ansible-tmp\nremote_tmp = {self.tmp}/ansible-remote\n',
        )
        self.database = self.tmp / 'state/jobs.sqlite3'
        write(
            self.root / 'config/script_jobs_controller.json',
            json.dumps({'database': str(self.database), 'notify_operations': False}),
        )
        self.supplement = (
            'schema: 1\nfeatures: {backup: true}\nsettings:\n'
            f'  backup_root: {self.storage}\n  backup_target_source: "{source}"\n  backup_target_fstype: fixturefs\n'
            f'  host_backup_paths: {{config: [{self.sources / "app"}]}}\n'
            '  backup_retention:\n    config: {days: 2, weeks: 0, months: 0}\n'
            '    bond-monitor: {days: 3, weeks: 0, months: 0}\n'
            'hosts:\n  linux01: {host_backup_kinds: [config]}\n'
            f'  bond01:\n    host_backup_kinds: [config, bond-monitor]\n'
            f'    host_backup_paths: {{bond-monitor: [{self.sources / "bond"}]}}\n'
        )
        self.local(self.supplement)
        write(self.root / 'bin/control.d/fixture-addon.json', json.dumps(FIXTURE_ADDON))
        write(
            self.root / 'bin/control.d/fixture-addon.sh',
            '#!/usr/bin/env bash\nset -euo pipefail\nsource "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"\n'
            'run_playbook_logged fixture-addon addons/Fixture/playbooks/use.yml "$@"\n',
            0o700,
        )
        write(
            self.root / 'addons/Fixture/playbooks/use.yml',
            '- hosts: all_linux_systems\n  gather_facts: false\n  tasks:\n'
            '    - name: Use the supplemented mount without printing it\n'
            '      ansible.builtin.assert:\n        that: [backup_root is defined, features.backup | bool]\n'
            '        quiet: true\n',
        )
        self.outputs = []

    def control(self, *args, expect=0):
        result = subprocess.run(
            ['bash', str(self.root / 'bin/control'), *args],
            cwd=self.root,
            env=controller_env(self.tmp),
            capture_output=True,
            text=True,
            timeout=300,
        )
        output = result.stdout + result.stderr
        self.outputs.append(output)
        if expect is not None:
            self.assertEqual(result.returncode, expect, output)
        return result

    def assert_no_leak(self):
        texts = list(self.outputs)
        texts += [path.read_text(errors='replace') for path in sorted((self.root / 'logs').glob('*.log'))]
        if self.database.exists():
            texts.append(self.database.read_bytes().decode('utf-8', 'replace'))
        argv = self.tmp / 'checker-argv.jsonl'
        if argv.exists():
            texts.append(argv.read_text())
        self.assertTrue(texts)
        for text in texts:
            self.assertNotIn(MARKER, text)
            self.assertNotIn(str(self.storage), text)
            self.assertNotIn(str(self.sources), text)

    def archives(self, host, kind):
        return list((self.storage / 'Confbackups/autobackup' / host / kind).glob('*/backup.tar.gz'))

    def test_linux_and_bond_in_one_backup_run_without_leaks(self):
        self.control('backup', '--limit', 'all_linux_systems')
        self.assertEqual(len(self.archives('linux01', 'config')), 1)
        self.assertEqual(len(self.archives('bond01', 'config')), 1)
        self.assertEqual(len(self.archives('bond01', 'bond-monitor')), 1)
        self.assertEqual(self.archives('linux01', 'bond-monitor'), [])
        verbose = self.control('backup', '--limit', 'all_linux_systems', '-vvvv')
        self.assertIn('EXEC', verbose.stdout)
        self.control('backup', '--limit', 'all_linux_systems', '--check')
        self.control('backup-retention-preview', '--limit', 'all_linux_systems', '-vvvv')
        write(self.storage / 'Confbackups/cron/legacy.txt', 'legacy\n')
        preview = self.control('backup-archive-preview', '-vvvv')
        self.assertIn('Confbackups/cron', preview.stdout)
        self.control('backup-archive-apply')
        self.assertTrue(list((self.storage / '_old').glob('*/Confbackups/cron/legacy.txt')))
        self.assertIn('ansible:backup_all.yml', self.database.read_bytes().decode('utf-8', 'replace'))
        self.assert_no_leak()

    def test_failure_paths_report_neutral_reasons_only(self):
        (self.tmp / 'fail-mount').touch()
        result = self.control('backup', '--limit', 'all_linux_systems', '-vvvv', expect=None)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Verify the exact writable backup mount', result.stdout + result.stderr)
        (self.tmp / 'fail-mount').unlink()
        shutil.rmtree(self.sources / 'bond')
        result = self.control('backup', '--limit', 'all_linux_systems', expect=None)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Archive the configured source files', result.stdout + result.stderr)
        write(self.root / 'group_vars/all/settings.yml', 'features: {backup: false}\n')
        result = self.control('backup', '--limit', 'all_linux_systems', expect=None)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('features.backup', result.stdout + result.stderr)
        write(self.root / 'group_vars/all/settings.yml', 'controller_lang: de\n')
        self.local(self.supplement + f'  broken: "{MARKER}\n')
        result = self.control('backup', '--limit', 'all_linux_systems', expect=None)
        self.assertNotEqual(result.returncode, 0)
        self.assert_no_leak()

    def test_operation_notice_contains_scopes_only(self):
        (self.tmp / 'fail-mount').touch()
        notice = self.tmp / 'notice.txt'
        script = (
            'ROOT_DIR=$1; source "$ROOT_DIR/lib/controller_environment.sh"; '
            'ANSIBLE_CALLBACK_PLUGINS="$ROOT_DIR/tools/callbacks" ANSIBLE_CALLBACKS_ENABLED=script_job_results '
            'exec ansible-playbook playbooks/backup/backup_all.yml --limit all_linux_systems'
        )
        result = subprocess.run(
            ['bash', '-c', script, '_', str(self.root)],
            cwd=self.root,
            env=controller_env(self.tmp) | {'ALLGM_OPERATION_NOTICE_FILE': str(notice), 'SCRIPT_JOBS_CALLBACK': '0'},
            capture_output=True,
            text=True,
            timeout=300,
        )
        self.outputs += [result.stdout + result.stderr, notice.read_text()]
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('bond01: Backup config: Verify the exact writable backup mount', notice.read_text())
        self.assert_no_leak()

    def test_shared_addon_environment_and_cli_print_no_private_values(self):
        self.control('fixture-addon', '--limit', 'all_linux_systems', '-vvvv')
        self.control('help-all')
        self.control('modules-check')
        self.control('features-check')
        env = subprocess.run(
            ['bash', '-c', 'ROOT_DIR=$1; source "$ROOT_DIR/lib/controller_environment.sh"; env', '_', str(self.root)],
            env=controller_env(self.tmp),
            capture_output=True,
            text=True,
            check=True,
        )
        self.outputs.append(env.stdout)
        check = subprocess.run(
            [
                sys.executable,
                str(self.root / 'scripts/controller_local_settings.py'),
                '--root',
                str(self.root),
                'check',
            ],
            capture_output=True,
            text=True,
        )
        self.outputs.append(check.stdout + check.stderr)
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assert_no_leak()


def source_environment(root, times, env=None, cfg=None):
    """Source lib/controller_environment.sh several times and return the vars plugin settings."""
    if cfg is not None:
        write(root / 'ansible.cfg', cfg)
    script = 'ROOT_DIR=$1; for _ in $(seq "$2"); do source "$ROOT_DIR/lib/controller_environment.sh"; done; '
    script += 'printf "%s\\n%s" "$ANSIBLE_VARS_ENABLED" "$ANSIBLE_VARS_PLUGINS"'
    result = subprocess.run(
        ['bash', '-c', script, '_', str(root), str(times)],
        env={'PATH': '/usr/bin:/bin', **(env or {})},
        capture_output=True,
        text=True,
        check=True,
    )
    enabled, plugins = result.stdout.split('\n')
    return enabled, plugins


class EnvironmentReload(Project):
    """Repeated sourcing keeps controller_local_settings exactly once."""

    def setUp(self):
        super().setUp()
        (self.root / 'lib').mkdir()
        shutil.copy2(ROOT / 'lib/controller_environment.sh', self.root / 'lib/controller_environment.sh')

    def test_repeated_sourcing_is_idempotent(self):
        plugin_dir = str(self.root / 'lib/ansible_plugins/vars')
        cases = {
            'default': ({}, None, 'controller_local_settings'),
            'already loaded': (
                {'ANSIBLE_VARS_ENABLED': 'controller_local_settings'},
                None,
                'controller_local_settings',
            ),
            'empty from a broken parent': ({'ANSIBLE_VARS_ENABLED': ''}, None, 'controller_local_settings'),
            'both names': (
                {'ANSIBLE_VARS_ENABLED': 'host_group_vars, controller_local_settings'},
                None,
                'controller_local_settings',
            ),
            'foreign plugins from env': (
                {'ANSIBLE_VARS_ENABLED': 'fixture.one, ansible.builtin.host_group_vars, fixture.two, fixture.one'},
                None,
                'fixture.one,controller_local_settings,fixture.two',
            ),
            'foreign plugins from ansible.cfg': (
                {},
                '[defaults]\nvars_plugins_enabled = fixture.one, host_group_vars, fixture.two\n',
                'fixture.one,controller_local_settings,fixture.two',
            ),
            'host_group_vars deliberately absent': ({'ANSIBLE_VARS_ENABLED': 'fixture.only'}, None, 'fixture.only'),
        }
        for name, (env, cfg, expected) in cases.items():
            for times in (1, 2, 3, 5):
                with self.subTest(name, times=times):
                    (self.root / 'ansible.cfg').unlink(missing_ok=True)
                    enabled, plugins = source_environment(self.root, times, env, cfg)
                    self.assertEqual(enabled, expected)
                    self.assertEqual(plugins.split(':').count(plugin_dir), 1)

    def test_existing_plugin_path_is_kept(self):
        enabled, plugins = source_environment(self.root, 3, {'ANSIBLE_VARS_PLUGINS': '/opt/fixture/vars'})
        self.assertEqual(plugins, f'{self.root}/lib/ansible_plugins/vars:/opt/fixture/vars')
        self.assertEqual(enabled, 'controller_local_settings')


NESTED_HANDLER = """#!/usr/bin/env bash
set -euo pipefail
# Like an add-on handler: load the controller environment again before running.
ROOT_DIR=${CONTROL_PROJECT_ROOT:?}
source "$ROOT_DIR/lib/controller_environment.sh"
source "$ROOT_DIR/lib/control/helpers.sh"
run_playbook_logged fixture-vars playbooks/fixture/vars.yml "$@"
"""
OUTER_HANDLER = """#!/usr/bin/env bash
set -euo pipefail
# Like a check hook: call bin/control again from inside a handler.
"${CONTROL_PROJECT_ROOT:?}/bin/control" fixture-vars "$@"
"""
VARS_PLAYBOOK = """- hosts: all
  gather_facts: false
  tasks:
    - name: Record the variables this host sees
      ansible.builtin.copy:
        dest: "{{ result_dir }}/{{ inventory_hostname }}.json"
        content: >-
          {{ {'enabled': lookup('ansible.builtin.env', 'ANSIBLE_VARS_ENABLED'),
              'features': features | default(none), 'group_marker': group_marker | default(none),
              'host_marker': host_marker | default(none), 'backup_root': backup_root | default(none)} | to_json }}
      delegate_to: localhost
"""


@unittest.skipUnless(ANSIBLE_PLAYBOOK.exists(), 'ansible-playbook required')
class NestedHandlers(Project):
    """group_vars and host_vars survive nested bin/control calls and re-sourced environments."""

    def setUp(self):
        super().setUp()
        ignore = shutil.ignore_patterns('__pycache__', '.ruff_cache', '.ansible', 'tests', '*.pyc')
        for name in ('bin', 'lib', 'scripts', 'config'):
            shutil.copytree(ROOT / name, self.root / name, ignore=ignore, dirs_exist_ok=True, symlinks=True)
        (self.root / 'inventory').mkdir()
        (self.root / 'inventory/group_vars').symlink_to('../group_vars', target_is_directory=True)
        (self.root / 'inventory/host_vars').symlink_to('../host_vars', target_is_directory=True)
        write(
            self.root / 'inventory/10_static.yml',
            json.dumps(
                {'all': {'vars': {'ansible_connection': 'local'}, 'children': {'web': {'hosts': {'h1': {}, 'h2': {}}}}}}
            ),
        )
        write(self.root / 'group_vars/all/settings.yml', 'features: {fixture: true}\n')
        write(self.root / 'group_vars/web/vars.yml', 'group_marker: from-group\nfeatures: {fixture: true, web: true}\n')
        write(self.root / 'host_vars/h1.yml', 'host_marker: from-host\n')
        write(
            self.root / 'ansible.cfg',
            f'[defaults]\ninventory = inventory\nhome = {self.tmp}/ansible-home\nlocal_tmp = {self.tmp}/ansible-tmp\n',
        )
        write(self.root / 'playbooks/fixture/vars.yml', VARS_PLAYBOOK)
        for name, handler in (('fixture-vars', NESTED_HANDLER), ('fixture-outer', OUTER_HANDLER)):
            command = {'name': name, 'description': 'Synthetic nested handler', 'handler': f'bin/control.d/{name}.sh'}
            write(self.root / f'bin/control.d/{name}.json', json.dumps({'schema': 1, 'commands': [command]}))
            write(self.root / f'bin/control.d/{name}.sh', handler, 0o700)
        self.results = self.tmp / 'results'

    def run_command(self, name):
        shutil.rmtree(self.results, ignore_errors=True)
        self.results.mkdir()
        result = subprocess.run(
            ['bash', str(self.root / 'bin/control'), name, '-e', f'result_dir={self.results}'],
            cwd=self.root,
            env=controller_env(self.tmp),
            capture_output=True,
            text=True,
            timeout=180,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        seen = {path.stem: json.loads(path.read_text()) for path in self.results.glob('*.json')}
        # No host may be skipped silently: every host wrote its record.
        self.assertEqual(set(seen), {'h1', 'h2'}, output)
        return seen

    def test_variables_survive_nesting_with_and_without_supplement(self):
        for supplement in (False, True):
            if supplement:
                self.local(f'schema: 1\nfeatures: {{backup: true}}\nsettings: {{backup_root: /mnt/{MARKER}}}\n')
            for name in ('fixture-vars', 'fixture-outer'):
                with self.subTest(supplement=supplement, command=name):
                    seen = self.run_command(name)
                    added = {'backup': True} if supplement else {}
                    for host in ('h1', 'h2'):
                        self.assertEqual(seen[host]['enabled'], 'controller_local_settings')
                        self.assertEqual(seen[host]['group_marker'], 'from-group')
                        self.assertEqual(seen[host]['features'], {'fixture': True, 'web': True} | added)
                        self.assertEqual(seen[host]['backup_root'], f'/mnt/{MARKER}' if supplement else None)
                    self.assertEqual(seen['h1']['host_marker'], 'from-host')
                    self.assertIsNone(seen['h2']['host_marker'])


class ControllerBackup(tcb.ControllerFixture):
    """Target, source, opt-in and retention from the supplement; backup and restore."""

    def supplement(self, layout, text):
        path = layout['project'] / cls.RELATIVE
        path.parent.mkdir(mode=0o700, exist_ok=True)
        write(path, text)
        cls._CACHE.clear()

    def test_target_and_retention_come_from_the_supplement(self):
        project = self.source['project']
        self.supplement(self.source, USE_CASE)
        args = cb.parser().parse_args(['backup', '--project', str(project)])
        with patch.object(os, 'geteuid', return_value=0):
            target, source, fstype, group = cb.resolve_target(args, project)
        self.assertEqual((target, source, fstype, group), ('/mnt/controller-backup', SOURCE, 'cifs', True))
        policy, enabled = cb.retention_config(project)
        self.assertEqual(policy, {'days': 7, 'weeks': 4, 'months': 3})
        self.assertTrue(enabled)

    def test_overlap_or_invalid_supplement_aborts_without_values(self):
        project = self.source['project']
        write(project / 'group_vars/all/settings.yml', f'controller_backup_target: {self.target}\n')
        self.supplement(self.source, f"schema: 1\nsettings: {{controller_backup_target: '/{MARKER}'}}\n")
        code, out, err = self.cli(self.source, 'backup')
        self.assertEqual(code, 2)
        self.assertIn('controller_backup_target', err)
        self.assertNotIn(MARKER, out + err)
        self.assertEqual(list(self.target.iterdir()), [])
        self.supplement(self.source, f'schema: 1\nsettings: {{controller_backup_target_source: !vault "{MARKER}"}}\n')
        code, out, err = self.cli(self.source, 'backup')
        self.assertEqual(code, 2)
        self.assertNotIn(MARKER, out + err)

    def test_cli_output_never_names_the_mount(self):
        private = self.target / MARKER
        private.mkdir()
        self.supplement(self.source, f"schema: 1\nsettings: {{controller_backup_target: '{private}'}}\n")
        code, out, err = self.cli(self.source, 'backup')
        self.assertEqual(code, 0, err)
        self.assertIn('Controller-Sicherung erstellt: controller-backup-', out)
        # The preview's private receipt check depends on the host platform; only its output matters here.
        with patch.object(sys.modules['backup_retention'], 'independent'):
            _, out2, err2 = self.cli(self.source, 'backup', '--retention-preview')
        code, out3, err3 = self.cli(self.source, 'backup', mounted=False)
        self.assertEqual(code, 2)
        for text in (out, err, out2, err2, out3, err3):
            self.assertNotIn(MARKER, text)
            self.assertNotIn(str(self.target), text)

    def test_supplement_is_backed_up_and_restored_privately(self):
        self.supplement(self.source, f"schema: 1\nsettings: {{controller_backup_target: '{self.target}'}}\n")
        code, out, err = self.cli(self.source, 'backup')
        self.assertEqual(code, 0, err)
        (folder,) = [path for path in self.target.iterdir() if path.name.startswith(cb.PREFIX)]
        manifest = json.loads((folder / cb.MANIFEST).read_text())
        entry = next(e for e in manifest['entries'] if e['path'] == 'project/' + cls.RELATIVE)
        self.assertEqual((entry['category'], entry['mode']), ('settings', 0o600))
        code, out, err = self.cli(self.empty, 'restore', str(folder), '--apply', '--category', 'settings')
        self.assertEqual(code, 0, err)
        restored = self.empty['project'] / cls.RELATIVE
        self.assertEqual(restored.read_bytes(), (self.source['project'] / cls.RELATIVE).read_bytes())
        self.assertEqual(stat.S_IMODE(restored.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(restored.parent.stat().st_mode), 0o700)
        cls._CACHE.clear()
        self.assertEqual(cls.load(self.empty['project'])['settings']['controller_backup_target'], str(self.target))


class Schedules(Project):
    REGISTRY = (
        {
            'backup': {},
            'controller-backup': {},
            'syntax': {},
            'schedules': {'schedule_policy': 'disabled'},
            'fixture-addon': {},
        },
        {},
        {
            'bin/control.d/backup.json': 'Allgm',
            'bin/control.d/controller-backup.json': 'Allgm',
            'bin/control.d/syntax.json': 'Allgm',
            'bin/control.d/fixture-addon.json': 'Fixture',
        },
    )
    LEGACY = [
        {'name': 'old-backup', 'job': '/root/ansible/bin/control backup --limit all >> /x.log 2>&1'},
        {'name': 'syntax', 'command': 'syntax', 'cron': {'special_time': 'daily'}},
    ]

    def render(self, inventory, scope, text=USE_CASE):
        self.local(text)
        local = cs.local_schedules(str(self.root))
        return cs.render_scoped(
            inventory, local, scope, '/srv/controller', '/var/lib/jobs.sqlite3', '/usr/bin/python3', self.REGISTRY
        )

    def test_use_case_renders_one_linux_backup_and_the_rotating_controller_backup(self):
        result = self.render(self.LEGACY, 'local')
        self.assertEqual(result['failed'], [])
        items = {item['label']: item for item in result['present']}
        self.assertEqual(set(items), {'linux-backup', 'controller-backup'})
        self.assertEqual(
            (items['linux-backup']['cron']['hour'], items['controller-backup']['cron']['hour']), ('23', '3')
        )
        self.assertTrue(
            items['linux-backup']['command_line'].endswith(
                ' -- backup --limit all_linux_systems >> /var/lib/controller-schedules.log 2>&1'
            )
        )
        self.assertTrue(
            items['controller-backup']['command_line'].endswith(
                ' -- controller-backup --rotate >> /var/lib/controller-schedules.log 2>&1'
            )
        )
        for item in items.values():
            self.assertNotIn(MARKER, json.dumps(item))
            self.assertNotIn('nas.example.invalid', item['command_line'])
            self.assertNotIn('/mnt/', item['command_line'])
        self.assertEqual(
            result['not_in_scope'],
            [
                {'job': 'controller:old-backup', 'status': 'not_in_scope'},
                {'job': 'controller:syntax', 'status': 'not_in_scope'},
            ],
        )

    def test_all_scope_keeps_previous_failures_for_free_job_lines(self):
        result = self.render(self.LEGACY, 'all')
        self.assertEqual(result['not_in_scope'], [])
        self.assertIn('controller:old-backup', [failure['job'] for failure in result['failed']])
        self.assertEqual({item['label'] for item in result['present']}, {'syntax', 'linux-backup', 'controller-backup'})

    def test_local_names_and_commands_never_collide_with_the_inventory(self):
        inventory = [
            {'name': 'linux-backup', 'command': 'syntax', 'cron': {'special_time': 'daily'}},
            {'name': 'nightly', 'command': 'controller-backup', 'cron': {'special_time': 'daily'}},
        ]
        result = self.render(inventory, 'local')
        reasons = {failure['job']: failure['reason'] for failure in result['failed']}
        self.assertIn('also defined', reasons['controller:linux-backup'])
        self.assertIn('nightly', reasons['controller:controller-backup'])
        self.assertEqual(result['present'], [])

    def test_addon_command_without_policy_is_rejected_by_the_registry(self):
        text = 'schema: 1\ncontroller_schedules: [{name: addon, command: fixture-addon, cron: {special_time: daily}}]\n'
        result = self.render([], 'local', text)
        self.assertIn('explicit scheduling policy', result['failed'][0]['reason'])

    def test_invalid_supplement_changes_no_crontab(self):
        result = self.render([], 'local', f'schema: 1\ncontroller_schedules: [{{name: a, job: "{MARKER}"}}]\n')
        self.assertEqual(result['present'], [])
        self.assertIn('Free shell', result['failed'][0]['reason'])
        self.assertNotIn(MARKER, json.dumps(result))
        self.local('schema: 1\ncontroller_schedules: {}\n')
        with self.assertRaises(cs.EntryError):
            cs.local_schedules(str(self.root))


class UpdateCheckAndAudit(Project):
    def test_update_check_reports_merged_values_and_conflicts_by_key(self):
        import check

        self.local()
        values, errors = check.global_settings(self.root)
        self.assertEqual(errors, [])
        self.assertTrue(values['features']['backup'])
        write(self.root / 'group_vars/linux/x.yml', 'features: {docker: false}\n')
        cls._CACHE.clear()
        self.assertEqual(check.global_settings(self.root)[1], [])
        write(self.root / 'group_vars/all/zz.yml', 'controller_schedules: [{name: linux-backup}]\nbackup_root: /x\n')
        write(self.root / 'group_vars/linux/x.yml', 'features: {backup: false}\n')
        cls._CACHE.clear()
        values, errors = check.global_settings(self.root)
        statuses = {(error['status'], error.get('key')) for error in errors}
        self.assertIn(('LOKALE_ERGAENZUNG_KONFLIKT', 'backup_root'), statuses)
        self.assertIn(('LOKALE_ERGAENZUNG_VERDECKT', 'features.backup'), statuses)
        self.assertIn(('LOKALER_ZEITPLAN_DOPPELT', 'controller_schedules.linux-backup'), statuses)
        self.assertNotIn(MARKER, json.dumps(errors))
        self.local(f'schema: 1\nsettings: {{backup_target_source: "{MARKER}\n')
        _, errors = check.global_settings(self.root)
        self.assertIn('LOKALE_ERGAENZUNG_UNGUELTIG', {error['status'] for error in errors})
        self.assertNotIn(MARKER, json.dumps(errors))

    def test_update_check_settings_rows_contain_no_values(self):
        import check

        self.local()
        contract = json.loads((ROOT / 'update_check/settings_contract.json').read_text())
        rows = check.check_settings(self.root, contract)
        self.assertNotIn(MARKER, json.dumps(rows, default=str))

    def test_feature_audit_names_the_supplement_as_source(self):
        import feature_audit

        self.local('schema: 1\nfeatures: {backup: true}\n')
        commands = {'backup': {'name': 'backup', 'feature': 'backup'}}
        with patch.object(feature_audit, 'environment_hints', return_value=[]):
            report = feature_audit.collect(self.root, commands, ROOT / 'scripts/feature_catalog.json')
        row = next(row for row in report['features'] if row['key'] == 'features.backup')
        self.assertEqual((row['status'], row['path']), ('AKTIV', cls.RELATIVE))
        docker = next(row for row in report['features'] if row['key'] == 'features.docker')
        self.assertEqual(docker['path'], 'group_vars/all/settings.yml')

    def test_updates_and_releases_never_ship_or_replace_the_supplement(self):
        import install_controller
        import staging_manifest

        self.assertFalse(install_controller.is_code(cls.RELATIVE))
        self.assertFalse(staging_manifest.allowed(cls.RELATIVE))
        self.assertFalse(staging_manifest.ship(cls.RELATIVE))
        for relative in (
            'scripts/controller_local_settings.py',
            'lib/ansible_plugins/vars/controller_local_settings.py',
        ):
            self.assertTrue(install_controller.is_code(relative), relative)
            self.assertTrue(staging_manifest.ship(relative), relative)


class Arguments(unittest.TestCase):
    def test_backup_tasks_keep_configuration_out_of_arguments_and_environment(self):
        for path in (
            ROOT / 'playbooks/backup/tasks/preflight.yml',
            ROOT / 'playbooks/backup/tasks/commit.yml',
            ROOT / 'playbooks/backup/tasks/linux.yml',
            ROOT / 'playbooks/backup/archive_legacy.yml',
        ):
            text = path.read_text()
            with self.subTest(path.name):
                # Ansible prefixes environment values to the shell command line.
                self.assertNotIn('environment:', text)
                self.assertNotIn("'--source='", text)

    def test_stdin_checker_rejects_mixed_or_invalid_input(self):
        checker = ROOT / 'artifacts/script-library/bin/backup-target-check'
        for argv, stdin in (
            (['--target-stdin', '/mnt'], '{"path": "/mnt"}'),
            (['--target-stdin'], ''),
            (['--target-stdin'], json.dumps({'path': '/mnt', 'secret': MARKER})),
            (['--target-stdin'], f'{{"path": "/{MARKER}"'),
        ):
            result = subprocess.run(
                [sys.executable, str(checker), *argv], input=stdin, capture_output=True, text=True, timeout=30
            )
            self.assertNotEqual(result.returncode, 0, result.stderr)
            self.assertNotIn(MARKER, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
