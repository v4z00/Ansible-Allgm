import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / 'tools/gpo_tasks.py'
spec = importlib.util.spec_from_file_location('gpo_tasks', TOOL)
gpo_tasks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpo_tasks)


class GpoTaskTests(unittest.TestCase):
    def setUp(self):
        example = ROOT / 'examples/windows/gpo-tasks.json.example'
        self.profile = json.loads(example.read_text())

    def test_repeatable_system_and_interactive_tasks(self):
        result = gpo_tasks.build_tasks(self.profile)
        computer, user = result['computer'][0], result['user'][0]
        self.assertEqual(computer.findtext('Properties/Task/Principals/Principal/UserId'), 'S-1-5-18')
        self.assertEqual(
            computer.find('Properties/Task/Triggers/CalendarTrigger/ScheduleByWeek/DaysOfWeek/Friday').tag, 'Friday'
        )
        self.assertEqual(user.find('Properties').get('logonType'), 'InteractiveToken')
        self.assertTrue(user.get('name').endswith('%LogonDomain%-%LogonUser%'))
        self.assertEqual(user.findtext('Properties/Task/Principals/Principal/RunLevel'), 'LeastPrivilege')
        self.assertIn(
            r'\\example.invalid\SYSVOL\example.invalid\scripts', user.findtext('Properties/Task/Actions/Exec/Arguments')
        )
        self.assertEqual(
            gpo_tasks.render_xml(result['user']), gpo_tasks.render_xml(gpo_tasks.build_tasks(self.profile)['user'])
        )
        self.profile['tasks'][1]['enabled'] = False
        disabled = gpo_tasks.build_tasks(self.profile)['user'][0]
        self.assertEqual(disabled.get('uid'), user.get('uid'))
        self.assertEqual(disabled.findtext('Properties/Task/Settings/Enabled'), 'false')

    def test_rejects_unmanaged_trigger_path_and_field(self):
        for changed in (
            {'script': '../payload.ps1'},
            {'script': r'C:\payload.ps1'},
            {'trigger': {'type': 'immediate', 'start': '2026-01-01T00:00:00'}},
            {'trigger': {'type': 'daily', 'start': '2026-02-30T07:00:00'}},
            {'cpassword': 'test-placeholder'},
            {'enabled': 'false'},
            {'timeout_minutes': True},
            {'id': self.profile['tasks'][1]['id']},
        ):
            with self.subTest(changed=changed):
                profile = copy.deepcopy(self.profile)
                profile['tasks'][0].update(changed)
                with self.assertRaises(ValueError):
                    gpo_tasks.build_tasks(profile)

    def test_immediate_tasks_use_the_gpp_item_and_refresh_time(self):
        for task in self.profile['tasks']:
            task['trigger'] = {'type': 'immediate'}
        for root in gpo_tasks.build_tasks(self.profile).values():
            item = root[0]
            self.assertEqual(item.tag, 'ImmediateTaskV2')
            self.assertEqual(item.get('clsid'), gpo_tasks.IMMEDIATE_TASK_CLSID)
            self.assertEqual(item.find('Properties').get('action'), 'C')
            boundary = 'Properties/Task/Triggers/TimeTrigger/'
            self.assertEqual(item.findtext(boundary + 'StartBoundary'), '%LocalTimeXmlEx%')
            self.assertEqual(item.findtext(boundary + 'EndBoundary'), '%LocalTimeXmlEx%')

    def test_reviewed_native_task_preserves_filters_and_rejects_source_drift(self):
        self.profile['tasks'][1]['trigger'] = {'type': 'immediate'}
        root = gpo_tasks.build_tasks(self.profile)['user']
        item = root[0]
        ET.SubElement(ET.SubElement(item, 'Filters'), 'FilterGroup', sid='S-1-5-32-545')
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)
            relative = gpo_tasks.preference_path('user')
            path = source / relative
            path.parent.mkdir(parents=True)
            content = gpo_tasks.render_xml(root)
            path.write_bytes(content)
            self.profile['tasks'][1] = {
                'id': 'existing-task',
                'scope': 'user',
                'script': self.profile['tasks'][1]['script'],
                'native': {
                    'file': relative.as_posix(),
                    'uid': item.get('uid'),
                    'sha256': hashlib.sha256(content).hexdigest(),
                },
            }
            self.assertEqual(gpo_tasks.render_xml(gpo_tasks.build_tasks(self.profile, source)['user']), content)
            path.write_bytes(content + b'\n')
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                gpo_tasks.build_tasks(self.profile, source)
            path.write_bytes(content)
            for change in ({'scope': 'computer'}, {'script': 'elsewhere/run.ps1'}):
                variant = copy.deepcopy(self.profile)
                variant['tasks'][1].update(change)
                with self.assertRaises(ValueError):
                    gpo_tasks.build_tasks(variant, source)

    def test_user_ps_wrapper_retains_the_interactive_identity(self):
        spec = {
            'id': 'example',
            'scope': 'user',
            'trigger': {'type': 'logon'},
            'script': 'Tools/Sample.ps1',
            'wrapper': {'executable': r'C:\Program Files\Wrapper\pswrapper.exe', 'arguments': ['-NoEventLog']},
        }
        _, item = gpo_tasks.make_task('wrapper', 'example.test', spec)
        action = item.find('./Properties/Task/Actions/Exec')
        self.assertEqual(action.findtext('Command'), spec['wrapper']['executable'])
        self.assertEqual(
            action.findtext('Arguments'),
            r'-ScriptPath \\example.test\SYSVOL\example.test\scripts\Tools\Sample.ps1 -NoEventLog',
        )
        self.assertEqual(item.findtext('./Properties/Task/Principals/Principal/LogonType'), 'InteractiveToken')
        self.assertEqual(item.findtext('./Properties/Task/Principals/Principal/RunLevel'), 'LeastPrivilege')
        for change in ({'background': False}, {'scope': 'computer'}, {'arguments': ['-Example']}):
            with self.assertRaises(ValueError):
                gpo_tasks.make_task('wrapper', 'example.test', {**spec, **change})

    def test_local_admin_tiers_use_only_additive_computer_group_filters(self):
        config = {
            'schema': 1,
            'profile': 'local-admins',
            'domain': 'example.test',
            'local_admins': [
                {
                    'id': 'workstations',
                    'admin_group': r'EXAMPLE\Workstation Admins',
                    'computer_group': r'EXAMPLE\Managed Workstations',
                },
                {
                    'id': 'servers',
                    'admin_group': r'EXAMPLE\Server Admins',
                    'computer_group': r'EXAMPLE\Managed Servers',
                },
            ],
        }
        tasks, groups = gpo_tasks.build_preferences(config)
        self.assertFalse(tasks)
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0].find('Properties').get('groupSid'), 'S-1-5-32-544')
        self.assertEqual(groups[0].find('Properties').get('deleteAllGroups'), '0')
        self.assertEqual(groups[1].find('Properties/Members/Member').get('action'), 'ADD')
        self.assertEqual(groups[1].find('Filters/FilterGroup').get('name'), r'EXAMPLE\Managed Servers')
        self.assertEqual(groups[1].find('Filters/FilterGroup').get('userContext'), '0')
        with self.assertRaises(ValueError):
            gpo_tasks.build_local_admins('local-admins', [config['local_admins'][0]] * 2)

    def test_local_admin_package_requires_a_disarmed_group_seed(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed = Path(tmp)
            folder = seed / '{20202020-2020-4020-8020-202020202020}'
            path = folder / 'DomainSysvol/GPO' / gpo_tasks.LOCAL_ADMINS_PATH
            path.parent.mkdir(parents=True)
            for meta in (seed / 'manifest.xml', folder / 'Backup.xml', folder / 'bkupInfo.xml'):
                meta.write_text('<BackupMetadata/>')
            placeholder = (
                f'<Groups clsid="{gpo_tasks.GROUPS_CLSID}"><Group disabled="1">'
                '<Properties action="U"/></Group></Groups>'
            )
            path.write_text(placeholder)
            config = {'id': 'tier-1', 'admin_group': r'EXAMPLE\Tier Admins', 'computer_group': r'EXAMPLE\Tier PCs'}
            groups = gpo_tasks.build_local_admins('local-admins', [config])
            _, prefix, files = gpo_tasks.seed_files(seed, {}, groups)
            self.assertNotIn(prefix / gpo_tasks.LOCAL_ADMINS_PATH, files)
            self.assertEqual(path.read_text(), placeholder)
            path.write_text(placeholder.replace('disabled="1"', 'disabled="0"'))
            with self.assertRaises(ValueError):
                gpo_tasks.seed_files(seed, {}, groups)

    def test_backup_copy_changes_only_selected_xml_and_refuses_existing_output(self):
        backup_id = '20202020-2020-4020-8020-202020202020'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed = root / 'seed'
            folder = seed / ('{' + backup_id + '}')
            folder.mkdir(parents=True)
            for path in (seed / 'manifest.xml', folder / 'Backup.xml', folder / 'bkupInfo.xml'):
                path.write_text('<BackupMetadata/>')
            for scope in ('computer', 'user'):
                path = folder / 'DomainSysvol/GPO' / gpo_tasks.preference_path(scope)
                path.parent.mkdir(parents=True)
                path.write_text(
                    f'<ScheduledTasks clsid="{gpo_tasks.ROOT_CLSID}">'
                    f'<TaskV2 name="{gpo_tasks.SEED_NAME}"><Properties><Task><Settings>'
                    '<Enabled>false</Enabled></Settings></Task></Properties></TaskV2></ScheduledTasks>'
                )
            original = {path.relative_to(seed): path.read_bytes() for path in seed.rglob('*') if path.is_file()}
            profile = root / 'tasks.json'
            profile.write_text(json.dumps(self.profile))
            command = [sys.executable, str(TOOL), str(profile), '--seed', str(seed)]
            report = json.loads(subprocess.check_output(command, text=True))
            self.assertFalse(report['written'])
            output = root / 'candidate'
            self.assertEqual(
                json.loads(subprocess.check_output(command + ['--output', str(output)], text=True))['backup_id'],
                backup_id,
            )
            self.assertEqual({path.relative_to(output) for path in output.rglob('*') if path.is_file()}, set(original))
            for path, content in original.items():
                self.assertEqual((seed / path).read_bytes(), content)
                if path.name != 'ScheduledTasks.xml':
                    self.assertEqual((output / path).read_bytes(), content)
                else:
                    self.assertNotEqual(ET.parse(output / path).getroot()[0].get('name'), gpo_tasks.SEED_NAME)
            self.assertNotEqual(subprocess.run(command + ['--output', str(output)], capture_output=True).returncode, 0)
            (folder / 'DomainSysvol/GPO/Machine/Registry.pol').write_bytes(b'unmanaged')
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)


if __name__ == '__main__':
    unittest.main()
