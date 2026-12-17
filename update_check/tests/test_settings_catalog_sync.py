"""The settings catalog describes exactly the contract fields, in contract order."""

import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
CATALOG = json.loads((ROOT / 'update_check/settings_catalog.json').read_text())
CONTRACT = json.loads((ROOT / 'update_check/settings_contract.json').read_text())
CURATED = (
    'host_updates_reboot',
    'ssh_rollback_timeout_seconds',
    'script_jobs_mail_to',
    'script_jobs_smtp',
    'script_security_channels',
)


class SettingsCatalogSync(unittest.TestCase):
    def test_catalog_matches_contract_fields(self):
        keys = [rule['key'] for rule in CONTRACT['fields']]
        self.assertEqual(list(CATALOG['fields']), keys)

    def test_every_field_has_a_description(self):
        for key, info in CATALOG['fields'].items():
            with self.subTest(key=key):
                self.assertTrue(info.get('description', '').strip())

    def test_generator_agrees_on_field_set_and_curated_texts(self):
        # A full rebuild depends on the reviewed first-run template; field set and
        # curated descriptions must still agree with the generator.
        try:
            spec = importlib.util.spec_from_file_location('build_catalog', ROOT / 'tools/update_check/build_catalog.py')
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        except ModuleNotFoundError as error:
            self.skipTest(f'generator dependency missing: {error.name}')
        with tempfile.TemporaryDirectory(prefix='catalog-build-') as temporary:
            # The generator writes an example file; never touch the checkout.
            package = Path(temporary)
            shutil.copytree(ROOT / 'examples', package / 'examples')
            (package / 'update_check').mkdir()
            shutil.copy(ROOT / 'update_check/settings_contract.json', package / 'update_check')
            fields = module.build(package, package, False)['fields']
        self.assertEqual(list(fields), list(CATALOG['fields']))
        for key in CURATED:
            with self.subTest(key=key):
                self.assertEqual(fields[key]['description'], CATALOG['fields'][key]['description'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
