"""Verify Docker Compose source checks and read-only external network lookups."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.check_docker_sources import check, check_live


ROOT = Path(__file__).resolve().parents[2]
ANSIBLE = shutil.which('ansible-playbook')
POOLS = [
    {'Subnet': '192.0.2.0/25', 'Gateway': '192.0.2.1', 'AuxiliaryAddresses': {'reserved': '192.0.2.2'}},
    {'Subnet': '192.0.2.128/25', 'Gateway': '192.0.2.129'},
    {'Subnet': '2001:db8::/64', 'Gateway': '2001:db8::1'},
]


def rendered(ipv4='192.0.2.10', ipv6='2001:db8::10'):
    return {
        'networks': {
            'alias': {'name': 'external-exact', 'external': True},
            'dynamic': {'name': 'dynamic-only', 'external': True},
        },
        'services': {
            'app': {'networks': {'alias': {'ipv4_address': ipv4, 'ipv6_address': ipv6}, 'dynamic': None}},
        },
    }


class DockerCheckTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name).resolve()
        self.host = self.work / 'sample'
        self.compose('project')
        self.config = {'base': str(self.work), 'host': 'sample', 'patterns': ['compose.yml'], 'networks': []}

    def compose(self, project):
        folder = self.host / project
        folder.mkdir(parents=True)
        (folder / 'compose.yml').write_text('services: {}\n')

    def source_check(self, data, *, collect=True):
        messages = []
        pending = {} if collect else None
        result = subprocess.CompletedProcess([], 0, json.dumps(data), '')
        with patch('scripts.check_docker_sources.subprocess.run', return_value=result):
            status = check(self.config, messages.append, pending)
        return status, '\n'.join(messages), pending

    def test_only_resolved_unmanaged_static_name_is_collected(self):
        status, _, pending = self.source_check(rendered())
        self.assertEqual(status, 0)
        self.assertEqual(
            pending,
            {
                'external-exact': [
                    ('project/compose.yml/app', '192.0.2.10'),
                    ('project/compose.yml/app', '2001:db8::10'),
                ]
            },
        )
        data = rendered()
        del data['networks']['alias']['name']
        status, _, pending = self.source_check(data)
        self.assertEqual((status, pending), (1, {}))

    def test_managed_present_absent_and_offline_do_not_fall_back(self):
        status, report, _ = self.source_check(rendered(), collect=False)
        self.assertEqual(status, 1)
        self.assertIn('kein explizites IPv4-Subnetz', report)

        self.config['networks'] = [{'name': 'external-exact', 'subnet': '192.0.2.0/25', 'gateway': '192.0.2.1'}]
        status, _, pending = self.source_check(rendered(ipv6=None))
        self.assertEqual((status, pending), (0, {}))
        status, _, pending = self.source_check(rendered(ipv4='192.0.2.140'))
        self.assertEqual((status, pending), (1, {}))

        self.config['networks'][0]['state'] = 'absent'
        status, report, pending = self.source_check(rendered(ipv4=None, ipv6=None))
        self.assertEqual((status, pending), (1, {}))
        self.assertIn('state: absent', report)

    def test_duplicate_addresses_across_projects_and_wrong_family_fail_before_lookup(self):
        self.compose('another-project')
        status, report, _ = self.source_check(rendered(ipv6='192.0.2.10'))
        self.assertEqual(status, 1)
        self.assertIn('bereits durch', report)
        self.assertIn('falsche Adressfamilie', report)
        status, report, _ = self.source_check(rendered(ipv6='2001:db8::1%zone'))
        self.assertEqual(status, 1)
        self.assertNotIn('%zone', report)

    def test_multiple_pools_and_all_reservations(self):
        for address, expected in {
            '192.0.2.10': 0,
            '192.0.2.140': 0,
            '2001:db8::10': 0,
            '192.0.2.0': 1,
            '192.0.2.1': 1,
            '192.0.2.2': 1,
            '192.0.2.127': 1,
            '192.0.2.129': 1,
            '2001:db8::': 1,
            '2001:db8::1': 1,
            '198.51.100.10': 1,
            '2001:db8:1::10': 1,
        }.items():
            with self.subTest(address=address):
                result, report = self.live_check(address, {'Name': 'external-exact', 'Pools': POOLS})
                self.assertEqual(result, expected)
                self.assertNotIn(address, report)

    def test_missing_ambiguous_malformed_or_wrong_name_fails_closed(self):
        for observation in (
            None,
            {'Name': 'foreign-network', 'Pools': POOLS},
            {'Name': 'external-exact', 'Pools': []},
            {'Name': 'external-exact', 'Pools': [*POOLS, POOLS[0]]},
            {'Name': 'external-exact', 'Pools': [{'Subnet': 'invalid-private-data'}]},
            {'Name': 'external-exact', 'Pools': [{'Subnet': '192.0.2.0/25', 'Gateway': '2001:db8::1'}]},
        ):
            with self.subTest(observation=observation):
                result, report = self.live_check('192.0.2.10', observation)
                self.assertEqual(result, 1)
                self.assertIn('fehlen oder sind unbrauchbar', report)
                self.assertNotIn('foreign-network', report)
                self.assertNotIn('invalid-private-data', report)

    def live_check(self, address, observation):
        messages = []
        result = check_live(
            {
                'pending': {'external-exact': [('project/compose.yml/app', address)]},
                'live_ipam': {'external-exact': json.dumps(observation)} if observation is not None else {},
            },
            messages.append,
        )
        return result, '\n'.join(messages)

    @unittest.skipUnless(ANSIBLE, 'ansible-playbook required')
    def test_playbook_looks_up_only_required_names_and_respects_skip_tags(self):
        trace = self.work / 'docker-calls'
        docker = self.work / 'docker'
        docker.write_text(
            f'#!{sys.executable}\n'
            'import json, os, sys\n'
            'with open(os.environ["DOCKER_TEST_TRACE"], "a") as out:\n'
            '    out.write(json.dumps(sys.argv[1:]) + "\\n")\n'
            'if sys.argv[1:2] == ["compose"]:\n'
            '    print(os.environ["DOCKER_TEST_COMPOSE"])\n'
            'elif sys.argv[1:4] == ["network", "inspect", "--format"]:\n'
            '    print(os.environ["DOCKER_TEST_INSPECT"])\n'
            'else:\n'
            '    sys.exit(1)\n'
        )
        docker.chmod(0o700)
        cfg = self.work / 'ansible.cfg'
        cfg.write_text('[defaults]\n')
        inventory = self.work / 'hosts.ini'
        inventory.write_text('[docker_deployment_hosts]\nsample ansible_connection=local\n')
        env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(('ANSIBLE_', 'DOCKER_')) or key == 'ANSIBLE_COLLECTIONS_PATH'
        }
        env.update(
            PATH=str(self.work) + os.pathsep + os.environ['PATH'],
            ANSIBLE_CONFIG=str(cfg),
            ANSIBLE_NOCOLOR='1',
            ANSIBLE_LOCAL_TEMP=str(self.work / 'local-tmp'),
            ANSIBLE_REMOTE_TEMP=str(self.work / 'remote-tmp'),
            DOCKER_TEST_COMPOSE=json.dumps(rendered(ipv4='192.0.2.140')),
            DOCKER_TEST_INSPECT=json.dumps({'Name': 'external-exact', 'Pools': POOLS}),
            DOCKER_TEST_TRACE=str(trace),
        )
        command = [
            ANSIBLE,
            '-i',
            str(inventory),
            str(ROOT / 'playbooks/docker/check_docker.yml'),
            '-e',
            json.dumps(
                {
                    'ansible_become': False,
                    'ansible_python_interpreter': sys.executable,
                    'docker_local_base_dir': str(self.work),
                }
            ),
            '-vvv',
        ]
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn('192.0.2.', result.stdout + result.stderr)
        calls = [json.loads(line) for line in trace.read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][:2], ['compose', '-f'])
        self.assertEqual(
            calls[1],
            [
                'network',
                'inspect',
                '--format',
                '{"Name":{{json .Name}},"Pools":{{json .IPAM.Config}}}',
                '--',
                'external-exact',
            ],
        )

        trace.unlink()
        result = subprocess.run(
            [*command, '--skip-tags', 'docker_live'], env=env, capture_output=True, text=True, timeout=30
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('kein explizites IPv4-Subnetz', result.stdout)
        self.assertEqual(len(trace.read_text().splitlines()), 1)

        trace.unlink()
        env['DOCKER_TEST_INSPECT'] = json.dumps({'Name': 'foreign-network', 'Pools': POOLS})
        result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('fehlen oder sind unbrauchbar', result.stdout)
        self.assertNotIn('foreign-network', result.stdout + result.stderr)
