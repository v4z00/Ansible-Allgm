"""Run the script_jobs role locally with a fixture-only crontab executable."""

import grp
import hashlib
import json
import os
import pwd
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
ANSIBLE = Path(sys.executable).with_name('ansible-playbook')


@unittest.skipUnless(ANSIBLE.is_file(), 'ansible-playbook from the test interpreter is required')
class CronIsolation(unittest.TestCase):
    def test_foreign_cron_does_not_block_independent_jobs_or_roles(self):
        with tempfile.TemporaryDirectory(prefix='cron-isolation-') as tmp:
            root = Path(tmp)
            source = root / 'source/fixture'
            target = root / 'target'
            fake_bin = root / 'bin'
            fake_bin.mkdir()
            (fake_bin / 'python3').symlink_to(sys.executable)
            fake_crontab = fake_bin / 'crontab'
            fake_crontab.write_text(
                """#!/bin/sh
set -eu
while [ "$#" -gt 0 ]; do
    case "$1" in
        -u) shift ;;
        -l) list=yes ;;
        *) input=$1 ;;
    esac
    shift
done
if [ "${list:-}" = yes ]; then
    cat "$FIXTURE_CRONTAB"
else
    if [ "$input" = - ]; then entries=$(cat); else entries=$(cat "$input"); fi
    case "$entries" in *'#Ansible: script-jobs:cannot-write'*) exit 42 ;; esac
    printf '%s\\n' "$entries" > "$FIXTURE_CRONTAB"
fi
"""
            )
            fake_crontab.chmod(0o700)

            secret = 'fixture-cron-secret'
            blocked_legacy = '/old/blocked-fixture.sh --explicit'
            blocked_entries = f'6 2 * * * /foreign/blocked-fixture.sh --token {secret}\n7 2 * * * {blocked_legacy}\n'
            unrelated = '11 6 * * * /foreign/unrelated-fixture.sh\n'
            migrating_legacy = '/old/migrating-fixture.sh --exact'
            crontab = root / 'fixture.cron'
            crontab.write_text(
                blocked_entries
                + unrelated
                + f'8 2 * * * {migrating_legacy}\n'
                + '#Ansible: script-jobs:managed\n9 2 * * * /somewhere/managed-fixture.sh --old\n'
            )
            jobs = [
                {'name': 'blocked', 'legacy_command': blocked_legacy, 'args': [secret]},
                {'name': 'cannot-write'},
                {'name': 'migrating', 'legacy_command': migrating_legacy},
                {'name': 'managed', 'args': ['--updated']},
                {'name': 'backup', 'backup_targets': [{'path': str(source), 'fstype': 'nfs4'}]},
            ]
            manifest = []
            for job in jobs:
                job['script'] = job['name'] + '-fixture.sh'
                job['cron'] = {'minute': '15', 'hour': '4', 'weekday': '2'}
            for name in ['config/common.json', *(job['script'] for job in jobs)]:
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('{}\n' if name.endswith('.json') else '#!/bin/sh\nexit 0\n')
                manifest.append(
                    {
                        'path': name,
                        'kind': 'config' if name.endswith('.json') else 'script',
                        'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                    }
                )
            (source / 'deployment.json').write_text(json.dumps({'files': manifest}))
            target.mkdir()
            blocked_script = target / jobs[0]['script']
            blocked_script.write_text('#!/bin/sh\nexit 1\n')

            marker_role = root / 'roles/independent/tasks'
            marker_role.mkdir(parents=True)
            (marker_role / 'main.yml').write_text(
                '- ansible.builtin.set_fact:\n    fixture_independent_role_finished: true\n'
            )
            result_path = root / 'result.json'
            notice_path = root / 'notice.txt'
            notice_path.touch()
            report_tasks = yaml.safe_load((ROOT / 'playbooks/scripts/deploy_jobs.yml').read_text())[0]['post_tasks']
            play = {
                'hosts': 'fixture',
                'connection': 'local',
                'gather_facts': False,
                'environment': {'PATH': f'{fake_bin}:{os.defpath}', 'FIXTURE_CRONTAB': str(crontab)},
                'vars': {
                    'ansible_python_interpreter': sys.executable,
                    'script_jobs_source_root': str(source.parent),
                    'script_jobs_target_root': str(target),
                    'script_jobs_database_path': str(root / 'data/jobs.db'),
                    'script_jobs_owner': pwd.getpwuid(os.getuid()).pw_name,
                    'script_jobs_group': grp.getgrgid(os.getgid()).gr_name,
                    'script_jobs': jobs,
                },
                'roles': ['script_jobs', 'independent'],
                'post_tasks': [
                    {'ansible.builtin.assert': {'that': 'fixture_independent_role_finished'}},
                    {
                        'ansible.builtin.copy': {
                            'content': '{{ script_jobs_a10_failures | default([]) | to_json }}',
                            'dest': str(result_path),
                            'mode': '0600',
                        }
                    },
                ]
                + report_tasks,
            }
            playbook = root / 'play.yml'
            playbook.write_text(json.dumps([play]))
            config = root / 'ansible.cfg'
            config.write_text(
                f'[defaults]\nroles_path={ROOT / "roles"}:{root / "roles"}\n'
                f'local_tmp={root / "local-tmp"}\nremote_tmp={root / "remote-tmp"}\n'
            )
            outcome = subprocess.run(
                [str(ANSIBLE), str(playbook), '-i', 'fixture,', '-l', 'fixture'],
                env=dict(
                    os.environ,
                    ANSIBLE_CONFIG=str(config),
                    ANSIBLE_CALLBACK_PLUGINS=str(ROOT / 'tools/callbacks'),
                    ANSIBLE_CALLBACKS_ENABLED='script_job_results',
                    ALLGM_OPERATION_NOTICE_FILE=str(notice_path),
                    SCRIPT_JOBS_CALLBACK='0',
                ),
                capture_output=True,
                text=True,
                timeout=120,
            )
            output = outcome.stdout + outcome.stderr
            self.assertNotIn(secret, output)
            self.assertEqual(outcome.returncode, 2, output)
            self.assertIn('A10 · Cron blocked: Cron conflict', output)
            notice = notice_path.read_text()
            self.assertIn('fixture: A10 · Cron blocked: Cron conflict', notice)
            self.assertIn('A10 · Cron cannot-write: Could not write', notice)
            self.assertNotIn(secret, notice)
            failures = json.loads(result_path.read_text())
            self.assertNotIn(secret, json.dumps(failures))
            self.assertEqual([failure['job'] for failure in failures], ['blocked', 'cannot-write'])
            self.assertTrue(all(failure['status'] == 'failed' and failure['reason'] for failure in failures))

            resulting_cron = crontab.read_text()
            self.assertIn(blocked_entries, resulting_cron)
            self.assertIn(unrelated, resulting_cron)
            self.assertNotIn('#Ansible: script-jobs:blocked', resulting_cron)
            self.assertNotIn('#Ansible: script-jobs:cannot-write', resulting_cron)
            self.assertNotIn(migrating_legacy, resulting_cron)
            self.assertIn(
                f'#Ansible: script-jobs:migrating\n15 4 * * 2 {target}/migrating-fixture.sh\n', resulting_cron
            )
            self.assertIn(
                f'#Ansible: script-jobs:managed\n15 4 * * 2 {target}/managed-fixture.sh --updated\n', resulting_cron
            )
            self.assertEqual(blocked_script.read_text(), '#!/bin/sh\nexit 1\n')
            self.assertTrue((target / 'migrating-fixture.sh').is_file())
            self.assertTrue((target / 'managed-fixture.sh').is_file())
            command = resulting_cron.split('#Ansible: script-jobs:backup\n', 1)[1].splitlines()[0]
            command = command.removeprefix('15 4 * * 2 ')
            self.assertIn('--backup-targets-file', command)
            targets = target / 'config/backup-targets.d/backup.json'
            self.assertEqual(json.loads(targets.read_text()), {'backup': jobs[-1]['backup_targets']})
            run = subprocess.run(
                ['/bin/sh', '-c', command],
                env=dict(os.environ, PATH=f'{fake_bin}:{os.defpath}'),
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(run.returncode, 1, run.stderr)
            self.assertIn('Backup job not started', run.stderr)
            self.assertFalse((source / '.mount_ok').exists())

    def test_exact_legacy_entry_survives_a_failed_replacement(self):
        """A mapped legacy job is removed only after its replacement is in place."""
        with tempfile.TemporaryDirectory(prefix='cron-legacy-') as tmp:
            root = Path(tmp)
            source = root / 'source/fixture'
            target = root / 'target'
            fake_bin = root / 'bin'
            fake_bin.mkdir()
            (fake_bin / 'python3').symlink_to(sys.executable)
            # Fixture crontab: refuses any write that adds the "unwritable" entry,
            # and any guard (stdin) write that would drop the "stuck" legacy line.
            fake_crontab = fake_bin / 'crontab'
            fake_crontab.write_text(
                f'#!{sys.executable}\n'
                + """import os, sys
from pathlib import Path
args = [a for a in sys.argv[1:] if a != '-u']
store = Path(os.environ['FIXTURE_CRONTAB'])
if '-l' in args:
    sys.stdout.write(store.read_text())
    sys.exit(0)
source = args[-1]
entries = sys.stdin.read() if source == '-' else Path(source).read_text()
if '#Ansible: script-jobs:unwritable' in entries:
    sys.exit(42)
if source == '-' and '/old/stuck-fixture.sh --exact' not in entries:
    sys.exit(43)
store.write_text(entries)
"""
            )
            fake_crontab.chmod(0o700)
            legacy = {name: f'/old/{name}-fixture.sh --exact' for name in ('unwritable', 'stuck', 'migrating')}
            foreign = '11 6 * * * /foreign/unrelated-fixture.sh\n'
            crontab = root / 'fixture.cron'
            crontab.write_text(
                foreign
                + f'1 1 * * * {legacy["unwritable"]}\n'
                + f'2 2 * * * {legacy["stuck"]}\n'
                + f'#Ansible: migrating\n3 3 * * * {legacy["migrating"]}\n'
            )
            jobs = [{'name': name, 'legacy_command': command} for name, command in legacy.items()]
            manifest = []
            for job in jobs:
                job['script'] = job['name'] + '-fixture.sh'
                job['cron'] = {'minute': '15', 'hour': '4', 'weekday': '2'}
            for name in ['config/common.json', *(job['script'] for job in jobs)]:
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('{}\n' if name.endswith('.json') else '#!/bin/sh\nexit 0\n')
                manifest.append(
                    {
                        'path': name,
                        'kind': 'config' if name.endswith('.json') else 'script',
                        'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                    }
                )
            (source / 'deployment.json').write_text(json.dumps({'files': manifest}))
            target.mkdir()
            result_path = root / 'result.json'
            play = {
                'hosts': 'fixture',
                'connection': 'local',
                'gather_facts': False,
                'environment': {'PATH': f'{fake_bin}:{os.defpath}', 'FIXTURE_CRONTAB': str(crontab)},
                'vars': {
                    'ansible_python_interpreter': sys.executable,
                    'script_jobs_source_root': str(source.parent),
                    'script_jobs_target_root': str(target),
                    'script_jobs_database_path': str(root / 'data/jobs.db'),
                    'script_jobs_owner': pwd.getpwuid(os.getuid()).pw_name,
                    'script_jobs_group': grp.getgrgid(os.getgid()).gr_name,
                    'script_jobs': jobs,
                },
                'roles': ['script_jobs'],
                'post_tasks': [
                    {
                        'ansible.builtin.copy': {
                            'content': '{{ script_jobs_a10_failures | default([]) | to_json }}',
                            'dest': str(result_path),
                            'mode': '0600',
                        }
                    },
                ],
            }
            playbook = root / 'play.yml'
            playbook.write_text(json.dumps([play]))
            config = root / 'ansible.cfg'
            config.write_text(
                f'[defaults]\nroles_path={ROOT / "roles"}\n'
                f'local_tmp={root / "local-tmp"}\nremote_tmp={root / "remote-tmp"}\n'
            )
            outcome = subprocess.run(
                [str(ANSIBLE), str(playbook), '-i', 'fixture,', '-l', 'fixture'],
                env=dict(os.environ, ANSIBLE_CONFIG=str(config), SCRIPT_JOBS_CALLBACK='0'),
                capture_output=True,
                text=True,
                timeout=120,
            )
            output = outcome.stdout + outcome.stderr
            self.assertEqual(outcome.returncode, 0, output)
            failures = {failure['job']: failure['reason'] for failure in json.loads(result_path.read_text())}
            self.assertEqual(sorted(failures), ['stuck', 'unwritable'], output)
            resulting_cron = crontab.read_text()
            self.assertIn(foreign, resulting_cron)
            # Failed replacements keep the exactly mapped legacy job running alone.
            self.assertIn(f'1 1 * * * {legacy["unwritable"]}\n', resulting_cron)
            self.assertIn(f'2 2 * * * {legacy["stuck"]}\n', resulting_cron)
            self.assertNotIn('#Ansible: script-jobs:unwritable', resulting_cron)
            self.assertNotIn('#Ansible: script-jobs:stuck', resulting_cron)
            self.assertIn('previous crontab restored', failures['stuck'])
            # A successful replacement drops the legacy line together with its old marker.
            self.assertNotIn(legacy['migrating'], resulting_cron)
            self.assertNotIn('#Ansible: migrating\n', resulting_cron)
            self.assertIn(
                f'#Ansible: script-jobs:migrating\n15 4 * * 2 {target}/migrating-fixture.sh\n', resulting_cron
            )
