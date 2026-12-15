"""Signing metadata and mocked Authenticode workflow; actual signing needs Windows."""

import base64
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
import yaml

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('windows_signing_bundle', ROOT / 'scripts/windows_signing_bundle.py')
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)
PWSH = os.environ.get('PWSH') or shutil.which('pwsh')


class Signing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Synthetic code signer')])
        now = datetime.datetime.now(datetime.UTC)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CODE_SIGNING]), critical=False)
            .sign(key, hashes.SHA256())
        )
        self.certificate = self.root / 'public.cer'
        self.certificate.write_bytes(cert.public_bytes(serialization.Encoding.DER))
        self.code = self.root / 'code.ps1'
        self.code.write_text('Write-Output "synthetic"')

    def tearDown(self):
        self.tmp.cleanup()

    def test_code_batch_and_environment_identity_are_reproducible(self):
        rows = [{'path': 'programs/code.ps1', 'source': str(self.code)}]
        first = bundle.prepare(rows, self.certificate, self.root / 'cache')
        second = bundle.prepare(rows, self.certificate, self.root / 'cache')
        self.assertEqual(first['batch_id'], second['batch_id'])
        third = bundle.prepare(rows, self.certificate, self.root / 'cache', 'https://timestamp.example.invalid')
        self.assertNotEqual(first['batch_id'], third['batch_id'])
        self.assertTrue(bundle.certificate_info(self.certificate)['code_signing'])
        self.assertTrue(bundle.certificate_info(self.certificate)['self_issued'])

    def test_code_inventory_skips_private_configuration_before_reading(self):
        root = self.root / 'suite'
        root.mkdir()
        (root / 'start.ps1').write_text('Write-Output 1')
        private = root / 'config'
        private.mkdir()
        (private / 'credentials.ps1').write_text('do not read')
        (root / 'settings.json').write_text('do not read')
        original = Path.read_bytes

        def read(path):
            if path.parent.name == 'config' or path.suffix == '.json':
                self.fail('Private file opened by code inventory')
            return original(path)

        with patch.object(Path, 'read_bytes', read):
            rows = bundle.code_files(root)
        self.assertEqual([row['path'] for row in rows], ['start.ps1'])

    def test_pfx_is_not_read_by_artifact_preparation(self):
        private = self.root / 'key.pfx'
        private.write_bytes(b'synthetic placeholder')
        original = Path.read_bytes

        def read(path):
            if path.suffix == '.pfx':
                self.fail('Private key was opened by artifact builder')
            return original(path)

        with patch.object(Path, 'read_bytes', read), self.assertRaises(ValueError):
            bundle.certificate_identity(private)

    def test_invalid_paths_collisions_configs_and_symlinks_are_refused(self):
        for path in ('../bad.ps1', 'C:\\bad.ps1', 'x:stream.ps1', 'lib/bad.ps1 ', 'lib/NUL.ps1', 'lib/BAD~1.PS1'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                bundle.relative(path)
        rows = [{'path': 'A.ps1', 'source': str(self.code)}, {'path': 'a.ps1', 'source': str(self.code)}]
        with self.assertRaises(ValueError):
            bundle.prepare(rows, self.certificate, self.root / 'cache')
        source = self.root / 'secret.json'
        source.write_text('{}')
        with self.assertRaises(ValueError):
            bundle.prepare(
                [{'path': 'config/secret.json', 'source': str(source)}], self.certificate, self.root / 'cache'
            )
        linked = self.root / 'linked.ps1'
        linked.symlink_to(self.code)
        with self.assertRaises(ValueError):
            bundle.prepare([{'path': 'linked.ps1', 'source': str(linked)}], self.certificate, self.root / 'cache')

    def test_returned_byte_mapping_is_verified(self):
        result = bundle.prepare([{'path': 'code.ps1', 'source': str(self.code)}], self.certificate, self.root / 'cache')
        root = Path(result['signed_root'])
        (root / 'code.ps1').write_bytes(self.code.read_bytes())
        receipt = {
            'schema': 1,
            'certificate_thumbprint': result['certificate_thumbprint'],
            'files': [
                {
                    'path': 'code.ps1',
                    'source_sha256': result['files'][0]['sha256'],
                    'signed_sha256': result['files'][0]['sha256'],
                }
            ],
        }
        (root / 'signed-manifest.json').write_text(json.dumps(receipt))
        expected = json.loads(Path(result['source_manifest']).read_text())
        self.assertTrue(bundle.verify(root, expected))
        (root / 'code.ps1').write_text('tampered')
        with self.assertRaises(ValueError):
            bundle.verify(root, expected)

    def library(self):
        target = self.root / 'library'
        source = ROOT / 'artifacts/script-library'
        for name in ('windows/lib', 'windows/bin', 'lib/data'):
            shutil.copytree(source / name, target / name)
        return target

    def test_committed_library_manifest_matches_every_function(self):
        library = ROOT / 'artifacts/script-library'
        listed = {Path(p).name for p in bundle.library_manifest(library) if p.startswith('lib/functions/')}
        self.assertEqual(listed, {p.name for p in (library / 'windows/lib/functions').glob('*.ps1')})
        paths = [row['path'] for row in bundle.source_files(library)]
        self.assertIn(bundle.LIBRARY_LOADER, paths)
        self.assertTrue(set(bundle.LIBRARY_COMMANDS) <= set(paths))

    def test_library_excludes_stale_files_until_the_manifest_is_refreshed(self):
        library = self.library()
        before = bundle.source_files(library)
        stale = library / 'windows/lib/functions/Get-StaleValue.ps1'
        stale.write_text('throw "stale"')
        self.assertEqual(bundle.source_files(library), before)
        bundle.write_library_manifest(library)
        self.assertIn('lib/functions/Get-StaleValue.ps1', [row['path'] for row in bundle.source_files(library)])
        stale.unlink()
        with self.assertRaises(ValueError):
            bundle.source_files(library)

    def test_library_rejects_changed_code_data_and_symlinks(self):
        library = self.library()
        for name in ('windows/lib/functions/Get-JobState.ps1', 'lib/data/job-schema.sql'):
            path = library / name
            original = path.read_bytes()
            with self.subTest(name=name):
                path.write_bytes(original + b' ')
                with self.assertRaises(ValueError):
                    bundle.source_files(library)
                outside = self.root / 'outside'
                outside.write_bytes(original)
                path.unlink()
                path.symlink_to(outside)
                with self.assertRaises(ValueError):
                    bundle.source_files(library)
                path.unlink()
                path.write_bytes(original)
        functions = library / 'windows/lib/functions'
        functions.rename(self.root / 'functions')
        functions.symlink_to(self.root / 'functions', target_is_directory=True)
        with self.assertRaises(ValueError):
            bundle.source_files(library)

    def test_library_rejects_unsafe_or_duplicate_manifest_entries(self):
        library = self.library()
        loader = library / 'windows/lib/ScriptLibrary.psm1'
        original = loader.read_text()
        entry = next(line for line in original.splitlines(True) if 'Get-JobState.ps1' in line)
        for changed in (
            entry.replace('Get-JobState', '../Get-JobState'),
            entry.replace('lib/functions/', '/lib/functions/'),
            entry + entry,
            entry + entry.replace('Get-JobState', 'get-jobstate'),
            entry.replace("    '", "    'x"),
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                loader.write_text(original.replace(entry, changed))
                bundle.source_files(library)

    def test_library_receipt_requires_its_matching_seal(self):
        result = bundle.prepare(bundle.source_files(self.library()), self.certificate, self.root / 'cache')
        root = Path(result['signed_root'])
        rows = []
        for item in result['files']:
            (root / item['path']).write_bytes(base64.b64decode(item['content_base64']))
            rows.append({'path': item['path'], 'source_sha256': item['sha256'], 'signed_sha256': item['sha256']})
        receipt = {'schema': 1, 'certificate_thumbprint': result['certificate_thumbprint'], 'files': rows}
        data = json.dumps(receipt).encode()
        (root / 'signed-manifest.json').write_bytes(data)
        expected = json.loads(Path(result['source_manifest']).read_text())
        with self.assertRaises(FileNotFoundError):
            bundle.verify(root, expected)
        seal = root / 'signed-manifest.psd1'
        seal.write_text(f"@{{ schema = 1; receipt_sha256 = '{hashlib.sha256(data).hexdigest()}' }}\r\n# SIG #\r\n")
        self.assertTrue(bundle.verify(root, expected))
        (root / 'signed-manifest.json').write_bytes(data + b' ')
        with self.assertRaises(ValueError):
            bundle.verify(root, expected)

    def test_role_deploys_the_manifest_list_and_fetches_the_library_seal(self):
        binary = Path(sys.executable).with_name('ansible-playbook')
        if not binary.is_file():
            self.skipTest('Ansible controller runtime required')
        library = self.library()
        (library / 'windows/lib/functions/Get-StaleValue.ps1').write_text('throw "stale"')
        role = yaml.safe_load((ROOT / 'roles/windows_script_library/tasks/main.yml').read_text())
        inventory = next(task for task in role if task.get('register') == 'windows_library_inventory')
        command = inventory['ansible.builtin.command']
        command['argv'] = [
            value.replace('{{ role_path }}/../../artifacts/script-library', str(library)).replace(
                '{{ role_path }}/../..', str(ROOT)
            )
            for value in command['argv']
        ]
        deploy = next(task for task in role if 'manifest-listed' in task['name'])
        signer = yaml.safe_load((ROOT / 'roles/windows_code_signing/tasks/sign_on_host.yml').read_text())
        fetch = next(task for task in signer if 'ansible.builtin.fetch' in task)
        functions = sorted(p.name for p in (ROOT / 'artifacts/script-library/windows/lib/functions').glob('*.ps1'))
        play = self.root / 'role.yml'
        play.write_text(
            yaml.safe_dump(
                [
                    {
                        'hosts': 'localhost',
                        'connection': 'local',
                        'gather_facts': False,
                        'tasks': [
                            inventory,
                            {
                                'ansible.builtin.assert': {
                                    'that': [
                                        'deployed | sort == functions | sort',
                                        "library_fetch[-2:] == ['signed-manifest.json', 'signed-manifest.psd1']",
                                        "other_fetch == ['code.ps1', 'signed-manifest.json']",
                                    ]
                                },
                                'vars': {
                                    'functions': functions,
                                    'deployed': deploy['loop'],
                                    'library_fetch': fetch['loop'].replace('windows_signing_bundle', 'library_bundle'),
                                    'other_fetch': fetch['loop'].replace('windows_signing_bundle', 'other_bundle'),
                                    'library_bundle': {'files': [{'path': bundle.LIBRARY_LOADER}]},
                                    'other_bundle': {'files': [{'path': 'code.ps1'}]},
                                },
                            },
                        ],
                    }
                ]
            )
        )
        environment = {
            **os.environ,
            'ANSIBLE_LOCAL_TEMP': str(self.root / 'ansible-tmp'),
            'ANSIBLE_REMOTE_TMP': str(self.root / 'ansible-remote-tmp'),
        }
        result = subprocess.run(
            [str(binary), '-i', 'localhost,', str(play)], env=environment, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_presigned_cache_is_checked_before_publisher_trust(self):
        binary = Path(sys.executable).with_name('ansible-playbook')
        if not binary.is_file():
            self.skipTest('Ansible controller runtime required')
        scripts = self.root / 'scripts'
        scripts.mkdir()
        shutil.copy2(ROOT / 'scripts/windows_signing_bundle.py', scripts)
        tasks = self.root / 'roles/windows_code_signing/tasks'
        tasks.mkdir(parents=True)
        shutil.copy2(ROOT / 'roles/windows_code_signing/tasks/bundle.yml', tasks)
        (tasks / 'validate.yml').write_text('---\n[]\n')
        (tasks / 'sign_on_host.yml').write_text('- ansible.builtin.fail:\n    msg: SIGNER_PROCESS_MUST_NOT_RUN\n')
        (tasks / 'trust.yml').write_text(
            '- name: TEST_CONFIGURE_PUBLISHER_TRUST\n  ansible.builtin.debug:\n    msg: trust\n'
        )
        code_root = self.root / 'code'
        code_root.mkdir()
        shutil.copy2(self.code, code_root)
        cache = self.root / 'cache'
        batch = bundle.prepare(bundle.code_files(code_root), self.certificate, cache)
        signed_root = Path(batch['signed_root'])
        receipt = {
            'schema': 1,
            'certificate_thumbprint': batch['certificate_thumbprint'],
            'files': [
                {
                    'path': 'code.ps1',
                    'source_sha256': batch['files'][0]['sha256'],
                    'signed_sha256': batch['files'][0]['sha256'],
                }
            ],
        }
        variables = {
            'windows_signing_source_kind': 'code-root',
            'windows_signing_source_path': str(code_root),
            'windows_signing_effective': {
                'enabled': True,
                'use_presigned_cache': True,
                'public_certificate_src': str(self.certificate),
                'cache_root': str(cache),
                'timestamp_server': '',
            },
        }
        play = self.root / 'play.yml'
        play.write_text(
            yaml.safe_dump(
                [
                    {
                        'hosts': 'localhost',
                        'connection': 'local',
                        'gather_facts': False,
                        'vars': variables,
                        'tasks': [
                            {'ansible.builtin.include_role': {'name': 'windows_code_signing', 'tasks_from': 'bundle'}},
                            {'ansible.builtin.assert': {'that': 'windows_signed_bundle_root is defined'}},
                        ],
                    }
                ]
            )
        )
        command = [str(binary), '-i', 'localhost,', str(play)]
        environment = {
            **os.environ,
            'ANSIBLE_LOCAL_TEMP': str(self.root / 'ansible-tmp'),
            'ANSIBLE_REMOTE_TMP': str(self.root / 'ansible-remote-tmp'),
        }
        missing = subprocess.run(command, env=environment, capture_output=True, text=True, timeout=30)
        self.assertNotEqual(missing.returncode, 0)
        self.assertNotIn('TEST_CONFIGURE_PUBLISHER_TRUST', missing.stdout)
        shutil.copy2(self.code, signed_root)
        (signed_root / 'signed-manifest.json').write_text(json.dumps(receipt))
        valid = subprocess.run(command, env=environment, capture_output=True, text=True, timeout=30)
        self.assertEqual(valid.returncode, 0, valid.stdout + valid.stderr)
        self.assertIn('TEST_CONFIGURE_PUBLISHER_TRUST', valid.stdout)
        self.assertNotIn('SIGNER_PROCESS_MUST_NOT_RUN', valid.stdout)

    @unittest.skipUnless(PWSH, 'Portable PowerShell runtime required')
    def test_signer_control_flow_with_mock_authenticode_cmdlets(self):
        path = self.root / 'fixture'
        path.mkdir()
        result = subprocess.run(
            [
                PWSH,
                '-NoLogo',
                '-NoProfile',
                '-NonInteractive',
                '-File',
                str(Path(__file__).with_name('signing_fixture.ps1')),
                '-Root',
                str(ROOT),
                '-Directory',
                str(path),
            ],
            text=True,
            capture_output=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
