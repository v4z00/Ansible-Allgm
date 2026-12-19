"""zfs-optimize: optional feature, explicit target and settings, --check preview.

Synthetic only: a fake zfs command keeps dataset properties in a JSON file.
No real pool, Proxmox host or Homelab setting is involved.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
PLAYBOOK = ROOT / 'playbooks/storage/zfs/optimize.yml'
ANSIBLE_PLAYBOOK = Path(sys.executable).with_name('ansible-playbook')

FAKE_ZFS = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
state = Path(os.environ['FAKE_ZFS_STATE'])
data = json.loads(state.read_text())
with open(os.environ['FAKE_ZFS_LOG'], 'a') as log:
    log.write(' '.join(sys.argv[1:]) + '\n')
args = sys.argv[1:]
if args[:4] == ['get', '-H', '-o', 'value'] and len(args) == 6:
    prop, dataset = args[4:]
    if dataset not in data:
        print(f"cannot open '{dataset}': dataset does not exist", file=sys.stderr)
        sys.exit(1)
    print(data[dataset].get(prop, '-'))
elif args[:1] == ['set'] and len(args) == 3:
    prop, value = args[1].split('=', 1)
    if args[2] not in data:
        sys.exit(1)
    data[args[2]][prop] = value
    state.write_text(json.dumps(data))
else:
    sys.exit(2)
'''


@unittest.skipUnless(ANSIBLE_PLAYBOOK.exists(), 'ansible-playbook required')
class ZfsOptimizeTest(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.tmp = Path(workspace.name)
        fakebin = self.tmp / 'bin'
        fakebin.mkdir()
        (fakebin / 'zfs').write_text(FAKE_ZFS)
        (fakebin / 'zfs').chmod(0o700)
        self.state = self.tmp / 'zfs.json'
        self.state.write_text(
            json.dumps(
                {
                    'tank/data': {'compression': 'off', 'atime': 'on'},
                    'tank/vm': {'compression': 'lz4', 'recordsize': '128K'},
                }
            )
        )
        self.log = self.tmp / 'zfs.log'
        self.inventory = self.tmp / 'hosts.ini'
        self.inventory.write_text(
            '[all_linux_systems]\n'
            f'zfs-host ansible_connection=local ansible_python_interpreter={sys.executable} ansible_become=false\n'
            f'other-host ansible_connection=local ansible_python_interpreter={sys.executable} ansible_become=false\n'
        )
        self.env = {
            'PATH': os.pathsep.join((str(fakebin), str(ANSIBLE_PLAYBOOK.parent), '/usr/bin', '/bin')),
            'HOME': str(self.tmp),
            'ANSIBLE_HOME': str(self.tmp / '.ansible'),
            'ANSIBLE_LOCAL_TEMP': str(self.tmp / '.ansible/tmp'),
            'ANSIBLE_NOCOLOR': '1',
            'PYTHONDONTWRITEBYTECODE': '1',
            'FAKE_ZFS_STATE': str(self.state),
            'FAKE_ZFS_LOG': str(self.log),
        }
        self.settings = [
            {'dataset': 'tank/data', 'property': 'compression', 'value': 'lz4'},
            {'dataset': 'tank/data', 'property': 'atime', 'value': 'off'},
            {'dataset': 'tank/vm', 'property': 'recordsize', 'value': '128K'},
        ]

    def run_playbook(self, *, features=None, settings=None, limit='zfs-host', check=False):
        variables = {}
        if features is not None:
            variables['features'] = features
        if settings is not None:
            variables['zfs_property_settings'] = settings
        extra = self.tmp / 'vars.json'
        extra.write_text(json.dumps(variables))
        command = [str(ANSIBLE_PLAYBOOK), '-i', str(self.inventory), '-e', f'@{extra}', str(PLAYBOOK)]
        if limit:
            command += ['--limit', limit]
        if check:
            command.append('--check')
        result = subprocess.run(command, cwd=self.tmp, env=self.env, capture_output=True, text=True, timeout=180)
        return result, result.stdout + result.stderr

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def properties(self):
        return json.loads(self.state.read_text())

    def test_feature_is_off_unless_enabled_and_needs_no_proxmox(self):
        before = self.properties()
        for features in (None, {}, {'zfs_optimize': False}, {'proxmox': True}):
            with self.subTest(features=features):
                result, output = self.run_playbook(features=features, settings=self.settings)
                self.assertNotEqual(result.returncode, 0, output)
                self.assertIn('features.zfs_optimize', output)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.properties(), before)
        result, output = self.run_playbook(features={'zfs_optimize': True}, settings=self.settings)
        self.assertEqual(result.returncode, 0, output)

    def test_explicit_target_and_settings_are_required(self):
        enabled = {'zfs_optimize': True}
        result, output = self.run_playbook(features=enabled, settings=self.settings, limit='')
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn('--limit', output)
        for settings in (None, [], {'tank/data': 'lz4'}):
            with self.subTest(settings=settings):
                result, output = self.run_playbook(features=enabled, settings=settings)
                self.assertNotEqual(result.returncode, 0, output)
        self.assertEqual(self.calls(), [])

    def test_invalid_settings_fail_before_any_zfs_call(self):
        enabled = {'zfs_optimize': True}
        cases = (
            [{'dataset': 'tank/data', 'property': 'mountpoint', 'value': '/x'}],
            [{'dataset': 'tank/data', 'property': 'compression', 'value': 'lz4 -o x'}],
            [{'dataset': 'tank/data', 'property': 'compression', 'value': 1}],
            [{'dataset': '-o tank', 'property': 'compression', 'value': 'lz4'}],
            [{'dataset': 'tank/../x', 'property': 'compression', 'value': 'lz4'}],
            [{'dataset': 'tank/data@snap', 'property': 'compression', 'value': 'lz4'}],
            [self.settings[0], dict(self.settings[0], value='zstd')],
        )
        for settings in cases:
            with self.subTest(settings=settings):
                result, output = self.run_playbook(features=enabled, settings=settings)
                self.assertNotEqual(result.returncode, 0, output)
        self.assertEqual(self.calls(), [])

    def test_check_previews_and_apply_sets_only_differences(self):
        enabled = {'zfs_optimize': True}
        before = self.properties()
        result, output = self.run_playbook(features=enabled, settings=self.settings, check=True)
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('tank/data: compression off -> lz4', output)
        self.assertIn('tank/data: atime on -> off', output)
        self.assertNotIn('recordsize 128K ->', output)
        self.assertEqual(self.properties(), before)
        self.assertFalse(any(call.startswith('set') for call in self.calls()))

        result, output = self.run_playbook(features=enabled, settings=self.settings)
        self.assertEqual(result.returncode, 0, output)
        self.assertEqual(
            [call for call in self.calls() if call.startswith('set')],
            ['set compression=lz4 tank/data', 'set atime=off tank/data'],
        )
        self.assertEqual(self.properties()['tank/data'], {'compression': 'lz4', 'atime': 'off'})
        self.assertRegex(output, r'zfs-host\s+: ok=\d+\s+changed=1 ')  # one looped task
        self.assertNotIn('other-host', output.split('PLAY RECAP')[-1])

        result, output = self.run_playbook(features=enabled, settings=self.settings)
        self.assertEqual(result.returncode, 0, output)
        self.assertRegex(output, r'zfs-host\s+: ok=\d+\s+changed=0 ')

    def test_unknown_dataset_fails_without_changes(self):
        settings = [*self.settings, {'dataset': 'tank/missing', 'property': 'compression', 'value': 'lz4'}]
        result, output = self.run_playbook(features={'zfs_optimize': True}, settings=settings)
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn('dataset does not exist', output)
        self.assertFalse(any(call.startswith('set') for call in self.calls()))


if __name__ == '__main__':
    unittest.main()
