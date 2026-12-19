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
