import hashlib
from io import BytesIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.collection_lock import install


class CollectionLockTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.lock = self.root / "collections.lock.json"
        self.artifact = b"fixture collection"
        self.name = "example.collection"
        self.versions = {self.name: "1.2.3"}

    def write(self, records):
        self.lock.write_text(json.dumps({"schema": 1, "collections": records}))

    def test_correct_hash_installs_local_file(self):
        self.write({self.name: {"version": "1.2.3", "sha256": hashlib.sha256(self.artifact).hexdigest()}})

        def verify_call(argv, *, check):
            self.assertTrue(check)
            self.assertIn("--no-deps", argv)
            self.assertEqual(Path(argv[-1]).name, "example-collection-1.2.3.tar.gz")
            self.assertEqual(Path(argv[-1]).read_bytes(), self.artifact)

        with (
            patch("tools.collection_lock.urlopen", return_value=BytesIO(self.artifact)),
            patch("tools.collection_lock.subprocess.run", side_effect=verify_call) as run,
        ):
            install(self.versions, self.lock, "/usr/bin/ansible-galaxy", self.root)
            run.assert_called_once()

    def test_wrong_hash_refuses_installation(self):
        self.write({self.name: {"version": "1.2.3", "sha256": "0" * 64}})
        with (
            patch("tools.collection_lock.urlopen", return_value=BytesIO(self.artifact)),
            patch("tools.collection_lock.subprocess.run") as run,
            self.assertRaisesRegex(ValueError, "SHA-256 mismatch"),
        ):
            install(self.versions, self.lock, "/usr/bin/ansible-galaxy", self.root)
        run.assert_not_called()

    def test_missing_entry_or_digest_refuses_before_download(self):
        with patch("tools.collection_lock.urlopen") as download, patch("tools.collection_lock.subprocess.run") as run:
            for records in ({}, {self.name: {"version": "1.2.3"}}):
                with self.subTest(records=records), self.assertRaises(ValueError):
                    self.write(records)
                    install(self.versions, self.lock, "/usr/bin/ansible-galaxy", self.root)
            download.assert_not_called()
            run.assert_not_called()
