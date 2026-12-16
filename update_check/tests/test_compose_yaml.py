"""Compose merge tags are valid in Compose files only; the YAML checks stay strict everywhere else."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "update_check"))
import check  # noqa: E402 - Use the checker from this checkout.
import probes  # noqa: E402

COMPOSE = "playbooks/services/relay/compose.macvlan.yml"
OVERLAY = (
    "services:\n  relay:\n    ports: !reset []\n    environment: !override\n      MODE: test\n    user: !reset null\n"
)
INVALID = {
    "duplicate": "services:\n  relay: {}\n  relay: {}\n",
    "duplicate below tag": "services:\n  relay:\n    environment: !override\n      A: 1\n      A: 2\n",
    "duplicate in tagged list": "services:\n  relay:\n    ports: !override\n      - {a: 1, a: 2}\n",
    "unknown tag": "services:\n  relay:\n    ports: !remove []\n",
    "python tag": "services:\n  relay: !!python/object/apply:os.getcwd []\n",
    "python tag below reset": "services:\n  relay: !reset [!!python/name:os.system ]\n",
    "syntax": "services: [\n",
    "two documents": "services: {}\n---\nservices: {}\n",
}
FOREIGN = (
    "playbooks/site.yml",
    "playbooks/services/relay/my-compose.yml",
    "playbooks/docker/tasks/compose.yml",
    "playbooks/docker/vars/compose.yml",
    "roles/relay/tasks/compose.yml",
    "roles/relay/defaults/compose.yml",
    "inventory/compose.yml",
)


class ComposeYamlTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "ansible.cfg").write_text("[defaults]\n")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def issues(self):
        (row,) = (row for row in probes.local_configuration(self.root, check) if row["id"] == "yaml_struktur")
        self.assertEqual(row["status"] == "OK", not row["issues"])
        return [issue["path"] for issue in row["issues"]]

    def syntax(self):
        for name in ("update_check", "scripts", "artifacts", "lib"):
            link = self.root / name
            if not link.exists():
                link.symlink_to(ROOT / name)
        tools = self.root / "test-bin"
        tools.mkdir(exist_ok=True)
        for name, body in {
            "ansible-playbook": 'echo "$2" >> called',
            "python3": f'exec "{sys.executable}" "$@"',
        }.items():
            (tools / name).write_text(f"#!/bin/sh\n{body}\n")
            (tools / name).chmod(0o700)
        env = dict(os.environ, PATH=f"{tools}{os.pathsep}{os.environ['PATH']}", PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(
            ["bash", str(ROOT / "bin/control.d/syntax.sh")], cwd=self.root, env=env, capture_output=True, text=True
        )

    def test_compose_merge_tags_are_accepted(self):
        for name in ("compose.yml", "compose.yaml", "compose.macvlan.yml", "docker-compose.override.yml"):
            self.write("playbooks/services/relay/" + name, OVERLAY)
        self.write("playbooks/site.yml", "- hosts: localhost\n")
        self.assertEqual(self.issues(), [])
        result = self.syntax()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "called").read_text(), "playbooks/site.yml\n")

    def test_invalid_compose_files_are_rejected(self):
        for name, text in INVALID.items():
            with self.subTest(name=name):
                self.write(COMPOSE, text)
                self.assertEqual(self.issues(), [COMPOSE])
                self.assertNotEqual(self.syntax().returncode, 0)

    def test_tags_stay_invalid_outside_compose_files(self):
        for name in FOREIGN:
            with self.subTest(name=name):
                path = self.write(name, OVERLAY)
                self.assertEqual(self.issues(), [name])
                path.unlink()
        # A matching name is not enough: playbooks and variable files keep the strict loader.
        for text in ("- hosts: all\n  vars: !reset {}\n", "example: !reset []\n"):
            with self.subTest(text=text):
                self.write(COMPOSE, text)
                self.assertEqual(self.issues(), [COMPOSE])
                self.assertNotEqual(self.syntax().returncode, 0)

    def test_shared_loaders_do_not_learn_the_tags(self):
        for loader in (check.UniqueLoader, check.yaml.SafeLoader):
            self.assertFalse({"!reset", "!override"} & loader.yaml_constructors.keys())
        self.assertEqual(check.load_project_yaml(COMPOSE, OVERLAY)["services"]["relay"]["ports"], [])


if __name__ == "__main__":
    unittest.main()
