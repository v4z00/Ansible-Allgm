"""Offline GPO contract tests. Real AD/GPMC execution remains a separate pilot."""

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from jinja2 import Environment, StrictUndefined

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('gpo_plan', ROOT / 'roles/windows_gpo/filter_plugins/gpo_plan.py')
gpo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpo)
PWSH = os.environ.get('PWSH') or shutil.which('pwsh')


class Gpo(unittest.TestCase):
    def test_gpo_backup_selection_uses_only_configured_managed_settings(self):
        profiles = [
            {'id': 'security', 'name': 'Security', 'settings': {'winrm_basic': False}},
            {'id': 'manual', 'name': 'Manual', 'prefix': '', 'settings': {'winrm_basic': False}},
            {'id': 'existence_only', 'name': 'Reference', 'require_existing': True},
        ]
        self.assertEqual(gpo.backup_names([], profiles, 'Ansible: ', 'kerberos', True), ['Ansible: Security'])
        self.assertEqual(gpo.backup_names([], profiles, 'Ansible: ', 'kerberos', False), [])
        self.assertEqual(gpo.backup_names(['Manual'], profiles, 'Ansible: ', 'kerberos', True), ['Manual'])
        for names in ('Manual', ['Manual', 'manual'], ['  ']):
            with self.subTest(names=names), self.assertRaises(ValueError):
                gpo.backup_names(names, profiles, 'Ansible: ', 'kerberos', True)

    def test_only_explicit_typed_values_and_topic_names(self):
        data = gpo.plan(
            [{'id': 'security', 'name': 'Security', 'settings': {'winrm_basic': False, 'smb_client_signing': True}}]
        )
        self.assertEqual(data['profiles'][0]['name'], 'Ansible: Security')
        self.assertEqual([v['value'] for v in data['profiles'][0]['values']], [0, 1])
        self.assertEqual(gpo.plan([{'id': 'windows', 'name': 'Windows', 'settings': {}}])['profiles'], [])
        for value in ('false', 0, 1, [], {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                gpo.plan([{'id': 'security', 'name': 'Security', 'settings': {'winrm_basic': value}}])

    def test_unknown_settings_duplicate_names_and_ntlm_lockout_are_rejected(self):
        for profiles in (
            [{'id': 'security', 'name': 'Security', 'settings': {'typo': True}}],
            [{'id': 'a', 'name': 'Security'}, {'id': 'b', 'name': 'security'}],
            [{'id': 'security', 'name': 'Security', 'settings': {'ntlm_outgoing': 'deny'}}],
        ):
            with self.assertRaises(ValueError):
                gpo.plan(profiles)
        self.assertEqual(
            gpo.plan(
                [{'id': 'security', 'name': 'Security', 'settings': {'ntlm_outgoing': 'deny'}}], transport='kerberos'
            )['profiles'][0]['values'][0]['value'],
            2,
        )

    def test_profiles_can_address_existing_names_without_changing_the_global_prefix(self):
        profiles = [
            {'id': 'security', 'name': 'Security', 'settings': {'smb_server_signing': True}},
            {
                'id': 'remote',
                'name': 'WIN-RM',
                'prefix': '',
                'adopt_existing': True,
                'require_existing': True,
                'settings': {'winrm_basic': False},
            },
        ]
        standard, remote = gpo.plan(profiles)['profiles']
        self.assertEqual(standard['name'], 'Ansible: Security')
        self.assertNotIn('adopt_existing', standard)
        self.assertEqual(remote['name'], 'WIN-RM')
        self.assertTrue(remote['adopt_existing'])
        self.assertTrue(remote['require_existing'])

        verify = gpo.plan([{'id': 'wrapper', 'name': 'Deploy PS Wrapper', 'require_existing': True}])
        self.assertEqual(verify['profiles'][0]['values'], [])
        self.assertTrue(verify['profiles'][0]['require_existing'])

        for field, invalid in [('prefix', '\n'), ('adopt_existing', 'true'), ('require_existing', 'true')]:
            invalid_profile = {**profiles[1], field: invalid}
            with self.subTest(field=field), self.assertRaises(ValueError):
                gpo.plan([invalid_profile])

    def test_domain_catalog_and_workgroup_guards(self):
        profile = {
            'id': 'security',
            'name': 'Security',
            'settings': {
                'firewall_baseline': True,
                'bitlocker_ad_escrow': True,
                'defender_behavior_monitoring': True,
                'powershell_execution_policy': 'all_signed',
                'ldap_server_signing': True,
            },
        }
        values = gpo.plan([profile])['profiles'][0]['values']
        resolved = {v['name']: (v['type'], v['value']) for v in values}
        self.assertEqual(resolved['DisableBehaviorMonitoring'], ('DWord', 0))
        self.assertEqual(resolved['ExecutionPolicy'], ('String', 'AllSigned'))
        self.assertEqual(resolved['OSRequireActiveDirectoryBackup'], ('DWord', 1))
        self.assertEqual(resolved['LDAPServerIntegrity'], ('DWord', 2))
        self.assertEqual(sum(v['feature'] == 'firewall_baseline' for v in values), 9)
        with self.assertRaisesRegex(ValueError, 'Active Directory'):
            gpo.plan([profile], scope='workgroup')
        profile['settings'] = {'winrm_basic': False}
        with self.assertRaisesRegex(ValueError, 'disabling Basic'):
            gpo.plan([profile], transport='basic', scope='workgroup')
        self.assertEqual(
            gpo.plan([profile], transport='certificate', scope='workgroup')['profiles'][0]['values'][0]['value'], 0
        )
        with self.assertRaisesRegex(ValueError, 'one Workgroup profile'):
            gpo.plan([profile, dict(profile, id='other', name='Other')], scope='workgroup')

    def test_laps_accepts_ansible_integer_subclasses_without_accepting_booleans(self):
        class TaggedInt(int):
            pass

        options = {
            'password_length': TaggedInt(20),
            'password_complexity': TaggedInt(5),
            'history_size': TaggedInt(3),
            'post_authentication_actions': TaggedInt(11),
            'post_authentication_reset_hours': TaggedInt(4),
        }
        topic = {'id': 'security_ad', 'name': 'Security AD', 'settings': {'laps_ad': options}}
        output = gpo.plan([topic])['profiles'][0]['values']
        self.assertTrue(all(type(setting['value']) is int for setting in output))
        options['post_authentication_actions'] = True
        with self.assertRaisesRegex(ValueError, 'post-authentication'):
            gpo.plan([topic])

    def test_laps_accepts_scoped_reader_and_existing_account(self):
        options = {
            'password_length': 20,
            'password_complexity': 4,
            'history_size': 3,
            'post_authentication_actions': 3,
            'post_authentication_reset_hours': 4,
            'password_age_days': 30,
            'administrator_account': 'LapsAdmin',
            'encryption_principal_sid': 'S-1-5-21-100000001-100000002-100000003-1234',
            'backup_dsrm': False,
        }
        topic = {'id': 'laps', 'name': 'Windows LAPS', 'settings': {'laps_ad': options}}
        result = {item['name']: item['value'] for item in gpo.plan([topic])['profiles'][0]['values']}
        self.assertEqual(result['ADPasswordEncryptionPrincipal'], options['encryption_principal_sid'])
        self.assertEqual(result['AdministratorAccountName'], 'LapsAdmin')
        self.assertEqual(result['ADBackupDSRMPassword'], 0)
        for key, value in [
            ('backup_dsrm', 'false'),
            ('administrator_account', 'bad/name'),
            ('password_age_days', 0),
            ('encryption_principal_sid', 'Everyone'),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                gpo.compile_compound('laps_ad', dict(options, **{key: value}))

    def test_native_topics_and_named_laps_principal(self):
        uid = '0cce9215-69ae-11d9-bed3-505054503030'
        profile = {
            'id': 'security',
            'name': 'Security',
            'advanced_audit': {uid: 'none'},
            'user_rights': {'SeDenyInteractiveLogonRight': ['S-1-5-32-546'], 'SeBatchLogonRight': []},
            'ps_wrapper': {'source': r'Tools\Wrapper.exe', 'destination': r'C:\Program Files\Wrapper.exe'},
        }
        native = gpo.plan([profile])['profiles'][0]['native']
        self.assertEqual(native['advanced_audit'], {uid: 4})
        named = gpo.plan([{**profile, 'advanced_audit': {'logon': 'none'}}])['profiles'][0]['native']
        self.assertEqual(named['advanced_audit'], {uid: 4})
        self.assertEqual(native['user_rights'][1]['sids'], [])
        self.assertEqual(native, gpo.plan([profile])['profiles'][0]['native'])
        self.assertTrue(gpo.plan([{**profile, 'prefix': ''}])['profiles'][0]['require_existing'])
        for changes in (
            {'advanced_audit': {uid: 0}},
            {'user_rights': {'SeNetworkLogonRight': ['CHANGE_ME']}},
            {'ps_wrapper': {**profile['ps_wrapper'], 'source': r'..\Bad.exe'}},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                gpo.plan([{**profile, **changes}])
        with self.assertRaises(ValueError):
            gpo.plan([profile], scope='workgroup')
        rights = gpo.plan(
            [{**profile, 'user_rights': {'SeNetworkLogonRight': ['Domain Users'], 'SeBatchLogonRight': None}}]
        )['profiles'][0]['native']['user_rights']
        self.assertEqual(rights, [{'name': 'SeNetworkLogonRight', 'sids': ['Domain Users']}])
        guid = '11111111-1111-4111-8111-111111111111'
        self.assertEqual(
            gpo.plan([{**profile, 'expected_gpo_id': guid, 'require_existing': True}])['profiles'][0][
                'expected_gpo_id'
            ],
            guid,
        )
        with self.assertRaises(ValueError):
            gpo.plan([{**profile, 'expected_gpo_id': guid}])
        # The exact GUID binds previously managed names that never carried the prefix.
        unprefixed = gpo.plan([{**profile, 'expected_gpo_id': guid, 'require_existing': True, 'prefix': ''}])
        self.assertEqual(unprefixed['profiles'][0]['name'], 'Security')
        self.assertEqual(unprefixed['profiles'][0]['expected_gpo_id'], guid)
        for invalid in ({'expected_gpo_id': 'CHANGE_ME'}, {'initial_backup': {'path': 'C:\\T', 'id': guid}}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                gpo.plan(
                    [
                        {
                            'id': 'bound',
                            'name': 'Bound',
                            'prefix': '',
                            'require_existing': True,
                            'expected_gpo_id': guid,
                            **invalid,
                        }
                    ]
                )

        options = {
            'password_length': 20,
            'password_complexity': 5,
            'history_size': 3,
            'post_authentication_actions': 3,
            'post_authentication_reset_hours': 4,
            'passphrase_length': 6,
            'encryption_principal': r'EXAMPLE\LapsReaders',
        }
        values = {item['name']: item['value'] for item in gpo.compile_compound('laps_ad', options)}
        self.assertEqual(values['PassphraseLength'], 6)
        self.assertEqual(values['ADPasswordEncryptionPrincipal'], options['encryption_principal'])
        with self.assertRaises(ValueError):
            gpo.compile_compound('laps_ad', {**options, 'encryption_principal': 'LapsReaders'})

    @unittest.skipUnless(PWSH, 'PowerShell runtime required')
    def test_native_policy_files_with_mocked_ad(self):
        fixture = Path(__file__).with_name('gpo_native_fixture.ps1')
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [
                    PWSH,
                    '-NoProfile',
                    '-NonInteractive',
                    '-File',
                    str(fixture),
                    '-Root',
                    str(ROOT),
                    '-Directory',
                    directory,
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_initial_backup_is_scoped_and_typed(self):
        backup = {'path': r'C:\GpoTemplates', 'id': '11111111-1111-4111-8111-111111111111'}
        topic = {'id': 'audit', 'name': 'Security Audit', 'initial_backup': backup}
        self.assertEqual(gpo.plan([topic])['profiles'][0]['initial_backup'], backup)
        for path in (r'\server\share', r'C:\staging\..\other', 'C:relative', 'C:/forward'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                gpo.plan([dict(topic, initial_backup=dict(backup, path=path))])
        with self.assertRaisesRegex(ValueError, 'domain GPO'):
            gpo.plan([topic], scope='workgroup')

    def test_tls_and_explicit_security_values(self):
        option = {
            'tls_protocols': {'tls_1_0': {'server': False}, 'tls_1_1': {'server': False}},
            'tls_cipher_suite_order': ['TLS_AES_256_GCM_SHA384', 'TLS_AES_128_GCM_SHA256'],
            'security_registry': [
                {
                    'key': r'HKLM\Software\Policies\Microsoft\Windows Defender\Scan',
                    'name': 'DisableArchiveScanning',
                    'value': 0,
                }
            ],
        }
        topic = {'id': 'security', 'name': 'Security', 'settings': option}
        values = gpo.plan([topic])['profiles'][0]['values']
        self.assertEqual([v['value'] for v in values], [0, 0, 'TLS_AES_256_GCM_SHA384,TLS_AES_128_GCM_SHA256,', 0])
        self.assertTrue(values[0]['key'].endswith(r'\TLS 1.0\Server'))
        self.assertTrue(values[1]['key'].endswith(r'\TLS 1.1\Server'))
        for key, value in (
            ('tls_protocols', {'tls_1_0': {'server': 'false'}}),
            ('tls_cipher_suite_order', ['TLS_AES_256_GCM_SHA384'] * 2),
            ('tls_cipher_suite_order', ['TLS_A' + 'A' * 1024]),
            (
                'security_registry',
                [
                    {
                        'key': r'HKLM\Software\Policies\Microsoft\Windows\WinRM\Service',
                        'name': 'AllowUnencryptedTraffic',
                        'value': 1,
                    }
                ],
            ),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                gpo.plan([dict(topic, settings={**option, key: value})])

    def test_update_power_and_browser_policy_values(self):
        for key, name, value in [
            (r'HKLM\Software\Policies\Microsoft\Windows\WindowsUpdate\AU', 'NoAutoUpdate', 0),
            (r'HKLM\Software\Policies\Microsoft\Power\PowerSettings', 'ActivePowerScheme', 'test'),
            (r'HKLM\Software\Policies\Mozilla\Firefox', 'PasswordManagerEnabled', 0),
        ]:
            with self.subTest(key=key):
                record = {'key': key, 'name': name, 'value': value}
                self.assertEqual(gpo.security_registry('security_registry', [record])[0]['value'], value)

    def test_live_source_requires_exact_versions_and_own_target(self):
        source = {'id': '22222222-2222-4222-8222-222222222222', 'computer_version': 22, 'user_version': 4}
        topic = {'id': 'security', 'name': 'Security', 'initial_source': source}
        self.assertEqual(gpo.plan([topic])['profiles'][0]['initial_source'], source)
        with self.assertRaisesRegex(ValueError, 'computer_version'):
            gpo.plan([dict(topic, initial_source=dict(source, computer_version=True))])
        with self.assertRaisesRegex(ValueError, 'one per profile'):
            gpo.plan([dict(topic, initial_backup={'path': r'C:\GpoTemplates', 'id': source['id']})])

    def test_firewall_requires_explicit_controller_sources(self):
        self.assertEqual(gpo.winrm_https_firewall({}), {})
        config = {'gpo_name': 'Existing policy', 'remote_addresses': ['192.0.2.10/32', '2001:0db8::10', '192.0.2.10']}
        self.assertEqual(gpo.winrm_https_firewall(config)['remote_addresses'], ['192.0.2.10', '2001:db8::10'])
        for sources in (
            [],
            '192.0.2.10',
            ['Any'],
            ['LocalSubnet'],
            ['::/0'],
            ['0.0.0.0/0'],
            ['192.0.2.1/24'],
            ['fe80::1%6'],
        ):
            with self.subTest(sources=sources), self.assertRaises(ValueError):
                gpo.winrm_https_firewall(dict(config, remote_addresses=sources))
        with self.assertRaises(ValueError):
            gpo.winrm_https_firewall(dict(config, gpo_name=r'other.invalid\Policy'))

    @unittest.skipUnless(PWSH, 'PowerShell runtime required')
    def test_firewall_preview_apply_and_existing_policy_protection(self):
        template = ROOT / 'roles/windows_gpo/templates/manage-winrm-firewall.ps1.j2'
        fixture = Path(__file__).with_name('gpo_firewall_fixture.ps1')
        with tempfile.TemporaryDirectory() as directory:
            manager = Path(directory) / 'manage-winrm-firewall.ps1'
            manager.write_text(
                Environment(undefined=StrictUndefined)
                .from_string(template.read_text())
                .render(
                    role_path=str(ROOT / 'roles/windows_gpo'),
                    # The fixture mocks the GPMC COM backup catalog.
                    lookup=lambda _plugin, path, **_kwargs: (
                        '' if path.endswith('/Get-GpoBackupCatalog.ps1') else Path(path).read_text()
                    ),
                )
            )
            result = subprocess.run(
                [PWSH, '-NoProfile', '-NonInteractive', '-File', str(fixture), '-Manager', str(manager)],
                capture_output=True,
                text=True,
                timeout=30,
            )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    @unittest.skipUnless(PWSH, 'PowerShell runtime required')
    def test_native_parser_and_mocked_gpo_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            role = ROOT / 'roles/windows_gpo'
            text = (role / 'templates/manage.ps1.j2').read_text()

            # Keep the fixture's snapshot and backup catalog mocks; production uses the real functions.
            def lookup(kind, path, rstrip=False):
                stubbed = ('/Get-GpoRegistrySnapshot.ps1', '/Get-GpoBackupCatalog.ps1')
                return '' if path.endswith(stubbed) else Path(path).read_text()

            rendered = (
                Environment(undefined=StrictUndefined).from_string(text).render(role_path=str(role), lookup=lookup)
            )
            manager = directory / 'manage.ps1'
            manager.write_text(rendered)
            result = subprocess.run(
                [
                    PWSH,
                    '-NoProfile',
                    '-NonInteractive',
                    '-File',
                    str(Path(__file__).with_name('gpo_fixture.ps1')),
                    '-Root',
                    str(ROOT),
                    '-Directory',
                    str(directory),
                    '-Manager',
                    str(manager),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == '__main__':
    unittest.main()
