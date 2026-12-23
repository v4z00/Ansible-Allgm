"""Offline tests for the update collector and its Ansible exchange."""

import gzip
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parents[2]
PLAYBOOK = ROOT / 'playbooks/update_report_collect'
sys.path.insert(0, str(ROOT / 'scripts'))
import update_report as report  # noqa: E402

SPEC = importlib.util.spec_from_file_location('update_report_linux', PLAYBOOK / 'files/update_report_linux.py')
linux = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(linux)

NOW = 1_798_000_000
BOOTS = {'linux': 'db8a161d-59fe-4667-8515-c903154e4054', 'windows': 'win:1797000000'}


def observation(platform, pending=False, **values):
    return {
        'payload': {
            'pending': pending,
            'reboot_status': 'ok',
            'boot_id': BOOTS[platform],
            'uptime_seconds': 200,
            'uptime_status': 'ok',
            'last_update': NOW - 400,
            'history_status': 'ok',
            'updates': 0,
            'security': 0,
            'updates_status': 'ok',
            'cache_age_seconds': 90,
            'cache_status': 'ok',
            'search_cache_time': NOW - 1800,
            **values,
        },
    }


class ReportTests(unittest.TestCase):
    def run_report(self, probes, previous=None, now=NOW, variables=None):
        variables = variables or {
            'debian': {'_report_platform': 'linux'},
            'windows': {'_report_platform': 'windows'},
        }
        with patch.object(report, '_query', return_value=(probes, 'Zeitlimit erreicht.')):
            result = report.collect(ROOT, variables, now, previous or {})
        return {(row['host'], row['service']): row for row in result}

    def test_linux_and_windows_pending_and_clear(self):
        for pending in (False, True):
            with self.subTest(pending=pending):
                facts = observation('windows', pending)
                rows = self.run_report(
                    {
                        'debian': {'linux': observation('linux', pending)},
                        'windows': {'windows': facts, 'windows_search': facts},
                    }
                )
                self.assertEqual(len(rows), 4)
                for host in ('debian', 'windows'):
                    reboot = rows[host, 'reboot']
                    self.assertIs(reboot['data']['pending'], pending)
                    self.assertEqual(reboot['data']['since'], NOW if pending else None)
                    self.assertEqual(reboot['data']['since_source'], 'first_observed' if pending else None)
                    self.assertEqual(rows[host, 'updates']['state'], 'ok')
                    self.assertEqual(rows[host, 'updates']['data']['last_update'], NOW - 400)

    def test_reboot_age_boundary_and_reset_after_boot_change(self):
        for platform in ('linux', 'windows'):
            with self.subTest(platform=platform):
                facts = observation(platform, True)
                probes = {'host': {platform: facts, 'windows_search': facts}}
                hosts = {'host': {'_report_platform': platform}}
                first = self.run_report(probes, variables=hosts)['host', 'reboot']
                previous = {'host': [first]}
                cases = ((7 * report.DAY - 1, 'ok'), (7 * report.DAY, 'warn'), (14 * report.DAY, 'crit'))
                for elapsed, state in cases:
                    row = self.run_report(probes, previous, now=NOW + elapsed, variables=hosts)['host', 'reboot']
                    self.assertEqual(row['state'], state)
                    self.assertEqual(row['data']['since'], NOW)
                facts['payload']['boot_id'] = BOOTS['linux' if platform == 'windows' else 'windows']
                row = self.run_report(probes, previous, now=NOW + 15 * report.DAY, variables=hosts)['host', 'reboot']
                self.assertEqual(row['state'], 'ok')
                self.assertEqual(row['data']['since'], NOW + 15 * report.DAY)

    def test_update_and_cache_thresholds_and_configuration(self):
        cases = (
            ({'updates': 1, 'security': 1}, 'warn'),
            ({'updates': 10, 'security': 10}, 'crit'),
            ({'updates': 24}, 'ok'),
            ({'updates': 25}, 'warn'),
            ({'updates': 100}, 'crit'),
            ({'cache_age_seconds': 48 * report.HOUR - 1}, 'ok'),
            ({'cache_age_seconds': 48 * report.HOUR}, 'warn'),
        )
        for values, expected in cases:
            with self.subTest(values=values):
                result = self.run_report({'debian': {'linux': observation('linux', **values)}})
                self.assertEqual(result['debian', 'updates']['state'], expected)
        hosts = {'debian': {'_report_platform': 'linux', 'update_report_updates_warn': '2'}}
        probes = {'debian': {'linux': observation('linux', updates=2)}}
        self.assertEqual(self.run_report(probes, variables=hosts)['debian', 'updates']['state'], 'warn')
        hosts['debian']['update_report_updates_crit'] = 1
        self.assertEqual(self.run_report(probes, variables=hosts)['debian', 'updates']['state'], 'error')

    def test_linux_uses_marker_date_without_saved_history_and_prefers_older_observation(self):
        marker = NOW - 20 * report.DAY
        facts = observation('linux', True, marker_time=marker, uptime_seconds=30 * report.DAY)
        probes = {'debian': {'linux': facts}}
        row = self.run_report(probes)['debian', 'reboot']
        self.assertEqual(row['state'], 'crit')
        self.assertEqual(row['data']['since'], marker)
        self.assertEqual(row['data']['since_source'], 'marker')
        self.assertIn('Marker vom', row['message'])

        older = marker - report.DAY
        row['data'].update(since=older, since_source='first_observed')
        newer = self.run_report(probes, {'debian': [row]})['debian', 'reboot']
        self.assertEqual(newer['data']['since'], older)
        self.assertEqual(newer['data']['since_source'], 'first_observed')

        row['data'].update(since=marker + report.DAY)
        newer = self.run_report(probes, {'debian': [row]})['debian', 'reboot']
        self.assertEqual(newer['data']['since'], marker)
        self.assertEqual(newer['data']['since_source'], 'marker')

        for invalid in (NOW + 1, NOW - 31 * report.DAY):
            facts['payload']['marker_time'] = invalid
            row = self.run_report(probes)['debian', 'reboot']
            self.assertEqual(row['data']['since'], NOW)
            self.assertEqual(row['data']['since_source'], 'first_observed')

    def test_optional_security_classification_preserves_other_update_data_and_severity(self):
        for platform, host in (('linux', 'debian'), ('windows', 'windows')):
            for count, state in ((5, 'ok'), (25, 'warn'), (100, 'crit')):
                with self.subTest(platform=platform, count=count):
                    facts = observation(platform, security=None, updates=count)
                    row = self.run_report({host: {platform: facts, 'windows_search': facts}})[host, 'updates']
                    self.assertEqual(row['state'], state)
                    self.assertEqual(row['data']['updates'], count)
                    self.assertEqual(row['data']['last_update'], NOW - 400)
                    self.assertEqual(row['data']['uptime_seconds'], 200)
                    self.assertIsNone(row['data']['security'])
                    self.assertIn('Sicherheitsanteil nicht bestimmbar', row['message'])

    def test_partial_unknowns_and_feature_skip_are_distinct(self):
        rows = self.run_report(
            {
                'debian': {'linux': observation('linux', None, reboot_status='unknown', security=None, updates=5)},
                'windows': {'windows': observation('windows'), 'windows_search': {'failed': True}},
            }
        )
        self.assertEqual(rows['debian', 'reboot']['state'], 'unknown')
        self.assertIsNone(rows['debian', 'reboot']['data']['pending'])
        self.assertEqual(rows['debian', 'updates']['state'], 'ok')
        self.assertEqual(rows['windows', 'updates']['state'], 'error')
        self.assertEqual(rows['windows', 'reboot']['state'], 'ok')
        hosts = {'debian': {'_report_platform': 'linux', 'update_report_enabled': False}}
        with patch.object(report, '_query') as query:
            self.assertTrue(all(row['state'] == 'skip' for row in report.collect(ROOT, hosts, NOW, {})))
        query.assert_not_called()

    def test_unreachable_retains_last_values_without_affecting_other_hosts(self):
        linux_observation = {'debian': {'linux': observation('linux', True, updates=3)}}
        first = self.run_report(linux_observation)
        facts = observation('windows')
        rows = self.run_report(
            {
                'debian': {'linux': {'unreachable': True}},
                'windows': {'windows': facts, 'windows_search': facts},
            },
            {'debian': [first['debian', 'updates'], first['debian', 'reboot']]},
            now=NOW + 10,
        )
        for service in ('updates', 'reboot'):
            row = rows['debian', service]
            self.assertEqual(row['state'], 'error')
            self.assertIn('veraltet', row['message'])
            self.assertTrue(row['data']['stale'])
            self.assertEqual(row['data']['measured_at'], NOW)
            self.assertEqual(row['data']['updates'], 3)
            self.assertEqual(rows['windows', service]['state'], 'ok')

    def test_timeout_keeps_completed_results_and_rejects_mismatched_host(self):
        def partial(command, **kwargs):
            request = json.loads(Path(command[command.index('-e') + 1][1:]).read_text())
            directory = Path(request['_update_report_directory'])
            (directory / '0-linux.json').write_text(json.dumps({'host': 'one', **observation('linux')}))
            (directory / '1-linux.json').write_text(json.dumps({'host': 'unrelated', **observation('linux')}))
            self.assertTrue(kwargs['start_new_session'])
            process = MagicMock(pid=321)
            process.wait.side_effect = subprocess.TimeoutExpired(command, report.TIMEOUT)
            handle = MagicMock()
            handle.__enter__.return_value = process
            return handle

        with (
            patch.object(report.shutil, 'which', return_value='/fake/ansible-playbook'),
            patch.object(report.subprocess, 'Popen', side_effect=partial),
            patch.object(report.os, 'killpg') as kill,
        ):
            rows = report.collect(ROOT, {name: {'_report_platform': 'linux'} for name in ('one', 'two')}, NOW, {})
        kill.assert_called_once_with(321, report.signal.SIGKILL)
        self.assertEqual([row['state'] for row in rows], ['ok', 'ok', 'error', 'error'])
        self.assertIn('Zeitlimit', rows[-1]['message'])


class LinuxProbeTests(unittest.TestCase):
    def test_reboot_marker_absence_needs_a_known_provider(self):
        with tempfile.TemporaryDirectory() as directory:
            marker, provider = Path(directory) / 'required', Path(directory) / 'provider'
            with patch.object(linux, 'REBOOT_MARKERS', (marker,)), patch.object(linux, 'REBOOT_PROVIDERS', (provider,)):
                self.assertEqual(linux.reboot_pending(), {'reboot_status': 'unknown'})
                provider.touch()
                self.assertIs(linux.reboot_pending()['pending'], False)
                marker.touch()
                self.assertIs(linux.reboot_pending()['pending'], True)

    def test_reboot_marker_time_must_be_within_current_boot(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'required'
            marker.touch()
            with patch.object(linux, 'REBOOT_MARKERS', (marker,)), patch.object(linux.time, 'time', return_value=NOW):
                for age in (-1, 0, 20 * report.DAY, 31 * report.DAY):
                    with self.subTest(age=age):
                        stamp = NOW - age
                        os.utime(marker, (stamp, stamp))
                        result = linux.reboot_pending(30 * report.DAY)
                        self.assertTrue(result['pending'])
                        self.assertEqual(result.get('marker_time'), stamp if 0 <= age <= 30 * report.DAY else None)

    def test_broken_apt_origin_metadata_preserves_update_count(self):
        class NoOrigin:
            @property
            def origins(self):
                raise RuntimeError('metadata unavailable')

        cache = [SimpleNamespace(is_upgradable=True, candidate=NoOrigin())]
        with patch.dict(sys.modules, {'apt': SimpleNamespace(Cache=lambda **kwargs: cache)}):
            self.assertEqual(linux.apt_candidates(), (1, None))

    def test_dpkg_history_needs_a_completed_upgrade_and_reads_rotations(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / 'dpkg.log'
            with gzip.open(str(log) + '.2.gz', 'wt') as stream:
                stream.write('2026-12-01 09:00:00 upgrade abc:amd64 1 2\n')
                stream.write('2026-12-01 09:01:00 status installed abc:amd64 2\n')
            log.write_text(
                '2026-12-02 09:00:00 upgrade abc:amd64 2 3\n'
                '2026-12-02 09:20:00 install xyz:amd64 <none> 2\n'
                '2026-12-02 09:21:00 status installed xyz:amd64 2\n'
            )
            with patch.object(linux, 'local_timestamp', side_effect=lambda text: {'2026-12-01 09:01:00': 100}[text]):
                self.assertEqual(linux.last_upgrade(log), 100)

    def test_apt_without_existing_index_never_reports_zero(self):
        with (
            patch.object(linux.shutil, 'which', return_value='/fake/apt-get'),
            patch.object(linux, 'apt_command', return_value=subprocess.CompletedProcess([], 0, '')),
        ):
            self.assertEqual(linux.apt_observation(), {'updates_status': 'unknown', 'cache_status': 'unknown'})


class WireTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('ansible-playbook'), 'requires an isolated Ansible runtime')
    def test_ssh_forces_first_host_key_option_and_keeps_spool(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            shutil.copytree(PLAYBOOK, project / 'playbooks/update_report_collect')
            stub = project / 'ssh-stub'
            stub.write_text(
                f'#!{sys.executable}\n'
                'import json, os, sys\n'
                'sys.stdin.buffer.read()\n'
                'with open(os.environ["UPDATE_TEST_SSH_LOG"], "a") as log:\n'
                '    log.write(json.dumps(sys.argv[1:]) + "\\n")\n'
                'print(json.dumps({"changed": False, "rc": 0, "stdout": os.environ["UPDATE_TEST_RESPONSE"]}))\n'
            )
            stub.chmod(0o700)
            inventory = project / 'inventory'
            inventory.write_text(
                '[all]\n'
                "inventoryargs ansible_ssh_args='-o StrictHostKeyChecking=accept-new -o ConnectTimeout=9'\n"
                'configargs\n'
                '[all:vars]\n'
                'ansible_connection=ssh\n'
                f'ansible_ssh_executable={stub}\n'
                f'ansible_python_interpreter={sys.executable}\n'
                'ansible_pipelining=true\n'
                "ansible_ssh_common_args='-o StrictHostKeyChecking=no -o ProxyJump=fixture'\n"
            )
            config = project / 'ansible.cfg'
            config.write_text('[defaults]\ninventory = inventory\n')
            ssh_log = project / 'ssh-log.jsonl'
            env = {
                'ANSIBLE_CONFIG': str(config),
                'ANSIBLE_INVENTORY': str(inventory),
                'ANSIBLE_SSH_ARGS': '-o StrictHostKeyChecking=accept-new -o Compression=yes',
                'UPDATE_TEST_SSH_LOG': str(ssh_log),
                'UPDATE_TEST_RESPONSE': json.dumps(observation('linux', updates=3)['payload']),
            }
            hosts = {name: {'_report_platform': 'linux'} for name in ('inventoryargs', 'configargs')}
            with patch.dict(os.environ, env):
                rows = report.collect(project, hosts, NOW, {})
            self.assertEqual(
                [(row['host'], row['state']) for row in rows],
                [
                    ('inventoryargs', 'ok'),
                    ('inventoryargs', 'ok'),
                    ('configargs', 'ok'),
                    ('configargs', 'ok'),
                ],
            )
            self.assertEqual([row['data']['updates'] for row in rows], [3, 3, 3, 3])
            calls = [json.loads(line) for line in ssh_log.read_text().splitlines()]
            self.assertEqual(len(calls), 2)
            for args in calls:
                options = [arg for arg in args if arg.startswith('StrictHostKeyChecking=')]
                self.assertEqual(
                    options,
                    [
                        'StrictHostKeyChecking=yes',
                        'StrictHostKeyChecking=accept-new',
                        'StrictHostKeyChecking=no',
                    ],
                )
                self.assertIn('ProxyJump=fixture', args)
                self.assertIn('ConnectTimeout=9' if 'inventoryargs' in args else 'Compression=yes', args)

    @unittest.skipUnless(shutil.which('ansible-playbook'), 'requires an isolated Ansible runtime')
    def test_ansible_spool_uses_exact_inventory_names(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            shutil.copytree(PLAYBOOK, project / 'playbooks/update_report_collect')
            (project / 'inventory').write_text(
                'first ansible_connection=local\nsecond ansible_connection=local\n'
                '[first_group]\nuntargeted ansible_connection=local\n'
            )
            (project / 'ansible.cfg').write_text('[defaults]\ninventory = inventory\n')
            fake = json.dumps(observation('linux', updates=3)['payload'])
            script = project / 'playbooks/update_report_collect/files/update_report_linux.py'
            script.write_text(f'print({fake!r})\n')
            with patch.dict(os.environ, {'ANSIBLE_CONFIG': str(project / 'ansible.cfg')}):
                os.environ.pop('ANSIBLE_INVENTORY', None)
                rows = report.collect(
                    project,
                    {
                        'first': {'_report_platform': 'linux'},
                        'second': {'_report_platform': 'windows'},
                    },
                    NOW,
                    {},
                )
            self.assertEqual(
                [(row['host'], row['state']) for row in rows],
                [
                    ('first', 'ok'),
                    ('first', 'ok'),
                    ('second', 'error'),
                    ('second', 'error'),
                ],
            )
            self.assertEqual(rows[0]['data']['updates'], 3)
            self.assertIn('Windows-Verbindungsrichtlinie', rows[2]['message'])

    @unittest.skipUnless(shutil.which('pwsh'), 'requires PowerShell for the WUA fixture')
    def test_windows_offline_search_filters_previews_and_uses_security_classification(self):
        script = r"""
param([string]$Probe)
function New-Object {
    param([string]$ComObject)
    if ($ComObject -eq 'Microsoft.Update.AutoUpdate') {
        return @{ Results = @{ LastSearchSuccessDate = [datetime]'2026-12-01T10:00:00' } }
    }
    $session = [pscustomobject]@{}
    $session | Add-Member ScriptMethod CreateUpdateSearcher {
        $searcher = [pscustomobject]@{ Online = $true }
        $searcher | Add-Member ScriptMethod Search {
            if ($this.Online -or $args[0] -ne "IsInstalled=0 and IsHidden=0 and Type='Software' and BrowseOnly=0") {
                throw 'Expected an offline search for nonoptional software'
            }
            return @{ ResultCode = 2; Updates = @(
                @{ Title = 'Security Update'; Categories = @(@{ CategoryID = '0fa1201d-4330-4fa8-8ae9-b877473b6441' }) }
                @{ Title = 'Cumulative Update Preview'; Categories = @(@{ CategoryID = 'unclassified' }) }
                @{ Title = 'Vorschau des kumulativen Updates'; Categories = @(@{ CategoryID = 'unclassified' }) }
            ) }
        }
        return $searcher
    }
    return $session
}
$Ansible = @{}
& $Probe -Search
$Ansible.Result | ConvertTo-Json -Compress
"""
        self.assertEqual(
            self.windows_fixture(script),
            {
                'updates_status': 'ok',
                'updates': 1,
                'security': 1,
                'search_cache_time': 1796119200,
            },
        )

    @unittest.skipUnless(shutil.which('pwsh'), 'requires PowerShell for the reboot fixture')
    def test_windows_pending_requires_evidence_and_access_errors_never_mean_clear(self):
        script = r"""
param([string]$Probe)
function New-Object {
    param([string]$ComObject)
    if ($ComObject -ne 'Microsoft.Update.SystemInfo') { throw 'Unexpected COM object' }
    if ($scenario -eq 'provider-error') { throw 'WUA unavailable' }
    return @{ RebootRequired = $false }
}
function Get-Item {
    [CmdletBinding()]
    param([string]$LiteralPath)
    if ($scenario -eq 'pending' -and $LiteralPath.EndsWith('RebootPending')) { return @{} }
    throw [System.Management.Automation.ItemNotFoundException]::new()
}
function Get-CimInstance {
    param([string]$ClassName)
    return @{ LastBootUpTime = [datetime]::UtcNow.AddHours(-2) }
}
function Get-WinEvent {
    [CmdletBinding()]
    param([hashtable]$FilterHashtable, [int]$MaxEvents)
    return @{ TimeCreated = [datetime]'2026-12-02T10:00:00Z' }
}
$results = @()
foreach ($scenario in @('clear', 'pending', 'provider-error')) {
    $Ansible = @{}
    & $Probe
    $results += $Ansible.Result
}
ConvertTo-Json -InputObject $results -Compress
"""
        clear, pending, failed = self.windows_fixture(script)
        self.assertIs(clear['pending'], False)
        self.assertIs(pending['pending'], True)
        self.assertEqual(pending['last_update'], 1796205600)
        self.assertGreater(pending['uptime_seconds'], 0)
        self.assertNotIn('pending', failed)
        self.assertEqual(failed['reboot_status'], 'error')

    def windows_fixture(self, script):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / 'fixture.ps1'
            fixture.write_text(script)
            result = subprocess.run(
                [
                    'pwsh',
                    '-NoLogo',
                    '-NoProfile',
                    '-NonInteractive',
                    '-File',
                    str(fixture),
                    str(PLAYBOOK / 'files/update_report_windows.ps1'),
                ],
                text=True,
                capture_output=True,
                check=True,
                timeout=30,
            )
        return json.loads(result.stdout)


if __name__ == '__main__':
    unittest.main()
