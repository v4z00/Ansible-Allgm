import os
from pathlib import Path
import shlex
import shutil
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

    def test_linux_base_all_passes_explicit_limit_to_preview_and_run(self):
        result = subprocess.run(
            ['bash', str(ROOT / 'bin/control.d/base.sh'), '--all', '--check'],
            env=self.env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.trace.read_text().splitlines(),
            [
                'playbooks/base.yml --check --limit all --list-hosts',
                'playbooks/base.yml --check --limit all',
            ],
        )


class BaseConfiguration(unittest.TestCase):
    def test_bootstrap_uses_controller_selection_and_baseline_passes_ansible_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('bin', 'lib/control', 'group_vars/all', 'scripts'):
                (root / name).mkdir(parents=True)
            script = root / 'configure_server_BASE.sh'
            script.write_bytes((ROOT / script.name).read_bytes())
            helper = Path('scripts/addon_extensions.py')
            (root / helper).write_bytes((ROOT / helper).read_bytes())
            (root / 'lib/controller_environment.sh').touch()
            (root / 'lib/control/i18n.sh').write_text('controller_tr() { printf "%s" "$1"; }\n')
            (root / 'group_vars/all/settings.yml').write_text('ansible_auth_mode: key_only\n')
            (root / 'inventory_config.yml').write_text('inventory_mode: static\n')
            for name in ('control', 'ansible-playbook', 'ansible-inventory'):
                fake = root / 'bin' / name
                fake.write_text('#!/bin/bash\nprintf "%s %s\\n" "${0##*/}" "$*" >> "$TRACE"\n')
                fake.chmod(0o700)
            trace = root / 'calls'
            result = subprocess.run(
                ['bash', str(script), '--lang=en'],
                env={**os.environ, 'PATH': str(root / 'bin') + os.pathsep + os.environ['PATH'], 'TRACE': str(trace)},
                input='group:!excluded\nY\nc\nvv\ns\n2,9\n\n\n',
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(
                trace.read_text().splitlines(),
                [
                    f'ansible-inventory -i {root / "inventory"} --graph',
                    'control bootstrap --target group:!excluded --check --diff -vv',
                    f'ansible-playbook -i {root / "inventory"} playbooks/base.yml '
                    '--limit group:!excluded --ask-become-pass --check --diff -vv',
                ],
            )


class PostfixQueueHelp(unittest.TestCase):
    def test_help_explains_delivery_retry_in_both_languages(self):
        explanations = {
            'de': ('für alle wartenden Nachrichten', 'löscht keine Nachrichten', 'in der Warteschlange bleiben'),
            'en': ('for all queued messages', 'does not delete messages', 'may remain in the queue'),
        }
        for language, phrases in explanations.items():
            with self.subTest(language=language):
                result = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / 'scripts/control_runtime.py'),
                        '--lang',
                        language,
                        'help',
                        'postfix-queue-clear',
                    ],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('bin/control postfix-queue-clear', result.stdout)
                self.assertIn('postqueue -f', result.stdout)
                for phrase in phrases:
                    self.assertIn(phrase, result.stdout)


class ShellHelp(unittest.TestCase):
    def test_overview_uses_controller_language(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        root = Path(area.name).resolve()
        for directory in ('bin', 'config', 'lib', 'scripts'):
            shutil.copytree(ROOT / directory, root / directory)
        settings = root / 'group_vars/all/settings.yml'
        settings.parent.mkdir(parents=True)
        env = {
            'ANSIBLE_PROJECT_ROOT': str(root),
            'HOME': str(root),
            'PATH': str(Path(sys.executable).parent) + os.pathsep + os.defpath,
        }
        cases = (
            ('', '', 'my-help', 'de'),
            ('en', '', 'my-help', 'en'),
            ('en', 'de', 'my-help', 'de'),
            ('de', 'en', 'my-help', 'en'),
            ('en', 'de', 'my-help --lang en', 'en'),
            ('de', 'en', 'my-help --lang=de', 'de'),
            ('de', '', 'myhelp --lang=en', 'en'),
        )
        strings = {
            'de': ('Projekt:', 'Lokale Helfer', 'Befehle und Shortcuts', 'Alle registrierten Befehle:', 'Modulstatus:'),
            'en': ('Project:', 'Local helpers', 'Commands and shortcuts', 'All registered commands:', 'Module status:'),
        }
        helpful_text = {
            'de': 'In das Ansible-Projekt wechseln',
            'en': 'Change to the Ansible project directory',
        }
        for executable in ('bash', 'zsh'):
            shell = shutil.which(executable)
            if shell is None and executable == 'zsh':
                continue
            for setting, environment, command, lang in cases:
                with self.subTest(shell=executable, setting=setting, environment=environment, command=command):
                    settings.write_text(f'controller_lang: {setting}\n' if setting else '')
                    result = subprocess.run(
                        [shell, '-c', f'source config/shell_aliases.sh; {command}'],
                        cwd=root,
                        env={**env, **({'CONTROLLER_LANG': environment} if environment else {})},
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )
                    self.assertEqual((result.returncode, result.stderr), (0, ''))
                    for phrase in strings[lang]:
                        self.assertIn(phrase, result.stdout)
                    for phrase in strings['en' if lang == 'de' else 'de']:
                        self.assertNotIn(phrase, result.stdout)
                    self.assertRegex(result.stdout, r'(?m)^  my-help +\S')
                    self.assertIn('control help-all', result.stdout)
                    self.assertIn('control modules-check', result.stdout)
                    self.assertIn(helpful_text[lang], result.stdout)
            result = subprocess.run(
                [shell, '-c', 'source config/shell_aliases.sh; my-help --lang en help postfix-queue-clear'],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual((result.returncode, result.stderr), (0, ''))
            self.assertIn('postqueue -f triggers another delivery attempt', result.stdout)
            self.assertNotIn('Local helpers', result.stdout)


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
