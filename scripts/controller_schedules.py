#!/usr/bin/env python3
"""Validate controller schedules and render them as script_jobs cron items.

Reads ``controller_schedules`` as JSON on stdin and prints items for the shared
script_jobs cron tasks (cron_guard.yml, cron_apply.yml). It never reads or writes
a crontab. Each item runs ``bin/control COMMAND ARGS`` through ``script-jobs run``
(job lock, local job database) under the cron marker
``script-jobs:controller:NAME``. The cron guard uses COMMAND as its conflict
token, so any other invocation of that command blocks the entry. An existing
job is adopted only via ``legacy_command``, the exact command part of its cron
line, which must call the same command with the same arguments.
"""

import argparse
import json
from pathlib import Path
import re
import shlex
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from job_cron_guard import validate_schedule  # noqa: E402

PREFIX = 'controller:'
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')
COMMAND = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')
ARGUMENT = re.compile(r'[A-Za-z0-9_./:,=+@-]{1,200}')
USER = re.compile(r'[a-z_][a-z0-9_-]{0,31}')
PATH = re.compile(r'/[A-Za-z0-9_./-]{1,4095}')
CRON_FIELDS = ('minute', 'hour', 'day', 'month', 'weekday')
# Commands that can restart systems or depend on an inventory reboot switch.
REBOOT_COMMANDS = {'windows-updates'}
REBOOT_WORDS = re.compile(r'(reboot|restart|shutdown|poweroff|neustart)')
# Arguments that could override inventory settings such as reboot switches.
FORBIDDEN_ARGUMENTS = re.compile(r'(-e|--extra-vars(=.*)?|--install|-e.+)')
SPECIAL_TIMES = {'hourly', 'daily', 'weekly', 'monthly', 'yearly', 'annually'}
REDIRECT = re.compile(r'\s+(?:>>?|1>>?)\s*[A-Za-z0-9_./-]+(?:\s+2>&1)?\s*$')
LEADING_CD = re.compile(r'^cd\s+[A-Za-z0-9_./-]+\s+&&\s+')
SHELL_SYNTAX = re.compile(r'[;&|<>`$()\\\n]')
FIELDS = {'name', 'state', 'user', 'command', 'args', 'cron', 'legacy_command'}


class EntryError(ValueError):
    """Rejected entry with a reason that contains no secrets."""


def cron_schedule(entry):
    """Return the validated cron mapping with explicit calendar fields."""
    cron = entry.get('cron')
    if not isinstance(cron, dict):
        raise EntryError('cron must be a mapping with minute, hour and weekday or special_time')
    unknown = set(cron) - set(CRON_FIELDS) - {'special_time'}
    if unknown:
        raise EntryError('Unknown cron fields: ' + ', '.join(sorted(unknown)))
    cron = {key: str(value) for key, value in cron.items()}
    if 'special_time' in cron:
        if cron['special_time'] not in SPECIAL_TIMES:
            raise EntryError('special_time must be one of: ' + ', '.join(sorted(SPECIAL_TIMES)))
    elif not all(key in cron for key in ('minute', 'hour', 'weekday')):
        raise EntryError('cron needs minute, hour and weekday explicitly')
    try:
        validate_schedule(cron)
    except ValueError as error:
        raise EntryError(str(error)) from None
    if 'special_time' in cron:
        return {'special_time': cron['special_time']}
    return {key: cron.get(key, '*') for key in CRON_FIELDS}


def simple_invocation(command_line):
    """Return (command, args) for a plain bin/control call, otherwise None."""
    line = REDIRECT.sub('', LEADING_CD.sub('', command_line.strip()))
    if SHELL_SYNTAX.search(line) or '%' in line:
        return None
    try:
        words = shlex.split(line)
    except ValueError:
        return None
    if len(words) < 2 or not (
        words[0] in ('bin/control', './bin/control')
        or (PATH.fullmatch(words[0]) and words[0].endswith('/bin/control') and '..' not in words[0].split('/'))
    ):
        return None
    return words[1], words[2:]


def normalize(entry, root, database, python):
    """Validate one entry and return a script_jobs cron item."""
    if not isinstance(entry, dict):
        raise EntryError('Entry must be a mapping')
    name = entry.get('name')
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise EntryError('name must match [A-Za-z0-9][A-Za-z0-9_.-]* (max. 64)')
    if 'job' in entry:
        raise EntryError(
            'Free shell "job" lines are not supported; convert to command, args and cron and adopt the old '
            'entry with legacy_command or remove it manually'
        )
    unknown = set(entry) - FIELDS
    if unknown:
        raise EntryError('Unknown fields: ' + ', '.join(sorted(unknown)))
    state = entry.get('state', 'present')
    if state not in ('present', 'absent'):
        raise EntryError('state must be present or absent')
    user = entry.get('user', 'root')
    if not isinstance(user, str) or not USER.fullmatch(user):
        raise EntryError('user is invalid')
    item = {'name': PREFIX + name, 'label': name, 'state': state, 'user': user}
    if state == 'absent':
        if 'legacy_command' in entry:
            raise EntryError('legacy_command applies only to present entries')
        return item
    command = entry.get('command')
    if not isinstance(command, str) or not COMMAND.fullmatch(command):
        raise EntryError('command must be a bin/control command name')
    if command in REBOOT_COMMANDS or REBOOT_WORDS.search(command) or command == 'schedules':
        raise EntryError('This command can restart systems or reschedule itself and is not scheduled automatically')
    args = entry.get('args', [])
    if not isinstance(args, list) or not all(isinstance(arg, str) and ARGUMENT.fullmatch(arg) for arg in args):
        raise EntryError('args must be a list of plain arguments without spaces or shell characters')
    if any(FORBIDDEN_ARGUMENTS.fullmatch(arg) for arg in args):
        raise EntryError('Inventory overrides such as -e/--extra-vars and --install are not scheduled')
    if any(arg.startswith('-') and REBOOT_WORDS.search(arg) for arg in args):
        raise EntryError('Restart arguments are not scheduled automatically')
    schedule = cron_schedule(entry)
    if 'legacy_command' in entry:
        legacy = entry['legacy_command']
        if not isinstance(legacy, str) or not legacy.strip() or '\n' in legacy or legacy != legacy.strip():
            raise EntryError('legacy_command must be the exact command part of one cron line')
        if simple_invocation(legacy) != (command, args):
            raise EntryError('legacy_command must plainly call bin/control with the same command and arguments')
        item['legacy_command'] = legacy
    runner = [
        python,
        root + '/artifacts/script-library/bin/script-jobs',
        '--db',
        database,
        'run',
        '--job',
        'controller.' + name,
        '--program',
        root + '/bin/control',
        '--category',
        'general',
        '--',
        command,
        *args,
    ]
    log = str(Path(database).parent / 'controller-schedules.log')
    line = 'umask 077; cd ' + shlex.quote(root) + ' && ' + ' '.join(shlex.quote(part) for part in runner)
    line += ' >> ' + shlex.quote(log) + ' 2>&1'
    # "script" is the cron guard's conflict token: the bin/control command name.
    item.update(script=command, args=args, cron=schedule, command_line=line)
    return item


def render(entries, root, database, python):
    items, failed = [], []
    for index, entry in enumerate(entries):
        label = entry.get('name') if isinstance(entry, dict) else None
        if not isinstance(label, str) or not NAME.fullmatch(label):
            label = None
        try:
            items.append(normalize(entry, root, database, python))
        except EntryError as error:
            failed.append({'job': PREFIX + (label or f'#{index + 1}'), 'status': 'failed', 'reason': str(error)})
    names = [item['name'] for item in items]
    present = [item for item in items if item['state'] == 'present']
    accepted = []
    for item in items:
        reason = None
        if names.count(item['name']) > 1:
            reason = 'Duplicate schedule name'
        elif item['state'] == 'present':
            twins = [o['label'] for o in present if o is not item and o['script'] == item['script']]
            if twins:
                reason = 'Same command is also scheduled as: ' + ', '.join(sorted(twins))
            elif [o.get('legacy_command') for o in present].count(item.get('legacy_command')) > 1 and item.get(
                'legacy_command'
            ):
                reason = 'legacy_command is assigned to several entries'
        if reason:
            failed.append({'job': item['name'], 'status': 'failed', 'reason': reason})
        else:
            accepted.append(item)
    return {
        'schema': 1,
        'absent': [item for item in accepted if item['state'] == 'absent'],
        'present': [item for item in accepted if item['state'] == 'present'],
        'failed': failed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--root', required=True, help='Controller project root')
    parser.add_argument('--database', required=True, help='Local script-jobs database')
    parser.add_argument('--python', required=True, help='Interpreter for script-jobs')
    args = parser.parse_args()
    for value in (args.root, args.database, args.python):
        if not PATH.fullmatch(value) or '..' in value.split('/'):
            raise SystemExit('Paths must be absolute and plain')
    entries = json.load(sys.stdin)
    if not isinstance(entries, list):
        raise SystemExit('controller_schedules must be a list')
    print(json.dumps(render(entries, args.root, args.database, args.python), sort_keys=True))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, json.JSONDecodeError):
        print('Invalid schedule input; no crontab was changed.', file=sys.stderr)
        sys.exit(2)
