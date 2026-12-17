"""The settings catalog describes exactly the contract fields, in contract order."""

import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
CATALOG = json.loads((ROOT / 'update_check/settings_catalog.json').read_text())
CONTRACT = json.loads((ROOT / 'update_check/settings_contract.json').read_text())


class SettingsCatalogSync(unittest.TestCase):
    def test_catalog_matches_contract_fields(self):
        keys = [rule['key'] for rule in CONTRACT['fields']]
        self.assertEqual(list(CATALOG['fields']), keys)

    def test_every_field_has_a_description(self):
        for key, info in CATALOG['fields'].items():
            with self.subTest(key=key):
                self.assertTrue(info.get('description', '').strip())

    def test_generator_reproduces_the_entire_catalog_without_changing_sources(self):
        spec = importlib.util.spec_from_file_location('build_catalog', ROOT / 'tools/update_check/build_catalog.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        reference = ROOT / 'examples/settings/all_settings.example.yml'
        before = reference.read_bytes()
        self.assertEqual(module.build(ROOT), CATALOG)
        self.assertEqual(reference.read_bytes(), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
