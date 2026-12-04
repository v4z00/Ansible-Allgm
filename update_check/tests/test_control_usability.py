import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]


class TargetSelection(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        root = Path(area.name)
        self.trace = root / 'calls'
        (root / 'lib/control').mkdir(parents=True)
        (root / 'lib/control/helpers.sh').write_bytes((ROOT / 'lib/control/helpers.sh').read_bytes())
        self.env = {
            **os.environ,
            'CONTROL_PROJECT_ROOT': str(root),
            'PATH': str(root) + os.pathsep + os.environ['PATH'],
            'TRACE': str(self.trace),
        }
        driver = root / 'ansible-playbook'
        driver.write_text("""#!/bin/bash
printf '%s\n' "$*" >> "$TRACE"
if [[ " $* " == *' --list-hosts '* ]]; then
    echo '  play #1 (localhost): Local steps'
    if [[ " $* " == *' --limit box,localhost '* ]]; then
        printf '    hosts (1):\n      localhost\n'
    else
        echo '    hosts (0):'
    fi
    echo '  play #2 (managed): Remote steps'
    if [[ " $* " == *' --limit missing '* ]]; then
        echo '    hosts (0):'
    else
        printf '    hosts (1):\n      box\n'
    fi
fi
""")
        driver.chmod(0o700)

    def deploy(self, *args):
        return subprocess.run(
            ['bash', str(ROOT / 'bin/control.d/docker-deploy.sh'), *args],
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )

    def test_noninteractive_default_and_full_deploy(self):
        for extra, count in [((), 2), (('--all',), 4)]:
            with self.subTest(extra=extra):
                result = self.deploy('--limit', 'group:!excluded', *extra)
                self.assertEqual(result.returncode, 0, result.stderr)
                runs = [line for line in self.trace.read_text().splitlines() if '--list-hosts' not in line]
                self.assertEqual(len(runs), count)
                self.assertTrue(all(line.endswith('--limit box,localhost') for line in runs))
                self.trace.unlink()

    def test_empty_selection_fails_before_deploy(self):
        result = self.deploy('--limit', 'missing')
        self.assertEqual(result.returncode, 2)
        self.assertIn('No matching hosts', result.stderr)
        calls = self.trace.read_text().splitlines()
        self.assertEqual(len(calls), 1)
        self.assertIn('--list-hosts', calls[0])


class DirectCommandGuidance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(sys, 'path', [str(ROOT / 'scripts'), *sys.path]):
            import control_runtime
        cls.runtime = control_runtime

    def test_missing_target_completes_command_and_keeps_supplied_preview(self):
        spec = {'target': True, 'preview': '--check'}
        with patch('builtins.input', side_effect=['box:!excluded', 'yes']) as ask, patch('builtins.print') as output:
            result = self.runtime.guided_args('base', spec, ['--check', '--limit'])
        self.assertEqual(result, ['--check', '--limit', 'box:!excluded'])
        self.assertEqual(ask.call_count, 2)
        executable = str(ROOT / 'bin/control')
        self.assertEqual(
            shlex.split(output.call_args.args[0]),
            [
                executable,
                '--lang',
                self.runtime.language(),
                'base',
                *result,
            ],
        )

    def test_base_all_selects_targets_but_docker_all_selects_phases(self):
        for name, missing in [('base', False), ('docker-deploy', True)]:
            with self.subTest(name=name):
                commands, _ = self.runtime.registry()
                spec = commands[name]['menu']
                self.assertEqual(self.runtime.missing_target(spec, ['--all']), missing)
                self.assertFalse(self.runtime.missing_target(spec, ['--limit=box']))


if __name__ == '__main__':
    unittest.main()
