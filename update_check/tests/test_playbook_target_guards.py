"""Verify deployable playbooks guard target selection before running modules or roles."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import yaml

PLAYBOOKS = Path(__file__).resolve().parents[2] / "playbooks"
ANSIBLE = shutil.which("ansible-playbook")

# Read-only remote operations and controller-only operations with their own inputs.
UNTARGETED = {
    "controller_smoke.yml",
    "docker/check_docker.yml",
    "docker/check_portainer.yml",
    "docker/get_docker_ips.yaml",
    "maintenance/audit_uid_1000.yaml",
    "maintenance/check-dns.yml",
    "maintenance/get_resolv.yml",
    "maintenance/notify.yml",
    "maintenance/wan_check.yaml",
    "network/snmp_check.yml",
    "reporting/lynis_summary.yml",
    "scripts/setup_controller.yml",
    "scripts/show_status.yml",
    "scripts/summary_jobs.yml",
    "windows/check.yml",
}


def load_playbook(path):
    return yaml.safe_load((PLAYBOOKS / path).read_text())


class PlaybookTargetGuards(unittest.TestCase):
    @unittest.skipUnless(ANSIBLE, 'ansible-playbook required')
    def test_disabled_telegraf_and_keytabs_leave_hosts_with_a_green_result(self):
        features = {'telegraf': False, 'kerberos': True, 'kerberos_keytabs': False}
        paths = (
            'monitoring/deploy_telegraf.yml',
            'monitoring/deploy_telegraf_windows.yml',
            'identity/generate_keytabs.yml',
        )
        for path in paths:
            with self.subTest(path=path), tempfile.TemporaryDirectory() as directory:
                # Exercise the actual early guard with no production tasks available.
                book = Path(directory) / 'guard.yml'
                book.write_text(
                    yaml.safe_dump(
                        [
                            {
                                'hosts': 'fixture',
                                'connection': 'local',
                                'gather_facts': False,
                                'vars': {'features': features},
                                'pre_tasks': load_playbook(path)[0]['pre_tasks'][:2],
                                'tasks': [{'ansible.builtin.fail': {'msg': 'Deactivated host was not skipped'}}],
                            }
                        ]
                    )
                )
                result = subprocess.run(
                    [ANSIBLE, '-i', 'fixture,', '--limit', 'fixture', str(book)],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    timeout=30,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_guard(self, play, selector="ansible_limit"):
        self.assertIs(play["gather_facts"], False)
        task = play["pre_tasks"][0]
        self.assertIn("always", task["tags"])
        self.assertNotIn("when", task)
        conditions = task["ansible.builtin.assert"]["that"]
        if selector == "ansible_limit":
            self.assertIn("regex_replace('[,:]', '')", str(conditions))
        self.assertIn(selector, str(conditions))

    def test_mutating_plays_guard_targets_before_fact_gathering(self):
        special = {
            "backup/archive_legacy.yml",
            "backup/notify.yml",
            "bootstrap/root_access.yml",
            "checkmk/migrate_hosts.yml",
            "docker/deploy_docker_stacks.yml",
            "maintenance/manage_controller_schedules.yml",
            "scripts/checkmk_jobs.yml",
            "windows/read_hyperv_inventory.yml",
        }
        for path in PLAYBOOKS.rglob("*"):
            if path.suffix not in {".yaml", ".yml"} or path.parent.name in {"tasks", "vars"}:
                continue
            relative = path.relative_to(PLAYBOOKS).as_posix()
            if relative == "update_report_collect/save.yml":
                # This task include only writes the controller-side report spool.
                for task in load_playbook(path):
                    self.assertNotIn("hosts", task)
                    self.assertEqual(task["delegate_to"], "localhost")
                continue
            if relative in special | UNTARGETED:
                continue
            for play in load_playbook(path):
                with self.subTest(path=relative, play=play.get("name")):
                    if "ansible.builtin.import_playbook" in play:
                        self.assertTrue((path.parent / play["ansible.builtin.import_playbook"]).is_file())
                    else:
                        self.assert_guard(play)

    def test_checkmk_jobs_requires_exact_localhost_for_health_setup(self):
        existing, health = load_playbook("scripts/checkmk_jobs.yml")
        self.assert_guard(existing)
        self.assertEqual(health["hosts"], "localhost")
        self.assert_guard(health, "== 'localhost'")
        conditions = health["pre_tasks"][0]["ansible.builtin.assert"]["that"]
        self.assertIn("ansible_limit", conditions)
        self.assertIn("'controller-health' not in ansible_run_tags", conditions)

    def test_explicit_target_variables_for_bootstrap_migration_and_hyperv(self):
        for path, selector in (
            ("backup/archive_legacy.yml", "backup_root"),
            ("backup/notify.yml", "backup_summary_file"),
            ("maintenance/manage_controller_schedules.yml", "controller_schedules_entries"),
        ):
            with self.subTest(path=path):
                (local_play,) = load_playbook(path)
                self.assertEqual(local_play["hosts"], "localhost")
                self.assert_guard(local_play, selector)
        controller, runtime, _ = load_playbook("bootstrap/root_access.yml")
        for play in (controller, runtime):
            self.assert_guard(play, "bootstrap_target")
            self.assertNotIn("default('all')", str(play))
        limit_check, migration = load_playbook("checkmk/migrate_hosts.yml")
        self.assertTrue(limit_check["any_errors_fatal"])
        self.assertIn("always", limit_check["tasks"][0]["tags"])
        self.assert_guard(migration, "checkmk_backup_target_host")
        (hyperv,) = load_playbook("windows/read_hyperv_inventory.yml")
        self.assert_guard(hyperv, "hyperv_inventory_endpoints")
        self.assertEqual(hyperv["tasks"][0]["when"], "inventory_hostname in hyperv_inventory_endpoints")

    def test_docker_stack_guards_both_execution_paths(self):
        plays = load_playbook("docker/deploy_docker_stacks.yml")
        for hosts in {"docker_deployment_hosts", "localhost"}:
            play = next(play for play in plays if play["hosts"] == hosts)
            self.assert_guard(play)
            self.assertTrue(play.get("any_errors_fatal") or play["pre_tasks"][0]["any_errors_fatal"])

    def test_docker_local_preparation_uses_only_selected_remote_hosts(self):
        selection, controller, deployment = load_playbook("docker/prepare_deployment.yml")
        self.assertEqual(selection["hosts"], deployment["hosts"])
        self.assertEqual(controller["hosts"], "localhost")
        collect = selection["tasks"][0]
        self.assertEqual(collect["delegate_to"], "localhost")
        self.assertTrue(collect["delegate_facts"])
        self.assertIn("always", collect["tags"])
        self.assertEqual(collect["ansible.builtin.set_fact"]["_docker_prepare_hosts"], "{{ ansible_play_hosts_all }}")
        self.assertEqual(controller["tasks"][1]["loop"], "{{ _docker_prepare_hosts }}")

    @unittest.skipUnless(ANSIBLE, "ansible-playbook required")
    def test_tag_selection_runs_guard_and_explicit_limit_restricts_hosts(self):
        baseline = load_playbook("base.yml")[0]
        play = {
            "hosts": baseline["hosts"],
            "gather_facts": False,
            "connection": "local",
            "pre_tasks": baseline["pre_tasks"][:1],
            "tasks": [{"ansible.builtin.debug": {"msg": "would-deploy-{{ inventory_hostname }}"}, "tags": ["deploy"]}],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inventory = root / "inventory.ini"
            inventory.write_text("[all_linux_systems]\nalpha\nbeta\n[opnsense_firewall]\nappliance\n")
            config = root / "ansible.cfg"
            config.write_text("[defaults]\nretry_files_enabled = false\n")
            fixture = root / "fixture.yml"
            fixture.write_text(json.dumps([play]))
            env = {key: value for key, value in os.environ.items() if not key.startswith("ANSIBLE_")}
            env.update(HOME=str(root), ANSIBLE_CONFIG=str(config), ANSIBLE_LOCAL_TEMP=str(root / "ansible-tmp"))

            for limit in (None, "", " ", ", ,", " : : ", "alpha", "all", "alpha,beta", "alpha:beta"):
                with self.subTest(limit=limit):
                    options = ["--limit", limit] if limit is not None else []
                    result = subprocess.run(
                        [ANSIBLE, "-i", str(inventory), str(fixture), "--tags", "deploy", "--check", *options],
                        cwd=root,
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=25,
                    )
                    output = result.stdout + result.stderr
                    if limit in (None, "", " ", ", ,", " : : "):
                        self.assertNotEqual(result.returncode, 0, output)
                        self.assertIn("Specify --limit", output)
                        self.assertNotIn("would-deploy-", output)
                    else:
                        self.assertEqual(result.returncode, 0, output)
                        self.assertIn("would-deploy-alpha", output)
                        self.assertEqual("would-deploy-beta" in output, limit != "alpha")
                    self.assertNotIn("would-deploy-appliance", output)
