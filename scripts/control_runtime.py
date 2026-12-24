#!/usr/bin/env python3
"""One registry for controller execution, help and shell shortcuts."""

import functools
from contextlib import nullcontext
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

import yaml

from controller_i18n import cli_args, language, tr
from controller_local_settings import LocalSettingsError, effective_globals, literal_globals

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r'^[a-z0-9][a-z0-9-]*$')
BUILTINS = {'help', 'help-all', 'list', 'menu', 'shell-init', 'alias-names', 'local-help', 'modules-check'}


def inside(path, *, root=None):
    root = ROOT if root is None else root
    p = (root / path).resolve()
    if not p.is_relative_to(root) or Path(path).is_absolute():
        raise ValueError(tr('control.invalid_path', path=path))
    return p


def registry(*, root=None):
    resolve = inside if root is None else functools.partial(inside, root=root)
    root = ROOT if root is None else root
    commands, aliases = {}, {}
    for path in sorted((root / 'bin/control.d').glob('*.json')):
        data = json.loads(path.read_text())
        if data.get('schema') != 1 or not isinstance(data.get('commands'), list) or len(data['commands']) != 1:
            raise ValueError(tr('control.invalid_module', file=path.name))
        for command in data['commands']:
            name = command['name']
            if not NAME.fullmatch(name) or name in commands or name in BUILTINS:
                raise ValueError(tr('control.invalid_command', name=name))
            if path.stem != name:
                raise ValueError(tr('control.bad_filename', file=path.name))
            resolve(command['handler'])
            for requirement in command.get('requires', []):
                resolve(requirement)
            commands[name] = command
    for name, command in commands.items():
        for shortcut in command.get('aliases', []):
            alias = shortcut['name']
            if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9-]*', alias) or alias in aliases or alias in BUILTINS:
                raise ValueError(tr('control.bad_alias', name=alias))
            if alias in commands and alias != name:
                raise ValueError(tr('control.alias_conflict', name=alias))
            if not all(isinstance(a, str) for a in shortcut.get('args', [])):
                raise ValueError(tr('control.alias_args'))
            aliases[alias] = (name, shortcut.get('args', []))
    return commands, aliases


def truth(value):
    return value is True or isinstance(value, str) and value.lower() in {'yes', 'on', 'true', '1'}


@functools.cache
def inventory_globals():
    return literal_globals(ROOT)


def local_setting(settings, keys):
    """Return the effective top-level value for keys if the private supplement is present."""
    if not isinstance(settings, dict):
        return None
    base = dict(inventory_globals())
    # settings.yml is part of group_vars/all; keep its parsed values authoritative.
    base.update(settings)
    values, local = effective_globals(ROOT, base)
    if local is None:
        return None
    return values.get(keys[0])


def command_state(command, *, root=None, local_reader=local_setting, settings_reader=None):
    resolve = inside if root is None else functools.partial(inside, root=root)
    missing = [p for p in [command['handler'], *command.get('requires', [])] if not resolve(p).is_file()]
    if missing:
        return 'error', tr('control.missing', paths=', '.join(missing))
    feature = command.get('feature')
    if not feature:
        return 'ready', tr('control.ready')
    path = command.get('settings', 'group_vars/all/settings.yml')
    keys = command.get('setting_path', ['features', feature])
    try:
        settings_path = resolve(path)
        data = (settings_reader(settings_path) if settings_reader else yaml.safe_load(settings_path.read_text())) or {}
        value = data
        if path == 'group_vars/all/settings.yml':
            # Private additive settings can supply missing switches but never replace one.
            local_value = local_reader(data, keys)
            if local_value is not None:
                value = {keys[0]: local_value}
        for key in keys:
            value = value[key]
    except LocalSettingsError as error:
        return 'error', str(error)
    except KeyError:
        return (
            ('ready', tr('control.default_ready'))
            if command.get('feature_default') is True
            else ('skip', tr('control.unset', name=feature))
        )
    except (OSError, TypeError, yaml.YAMLError):
        return 'error', tr('control.unreadable', name=feature)
    if truth(value):
        return 'ready', tr('control.ready')
    if value is False or value is None or isinstance(value, str) and value.lower() in {'no', 'off', 'false', '0', ''}:
        return 'skip', tr('control.disabled', name=feature)
    return 'error', tr('control.unreadable', name=feature)


def state(command):
    status, reason = command_state(command)
    return status == 'ready', reason


def available(commands):
    return {name: command for name, command in commands.items() if state(command)[0]}


def command_title(name, command):
    path = ROOT / "descriptions" / "commands" / (name + ".md")
    if path.resolve() != path or not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
        return command["description"]
    block = re.search(r"^```json\s*\n(.*?)\n```", path.read_text(), re.M | re.S)
    if block:
        try:
            contract = json.loads(block[1])
            title = contract.get("i18n", {}).get(language(), {}).get("title")
            if isinstance(title, str) and title.strip():
                return title
        except (ValueError, AttributeError):
            pass
    return command["description"]


def help_text(commands, all_commands=False):
    print(tr('control.usage'))
    print(tr('control.menu_hint'))
    for name, command in sorted(commands.items()):
        enabled, why = state(command)
        if enabled or all_commands:
            shortcuts = [a['name'] for a in command.get('aliases', []) if a['name'] != name]
            suffix = (tr('control.aliases', names=', '.join(shortcuts))) if shortcuts else ''
            if not enabled:
                suffix += ' [' + why + ']'
            print(f'  {name:<27} {command_title(name, command)}{suffix}')
    print(tr('control.modules_help'))


def command_help(name, command):
    print(f'{name} – {command_title(name, command)}')
    suffix = command.get('usage', '')
    print(f'bin/control {name} {suffix}'.rstrip())
    if note := command.get('help', {}).get(language()):
        print(note)
    if (ROOT / 'descriptions/commands' / f'{name}.md').is_file():
        print(f'descriptions/commands/{name}.md')
    enabled, reason = state(command)
    if not enabled:
        print(reason)


def interactive_command(commands):
    choices = [(name, entry) for name, entry in sorted(available(commands).items()) if 'menu' in entry]
    print(tr('control.menu_title'))
    for index, (name, entry) in enumerate(choices, 1):
        print(f'{index:2}. {command_title(name, entry)} ({name})')
    choice = input(tr('control.menu_choice')).strip()
    if not choice:
        return []
    if not choice.isdecimal() or not 1 <= int(choice) <= len(choices):
        print(tr('control.menu_invalid'), file=sys.stderr)
        return []
    name, command = choices[int(choice) - 1]
    args = guided_args(name, command['menu'], [], from_menu=True)
    return [name, *args] if args is not None else []


def missing_target(spec, args):
    if not spec.get('target') or (spec.get('all_target') and '--all' in args):
        return False
    if args and args[-1] in {'-l', '--limit', '--limit='}:
        return True
    return not any(arg == '--limit' or arg.startswith(('-l', '--limit=')) for arg in args)


def guided_args(name, spec, args, *, from_menu=False):
    args = list(args)
    if missing_target(spec, args):
        if args and args[-1] in {'-l', '--limit', '--limit='}:
            args.pop()
        while True:
            target = input(tr('control.menu_target')).strip()
            if target == '?':
                # Resolve the controller executable via its configured PATH.
                subprocess.run(['ansible-inventory', '--graph'], cwd=ROOT, check=False)  # noqa: S607
            elif not target:
                return None
            elif target.startswith('-'):
                print(tr('control.menu_invalid'), file=sys.stderr)
            else:
                args.extend(['--limit', target])
                break
    if (
        from_menu
        and (option := spec.get('option'))
        and input(tr('control.menu_option', option=option)).strip().lower() in {'j', 'ja', 'y', 'yes'}
    ):
        args.insert(0, option)
    preview, apply = spec.get('preview'), spec.get('apply')
    if preview and not {'-C', preview, apply}.intersection(args):
        while True:
            mode = input(tr('control.menu_mode')).strip()
            if mode in {'', '1', '2'}:
                action = apply if mode == '2' else preview
                if action:
                    args.append(action)
                break
            print(tr('control.menu_invalid'), file=sys.stderr)
    if any(arg.startswith(('-e', '--extra-vars')) for arg in args):
        print(tr('control.command_extra_vars'))
    else:
        print(shlex.join([str(ROOT / 'bin/control'), '--lang', language(), name, *args]))
    if input(tr('control.menu_run')).strip().lower() in {'j', 'ja', 'y', 'yes'}:
        return args
    return None


def local_help(commands):
    # Local helpers remain functions. Command aliases are printed from the registry.
    path = ROOT / 'config/shell_aliases.sh'
    text = path.read_text()
    localized = {
        'control': tr('control.local.control'),
        'ansible-cd': tr('control.local.ansible_cd'),
        'ansible-status': tr('control.local.ansible_status'),
        'host-info': tr('control.local.host_info'),
        'group-show': tr('control.local.group_show'),
        'log-show': tr('control.local.log_show'),
        'ansible-run': tr('control.local.ansible_run'),
        'myhelp': tr('control.local.myhelp'),
        'audit-crons': tr('control.local.audit_crons'),
        'reload': tr('control.local.reload'),
        'edit-alias': tr('control.local.edit_alias'),
        'git-save': tr('control.local.git_save'),
        'bashrc-install': tr('control.local.bashrc_install'),
        'my-help': tr('control.local.my_help'),
    }
    pattern = r'^# help: ([^\n]+)\n([a-zA-Z0-9_-]+)\(\)\s*\{(.*?)^\}'
    always_shown = {'help', 'local-help', 'graph', 'last-log'}
    for description, name, body in re.findall(pattern, text, re.M | re.S):
        target = re.search(r'^\s+control ([a-z0-9-]+)', body, re.M)
        if target and target[1] not in always_shown and target[1] not in available(commands):
            continue
        print(f'  {name:<28} {localized.get(name, description)}')
    for description, name, value in re.findall(r'^# help: (.+)\nalias ([a-zA-Z0-9_-]+)=(.+)$', text, re.M):
        if not re.match(r"[\"']control ", value):
            print(f'  {name:<28} {localized.get(name, description)}')


def main():
    args = cli_args(sys.argv[1:], root=ROOT)
    commands, aliases = registry()
    name = args.pop(0) if args else 'help'
    from_menu = name == 'menu'
    if from_menu:
        if args or not sys.stdin.isatty() or not sys.stdout.isatty():
            print(tr('control.menu_terminal'), file=sys.stderr)
            return 2
        try:
            args = interactive_command(commands)
        except (EOFError, KeyboardInterrupt):
            return 0
        if not args:
            return 0
        name = args.pop(0)
    if name in {'help', '-h', '--help', 'help-all'}:
        if args and name == 'help':
            requested = args[0]
            command = aliases.get(requested, (requested, []))[0]
            if command not in commands:
                print(tr('control.unknown', name=requested), file=sys.stderr)
                return 2
            command_help(command, commands[command])
            return 0
        help_text(commands, name == 'help-all')
        return 0
    if name == 'list':
        print('\n'.join(sorted(available(commands))))
        return 0
    if name == 'alias-names':
        names = set(aliases)
        # Include obsolete literal aliases for safe cleanup during shell reload.
        path = ROOT / 'config/control/legacy_alias_names.json'
        if path.exists():
            names.update(json.loads(path.read_text()))
        print('\n'.join(sorted(names)))
        return 0
    if name == 'shell-init':
        enabled = available(commands)
        for alias, (command, fixed) in sorted(aliases.items()):
            if command in enabled:
                value = shlex.join(['control', command, *fixed])
                print('alias ' + shlex.quote(alias + '=' + value))
        return 0
    if name == 'local-help':
        overview = args == ['--overview']
        if overview:
            print(tr('control.shell_help_header', project=ROOT))
        local_help(commands)
        if overview:
            print(tr('control.shell_help_commands'))
            help_text(commands)
            print(tr('control.shell_help_footer'))
        return 0
    if name == 'modules-check':
        for command, entry in sorted(commands.items()):
            enabled, why = state(entry)
            print(f'{command}: {why}')
        return 0
    if name in aliases and name not in commands:
        name, fixed = aliases[name]
        args = fixed + args
    if name not in commands:
        print(tr('control.unknown', name=name), file=sys.stderr)
        return 2
    command = commands[name]
    job = os.environ.get('HM_JOB_NAME', '')
    scheduled = job.startswith('controller.') and os.environ.get('HM_JOB_MANAGED') == '1'
    ticket = os.environ.get('CONTROLLER_SCHEDULE_POLICY')
    if scheduled:
        from controller_schedules import check_execution, is_extension, registry_owners

        if os.path.lexists(ROOT / '.local/host-retire'):
            from host_retire_state import blocked_schedule

            if blocked_schedule(ROOT, job.removeprefix('controller.')):
                print('Zeitplan wegen Hoststilllegung gesperrt. Prüfe die Zielauswahl und Freigabe.', file=sys.stderr)
                return 0
        schedule_status, schedule_reason = command_state(commands['schedules'])
        if schedule_status != 'ready':
            print(schedule_reason, file=sys.stderr)
            return 0 if schedule_status == 'skip' else 2
        check_execution(
            job,
            name,
            args,
            'automatic',
            command.get('schedule_policy'),
            is_extension(name, registry_owners(ROOT)),
            ticket,
        )
    if args in (['--help'], ['-h']) and 'usage' in command:
        command_help(name, command)
        return 0
    status, why = command_state(command)
    if status != 'ready':
        print(name + ': ' + why, file=sys.stderr)
        return 0 if status == 'skip' else 2
    diagnostic = {'-h', '--help', '--version', '--syntax-check', '--list-hosts', '--list-tasks', '--list-tags'}
    spec = command.get('menu', {})
    if (
        not from_menu
        and not scheduled
        and sys.stdin.isatty()
        and sys.stdout.isatty()
        and not diagnostic.intersection(args)
        and missing_target(spec, args)
    ):
        try:
            args = guided_args(name, spec, args)
        except (EOFError, KeyboardInterrupt):
            return 0
        if args is None:
            return 0
    # Handler sources shared helpers and preserves original command arguments.
    env = dict(os.environ, CONTROL_PROJECT_ROOT=str(ROOT))
    env.pop('CONTROL_SCHEDULE_AUTOMATIC', None)
    if scheduled and ticket is not None:
        env['CONTROL_SCHEDULE_AUTOMATIC'] = '1'
    # Use the controller PATH and resolve registered handlers inside the checkout.
    lock = nullcontext()
    policy = command.get('schedule_policy')
    if scheduled and (ROOT / 'scripts/host_retire_state.py').is_file():
        from host_retire_state import READ_ONLY_SCHEDULES, locked, restart_schedule

        if restart_schedule(name, policy) or name in READ_ONLY_SCHEDULES or policy == 'automatic':
            lock = locked(ROOT, shared=True)
    with lock:
        # A retirement could have started after the initial scheduling check.
        if scheduled and os.path.lexists(ROOT / '.local/host-retire'):
            from host_retire_state import approved_schedule_args, schedule_target

            approved = approved_schedule_args(ROOT, job.removeprefix('controller.'), name, args, policy, ticket)
            if approved is None:
                print('Zeitplan wegen Hoststilllegung gesperrt. Prüfe die Zielauswahl und Freigabe.', file=sys.stderr)
                return 0
            if approved != args:
                from host_retire_files import inventory

                try:
                    active_inventory = inventory(ROOT)
                except (OSError, ValueError, subprocess.SubprocessError):
                    print('Verbleibende Zeitplanziele nicht nachweisbar. Prüfe das Inventory.', file=sys.stderr)
                    return 2
                names = {host for group in active_inventory.values() for host in group.get('hosts', [])}
                if not set(schedule_target(approved)[2].split(',')) <= names - active_inventory.keys():
                    print('Verbleibende Zeitplanziele nicht eindeutig. Prüfe Inventory und Freigabe.', file=sys.stderr)
                    return 2
            args = approved
        result = subprocess.run(['bash', str(inside(command['handler'])), *args], cwd=ROOT, env=env)  # noqa: S603, S607
    return result.returncode


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(tr('control.error', detail=exc), file=sys.stderr)
        raise SystemExit(2) from exc
