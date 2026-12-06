"""Controller-only deployment checks; no remote Windows actions are executed."""

import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WindowsDeployment(unittest.TestCase):
    def test_profile_task_plan_preserves_ordered_jobs_without_child_triggers(self):
        from ansible.errors import AnsibleFilterError

        module = load('windows_profiles', 'roles/windows_script_profiles/filter_plugins/windows_profiles.py')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            script = b'Write-Output "test"\n'
            for name in ('parent', 'child-one', 'child-two'):
                folder = root / name
                folder.mkdir()
                (folder / 'run.ps1').write_bytes(script)
                (folder / 'deployment.json').write_text(
                    json.dumps(
                        {'schema': 1, 'files': [{'path': 'run.ps1', 'sha256': hashlib.sha256(script).hexdigest()}]}
                    )
                )

            profiles = {
                'parent': {
                    'task': {
                        'script': 'run.ps1',
                        'triggers': [{'type': 'daily'}],
                        'additional_profiles': ['child-two', 'child-one'],
                    }
                },
                'child-one': {'task': {'script': 'run.ps1', 'on_demand': True}},
                'child-two': {'task': {'script': 'run.ps1', 'on_demand': True}},
            }
            planned = module.plan(profiles, ['child-one', 'child-two', 'parent'], root, 'local')
            self.assertEqual(planned[-1]['task']['additional_profiles'], ['child-two', 'child-one'])
            self.assertEqual(planned[0]['task']['triggers'], [])
            self.assertTrue(planned[0]['task']['on_demand'])
            with self.assertRaisesRegex(AnsibleFilterError, 'follow their on-demand profiles'):
                module.plan(profiles, ['parent', 'child-one', 'child-two'], root, 'local')
            profiles['child-one']['task']['principal'] = 'another-account'
            with self.assertRaisesRegex(AnsibleFilterError, 'calling task'):
                module.plan(profiles, ['child-one', 'child-two', 'parent'], root, 'local')

    def test_security_channel_filter_never_copies_unselected_credentials(self):
        module = load('security_configuration', 'roles/script_security_alerts/filter_plugins/security_config.py')
        source = {
            'MAIL_TO': 'receiver@example.invalid',
            'BOT_TOKEN': '12345:synthetic-token',
            'CHAT_ID': '-12345',
            'SMTP_HOST': 'relay.example.invalid',
            'SMTP_FROM': 'sender@example.invalid',
            'SMTP_TLS': 'none',
            'SMTP_AUTH': 'none',
            'SMTP_USERNAME': 'unused',
            'SMTP_PASSWORD': 'must-not-copy',
        }
        mail = module.configuration(source, ['mail'], True)
        self.assertNotIn('BOT_TOKEN', mail)
        self.assertNotIn('SMTP_PASSWORD', mail)
        self.assertEqual(mail['SMTP_PORT'], 25)
        telegram = module.configuration(source, ['telegram'], True)
        self.assertEqual(set(telegram), {'SECURITY_CHANNELS', 'BOT_TOKEN', 'CHAT_ID'})
        with self.assertRaises(ValueError):
            module.configuration({**source, 'SMTP_TLS': 'tls'}, ['mail'], True)

    def test_default_security_channels_preserve_legacy_and_prefer_mail_for_new_hosts(self):
        binary = Path(sys.executable).with_name('ansible-playbook')
        if not binary.exists():
            self.skipTest('Ansible required')
        role = ROOT / 'roles/script_security_alerts'
        defaults = yaml.safe_load((role / 'defaults/main.yml').read_text())
        defaults.pop('script_security_config')
        tasks = yaml.safe_load((role / 'tasks/main.yml').read_text())[:4]
        tasks.append(
            {
                'ansible.builtin.assert': {
                    'that': [
                        'security_runtime_config.notification_routes.security_alert == expected_channels',
                        "(security_runtime_config.notification_channels.mail.to is defined) == "
                        "('mail' in expected_channels)",
                        "(security_runtime_config.notification_channels.telegram.bot_token is defined) == "
                        "('telegram' in expected_channels)",
                    ],
                },
            }
        )
        legacy = {
            'MAIL_TO': 'recipient@example.invalid',
            'BOT_TOKEN': '12345:synthetic-token',
            'CHAT_ID': '-12345',
        }
        mail = {
            'enabled': True,
            'to': 'recipient@example.invalid',
            'smtp': {'host': 'relay.example.invalid', 'sender': 'reports@example.invalid'},
        }
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            inventory = root / 'inventory.yml'
            inventory.write_text(
                yaml.safe_dump(
                    {
                        'all': {
                            'children': {
                                'all_windows_systems': {
                                    'hosts': {
                                        'windows_legacy': {
                                            'script_security_config': legacy,
                                            'expected_channels': ['telegram'],
                                        },
                                        'windows_mail': {
                                            'script_security_config': {},
                                            'notification_channels': {'mail': mail},
                                            'expected_channels': ['mail'],
                                        },
                                    }
                                },
                                'all_linux_systems': {
                                    'hosts': {
                                        'linux_legacy': {
                                            'script_security_config': legacy,
                                            'expected_channels': ['mail', 'telegram'],
                                        },
                                        'linux_mail': {
                                            'script_security_config': {},
                                            'notification_channels': {'mail': mail},
                                            'expected_channels': ['mail'],
                                        },
                                    }
                                },
                            }
                        },
                    }
                )
            )
            playbook = root / 'playbook.yml'
            playbook.write_text(
                yaml.safe_dump(
                    [
                        {
                            'hosts': 'all',
                            'connection': 'local',
                            'gather_facts': False,
                            'vars': {**defaults, 'script_security_enabled': True},
                            'tasks': tasks,
                        }
                    ]
                )
            )
            environment = {
                **os.environ,
                'ANSIBLE_LOCAL_TEMP': str(root / 'tmp'),
                'ANSIBLE_ROLES_PATH': str(ROOT / 'roles'),
            }
            result = subprocess.run(
                [str(binary), '-i', str(inventory), '--limit', 'all', str(playbook)],
                env=environment,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn('synthetic-token', result.stdout + result.stderr)

    def test_security_tasks_follow_the_installed_windows_library_paths(self):
        binary = Path(sys.executable).with_name('ansible-playbook')
        if not binary.exists():
            self.skipTest('Ansible required')
        tasks_dir = ROOT / 'roles/script_security_alerts/tasks'
        windows = yaml.safe_load((tasks_dir / 'windows.yml').read_text())
        logoff = yaml.safe_load((tasks_dir / 'windows-logoff.yml').read_text())
        library = next(task for task in windows if 'ansible.builtin.include_role' in task)
        retry = next(
            task['community.windows.win_scheduled_task']
            for task in windows
            if 'community.windows.win_scheduled_task' in task
        )
        watcher = logoff[1]['community.windows.win_scheduled_task']
        initializer = logoff[0]['ansible.windows.win_command']['argv']
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            role = root / 'roles/windows_script_library'
            (role / 'tasks').mkdir(parents=True)
            (role / 'tasks/main.yml').write_text('[]\n')
            (role / 'defaults').mkdir()
            (role / 'defaults/main.yml').write_bytes(
                (ROOT / 'roles/windows_script_library/defaults/main.yml').read_bytes()
            )
            playbook = root / 'playbook.yml'
            playbook.write_text(
                yaml.safe_dump(
                    [
                        {
                            'hosts': 'localhost',
                            'connection': 'local',
                            'gather_facts': False,
                            'vars': {
                                'windows_script_root': r'D:\Managed Scripts',
                                'windows_state_root': r'E:\Job State',
                                'launcher': r'D:\Managed Scripts\bin\script-jobs.ps1',
                                'sqlite': r'D:\Managed Scripts\runtime\sqlite3.exe',
                                'database': r'E:\Job State\jobs.sqlite3',
                                'config': r'E:\Job State\config\security.json',
                            },
                            'tasks': [
                                library,
                                {
                                    'ansible.builtin.assert': {
                                        'that': [
                                            'launcher in initialize',
                                            'sqlite in initialize',
                                            'database in initialize',
                                            (
                                                'launcher in retry and sqlite in retry and database in retry and '
                                                'config in retry'
                                            ),
                                            (
                                                'launcher in watch and sqlite in watch and database in watch and '
                                                'config in watch'
                                            ),
                                        ]
                                    },
                                    'vars': {
                                        'initialize': initializer,
                                        'retry': retry['actions'][0]['arguments'],
                                        'watch': watcher['actions'][0]['arguments'],
                                        'windows_powershell_exe': 'powershell.exe',
                                    },
                                },
                            ],
                        }
                    ]
                )
            )
            environment = {
                **os.environ,
                'ANSIBLE_LOCAL_TEMP': str(root / 'tmp'),
                'ANSIBLE_ROLES_PATH': str(root / 'roles'),
            }
            result = subprocess.run(
                [str(binary), '-i', 'localhost,', str(playbook)], env=environment, capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_public_library_allowlist_excludes_runtime_binaries_and_configs(self):
        module = load('staging_public_windows', 'update_check/staging_manifest.py')
        for path in (
            'artifacts/script-library/windows/lib/ScriptLibrary.psm1',
            'artifacts/script-library/windows/lib/functions/Start-ScriptJob.ps1',
            'artifacts/script-library/lib/data/job-schema.sql',
        ):
            self.assertTrue(module.allowed(path), path)
        for path in (
            'artifacts/sqlite/windows/sqlite3.exe',
            'artifacts/script-library/windows/config/security.json',
            'artifacts/script-library/windows/lib/functions/../secrets.ps1',
        ):
            self.assertFalse(module.allowed(path), path)

    def test_windows_and_linux_path_assertions_in_real_ansible(self):
        binary = Path(sys.executable).with_name('ansible-playbook')
        if not binary.exists():
            self.skipTest('Ansible required')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tasks = yaml.safe_load((ROOT / 'roles/windows_bootstrap/tasks/main.yml').read_text())
            checks = next(task['ansible.builtin.assert']['that'] for task in tasks if 'ansible.builtin.assert' in task)
            defaults = yaml.safe_load((ROOT / 'roles/windows_bootstrap/defaults/main.yml').read_text())
            play = [
                {
                    'hosts': 'localhost',
                    'connection': 'local',
                    'gather_facts': False,
                    'vars': {**defaults, 'ansible_facts': {'os_family': 'Windows'}},
                    'tasks': [{'ansible.builtin.assert': {'that': checks}}],
                }
            ]
            path = root / 'assert.yml'
            path.write_text(yaml.safe_dump(play))
            result = subprocess.run(
                [str(binary), '-i', 'localhost,', str(path)],
                env={**os.environ, 'ANSIBLE_LOCAL_TEMP': str(root / 'tmp')},
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_new_playbooks_and_generated_collector_parse_in_ansible(self):
        binary = Path(sys.executable).with_name('ansible-playbook')
        if not binary.exists():
            self.skipTest('Ansible required')
        tree = ast.parse((ROOT / 'scripts/job_console.py').read_text())
        collector = next(
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'PLAY' for t in node.targets)
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            query = root / 'query.yml'
            query.write_text(collector)
            paths = list((ROOT / 'playbooks/windows').glob('*.yml')) + [
                ROOT / 'playbooks/scripts/security_alerts.yml',
                ROOT / 'playbooks/scripts/checkmk_jobs.yml',
                ROOT / 'playbooks/scripts/show_status.yml',
                query,
            ]
            env = {**os.environ, 'ANSIBLE_LOCAL_TEMP': str(root / 'tmp'), 'ANSIBLE_ROLES_PATH': str(ROOT / 'roles')}
            for path in paths:
                with self.subTest(playbook=path.name):
                    result = subprocess.run(
                        [str(binary), '-i', 'localhost,', '--syntax-check', '-e', 'job_targets=localhost', str(path)],
                        env=env,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
