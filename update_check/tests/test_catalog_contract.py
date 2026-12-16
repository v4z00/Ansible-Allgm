"""Check every catalog page against the rules of the form reader and the command registry."""

import copy
import json
from pathlib import Path, PurePosixPath
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "artifacts/script-library/lib/python"))
from notify_config import CHANNELS, ROUTE_DEFAULTS  # noqa: E402

FOLDERS = {"commands": "command", "playbooks": "playbook", "roles": "role", "configurations": "configuration"}
TYPES = {"string": str, "boolean": bool, "integer": int, "array": list}
MARKERS = {"```json", "<summary>Catalog metadata (JSON)</summary>"}


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def contract(text):
    """Return the metadata, or None for a plain guide."""
    if not any(line.strip() in MARKERS for line in text.splitlines()):
        return None
    _, start, block = text.partition("```json\n")
    block, end, rest = block.partition("\n```")
    if not start or not end or "```json" in rest:
        raise ValueError("exactly one closed JSON block required")
    return json.loads(block, object_pairs_hook=unique)


def field_problems(field, kind):
    name = field.get("id")
    for key, expected in {"id": str, "label": str, "description": str, "required": bool, "sensitive": bool}.items():
        if type(field.get(key)) is not expected or field[key] == "":
            yield f"field {name}: {key}"
    if field.get("type") not in TYPES:
        yield f"field {name}: type"
        return
    if field.get("sensitive") and {"default", "examples"} & field.keys():
        yield f"field {name}: value for a secret"
    choices = field.get("choices", [None])
    if (
        type(choices) is not list
        or not choices
        or ("choices" in field and any(type(item) is not TYPES[field["type"]] for item in choices))
    ):
        yield f"field {name}: choices"
    binding = field.get("binding")
    if binding is None:
        if kind == "command":
            yield f"field {name}: binding"
        return
    if binding.get("kind") not in ("flag", "option", "positional") or (
        binding["kind"] != "positional" and not re.fullmatch(r"-{1,2}[a-zA-Z][a-zA-Z0-9-]*", binding.get("name", ""))
    ):
        yield f"field {name}: binding"
    elif (binding["kind"] == "flag") != (field["type"] == "boolean"):
        yield f"field {name}: binding type"
    if field["type"] == "array" and binding.get("separator") != ",":
        yield f"field {name}: separator"


def problems(data, kind, registry):
    required = {
        "schema_version": int,
        "kind": str,
        "ref": str,
        "title": str,
        "documented": bool,
        "fields": list,
        "sources": list,
        "source_hashes": dict,
        "i18n": dict,
    }
    wrong = [key for key, expected in required.items() if type(data.get(key)) is not expected]
    if wrong:
        return wrong
    result = []
    if data["schema_version"] != 1:
        result.append("schema_version")
    if data["kind"] != kind:
        result.append("kind")
    reference = PurePosixPath(data["ref"])
    known = {
        "command": lambda: data["ref"] in registry,
        "playbook": lambda: (ROOT / reference).is_file(),
        "role": lambda: (ROOT / reference).is_dir(),
        "configuration": lambda: True,
    }
    if not data["ref"] or reference.is_absolute() or ".." in data["ref"] or not known[kind]():
        result.append("ref")
    if not data["title"] or data["title"] != data["i18n"].get("de", {}).get("title"):
        result.append("title")
    if data.keys() - required.keys() - {"constraints"}:
        result.append("unknown key")
    if set(data["sources"]) != data["source_hashes"].keys() or len(set(data["sources"])) != len(data["sources"]):
        result.append("sources")
    names = [field.get("id") for field in data["fields"]]
    if len(names) > 256 or len(set(names)) != len(names):
        result.append("fields")
    for field in data["fields"]:
        result.extend(field_problems(field, kind))
    if kind == "command" and data["documented"]:
        # An enabled form must offer the preview promised by the command registry.
        preview = registry.get(data["ref"], {}).get("menu", {}).get("preview")
        if preview and preview not in {(field.get("binding") or {}).get("name") for field in data["fields"]}:
            result.append("preview")
    for rule in data.get("constraints", []):
        if (
            not isinstance(rule, dict)
            or rule.get("kind") not in ("exactly_one_of", "at_most_one_of")
            or not rule.get("fields")
            or not set(rule["fields"]) <= set(names)
        ):
            result.append("constraints")
    return result


class CatalogContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = {}
        for path in sorted((ROOT / "bin/control.d").glob("*.json")):
            for command in json.loads(path.read_text(encoding="utf-8"))["commands"]:
                cls.registry[command["name"]] = command
        cls.pages = {
            path: contract(path.read_text(encoding="utf-8")) for path in sorted((ROOT / "descriptions").rglob("*.md"))
        }

    def page(self, name):
        return copy.deepcopy(self.pages[ROOT / f"descriptions/commands/{name}.md"])

    def test_every_catalog_page(self):
        references = set()
        for path, data in self.pages.items():
            folder = path.relative_to(ROOT / "descriptions").parts[0]
            with self.subTest(page=str(path.relative_to(ROOT))):
                self.assertLess(path.stat().st_size, 512 * 1024)
                if data is None:
                    self.assertNotEqual(folder, "commands", "a command needs metadata")
                    continue
                self.assertEqual(problems(data, FOLDERS[folder], self.registry), [])
                self.assertNotIn((data["kind"], data["ref"]), references)
                references.add((data["kind"], data["ref"]))
                if folder == "commands":
                    self.assertEqual(data["ref"], path.stem)
        self.assertEqual({ref for kind, ref in references if kind == "command"}, self.registry.keys())

    def test_notification_choices_match_the_runtime(self):
        channel, route = self.page("notify-test")["fields"]
        self.assertEqual(channel["choices"], sorted(CHANNELS))
        self.assertEqual(route["choices"], sorted(ROUTE_DEFAULTS))

    def test_damaged_contracts_are_detected(self):
        valid = self.page("notify-test")
        self.assertEqual(problems(valid, "command", self.registry), [])
        for key in ("schema_version", "kind", "ref", "title", "documented", "fields", "sources", "i18n"):
            with self.subTest(missing=key):
                broken = {name: value for name, value in valid.items() if name != key}
                self.assertIn(key, problems(broken, "command", self.registry))
        changes = {
            "kind": {"kind": "playbook"},
            "ref": {"ref": "missing-command"},
            "title": {"title": "Other"},
            "unknown key": {"target": False},
            "constraints": {"constraints": ["free text"]},
            "fields": {"fields": valid["fields"] * 2},
            "sources": {"sources": []},
        }
        for expected, change in changes.items():
            with self.subTest(changed=expected):
                self.assertIn(expected, problems(valid | change, "command", self.registry))
        for change in ({"binding": None}, {"type": "text"}, {"sensitive": True, "default": "x"}, {"choices": []}):
            with self.subTest(field=change):
                field = valid["fields"][0] | change
                self.assertTrue(problems(valid | {"fields": [field]}, "command", self.registry))

    def test_missing_preview_is_detected(self):
        data = self.page("windows-gpo")
        data["fields"] = [field for field in data["fields"] if field["id"] != "check"]
        self.assertEqual(problems(data, "command", self.registry), ["preview"])

    def test_damaged_blocks_are_detected(self):
        self.assertIsNone(contract("# Guide\n"))
        for text in (
            "```json\n{}\n",
            "<summary>Catalog metadata (JSON)</summary>\n",
            "```json\n{}\n```\n```json\n{}\n```\n",
            '```json\n{"ref":"a","ref":"b"}\n```\n',
            "```json\n{\n```\n",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                contract(text)


if __name__ == "__main__":
    unittest.main()
