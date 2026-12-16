"""Classify outdated update previews without losing the reason or exposing stored values."""

import copy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "update_check/tests"), str(ROOT / "update_check"), str(ROOT / "tools")]
import release_trust  # noqa: E402 - Use the verifier from this checkout.
import test_branches  # noqa: E402 - Reuse the disposable controller fixture.

PLAN = {"plan": "a" * 64, "releases": {"Allgm": {"tag": "v1.0.0"}}, "generation": 1}
CHANGES = {
    "plan": {"plan": "private-plan"},
    "releases": {"releases": {"Allgm": {"tag": "private-tag"}}},
    "generation": {"generation": 987654},
    "unknown": {"private-key": "private-value"},
}


class PreviewChangeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.history = release_trust.History(SimpleNamespace(generation=1), self.root, self.root / "state")

    def test_categories_alone_and_combined(self):
        self.assertEqual(self.history.preview_changes("stable", PLAN), ())
        names = list(CHANGES)
        for mask in range(1 << len(names)):
            expected = tuple(name for bit, name in enumerate(names) if mask >> bit & 1)
            stored = copy.deepcopy(PLAN)
            for name in expected:
                stored |= CHANGES[name]
            with self.subTest(expected=expected):
                self.history.remember_preview("stable", stored)
                self.assertEqual(self.history.preview_changes("stable", PLAN), expected)
        self.assertEqual(self.history.preview_changes("staging", PLAN), ())

    def test_damaged_or_foreign_content_is_unknown(self):
        self.history.remember_preview("stable", PLAN)
        path = self.history.preview.with_suffix(".stable.json")
        missing = {key: value for key, value in PLAN.items() if key != "plan"}
        for text in (
            "",
            "{",
            "[]",
            "null",
            '{"plan":"a","plan":"b"}',
            json.dumps(missing),
            json.dumps(PLAN | {"generation": "1"}),
            json.dumps(PLAN | {"generation": True}),
            json.dumps(PLAN | {"generation": 1.0}),
        ):
            with self.subTest(text=text):
                path.write_text(text)
                self.assertEqual(self.history.preview_changes("stable", PLAN), ("unknown",))

    def test_unsafe_preview_file_still_fails_closed(self):
        self.history.remember_preview("stable", PLAN)
        path = self.history.preview.with_suffix(".stable.json")
        path.chmod(0o666)
        with self.assertRaises(OSError):
            self.history.preview_changes("stable", PLAN)


class BlockedApplyTest(unittest.TestCase):
    """Run the real command against the local release fixture."""

    setUp = test_branches.BranchTests.setUp
    git = test_branches.BranchTests.git
    file = test_branches.BranchTests.file
    commit = test_branches.BranchTests.commit
    control = test_branches.BranchTests.control

    def preview_file(self, channel):
        (path,) = self.work.rglob(f"*.preview.{channel}.json")
        return path

    def blocked(self, channel, changes, *options, lang="en"):
        path = self.preview_file(channel)
        original = json.loads(path.read_text())
        path.write_text(json.dumps(original | changes))
        self.env["CONTROLLER_LANG"] = lang
        output = self.control("update-check", *options, "--apply", code=1)
        self.assertEqual(json.loads(path.read_text()), original)
        self.assertNotIn("private", output)
        self.assertNotIn("987654", output)
        self.assertNotIn(original["plan"], output)
        return output

    def test_block_names_each_change_and_never_installs(self):
        self.control("update-check", "--staging", "--remote")
        staged = self.controller / "scripts/staging-only.sh"
        labels = {
            "de": ("Updateplan:", "Release-Metadaten:", "Vertrauensrichtlinie:", "Unbekannt:"),
            "en": ("Update plan:", "Release metadata:", "Trust policy:", "Unknown:"),
        }
        cases = [(name,) for name in CHANGES] + [tuple(CHANGES)]
        for lang, words in labels.items():
            for names in cases:
                with self.subTest(lang=lang, names=names):
                    stored = {}
                    for name in names:
                        stored |= CHANGES[name]
                    output = self.blocked("staging", stored, "--staging", lang=lang)
                    for name, word in zip(CHANGES, words, strict=True):
                        self.assertEqual(word in output, name in names)
                    preview = output.index("bin/control update-check --staging --remote")
                    self.assertLess(preview, output.index("bin/control update-check --staging --apply"))
                    self.assertFalse(staged.exists())
        # An unchanged follow-up run passes the same check and installs once.
        self.control("update-check", "--staging", "--remote")
        self.control("update-check", "--staging", "--apply")
        self.assertTrue(staged.exists())

    def test_stable_instructions_and_json_categories(self):
        self.control("update-check", "--remote")
        output = self.blocked("stable", CHANGES["generation"])
        self.assertIn("bin/control update-check --remote", output)
        self.assertNotIn("--staging", output)
        path = self.preview_file("stable")
        path.write_text("{")
        report = json.loads(self.control("update-check", "--apply", "--json", code=1))
        self.assertEqual((report["preview_changes"], report["applied"]), (["unknown"], False))
        self.control("update-check", "--apply")

    def test_new_release_after_preview_is_reported(self):
        self.control("update-check", "--staging", "--remote")
        self.git("switch", "-q", "staging")
        self.file("scripts/staging-only.sh", "newer\n")
        self.commit()
        report = json.loads(self.control("update-check", "--staging", "--apply", "--json", code=1))
        self.assertEqual(report["preview_changes"], ["plan", "releases"])
        self.control("update-check", "--staging", "--apply")
        self.assertEqual((self.controller / "scripts/staging-only.sh").read_text(), "newer\n")
