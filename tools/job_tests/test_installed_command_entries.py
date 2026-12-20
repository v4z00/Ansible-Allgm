"""Installed bin/control entries that start Python helpers and the syntax check.

A real installation from this checkout with synthetic data; no host, network or
service is contacted.
"""

import json
import os
from pathlib import Path
import pty
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
ANSIBLE_INVENTORY = Path(sys.executable).with_name('ansible-inventory')
IGNORE = shutil.ignore_patterns('.git', '__pycache__', '.ruff_cache', '.ansible', '.local', 'logs', '*.pyc')


GNU_STAT = """#!/bin/sh
# Behaves like GNU coreutils stat: -f means file-system status, -c FORMAT the file format.
if [ "$1" = -f ]; then
  shift
  for operand in "$@"; do
    if [ -e "$operand" ]; then
      printf '  File: "%s"\\n    ID: 0 Namelen: 255 Type: ext2/ext3\\nBlock size: 4096\\n' "$operand"
    else
      echo "stat: cannot read file system information for '$operand': No such file or directory" >&2
      status=1
    fi
  done
  exit ${status:-0}
fi
if [ "$1" = -c ] && [ "$2" = '%a' ]; then
  exec python3 -c 'import os, stat, sys; print(format(stat.S_IMODE(os.lstat(sys.argv[1]).st_mode), "o"))' "$3"
fi
exit 2
"""
SENTINEL = 'SYNTHETIC-DOCTOR-SENTINEL-6b2e'


class InstalledCommandEntries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix='installed-entries-')
        cls.addClassCleanup(cls.temp.cleanup)
        cls.work = Path(cls.temp.name).resolve()
        source = cls.work / 'source'
        shutil.copytree(ROOT, source, ignore=IGNORE, symlinks=True)
        cls.controller = cls.work / 'controller'
        env = dict(os.environ, HOME=str(cls.work), ANSIBLE_HOME=str(cls.work / 'ansible'))
        env.pop('ANSIBLE_CONFIG', None)
        result = subprocess.run(
            [
                sys.executable,
                str(source / 'tools/install_controller.py'),
                '--unverified-local-checkout',
                '--lang',
                'de',
                '--skip-runtime',
                '--target',
                str(cls.controller),
            ],
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
        )
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)

    def setUp(self):
        self.settings = self.controller / 'group_vars/all/settings.yml'
        original = self.settings.read_bytes()
        self.addCleanup(self.settings.write_bytes, original)
        self.stubs = self.work / 'stubs'
        shutil.rmtree(self.stubs, ignore_errors=True)
        self.stubs.mkdir()
        self.env = {
            'PATH': os.pathsep.join((str(self.stubs), str(Path(sys.executable).parent), '/usr/bin', '/bin')),
            'HOME': str(self.work),
            'LANG': 'C.UTF-8',
            'TMPDIR': str(self.work),
            'PYTHONDONTWRITEBYTECODE': '1',
            'ANSIBLE_NOCOLOR': '1',
        }

    def features(self, **values):
        data = yaml.safe_load(self.settings.read_text())
        data.setdefault('features', {}).update(values)
        self.settings.write_text(yaml.safe_dump(data))

    def control(self, *args, stdin=None):
        return subprocess.run(
            ['bash', str(self.controller / 'bin/control'), *args],
            cwd=self.work,
            env=self.env,
            stdin=stdin,
            capture_output=True,
            text=True,
            timeout=300,
        )

    def test_handlers_do_not_depend_on_executable_helper_files(self):
        for name, script in (
            ('checkmk-migration-plan', 'plan_checkmk_migration.py'),
            ('docker-users-export', 'export_docker_users.py'),
        ):
            with self.subTest(name):
                registry = json.loads((self.controller / f'bin/control.d/{name}.json').read_text())
                command = registry['commands'][0]
                self.assertEqual([a['name'] for a in command.get('aliases', []) if a['name'] != name], [])
                handler = (self.controller / command['handler']).read_text()
                self.assertIn(f'exec python3 scripts/{script} "$@"', handler)

    def test_docker_users_export_reaches_the_helper_and_keeps_exit_codes(self):
        self.features(docker=True)
        source = self.work / 'docker-configs'
        compose = source / 'docker01/app/docker-compose.yml'
        compose.parent.mkdir(parents=True, exist_ok=True)
        compose.write_text(yaml.safe_dump({'services': {'app': {'environment': {'PUID': '1500', 'PGID': '1500'}}}}))
        target = self.controller / 'host_vars/docker01/docker_users.yml'
        result = self.control('docker-users-export', '--source', str(source), '--check')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('host_vars/docker01/docker_users.yml', result.stdout)
        self.assertNotIn('Permission denied', result.stderr)
        self.assertFalse(target.exists())
        result = self.control('docker-users-export', '--source', str(source))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertIn('uid: 1500', target.read_text())
        result = self.control('docker-users-export', '--source', str(source), '--check')
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.control('docker-users-export', '--source', str(self.work / 'missing'))
        self.assertEqual(result.returncode, 2)
        self.assertIn('Docker-Konfigurationsverzeichnis fehlt', result.stderr)
        self.features(docker=False)
        result = self.control('docker-users-export', '--source', str(source))
        self.assertEqual(result.returncode, 0)
        self.assertIn('Feature deaktiviert', result.stderr)

    @unittest.skipUnless(ANSIBLE_INVENTORY.is_file(), 'ansible-inventory from the test interpreter is required')
    def test_checkmk_migration_plan_reaches_the_helper(self):
        self.features(checkmk=True)
        result = self.control('checkmk-migration-plan', stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('Interaktive Migration benoetigt ein Terminal', result.stderr)
        self.assertNotIn('Permission denied', result.stderr)
        # With a terminal the helper reads the synthetic inventory and stops before any API call.
        primary, secondary = pty.openpty()
        try:
            result = self.control('checkmk-migration-plan', stdin=secondary)
        finally:
            os.close(primary)
            os.close(secondary)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('Checkmk-Endpunkt oder API-Credentials fehlen', result.stderr)

    def test_syntax_reports_a_failing_playbook_without_traceback(self):
        log = self.work / 'syntax.log'
        stub = self.stubs / 'ansible-playbook'
        stub.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$*" >> "$SYNTAX_LOG"\n'
            'case "$*" in *playbooks/base.yml*) exit 4 ;; esac\nexit 0\n'
        )
        stub.chmod(0o700)
        self.env['SYNTAX_LOG'] = str(log)
        result = self.control('syntax')
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn('Syntax check failed: playbooks/base.yml', result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        self.assertNotIn('CalledProcessError', result.stderr)
        stub.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$SYNTAX_LOG"\nexit 0\n')
        log.unlink()
        result = self.control('syntax')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertGreater(len(log.read_text().splitlines()), 20)

    def doctor(self):
        for name in ('ansible', 'ansible-playbook', 'ansible-inventory', 'ansible-galaxy'):
            stub = self.stubs / name
            stub.write_text('#!/bin/sh\nexit 0\n')
            stub.chmod(0o700)
        (self.stubs / 'stat').write_text(GNU_STAT)
        (self.stubs / 'stat').chmod(0o700)
        self.env['ANSIBLE_VARS_ENABLED'] = 'controller_local_settings'
        return self.control('doctor')

    def test_secret_mode_is_read_portably_and_wrong_modes_are_refused(self):
        secrets = self.controller / 'group_vars/all/secrets.yml'
        self.addCleanup(secrets.unlink, missing_ok=True)
        secrets.write_text(f'synthetic_secret: {SENTINEL}\n')
        local = self.controller / '.local/controller-settings.yml'
        local.parent.mkdir(mode=0o700, exist_ok=True)
        self.addCleanup(local.unlink, missing_ok=True)
        local.write_text(f'schema: 1\nsettings: {{backup_target_source: "//nas.example.invalid/{SENTINEL}"}}\n')
        local.chmod(0o600)
        secrets.chmod(0o600)
        result = self.doctor()
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 0, output)
        self.assertIn('OK   Secret-Dateimodus: 0600', output)
        self.assertIn('OK   Lokale Ergaenzung: .local/controller-settings.yml', output)
        self.assertNotIn(SENTINEL, output)
        self.assertNotIn('Block size', output)
        for mode in (0o640, 0o644, 0o400):
            with self.subTest(mode=oct(mode)):
                secrets.chmod(mode)
                result = self.doctor()
                output = result.stdout + result.stderr
                self.assertEqual(result.returncode, 1, output)
                self.assertIn(f'FEHLER Secret-Dateimodus: {mode:o} statt 0600', output)
                self.assertNotIn(SENTINEL, output)
        secrets.chmod(0o600)
        local.chmod(0o640)
        result = self.doctor()
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, 1, output)
        self.assertIn('FEHLER Lokale Ergaenzung', output)
        self.assertNotIn(SENTINEL, output)


if __name__ == '__main__':
    unittest.main()
