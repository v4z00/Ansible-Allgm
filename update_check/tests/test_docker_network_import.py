"""Exercise the real Control/Ansible import with synthetic targets and Docker."""

import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]
ANSIBLE = shutil.which('ansible-playbook')
SECRET = 'SYNTHETIC-PRIVATE-DOCKER-LABEL'
MAC = 'mail-net'
MANAGED = 'bridge-example'

DOCKER = """
import json, os, re, sys
from pathlib import Path

args = sys.argv[1:]
with open(os.environ['DOCKER_TRACE'], 'a') as trace:
    trace.write(json.dumps(args) + '\\n')
rows = json.loads(Path(os.environ['DOCKER_DATA']).read_text())
if args[:2] == ['network', 'ls']:
    if '--filter' in args:
        pattern = args[args.index('--filter') + 1].split('=', 1)[1]
        rows = [row for row in rows if re.search(pattern, row['Name'])]
    print('\\n'.join(row['Id'] for row in rows))
elif args[:2] == ['network', 'inspect']:
    value = args[-1]
    matches = [row for row in rows if value in (row['Id'], row['Name'])]
    if not matches:
        sys.exit(1)
    if '--format' in args:
        print(json.dumps({'Name': matches[0]['Name'], 'Pools': matches[0]['IPAM']['Config']}))
    else:
        print(json.dumps(matches))
elif args[:2] == ['compose', '-f']:
    print(Path(os.environ['DOCKER_COMPOSE']).read_text())
elif args[:2] == ['network', 'create']:
    print('synthetic-created-network')
else:
    sys.exit(90)
"""

DOCKER_MODULE = """
import json, os
from ansible.module_utils.basic import AnsibleModule

module = AnsibleModule(argument_spec={
    'name': {}, 'driver': {}, 'ipam_config': {'type': 'list'}, 'enable_ipv6': {'type': 'bool'},
    'internal': {'type': 'bool'}, 'appends': {'type': 'bool'}, 'state': {},
}, supports_check_mode=True)
with open(os.environ['DOCKER_TRACE'], 'a') as trace:
    trace.write(json.dumps(['mutating-module', module.params]) + '\\n')
module.exit_json(changed=True)
"""


def network(name, index, **fields):
    return {
        'Name': name,
        'Id': f'{index:064x}',
        'Driver': 'bridge',
        'Scope': 'local',
        'EnableIPv6': False,
        'IPAM': {'Driver': 'default', 'Config': [{'Subnet': '192.0.2.0/25', 'Gateway': '192.0.2.1'}]},
        **fields,
    }


@unittest.skipUnless(ANSIBLE, 'ansible-playbook required')
class DockerNetworkImportTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.root = self.work / 'controller'
        for directory in ('bin', 'config', 'lib', 'scripts', 'playbooks/docker', 'descriptions/commands'):
            shutil.copytree(
                ROOT / directory,
                self.root / directory,
                ignore=shutil.ignore_patterns('__pycache__', '*.pyc'),
            )
        self.store = self.root / '.local/docker-networks.json'
        settings = self.root / 'group_vars/all/settings.yml'
        settings.parent.mkdir(parents=True)
        settings.write_text('features:\n  docker: true\n')
        (self.root / 'ansible.cfg').write_text('[defaults]\ninventory = inventory.yml\n')
        self.host_vars = self.root / 'host_vars/alpha.yml'
        self.host_vars.parent.mkdir()
        self.host_vars.write_text('docker_networks:\n  - {name: blocked, state: absent}\n')
        hosts = {
            host: {
                'ansible_connection': 'local',
                'ansible_become': False,
                'ansible_python_interpreter': sys.executable,
                'docker_local_base_dir': str(self.work / 'compose'),
            }
            for host in ('alpha', 'beta')
        }
        (self.root / 'inventory.yml').write_text(
            yaml.safe_dump(
                {
                    'all': {
                        'children': {'docker_deployment_hosts': {'hosts': hosts}, 'other': {'hosts': {'untouched': {}}}}
                    },
                }
            )
        )
        for host in hosts:
            path = self.work / 'compose' / host / 'compose.yml'
            path.parent.mkdir(parents=True)
            path.write_text('services: {}\n')
        self.compose = self.work / 'compose.json'
        self.compose.write_text(
            json.dumps(
                {
                    'services': {
                        'relay': {
                            'networks': {'outside': {'ipv4_address': '192.0.2.140', 'ipv6_address': '2001:db8::8'}}
                        }
                    },
                    'networks': {'outside': {'name': MAC, 'external': True}},
                }
            )
        )
        self.rows = [
            network(
                MAC,
                1,
                Driver='macvlan',
                EnableIPv6=True,
                Labels={'example.private': SECRET},
                Options={'parent': 'eth0.42', 'macvlan_mode': 'bridge', 'example.secret': SECRET},
                Containers={'unused-id': {'Name': 'relay-instance', 'EndpointID': SECRET}},
                IPAM={
                    'Driver': 'default',
                    'Config': [
                        {
                            'Subnet': '192.0.2.128/25',
                            'Gateway': '192.0.2.129',
                            'IPRange': '192.0.2.192/26',
                            'AuxiliaryAddresses': {SECRET: '192.0.2.130'},
                        },
                        {'Subnet': '192.0.2.0/25', 'Gateway': '192.0.2.1'},
                        {'Subnet': '2001:db8::/64', 'Gateway': '2001:db8::1'},
                    ],
                },
            ),
            network(MANAGED, 2),
            network('blocked', 3),
            network('bridge', 4),
            network('none', 5),
            network('host', 6),
            network('custom-ingress', 7, Ingress=True),
            network('compose-default', 8, Labels={'com.docker.compose.project': SECRET}),
            network('config-example', 9, ConfigOnly=True),
        ]
        self.data = self.work / 'docker.json'
        self.save_data()
        self.trace = self.work / 'trace.jsonl'
        mock = self.work / 'docker'
        mock.write_text(f'#!{sys.executable}\n' + DOCKER)
        mock.chmod(0o700)
        collections = self.work / 'collections'
        modules = collections / 'ansible_collections/community/docker/plugins/modules'
        modules.mkdir(parents=True)
        (modules / 'docker_network.py').write_text(DOCKER_MODULE)
        self.env = {
            'PATH': os.pathsep.join((str(self.work), str(Path(ANSIBLE).parent), os.environ['PATH'])),
            'HOME': str(self.work),
            'TMPDIR': str(self.work),
            'ANSIBLE_HOME': str(self.work / 'ansible'),
            'ANSIBLE_COLLECTIONS_PATH': str(collections),
            'ANSIBLE_NOCOLOR': '1',
            'PYTHONDONTWRITEBYTECODE': '1',
            'DOCKER_TRACE': str(self.trace),
            'DOCKER_DATA': str(self.data),
            'DOCKER_COMPOSE': str(self.compose),
        }

    def save_data(self):
        self.data.write_text(json.dumps(self.rows))

    def run_command(self, command, status=0):
        result = subprocess.run(command, cwd=self.root, env=self.env, capture_output=True, text=True, timeout=60)
        output = result.stdout + result.stderr
        self.assertNotIn(SECRET, output)
        if status == 0:
            self.assertEqual(result.returncode, 0, output)
        else:
            self.assertNotEqual(result.returncode, 0, output)
        return output

    def control(self, *args, status=0):
        return self.run_command(['bash', 'bin/control', *args], status)

    def plan(self, *args):
        output = self.control('docker-networks-import', *args)
        return re.search(r'Plan SHA-256: ([0-9a-f]{64})', output).group(1)

    def calls(self):
        return [json.loads(line) for line in self.trace.read_text().splitlines()] if self.trace.exists() else []

    def play(self, name, *args, status=0):
        return self.run_command([ANSIBLE, f'playbooks/docker/{name}', '--limit=alpha', *args], status)

    def test_external_import_selection_stale_plan_idempotency_drift_and_deploy(self):
        self.control('docker-networks-import', status=1)
        self.assertIn('Preview without saving', self.control('--lang', 'en', 'docker-net-import', '--help'))
        self.assertIn('Vorschau ohne', self.control('--lang', 'de', 'docker-networks-import', '--help'))
        self.assertIn(
            'docker-networks-import',
            self.run_command(
                [
                    'bash',
                    '-c',
                    'export ANSIBLE_PROJECT_ROOT="$PWD"; source config/shell_aliases.sh; my-help',
                ]
            ),
        )
        self.assertFalse(self.calls())
        scope = ('--limit', 'docker_deployment_hosts')
        report = self.control('docker-net-import', *scope)
        self.assertIn('[alpha]', report)
        self.assertIn('[beta]', report)
        self.assertNotIn('untouched', report)
        self.assertIn('relay-instance', report)
        self.assertIn('vlan_id=42', report)
        self.assertIn('IP-Bereich: 192.0.2.192/26', report)
        self.assertIn('state=absent', report)
        for name in ('compose-default', 'custom-ingress', 'config-example', '  bridge:', '  none:', '  host:'):
            self.assertNotIn(name, report)
        self.assertFalse(self.store.exists())
        self.control('docker-networks-import', *scope, '--select', 'alpha/blocked', status=1)
        self.control('docker-networks-import', *scope, '--select', f'alpha/{MAC}', '--managed', status=1)
        selection = (*scope, '--select', f'alpha/{MAC}')
        plan = self.plan(*selection)
        self.rows[0]['Options']['parent'] = 'eth0.43'
        self.save_data()
        self.control('docker-networks-import', *selection, '--apply', plan, status=1)
        self.assertFalse(self.store.exists())
        self.rows[0]['Options']['parent'] = 'eth0.42'
        self.save_data()
        self.control('docker-networks-import', *selection, '--apply', plan)
        self.assertEqual(stat.S_IMODE(self.store.stat().st_mode), 0o600)
        baseline = self.store.read_text()
        self.assertNotIn(SECRET, baseline)
        self.assertNotIn('relay-instance', baseline)
        self.assertEqual(set(json.loads(baseline)['hosts']), {'alpha'})
        self.assertEqual(json.loads(baseline)['hosts']['alpha'][MAC]['mode'], 'external')
        self.assertIn('nichts geschrieben', self.control('docker-networks-import', *selection, '--apply', plan))
        self.assertEqual(self.store.read_text(), baseline)
        beta_selection = (*scope, '--select', f'beta/{MAC}')
        self.control('docker-networks-import', *beta_selection, '--apply', self.plan(*beta_selection))
        hosts = json.loads(self.store.read_text())['hosts']
        self.assertEqual(set(hosts), {'alpha', 'beta'})
        self.assertEqual(hosts['alpha'], json.loads(baseline)['hosts']['alpha'])
        self.assertEqual(hosts['alpha'], hosts['beta'])
        self.assertTrue(all(call[:2] in (['network', 'ls'], ['network', 'inspect']) for call in self.calls()))

        # Remove the unrelated absent inventory entry before using the deployment play.
        self.host_vars.unlink()
        self.trace.unlink()
        self.play('check_docker.yml', '--skip-tags', 'docker_live')
        self.assertEqual([call[0] for call in self.calls()], ['compose'])
        self.play('check_docker.yml')
        self.assertIn(['network', 'ls', '--no-trunc', '--quiet', '--filter', f'name=^{re.escape(MAC)}$'], self.calls())
        self.rows[0]['Options']['parent'] = 'eth0.43'
        self.save_data()
        self.assertIn('weicht ab: options', self.play('check_docker.yml', status=1))
        self.trace.unlink()
        self.play('deploy_docker_networks.yaml', '--tags', 'docker_networks')
        self.assertEqual(self.calls(), [])
        self.host_vars.write_text(f'docker_networks:\n  - {{name: {MAC}, state: absent}}\n')
        self.play('check_docker.yml', status=1)
        self.play('deploy_docker_networks.yaml', status=1)
        self.assertEqual(self.calls(), [])

    def test_managed_import_requires_confirmation_and_deploy_creates_only_missing_managed(self):
        self.host_vars.unlink()
        self.rows[1]['EnableIPv6'] = True
        self.rows[1]['IPAM']['Config'].append({'Subnet': '2001:db8:2::/64', 'Gateway': '2001:db8:2::1'})
        self.save_data()
        selection = ('--limit', 'alpha', '--select', f'alpha/{MANAGED}', '--managed')
        plan = self.plan(*selection)
        self.control('docker-networks-import', *selection, '--apply', plan)
        self.assertTrue(all(call[:2] in (['network', 'ls'], ['network', 'inspect']) for call in self.calls()))
        self.trace.unlink()
        self.play('deploy_docker_networks.yaml')
        self.assertFalse(any(call[0] == 'mutating-module' for call in self.calls()))
        self.rows[1]['IPAM']['Config'][0]['Gateway'] = '192.0.2.2'
        self.save_data()
        self.play('deploy_docker_networks.yaml', status=1)
        self.assertFalse(any(call[0] == 'mutating-module' for call in self.calls()))
        self.rows.pop(1)
        self.save_data()
        self.play('deploy_docker_networks.yaml', '--check')
        self.assertFalse(any(call[:2] == ['network', 'create'] for call in self.calls()))
        self.play('deploy_docker_networks.yaml')
        self.assertFalse(any(call[0] == 'mutating-module' for call in self.calls()))
        self.assertEqual(
            [call for call in self.calls() if call[:2] == ['network', 'create']],
            [
                [
                    'network',
                    'create',
                    '--driver',
                    'bridge',
                    '--subnet',
                    '192.0.2.0/25',
                    '--gateway',
                    '192.0.2.1',
                    '--ipv6',
                    '--subnet',
                    '2001:db8:2::/64',
                    '--gateway',
                    '2001:db8:2::1',
                    '--',
                    MANAGED,
                ]
            ],
        )

    def test_non_target_and_symlink_are_rejected(self):
        self.control('docker-networks-import', '--limit', 'untouched', status=1)
        self.assertFalse(self.calls())
        self.store.parent.mkdir(mode=0o700)
        other = self.work / 'original'
        other.write_text('original')
        self.store.symlink_to(other)
        self.control('docker-networks-import', '--limit', 'alpha', status=1)
        self.assertEqual(other.read_text(), 'original')
        self.assertFalse(self.calls())

    def test_interactive_my_help_can_cancel_confirm_and_repeat(self):
        master, slave = pty.openpty()
        env = {**self.env, 'PS1': 'fixture> ', 'TERM': 'dumb', 'CONTROLLER_LANG': 'de'}
        shell = subprocess.Popen(
            ['bash', '--noprofile', '--norc', '-i'], cwd=self.root, env=env, stdin=slave, stdout=slave, stderr=slave
        )
        os.close(slave)
        received = b''

        def wait_for(needle):
            nonlocal received
            mark = needle.encode()
            deadline = time.monotonic() + 30
            while mark not in received and time.monotonic() < deadline:
                ready, _, _ = select.select([master], [], [], max(0, deadline - time.monotonic()))
                if ready:
                    received += os.read(master, 16384)
            self.assertIn(mark, received, received.decode(errors='replace'))
            before, received = received.split(mark, 1)
            self.assertNotIn(SECRET, before.decode(errors='replace'))
            return before.decode(errors='replace')

        def type_line(line=''):
            os.write(master, (line + '\n').encode())

        try:
            wait_for('fixture> ')
            type_line('export ANSIBLE_PROJECT_ROOT="$PWD"; source config/shell_aliases.sh; my-help')
            self.assertIn('docker-networks-import', wait_for('fixture> '))
            type_line('my-help docker-networks-import')
            wait_for('Ziel wählen (Enter = Abbruch):')
            type_line()
            wait_for('Nichts geschrieben.')
            wait_for('fixture> ')
            self.assertFalse(self.calls())

            type_line('my-help docker-networks-import')
            wait_for('Ziel wählen (Enter = Abbruch):')
            type_line('1')
            report = wait_for('Nummern durch Komma trennen (Enter = Abbruch):')
            self.assertIn('Zielhost [alpha]', report)
            self.assertIn('Zielhost [beta]', report)
            self.assertIn('2) alpha/mail-net', report)
            type_line('2')
            self.assertIn('Docker-Netze und Container bleiben unverändert', wait_for('Auswahl speichern? [ja/NEIN]:'))
            type_line()
            wait_for('Nichts geschrieben.')
            wait_for('fixture> ')
            self.assertFalse(self.store.exists())

            type_line('my-help docker-networks-import')
            wait_for('Ziel wählen (Enter = Abbruch):')
            type_line('2')
            wait_for('Host oder Gruppe:')
            type_line('alpha')
            wait_for('Nummern durch Komma trennen (Enter = Abbruch):')
            type_line('2')
            wait_for('Auswahl speichern? [ja/NEIN]:')
            type_line('ja')
            wait_for('Übernommen: 1 Docker-Netzdefinition(en).')
            wait_for('fixture> ')
            self.assertEqual(set(json.loads(self.store.read_text())['hosts']['alpha']), {MAC})

            type_line('my-help docker-networks-import')
            wait_for('Ziel wählen (Enter = Abbruch):')
            type_line('2')
            wait_for('Host oder Gruppe:')
            type_line('alpha')
            repeat = wait_for('Nummern durch Komma trennen (Enter = Abbruch):')
            self.assertIn('mail-net: Bereits importiert (external)', repeat)
            self.assertNotIn(') alpha/mail-net', repeat)
            type_line()
            wait_for('Nichts geschrieben.')
            self.assertTrue(all(call[:2] in (['network', 'ls'], ['network', 'inspect']) for call in self.calls()))
            type_line('exit')
            self.assertEqual(shell.wait(timeout=10), 0)
        finally:
            if shell.poll() is None:
                shell.terminate()
                shell.wait(timeout=10)
            os.close(master)
