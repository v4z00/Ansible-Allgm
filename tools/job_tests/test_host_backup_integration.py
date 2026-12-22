"""Use the real Ansible entry point against synthetic local hosts and archives."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ANSIBLE = Path(sys.executable).with_name('ansible-playbook')


class HostBackupControl(unittest.TestCase):
    def test_real_registry_lists_configured_commands_and_resolves_alias(self):
        with tempfile.TemporaryDirectory(prefix='backup-control-') as tmp:
            settings = Path(tmp) / 'settings.yml'
            settings.write_text('features:\n  backup: true\n')
            cmd = [
                sys.executable,
                '-c',
                'import sys\n'
                'from pathlib import Path\n'
                'sys.path.insert(0, str(Path.cwd() / "scripts"))\n'
                'import control_runtime as runtime\n'
                'original = runtime.inside\n'
                'fixture = Path(sys.argv.pop(1))\n'
                'runtime.inside = lambda path: fixture if path == "group_vars/all/settings.yml" else original(path)\n'
                'sys.exit(runtime.main())\n',
                str(settings),
            ]
            listing = subprocess.run([*cmd, 'list'], cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(listing.returncode, 0, listing.stderr)
            names = ('backup', 'backup-playbook', 'backup-retention-preview')
            self.assertLessEqual(set(names), set(listing.stdout.splitlines()))
            inventory = Path(tmp) / 'inventory.ini'
            inventory.write_text('[all_linux_systems]\nfixture ansible_connection=local\n')
            env = dict(
                os.environ,
                PATH=f'{Path(sys.executable).parent}:{os.defpath}',
                ANSIBLE_ROLES_PATH=str(ROOT / 'roles'),
            )
            for name in (*names, 'backup-full'):
                with self.subTest(name=name):
                    help_result = subprocess.run(
                        [str(ROOT / 'bin/control'), name, '--help'],
                        cwd=ROOT,
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                    self.assertEqual(help_result.returncode, 0, help_result.stderr)
                    canonical = 'backup' if name == 'backup-full' else name
                    self.assertIn(f'bin/control {canonical} ', help_result.stdout)
                    if ANSIBLE.is_file():
                        check = subprocess.run(
                            [*cmd, name, '-i', str(inventory), '--syntax-check'],
                            cwd=ROOT,
                            env=env,
                            capture_output=True,
                            text=True,
                            timeout=30,
                        )
                        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
                        expected = 'preview_retention.yml' if name == 'backup-retention-preview' else 'backup_all.yml'
                        self.assertIn(f'playbook: playbooks/backup/{expected}', check.stdout)

    def test_wrapper_delivers_one_sanitized_summary_and_preserves_backup_failure(self):
        with tempfile.TemporaryDirectory(prefix='backup-notification-') as tmp:
            root = Path(tmp)
            (root / 'lib/control').mkdir(parents=True)
            (root / 'lib/control/helpers.sh').symlink_to(ROOT / 'lib/control/helpers.sh')
            fake_ansible = root / 'ansible-playbook'
            fake_ansible.write_text(
                """#!/bin/sh
set -eu
case "$1" in
    playbooks/backup/notify.yml)
        cat "${3#backup_summary_file=}" >> "$NOTICE"
        ;;
    playbooks/backup/backup_all.yml)
        case " $* " in
            *" --list-hosts "*)
                printf '  play #1 (all_linux_systems): Synthetic\\n    hosts (1):\\n      fixture\\n'
                ;;
            *)
                printf 'fixture: Backup cron: Archive the configured source files\\n' > "$ALLGM_OPERATION_NOTICE_FILE"
                exit 2
                ;;
        esac
        ;;
    *) exit 99 ;;
esac
"""
            )
            fake_ansible.chmod(0o700)
            report = root / 'notified.txt'
            shell = shutil.which('bash')
            result = subprocess.run(
                [shell, str(ROOT / 'bin/control.d/backup.sh'), '--limit', 'fixture'],
                env=dict(
                    os.environ,
                    CONTROL_PROJECT_ROOT=str(root),
                    SCRIPT_JOBS_CALLBACK='0',
                    NOTICE=str(report),
                    PATH=f'{root}:{os.defpath}',
                ),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            body = report.read_text()
            self.assertEqual(body.count('Host configuration backup'), 1)
            self.assertIn('Status: Failed (exit 2)', body)
            self.assertIn('fixture: Backup cron: Archive the configured source files', body)


@unittest.skipUnless(ANSIBLE.is_file(), 'ansible-playbook from the test interpreter is required')
class HostBackupIntegration(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('ALLGM_TEST_HOST_BACKUP_MOUNT'), 'disposable Linux tmpfs supplied by Ubuntu CI')
    def test_installed_mount_helper_publishes_and_preview_does_not_create_a_marker(self):
        storage = Path(os.environ['ALLGM_TEST_HOST_BACKUP_MOUNT'])
        with tempfile.TemporaryDirectory(prefix='native-host-backup-') as tmp:
            root = Path(tmp)
            source = root / 'settings.txt'
            source.write_text('fixture config\n')
            inventory = root / 'inventory.json'
            inventory.write_text(
                json.dumps(
                    {
                        'all': {
                            'children': {'all_linux_systems': {'hosts': {'native-fixture': {}}}},
                            'vars': {
                                'features': {'backup': True},
                                'ansible_connection': 'local',
                                'ansible_become': False,
                                'ansible_python_interpreter': sys.executable,
                                'backup_remote_python': sys.executable,
                                'backup_root': str(storage),
                                'backup_target_source': 'allgm-fixture',
                                'backup_target_fstype': 'tmpfs',
                                'host_backup_kinds': ['certificates'],
                                'host_backup_paths': {'certificates': [str(source)]},
                            },
                        }
                    }
                )
            )
            env = dict(os.environ, CONTROL_PROJECT_ROOT=str(ROOT), ANSIBLE_ROLES_PATH=str(ROOT / 'roles'), TMPDIR=tmp)

            def invoke(name):
                result = subprocess.run(
                    [str(ANSIBLE), '-i', str(inventory), '-l', 'native-fixture', str(ROOT / 'playbooks/backup' / name)],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=100,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout

            self.assertEqual(list(storage.iterdir()), [])
            invoke('preview_retention.yml')
            self.assertEqual(list(storage.iterdir()), [])
            invoke('backup_all.yml')
            (bundle,) = (storage / 'Cert/autobackup/native-fixture').glob('controller-auto-*')
            self.assertTrue((storage / '.mount_ok').is_file())
            self.assertEqual((bundle / 'backup.tar.gz').stat().st_mode & 0o777, 0o600)
            self.assertIn('behalten', invoke('preview_retention.yml'))
            self.assertTrue((bundle / 'backup.tar.gz').is_file())

    def test_mount_or_source_failure_does_not_stop_healthy_hosts_or_kinds(self):
        with tempfile.TemporaryDirectory(prefix='host-backup-') as tmp:
            root = Path(tmp).resolve()
            storage = root / 'mount'
            storage.mkdir()
            rejected = root / 'rejected'
            rejected.mkdir()
            (rejected / '.mount_ok').touch()
            source = root / 'fixture.conf'
            source.write_text('synthetic configuration\n')
            missing = root / 'private-fixture-missing.conf'
            checker = root / 'fixture-library/bin/backup-target-check'
            checker.parent.mkdir(parents=True)
            checker.write_text(
                'import json, sys\n'
                # Mount path, source and type arrive on stdin, never as arguments.
                f'expected = {{"path": {str(storage)!r}, "source": "fixture:/data", "fstype": "fixturefs"}}\n'
                'args = sys.argv[1:]\n'
                'if args[:1] == ["--mount-fd"]:\n'
                '    args = args[2:]\n'
                'if args != ["--target-stdin"]:\n'
                '    sys.exit(3)\n'
                'sys.exit(0 if json.loads(sys.stdin.read()) == expected else 1)\n'
            )
            config = root / 'ansible.cfg'
            config.write_text(
                f'[defaults]\nroles_path={ROOT / "roles"}\n'
                f'local_tmp={root / "local-tmp"}\nremote_tmp={root / "remote-tmp"}\n'
            )
            inventory = root / 'inventory.yml'
            inventory.write_text(
                json.dumps(
                    {
                        'all': {
                            'vars': {
                                'features': {'backup': True},
                                'ansible_connection': 'local',
                                'ansible_become': False,
                                'ansible_python_interpreter': sys.executable,
                                'backup_remote_python': sys.executable,
                                'backup_controller_library_root': str(checker.parents[1]),
                                'backup_root': str(storage),
                                'backup_target_source': 'fixture:/data',
                                'backup_target_fstype': 'fixturefs',
                                'host_backup_kinds': ['bond-monitor'],
                                'host_backup_paths': {'bond-monitor': [str(source)]},
                            },
                            'children': {
                                'all_linux_systems': {
                                    'hosts': {
                                        'healthy': {},
                                        'failed-source': {
                                            'host_backup_kinds': ['bad-path', 'bond-monitor'],
                                            'host_backup_paths': {
                                                'bad-path': [str(missing)],
                                                'bond-monitor': [str(source)],
                                            },
                                        },
                                        'failed-mount': {'backup_root': str(rejected)},
                                    }
                                }
                            },
                        }
                    }
                )
            )
            report = root / 'operation.txt'
            env = dict(
                os.environ,
                ANSIBLE_CONFIG=str(config),
                ANSIBLE_CALLBACK_PLUGINS=str(ROOT / 'tools/callbacks'),
                ANSIBLE_CALLBACKS_ENABLED='script_job_results',
                ALLGM_OPERATION_NOTICE_FILE=str(report),
                SCRIPT_JOBS_CALLBACK='0',
                TMPDIR=str(root),
            )
            action = ROOT / 'playbooks/backup/backup_all.yml'
            result = subprocess.run(
                [str(ANSIBLE), '-i', str(inventory), '--limit', 'all_linux_systems', str(action)],
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            output = result.stdout + result.stderr
            self.assertEqual(result.returncode, 2, output)
            diagnostics = report.read_text()
            self.assertIn('failed-source: Backup bad-path: Archive the configured source files', diagnostics)
            self.assertIn('failed-mount: Backup bond-monitor: Verify the exact writable backup mount', diagnostics)
            self.assertNotIn(missing.name, diagnostics + output)
            self.assertEqual(list(rejected.iterdir()), [rejected / '.mount_ok'])
            archives = storage / 'Confbackups/autobackup'
            for host in ('healthy', 'failed-source'):
                self.assertEqual(len(list((archives / host / 'bond-monitor').glob('*/backup.tar.gz'))), 1)
            self.assertFalse((archives / 'failed-source/bad-path').exists())
            self.assertFalse((archives / 'failed-mount').exists())
            self.assertEqual(list(root.glob('controller-stage-*')), [])
            self.assertEqual(list(root.glob('controller-source-*')), [])


def load_selection():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        'backup_selection', ROOT / 'playbooks/backup/filter_plugins/backup_selection.py'
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SEL = load_selection()
SENTINEL = 'SYNTHETIC-BACKUP-SENTINEL-51f0'
GROUPS = {
    'all': ['linux1', 'script1', 'bond1', 'cert1', 'both1', 'pve1'],
    'all_linux_systems': ['linux1', 'both1', 'pve1'],
    'all_script_hosts': ['linux1', 'script1'],
    'checkmk_proxmox_hosts': ['pve1'],
    'bond_monitor_backup_hosts': ['bond1', 'both1'],
    'certificate_backup_hosts': ['cert1', 'both1'],
}
BOND = [f'/etc/bond-{SENTINEL}']
CERT = [f'/etc/ssl/{SENTINEL}']


class BackupGroupSelection(unittest.TestCase):
    """Kinds and sources per backup group, host_backup_paths and host_backup_kinds."""

    def select(self, host, groups=GROUPS, **settings):
        return SEL.backup_host_selection(host, groups, {'script_path': '/scripte', **settings})

    def test_group_kinds_inside_and_outside_all_linux_systems(self):
        self.assertEqual(self.select('linux1')['kinds'], ['cron', 'fstab', 'scripts'])
        self.assertEqual(self.select('pve1')['kinds'], ['cron', 'root'])
        # Outside all_linux_systems: only the kinds of the backup groups, never cron.
        self.assertEqual(self.select('script1')['kinds'], ['fstab', 'scripts'])
        bond = self.select('bond1', bond_monitor_backup_paths=BOND)
        self.assertEqual(
            (bond['kinds'], bond['sources'], bond['errors']), (['bond-monitor'], {'bond-monitor': BOND}, [])
        )
        cert = self.select('cert1', certificate_backup_paths=CERT)
        self.assertEqual(cert['kinds'], ['certificates'])
        both = self.select('both1', bond_monitor_backup_paths=BOND, certificate_backup_paths=CERT)
        self.assertEqual(both['kinds'], ['cron', 'bond-monitor', 'certificates'])
        # Explicit sources of other kinds do not add unplanned kinds outside all_linux_systems.
        extra = self.select('bond1', bond_monitor_backup_paths=BOND, host_backup_paths={'extra': ['/srv']})
        self.assertEqual(extra['kinds'], ['bond-monitor'])
        self.assertEqual(self.select('linux1', host_backup_paths={'extra': ['/srv']})['kinds'][-1], 'extra')

    def test_missing_or_invalid_group_paths_stop_only_that_kind(self):
        for value in (None, [], 'relative', [f'relative-{SENTINEL}'], ['/'], ['/a/../b'], {'a': '/x'}, ['/x', '/x']):
            with self.subTest(value=value):
                result = self.select('both1', bond_monitor_backup_paths=value, certificate_backup_paths=CERT)
                self.assertEqual(result['kinds'], ['cron', 'certificates'])
                self.assertEqual(result['errors'], [{'kind': 'bond-monitor', 'reason': SEL.MISSING_PATHS}])
                self.assertNotIn(SENTINEL, json.dumps(result['errors']))

    def test_explicit_settings_are_used_and_contradictions_reported(self):
        same = self.select('bond1', bond_monitor_backup_paths=BOND, host_backup_paths={'bond-monitor': list(BOND)})
        self.assertEqual((same['kinds'], same['errors']), (['bond-monitor'], []))
        alone = self.select('bond1', host_backup_paths={'bond-monitor': ['/etc/bond']})
        self.assertEqual((alone['kinds'], alone['errors']), (['bond-monitor'], []))
        conflict = self.select('bond1', bond_monitor_backup_paths=BOND, host_backup_paths={'bond-monitor': ['/other']})
        self.assertEqual(conflict['errors'], [{'kind': 'bond-monitor', 'reason': SEL.CONFLICT}])
        self.assertEqual(conflict['kinds'], [])
        narrowed = self.select(
            'both1', bond_monitor_backup_paths=BOND, certificate_backup_paths=CERT, host_backup_kinds=['certificates']
        )
        self.assertEqual(narrowed['kinds'], ['certificates'])
        self.assertEqual(narrowed['errors'], [{'kind': 'bond-monitor', 'reason': SEL.DESELECTED}])
        self.assertEqual(narrowed['deselected'], ['cron'])
        for kinds in (['unknown'], 'cron', ['cron', 'cron'], ['openwrt']):
            with self.subTest(kinds=kinds):
                invalid = self.select('linux1', host_backup_kinds=kinds)
                self.assertEqual(invalid['errors'], [{'kind': 'configuration', 'reason': SEL.INVALID_SELECTION}])
                self.assertEqual(invalid['kinds'], [])
        bad = self.select('linux1', host_backup_paths={'cron': None, 'x': [f'rel-{SENTINEL}']})
        self.assertEqual(bad['errors'], [{'kind': 'x', 'reason': SEL.INVALID_SOURCES}])
        self.assertNotIn(SENTINEL, json.dumps(bad['errors']))

    def test_legacy_settings_add_only_permitted_unset_keys(self):
        unset = dict.fromkeys(SEL.LEGACY_KEYS)
        values = {
            'backup_root': f'/mnt/{SENTINEL}',
            'bond_monitor_backup_paths': BOND,
            'backup_retention': {'bond-monitor': {'days': 3, 'weeks': 0, 'months': 0}},
            'controller_backup_paths': ['/srv'],
        }
        result = SEL.backup_legacy_settings(values, unset)
        self.assertEqual(result['errors'], [])
        self.assertEqual(set(result['apply']), {'backup_root', 'bond_monitor_backup_paths', 'backup_retention'})
        self.assertEqual(result['unused'], ['controller_backup_paths'])
        same = SEL.backup_legacy_settings(values, dict(unset, backup_root=f'/mnt/{SENTINEL}'))
        self.assertNotIn('backup_root', same['apply'])
        self.assertEqual(same['errors'], [])
        self.assertEqual(SEL.backup_legacy_settings({}, unset, 'absent')['used'], False)
        refused = {
            SEL.LEGACY_CONFLICT: (values, dict(unset, backup_root='/mnt/other')),
            SEL.LEGACY_UNKNOWN: ({**values, 'features': {'backup': False}}, unset),
            SEL.LEGACY_INVALID: ({'backup_root': f'relative-{SENTINEL}'}, unset),
        }
        for reason, (data, current) in refused.items():
            with self.subTest(reason):
                result = SEL.backup_legacy_settings(data, current)
                self.assertEqual((result['errors'], result['apply'], result['used']), ([reason], {}, False))
                self.assertNotIn(SENTINEL, json.dumps(result))
        for value in ({'x': {'days': 0, 'weeks': 0, 'months': 0}}, {'x': {'days': 1}}, ['/a']):
            self.assertEqual(
                SEL.backup_legacy_settings({'backup_retention': value}, unset)['errors'], [SEL.LEGACY_INVALID]
            )
        self.assertEqual(SEL.backup_legacy_settings(values, unset, 'unsafe')['errors'], [SEL.LEGACY_UNSAFE])
        selection = SEL.backup_host_selection(
            'bond1', GROUPS, {'bond_monitor_backup_paths': BOND, 'legacy_errors': [SEL.LEGACY_CONFLICT]}
        )
        self.assertEqual(selection['kinds'], [])
        self.assertIn({'kind': 'configuration', 'reason': SEL.LEGACY_CONFLICT}, selection['errors'])

    def test_coverage_summary_counts_without_names(self):
        results = {
            host: self.select(host, bond_monitor_backup_paths=BOND, certificate_backup_paths=CERT)
            for host in GROUPS['all']
        }
        full = SEL.backup_coverage_summary(GROUPS, results, 'all,localhost')
        self.assertEqual(full['problems'], [])
        self.assertEqual((full['expected_targets'], full['selected_targets']), (6, 6))
        self.assertEqual(
            full['legacy_groups']['bond_monitor_backup_hosts'], {'expected': 2, 'covered': 2, 'planned': 2}
        )
        partial = {host: results[host] for host in GROUPS['all_linux_systems']}
        outside = SEL.backup_coverage_summary(GROUPS, partial, f'all_linux_systems:typo-{SENTINEL}')
        self.assertEqual(outside['problems'], ['targets_outside_limit', 'unknown_limit_names'])
        self.assertEqual(outside['targets_outside_limit'], 3)
        self.assertEqual(SEL.backup_coverage_summary(GROUPS, {}, 'none')['problems'][0], 'no_targets')
        failed = dict(results, bond1=self.select('bond1'), linux1={'disabled': True})
        reasons = SEL.backup_coverage_summary(GROUPS, failed, 'all')['reasons']
        self.assertEqual(reasons, {SEL.DISABLED: 1, SEL.MISSING_PATHS: 1})
        empty = SEL.backup_coverage_summary(
            {'all': ['a'], 'all_linux_systems': ['a']},
            {'a': self.select('a', groups={'all_linux_systems': ['a']})},
            'a',
        )
        self.assertEqual(empty['problems'], [])
        self.assertEqual(empty['legacy_groups']['certificate_backup_hosts']['expected'], 0)
        for summary in (full, outside, empty):
            text = json.dumps(summary)
            for host in GROUPS['all']:
                self.assertNotIn(f'"{host}"', text)
            self.assertNotIn(SENTINEL, text)


CHECKER = """import json, sys
from pathlib import Path
base = Path(__file__).resolve().parents[2]
with open(base / 'checker-calls.log', 'a') as log:
    log.write('call\\n')
args = sys.argv[1:]
if args[:1] == ['--mount-fd']:
    args = args[2:]
args = [arg for arg in args if arg != '--read-only']
target = json.loads(sys.stdin.read()) if args == ['--target-stdin'] else {}
sys.exit(0 if target.get('path') == (base / 'expected-root').read_text() else 1)
"""


# Connection that refuses every use: a coverage run must never reach a host.
NO_CONNECTION = '''from ansible.errors import AnsibleConnectionFailure
from ansible.plugins.connection import ConnectionBase

DOCUMENTATION = """
name: allgm_no_connection
short_description: Refuse every host contact in tests
description: [Refuses every host contact.]
author: Allgm tests
"""


class Connection(ConnectionBase):
    transport = 'allgm_no_connection'

    def _connect(self):
        raise AnsibleConnectionFailure('host contact refused by the test')

    def exec_command(self, cmd, in_data=None, sudoable=True):
        raise AnsibleConnectionFailure('host contact refused by the test')

    def put_file(self, in_path, out_path):
        raise AnsibleConnectionFailure('host contact refused by the test')

    def fetch_file(self, in_path, out_path):
        raise AnsibleConnectionFailure('host contact refused by the test')

    def close(self):
        self._connected = False
'''


@unittest.skipUnless(ANSIBLE.is_file(), 'ansible-playbook from the test interpreter is required')
class BackupGroupsThroughControl(unittest.TestCase):
    """bin/control backup and backup --coverage in a synthetic controller with local test hosts."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='backup-groups-')
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / 'controller'
        ignore = shutil.ignore_patterns('__pycache__', '.ruff_cache', '.ansible', 'tests', '*.pyc')
        for name in ('bin', 'lib', 'scripts', 'playbooks', 'roles', 'artifacts', 'config'):
            shutil.copytree(ROOT / name, self.root / name, ignore=ignore, symlinks=True)
        shutil.copytree(ROOT / 'tools/callbacks', self.root / 'tools/callbacks', ignore=ignore)
        self.storage = self.tmp / f'mnt-{SENTINEL}'
        self.storage.mkdir()
        (self.tmp / 'expected-root').write_text(str(self.storage))
        checker = self.tmp / 'library/bin/backup-target-check'
        checker.parent.mkdir(parents=True)
        checker.write_text(CHECKER)
        checker.chmod(0o700)
        self.sources = self.tmp / f'src-{SENTINEL}'
        for name in ('bond', 'cert', 'scripte'):
            (self.sources / name).mkdir(parents=True)
            (self.sources / name / 'file.conf').write_text('synthetic\n')
        (self.root / 'inventory').mkdir()
        (self.root / 'inventory/group_vars').symlink_to('../group_vars', target_is_directory=True)
        (self.root / 'inventory/host_vars').symlink_to('../host_vars', target_is_directory=True)
        self.hosts = {name: f'{name}-{SENTINEL.lower()}' for name in ('linux', 'bond', 'cert', 'both')}
        self.write_inventory()
        self.settings('features: {backup: true}\n')
        (self.root / 'ansible.cfg').write_text(
            f'[defaults]\ninventory = inventory\nroles_path = roles\nhome = {self.tmp}/ansible-home\n'
            f'local_tmp = {self.tmp}/ansible-tmp\nremote_tmp = {self.tmp}/ansible-remote\n'
        )
        (self.tmp / 'connection_plugins').mkdir()
        (self.tmp / 'connection_plugins/allgm_no_connection.py').write_text(NO_CONNECTION)
        self.database = self.tmp / 'jobs.sqlite3'
        (self.root / 'config/script_jobs_controller.json').write_text(
            json.dumps({'database': str(self.database), 'notify_operations': False})
        )

    def settings(self, text):
        path = self.root / 'group_vars/all/settings.yml'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def write_inventory(self, bond_paths=True, extra=None, legacy=False):
        h = self.hosts
        local = {
            'ansible_connection': 'local',
            'ansible_become': False,
            'ansible_python_interpreter': sys.executable,
            'backup_remote_python': sys.executable,
            'backup_controller_library_root': str(self.tmp / 'library'),
            'backup_root': str(self.storage),
            'script_path': str(self.sources / 'scripte'),
        }
        bond_vars = {'bond_monitor_backup_paths': [str(self.sources / 'bond')]} if bond_paths else {}
        cert_vars = {'certificate_backup_paths': [str(self.sources / 'cert')]}
        if legacy:
            # Target and group paths come from playbooks/backup/vars/settings.yml instead.
            del local['backup_root']
            local['site_mount'] = str(self.storage)
            bond_vars, cert_vars = {}, {}
        inventory = {
            'all': {
                'vars': local,
                'children': {
                    'all_linux_systems': {'hosts': {h['linux']: {'host_backup_kinds': ['scripts']}, h['both']: {}}},
                    'all_script_hosts': {'hosts': {h['linux']: {}}},
                    'bond_monitor_backup_hosts': {'hosts': {h['bond']: {}, h['both']: {}}, 'vars': bond_vars},
                    'certificate_backup_hosts': {
                        'hosts': {h['cert']: {}, h['both']: {}},
                        'vars': cert_vars,
                    },
                    'unrelated': {'hosts': {'unrelated-host': {}}},
                    **(extra or {}),
                },
            }
        }
        (self.root / 'inventory/10_static.json').write_text(json.dumps(inventory))
        # Hosts of all_linux_systems would back up cron; keep the synthetic run to files that exist.
        host_vars = self.root / 'host_vars'
        host_vars.mkdir(exist_ok=True)
        (host_vars / f"{h['both']}.yml").write_text('host_backup_kinds: [bond-monitor, certificates]\n')

    def control(self, *args):
        env = {
            'PATH': os.pathsep.join((str(ANSIBLE.parent), '/usr/bin', '/bin', '/usr/sbin', '/sbin')),
            'HOME': str(self.tmp),
            'TMPDIR': str(self.tmp),
            'LANG': 'C.UTF-8',
            'ANSIBLE_NOCOLOR': '1',
            'PYTHONDONTWRITEBYTECODE': '1',
            'ANSIBLE_CONNECTION_PLUGINS': str(self.tmp / 'connection_plugins'),
        }
        result = subprocess.run(
            ['bash', str(self.root / 'bin/control'), *args],
            cwd=self.tmp,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        return result, result.stdout + result.stderr

    def snapshot(self):
        return sorted(
            (str(path.relative_to(self.tmp)), path.stat().st_mtime_ns if path.is_file() else 0)
            for path in self.tmp.rglob('*')
            if not {'ansible-home', 'ansible-tmp', 'ansible-remote'} & set(path.parts) and path.name != 'tmp'
        )

    def coverage(self, limit, *extra):
        # Every managed host gets an unusable connection: any host contact would fail the check.
        path = self.root / 'inventory/10_static.json'
        original = path.read_text()
        inventory = json.loads(original)

        def isolate(group):
            for variables in (group.get('hosts') or {}).values():
                variables['ansible_connection'] = 'allgm_no_connection'
            for child in (group.get('children') or {}).values():
                isolate(child)

        isolate(inventory['all'])
        path.write_text(json.dumps(inventory))
        before = self.snapshot()
        try:
            result, output = self.control('backup', '--limit', limit, '--coverage', *extra)
            after = self.snapshot()
        finally:
            path.write_text(original)
        # Status only: no host contact, mount check, archive, log, job record or other file.
        self.assertFalse((self.tmp / 'checker-calls.log').exists(), output)
        self.assertEqual(list(self.storage.iterdir()), [])
        self.assertFalse((self.root / 'logs').exists() and any((self.root / 'logs').iterdir()))
        self.assertFalse(self.database.exists())
        self.assertEqual([entry for entry in after if entry not in before and not entry[0].startswith('tmp')], [])
        self.assertNotIn(SENTINEL, output)
        self.assertNotIn(SENTINEL.lower(), output)
        self.assertNotIn('unrelated-host', output)
        return result, output

    def test_coverage_reports_the_planned_selection_without_values(self):
        result, output = self.coverage('all')
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('expected targets: 4, selected by --limit: 4', output)
        self.assertIn('bond_monitor_backup_hosts: 2/2 selected, 2 with planned kind', output)
        self.assertIn('certificate_backup_hosts: 2/2 selected, 2 with planned kind', output)
        self.assertIn('planned kinds: bond-monitor 2, certificates 2, scripts 1', output)
        self.assertIn('default kinds narrowed by host_backup_kinds: 3 (note)', output)
        self.assertIn('Result: OK', output)
        # Control: the same isolated hosts do fail a regular backup, so the check really reached none.
        path = self.root / 'inventory/10_static.json'
        inventory = json.loads(path.read_text())
        for group in inventory['all']['children'].values():
            for variables in (group.get('hosts') or {}).values():
                variables['ansible_connection'] = 'allgm_no_connection'
        path.write_text(json.dumps(inventory))
        result, output = self.control('backup', '--limit', 'all')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('host contact refused by the test', output)

    def test_manual_participation_only_excludes_scripts(self):
        variables = self.root / 'host_vars' / self.hosts['linux'] / 'site.yml'
        variables.parent.mkdir()
        variables.write_text('central_script_backup_enabled: false\ncentral_job_collection_enabled: true\n')
        result, output = self.coverage('all')
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('planned kinds: bond-monitor 2, certificates 2\n', output)
        self.assertIn('scripts excluded by central_script_backup_enabled: 1', output)

    def test_participation_command_previews_applies_and_inherits(self):
        host = self.hosts['linux']
        self.settings('features: {backup: true}\ncentral_job_collection_enabled: false\n')
        args = ('host-participation', '--host', host)
        path = self.root / 'host_vars' / host / 'controller-participation.yml'
        change = ('--script-backup', 'aus', '--job-collection', 'an')
        result, output = self.control(*args, *change)
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('Vorschau', output)
        self.assertFalse(path.exists())
        self.assertFalse((self.root / '.local').exists())

        result, output = self.control(*args, *change, '--apply')
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('Übernommen', output)
        self.assertIn('central_script_backup_enabled: false', path.read_text())
        self.assertIn('central_job_collection_enabled: true', path.read_text())
        backups = self.root / '.local/host-participation-backups'
        (backup,) = backups.iterdir()
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertEqual(backup.read_text(), '{}\n')

        result, output = self.control(*args, *change, '--apply')
        self.assertEqual(result.returncode, 0, output)
        self.assertEqual(list(backups.iterdir()), [backup])
        result, output = self.control(*args, '--script-backup', 'erben', '--job-collection', 'erben', '--apply')
        self.assertEqual(result.returncode, 0, output)
        self.assertFalse(path.exists())
        self.assertIn('Skriptbackup an', output)
        self.assertIn('Fehlerabfrage) aus', output)

        result, output = self.control('host-participation', '--host', 'all_script_hosts', *change, '--apply')
        self.assertNotEqual(result.returncode, 0, output)
        self.assertFalse((self.root / 'host_vars/all_script_hosts').exists())

    def test_participation_explains_legacy_exclusions_without_editing_them(self):
        host = self.hosts['linux']
        pattern = f'all_linux_systems:!{host}'
        controller = self.root / 'config/script_jobs_controller.json'
        controller.write_text(
            json.dumps(
                {'targets': pattern, 'failure_targets': 'all_script_hosts', 'separate_failure_jobs': ['fixture']}
            )
        )
        old = controller.read_bytes()
        settings = self.root / 'inventory/10_static.json'
        inventory = json.loads(settings.read_text())
        inventory['all']['children']['all_linux_systems']['hosts'][host]['host_backup_kinds'] = ['cron', 'fstab']
        settings.write_text(json.dumps(inventory))
        result, output = self.control(
            'host-participation', '--host', host, '--script-backup', 'an', '--job-collection', 'an', '--apply'
        )
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('host_backup_kinds enthält scripts nicht', output)
        self.assertIn('Sammler: Host außerhalb', output)
        self.assertIn('Tagesbericht: Host außerhalb', output)
        self.assertIn('Fehlerabfrage: Host im Grund-Zielmuster', output)
        self.assertEqual(controller.read_bytes(), old)
        self.assertEqual(json.loads(settings.read_text()), inventory)

    def test_coverage_fails_for_omitted_targets_unknown_names_and_empty_selection(self):
        result, output = self.coverage('all_linux_systems')
        self.assertEqual(result.returncode, 1, output)
        self.assertIn('expected targets outside --limit: 2', output)
        self.assertIn('Result: FAILED (targets_outside_limit)', output)
        result, output = self.coverage(f"all:typo-{SENTINEL.lower()}")
        self.assertEqual(result.returncode, 1, output)
        self.assertIn('unknown names in --limit: 1', output)
        result, output = self.coverage('unrelated')
        self.assertEqual(result.returncode, 1, output)
        self.assertIn('FAILED (no_targets)', output)
        result, output = self.coverage('all', '-e', 'x=1')
        self.assertEqual(result.returncode, 2, output)

    def test_coverage_fails_for_missing_paths_contradictions_and_disabled_hosts(self):
        self.write_inventory(bond_paths=False)
        result, output = self.coverage('all')
        self.assertEqual(result.returncode, 1, output)
        self.assertIn(f'not planned: {SEL.MISSING_PATHS}: 2', output)
        self.assertIn('bond_monitor_backup_hosts: 2/2 selected, 0 with planned kind', output)
        self.write_inventory()
        (self.root / 'host_vars' / f"{self.hosts['both']}.yml").write_text(
            'host_backup_kinds: [certificates]\nfeatures: {backup: true}\n'
        )
        (self.root / 'host_vars' / f"{self.hosts['cert']}.yml").write_text('features: {backup: false}\n')
        result, output = self.coverage('all')
        self.assertEqual(result.returncode, 1, output)
        self.assertIn(f'not planned: {SEL.DESELECTED}: 1', output)
        self.assertIn(f'not planned: {SEL.DISABLED}: 1', output)

    def test_empty_backup_groups_are_an_expected_skip(self):
        h = self.hosts
        inventory = {
            'all': {
                'vars': {'ansible_connection': 'local'},
                'children': {'all_linux_systems': {'hosts': {h['linux']: {'host_backup_kinds': ['cron']}}}},
            }
        }
        (self.root / 'inventory/10_static.json').write_text(json.dumps(inventory))
        result, output = self.coverage('all_linux_systems')
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('bond_monitor_backup_hosts: empty (expected skip)', output)
        self.assertIn('certificate_backup_hosts: empty (expected skip)', output)

    def test_unloaded_legacy_backup_vars_file_is_reported(self):
        legacy = self.root / 'playbooks/backup/vars/settings.yml'
        legacy.parent.mkdir()
        legacy.write_text(f'backup_root: /{SENTINEL}\n')
        result, output = self.coverage('all')
        self.assertEqual(result.returncode, 1, output)
        self.assertIn('legacy_backup_vars_file_not_loaded', output)

    def test_host_feature_map_without_backup_switch_follows_the_controller(self):
        (self.root / 'host_vars' / f"{self.hosts['bond']}.yml").write_text('features: {docker: true}\n')
        result, output = self.coverage('all')
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('bond_monitor_backup_hosts: 2/2 selected, 2 with planned kind', output)

    def test_regular_run_backs_up_group_kinds_only(self):
        result, output = self.control('backup', '--limit', 'all')
        self.assertEqual(result.returncode, 0, output)
        archives = self.storage / 'Confbackups/autobackup'
        h = self.hosts
        self.assertEqual(sorted(p.name for p in (archives / h['bond']).iterdir()), ['bond-monitor'])
        self.assertEqual(sorted(p.name for p in (archives / h['both']).iterdir()), ['bond-monitor'])
        self.assertEqual(sorted(p.name for p in (archives / h['linux']).iterdir()), ['scripts'])
        certs = self.storage / 'Cert/autobackup'
        self.assertEqual(sorted(p.name for p in certs.iterdir()), sorted([h['cert'], h['both']]))
        self.assertFalse((archives / h['cert']).exists())
        self.assertFalse((archives / 'unrelated-host').exists())
        self.assertNotIn(str(self.storage), output)
        self.assertNotIn(str(self.sources), output)
        # An explicit limit keeps other targets untouched.
        shutil.rmtree(self.storage / 'Confbackups')
        shutil.rmtree(self.storage / 'Cert')
        result, output = self.control('backup', '--limit', h['bond'])
        self.assertEqual(result.returncode, 0, output)
        self.assertEqual([p.name for p in archives.iterdir()], [h['bond']])
        self.assertFalse((self.storage / 'Cert').exists())

    def reset_artifacts(self):
        (self.tmp / 'checker-calls.log').unlink(missing_ok=True)
        self.database.unlink(missing_ok=True)
        shutil.rmtree(self.root / 'logs', ignore_errors=True)
        for entry in self.storage.iterdir():
            shutil.rmtree(entry) if entry.is_dir() else entry.unlink()

    def legacy(self, text, mode=0o600):
        path = self.root / 'playbooks/backup/vars/settings.yml'
        path.parent.mkdir(exist_ok=True)
        path.parent.chmod(0o750)
        path.write_text(text)
        path.chmod(mode)
        return path

    def legacy_text(self, **extra):
        lines = [
            "backup_root: '{{ site_mount }}'",
            f'bond_monitor_backup_paths: [{self.sources / "bond"}]',
            f'certificate_backup_paths: [{self.sources / "cert"}]',
            'backup_retention:',
            '  bond-monitor: {days: 3, weeks: 0, months: 0}',
            '  certificates: {days: 3, weeks: 0, months: 0}',
            'controller_backup_paths: [/srv/obsolete]',
        ]
        lines += [f'{key}: {value}' for key, value in extra.items()]
        return '\n'.join(lines) + '\n'

    def test_legacy_settings_file_drives_backup_preview_and_coverage_identically(self):
        self.write_inventory(legacy=True)
        self.legacy(self.legacy_text())
        result, output = self.coverage('all')
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('playbooks/backup/vars/settings.yml used for targets: 4', output)
        self.assertIn('planned kinds: bond-monitor 2, certificates 2, scripts 1', output)
        self.assertIn('legacy keys without effect (controller-backup replaces them): 4 (note)', output)
        result, output = self.control('backup', '--limit', 'all')
        self.assertEqual(result.returncode, 0, output)
        archives = self.storage / 'Confbackups/autobackup'
        h = self.hosts
        planned = {(host, kind) for host in archives.iterdir() for kind in (p.name for p in host.iterdir())} | {
            (host.name, 'certificates') for host in (self.storage / 'Cert/autobackup').iterdir()
        }
        self.assertEqual(
            {(getattr(host, 'name', host), kind) for host, kind in planned},
            {
                (h['bond'], 'bond-monitor'),
                (h['both'], 'bond-monitor'),
                (h['linux'], 'scripts'),
                (h['cert'], 'certificates'),
                (h['both'], 'certificates'),
            },
        )
        self.assertNotIn(SENTINEL, output.replace(SENTINEL.lower(), ''))
        result, output = self.control('backup-retention-preview', '--limit', 'all')
        self.assertEqual(result.returncode, 0, output)
        self.assertNotIn(str(self.storage), output)
        logs = ''.join(path.read_text(errors='replace') for path in (self.root / 'logs').glob('*.log'))
        database = self.database.read_bytes().decode('utf-8', 'replace') if self.database.exists() else ''
        for text in (logs, database):
            self.assertNotIn(str(self.storage), text)
            self.assertNotIn(str(self.sources), text)

    def test_private_settings_may_add_source_but_not_another_target(self):
        self.write_inventory(legacy=True)
        self.legacy(self.legacy_text())
        local = self.root / '.local/controller-settings.yml'
        local.parent.mkdir(mode=0o700, exist_ok=True)
        local.write_text(
            'schema: 1\nsettings: {backup_target_source: "//nas.example.invalid/x", backup_target_fstype: cifs}\n'
        )
        local.chmod(0o600)
        result, output = self.coverage('all')
        self.assertEqual(result.returncode, 0, output)
        local.write_text(f'schema: 1\nsettings: {{backup_root: /mnt/other-{SENTINEL}}}\n')
        result, output = self.coverage('all')
        self.assertEqual(result.returncode, 1, output)
        self.assertIn('legacy_backup_vars_file_not_loaded', output)
        self.assertIn('Legacy backup settings differ from the inventory or private settings', output)
        local.write_text(f'schema: 1\nsettings: {{backup_root: {self.storage}}}\n')
        result, output = self.coverage('all')
        self.assertEqual(result.returncode, 0, output)

    def test_unsafe_or_invalid_legacy_settings_are_refused_without_values(self):
        self.write_inventory(legacy=True)
        cases = {
            'group-writable': (self.legacy_text(), 0o664, 'Legacy backup settings file is not a private regular file'),
            'foreign key': (self.legacy_text(features='{backup: false}'), 0o600, 'keys outside the backup contract'),
            'unresolvable': (
                self.legacy_text().replace('site_mount', f'missing_{SENTINEL.lower().replace("-", "_")}'),
                0o600,
                'cannot be resolved',
            ),
            'relative target': (
                self.legacy_text().replace("'{{ site_mount }}'", f'relative-{SENTINEL}'),
                0o600,
                'invalid value',
            ),
            'inventory conflict': (self.legacy_text(openwrt_backup_user='root'), 0o600, None),
        }
        for name, (text, mode, reason) in cases.items():
            with self.subTest(name):
                self.reset_artifacts()
                self.legacy(text, mode)
                if name == 'inventory conflict':
                    self.write_inventory()  # inventory also defines backup_root and paths, differently resolved
                    self.legacy(text.replace("'{{ site_mount }}'", f'/mnt/elsewhere-{SENTINEL}'), mode)
                    reason = 'differ from the inventory'
                result, output = self.coverage('all')
                self.assertEqual(result.returncode, 1, output)
                self.assertIn('legacy_backup_vars_file_not_loaded', output)
                self.assertIn(reason, output)
                result, output = self.control('backup', '--limit', 'all')
                self.assertNotEqual(result.returncode, 0, output)
                self.assertFalse((self.storage / 'Confbackups').exists())
                self.assertFalse((self.storage / 'Cert').exists())
                self.assertNotIn(SENTINEL, output)
                self.assertNotIn(str(self.sources), output)
                self.write_inventory(legacy=True)
        self.reset_artifacts()
        link = self.root / 'playbooks/backup/vars/settings.yml'
        link.unlink()
        target = self.tmp / 'elsewhere.yml'
        target.write_text(self.legacy_text())
        target.chmod(0o600)
        link.symlink_to(target)
        result, output = self.coverage('all')
        self.assertEqual(result.returncode, 1, output)
        self.assertIn('not a private regular file', output)

    def test_addon_playbook_uses_the_same_legacy_settings_through_control(self):
        self.write_inventory(legacy=True)
        self.legacy(self.legacy_text())
        playbook = self.root / 'addons/Fixture/playbooks/collect.yml'
        playbook.parent.mkdir(parents=True)
        result_file = self.tmp / 'addon-result.txt'
        playbook.write_text(
            '- hosts: bond_monitor_backup_hosts\n  gather_facts: false\n  vars:\n'
            '    backup_project_root: "{{ lookup(\'ansible.builtin.env\', \'ANSIBLE_PROJECT_ROOT\') }}"\n'
            '  tasks:\n'
            '    - ansible.builtin.include_tasks:\n'
            '        "{{ backup_project_root }}/playbooks/backup/tasks/load_defaults.yml"\n'
            '    - ansible.builtin.copy:\n'
            f'        dest: "{result_file}-{{{{ inventory_hostname }}}}"\n'
            f'        content: "{{{{ (backup_root == \'{self.storage}\') | string }}}}"\n'
            '      delegate_to: localhost\n      no_log: true\n'
        )
        command = {
            'name': 'fixture-collect',
            'description': 'Synthetic add-on collector using the shared backup defaults',
            'handler': 'bin/control.d/fixture-collect.sh',
        }
        (self.root / 'bin/control.d/fixture-collect.json').write_text(json.dumps({'schema': 1, 'commands': [command]}))
        handler = self.root / 'bin/control.d/fixture-collect.sh'
        handler.write_text(
            '#!/usr/bin/env bash\nset -euo pipefail\nsource "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"\n'
            'run_playbook_logged fixture-collect addons/Fixture/playbooks/collect.yml "$@"\n'
        )
        handler.chmod(0o700)
        result, output = self.control('fixture-collect', '--limit', 'bond_monitor_backup_hosts')
        self.assertEqual(result.returncode, 0, output)
        for host in (self.hosts['bond'], self.hosts['both']):
            self.assertEqual(Path(f'{result_file}-{host}').read_text(), 'True')
        self.assertNotIn(str(self.storage), output)

    def test_regular_run_reports_missing_paths_and_continues(self):
        self.write_inventory(bond_paths=False)
        notice = self.tmp / 'notice.txt'
        env = dict(
            os.environ,
            ANSIBLE_CONFIG=str(self.root / 'ansible.cfg'),
            ANSIBLE_CALLBACK_PLUGINS=str(self.root / 'tools/callbacks'),
            ANSIBLE_CALLBACKS_ENABLED='script_job_results',
            ALLGM_OPERATION_NOTICE_FILE=str(notice),
            ALLGM_BACKUP_FEATURE_GATE='1',
            SCRIPT_JOBS_CALLBACK='0',
            TMPDIR=str(self.tmp),
        )
        result = subprocess.run(
            [str(ANSIBLE), str(self.root / 'playbooks/backup/backup_all.yml'), '--limit', 'all'],
            cwd=self.root,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 2, output)
        text = notice.read_text()
        self.assertIn(f"{self.hosts['bond']}: Backup bond-monitor: {SEL.MISSING_PATHS}", text)
        self.assertNotIn(str(self.sources), text + output)
        certs = self.storage / 'Cert/autobackup'
        self.assertEqual(sorted(p.name for p in certs.iterdir()), sorted([self.hosts['cert'], self.hosts['both']]))
