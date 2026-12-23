#!/usr/bin/env python3
"""Validate controller schedules and render them as script_jobs cron items.

Reads ``controller_schedules`` as JSON on stdin and prints items for the shared
script_jobs cron tasks (cron_guard.yml, cron_apply.yml). It never reads or writes
a crontab. Automatic jobs run ``bin/control COMMAND ARGS`` under the shared
Script Jobs lock. Approval jobs only record a reminder in its local database.
An automatic job can adopt an existing entry only via its exact legacy command
line, which must call the same command with the same arguments.
"""

import argparse
import base64
import calendar
from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shlex
import stat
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
# Arguments that could override inventory settings such as reboot switches.
FORBIDDEN_ARGUMENTS = re.compile(r'-e.*|--extra-vars(?:=.*)?|--install(?:=.*)?')
SPECIAL_TIMES = {'hourly', 'daily', 'weekly', 'monthly', 'yearly', 'annually'}
REDIRECT = re.compile(r'\s+(?:>>?|1>>?)\s*[A-Za-z0-9_./-]+(?:\s+2>&1)?\s*$')
LEADING_CD = re.compile(r'^cd\s+[A-Za-z0-9_./-]+\s+&&\s+')
SHELL_SYNTAX = re.compile(r'[;&|<>`$()\\\n]')
FIELDS = {'name', 'state', 'user', 'command', 'args', 'cron', 'legacy_command', 'mode', 'approval'}
APPROVAL_FIELDS = ('target', 'reason', 'interruption', 'manual_steps')
DEFAULT_APPROVAL = {
    'target': 'Zielauswahl des Zeitplans im Inventar prüfen',
    'reason': 'Geplanter Eingriff',
    'interruption': 'Erwartete Unterbrechung für die ausgewählten Ziele vorab klären',
    'manual_steps': 'Ziel und Zeitpunkt prüfen, Freigabe einholen und den manuellen Ablauf bestätigen',
}
MODES = {'automatic', 'approval'}
WEEKDAYS = {'sun': 0, 'mon': 1, 'tue': 2, 'wed': 3, 'thu': 4, 'fri': 5, 'sat': 6}


class EntryError(ValueError):
    """Rejected entry with a reason that contains no secrets."""


def cron_schedule(entry):
    """Return the validated cron mapping with explicit calendar fields."""
    cron = entry.get('cron')
    if not isinstance(cron, dict):
        raise EntryError('cron must be a mapping with minute, hour and weekday or special_time')
    unknown = set(cron) - set(CRON_FIELDS) - {'special_time', 'month_week'}
    if unknown:
        raise EntryError('Unknown cron fields: ' + ', '.join(sorted(unknown)))
    cron = {key: str(value) for key, value in cron.items()}
    month_week = cron.pop('month_week', None)
    if 'special_time' in cron:
        if cron['special_time'] not in SPECIAL_TIMES:
            raise EntryError('special_time must be one of: ' + ', '.join(sorted(SPECIAL_TIMES)))
    elif not all(key in cron for key in ('minute', 'hour', 'weekday')):
        raise EntryError('cron needs minute, hour and weekday explicitly')
    try:
        validate_schedule(cron)
    except ValueError as error:
        raise EntryError(str(error)) from None
    last_weekday = None
    if month_week is not None:
        weekday = cron.get('weekday', '').lower()
        if (
            month_week != 'last'
            or 'special_time' in cron
            or cron.get('day', '*') != '*'
            or not re.fullmatch(r'[0-7]|sun|mon|tue|wed|thu|fri|sat', weekday)
            or not all(cron.get(field, '').isdigit() for field in ('minute', 'hour'))
        ):
            raise EntryError('month_week: last requires one weekday and a fixed hour and minute, without a day field')
        last_weekday = int(weekday) % 7 if weekday.isdigit() else WEEKDAYS[weekday]
    schedule = cron if 'special_time' in cron else {key: cron.get(key, '*') for key in CRON_FIELDS}
    return schedule, last_weekday


def schedule_policy(value, addon=False):
    if value is None and addon:
        raise EntryError('An exported add-on command needs an explicit scheduling policy')
    if value is None or value == 'automatic':
        return ('approval', 'automatic'), 'automatic'
    if value == 'approval':
        return ('approval',), 'approval'
    if value == 'disabled':
        raise EntryError('This command is not schedulable')
    if isinstance(value, dict) and value.keys() == {'modes', 'default'}:
        modes, default = value['modes'], value['default']
        if (
            isinstance(modes, list)
            and all(isinstance(mode, str) and mode in MODES for mode in modes)
            and len(modes) == len(set(modes))
            and default in modes
        ):
            return tuple(sorted(modes)), default
    raise EntryError('Unknown command scheduling policy')


def scheduled_arguments(args):
    if not isinstance(args, list) or not all(isinstance(arg, str) and ARGUMENT.fullmatch(arg) for arg in args):
        raise EntryError('args must be a list of plain arguments without spaces or shell characters')
    if any(FORBIDDEN_ARGUMENTS.fullmatch(arg) for arg in args):
        raise EntryError('Inventory overrides such as -e/--extra-vars and --install are not scheduled')


def policy_ticket(job, command, args, mode, policy):
    payload = json.dumps([job, command, args, mode, policy], separators=(',', ':'))
    return hashlib.sha256(payload.encode()).hexdigest()


def check_execution(job, command, args, mode, value, addon, ticket):
    policy = schedule_policy(value, addon)
    modes, default = policy
    scheduled_arguments(args)
    if mode not in modes:
        raise EntryError('Scheduling policy no longer permits this mode')
    if ticket is None:
        if mode == 'automatic' and default != 'automatic':
            raise EntryError('Automatic mode needs a newly rendered schedule with explicit approval')
    elif ticket != policy_ticket(job, command, args, mode, policy):
        raise EntryError('Scheduled command, arguments or policy changed; review and render the schedule again')


def registry_owners(root):
    path = Path(root) / '.controller-install.json'
    if not path.exists():
        return None
    with path.open() as stream:
        receipt = json.load(stream)
    return receipt.get('owners', {})


def is_extension(command, owners):
    # In a source checkout there is no installed add-on ownership receipt.
    # When a receipt exists, only a positively identified base command is exempt.
    return owners is not None and owners.get(f'bin/control.d/{command}.json') != 'Allgm'


def approval_payload(fields, command):
    if (
        not isinstance(fields, dict)
        or set(fields) != set(APPROVAL_FIELDS)
        or any(
            not isinstance(value, str) or not value.strip() or len(value) > 160 or not value.isprintable()
            for value in fields.values()
        )
    ):
        raise EntryError('approval requires target, reason, interruption and manual_steps as short single-line text')
    return json.dumps({'command': command, **fields}, sort_keys=True, ensure_ascii=False)


def last_weekday(today, weekday):
    return (today.weekday() + 1) % 7 == weekday and today.day + 7 > calendar.monthrange(today.year, today.month)[1]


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


def normalize(entry, root, database, python, registry=None):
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
        if 'legacy_command' in entry or 'approval' in entry:
            raise EntryError('legacy_command and approval apply only to present entries')
        return item
    command = entry.get('command')
    if not isinstance(command, str) or not COMMAND.fullmatch(command):
        raise EntryError('command must be a bin/control command name')
    args = entry.get('args', [])
    scheduled_arguments(args)
    canonical, policy, addon = command, None, False
    fixed = []
    aliases = {}
    if registry is not None:
        commands, aliases, owners = registry
        if command in aliases and command not in commands:
            canonical, fixed = aliases[command]
        if canonical not in commands:
            raise EntryError('The command is not in the installed Controller registry')
        policy = commands[canonical].get('schedule_policy')
        addon = is_extension(canonical, owners)
    effective = fixed + args
    scheduled_arguments(effective)
    policy = schedule_policy(policy, addon)
    modes, default = policy
    mode = entry.get('mode', default)
    if mode not in modes:
        raise EntryError('Scheduling policy does not permit the requested mode')
    if mode == 'automatic' and 'approval' in entry:
        raise EntryError('Approval text requires mode: approval')
    schedule, weekday = cron_schedule(entry)
    if 'legacy_command' in entry:
        if mode == 'approval':
            raise EntryError('An approval reminder never adopts a legacy execution job')
        legacy = entry['legacy_command']
        if not isinstance(legacy, str) or not legacy.strip() or '\n' in legacy or legacy != legacy.strip():
            raise EntryError('legacy_command must be the exact command part of one cron line')
        invocation = simple_invocation(legacy)
        if invocation is None:
            raise EntryError('legacy_command must plainly call bin/control with the same command and arguments')
        previous, previous_args = invocation
        if previous in aliases and previous not in commands:
            previous, previous_fixed = aliases[previous]
            previous_args = previous_fixed + previous_args
        if (previous, previous_args) != (canonical, effective):
            raise EntryError('legacy_command must plainly call bin/control with the same command and arguments')
        item['legacy_command'] = legacy
    scheduler = root + '/scripts/controller_schedules.py'
    job = 'controller.' + name
    ticket = policy_ticket(job, canonical, effective, mode, policy)
    if mode == 'approval':
        fields = json.loads(approval_payload(entry.get('approval', DEFAULT_APPROVAL), canonical))
        payload = json.dumps(fields | {'args': effective, 'policy': ticket}, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(payload.encode()).hexdigest()
        request = Path(database).parent / 'schedule-approvals' / f'{name}-{digest}.json'
        item.update(approval_payload=base64.b64encode(payload.encode()).decode('ascii'), approval_file=str(request))
        runner = [python, scheduler, '--remind', str(request), '--database', database, '--job', job]
    else:
        runner = [
            python,
            root + '/artifacts/script-library/bin/script-jobs',
            '--db',
            database,
            'run',
            '--job',
            job,
            '--program',
            root + '/bin/control',
            '--category',
            'general',
            '--',
            command,
            *args,
        ]
    log = str(Path(database).parent / 'controller-schedules.log')
    launch = f'CONTROLLER_SCHEDULE_POLICY={ticket} ' if mode == 'automatic' else ''
    line = 'umask 077; cd ' + shlex.quote(root) + ' && ' + launch + ' '.join(shlex.quote(part) for part in runner)
    line += ' >> ' + shlex.quote(log) + ' 2>&1'
    if weekday is not None:
        gate = shlex.join([python, scheduler, '--last-weekday', str(weekday)])
        line = f'if {gate}; then {line}; fi'
    item.update(
        script=job if mode == 'approval' else canonical,
        script_aliases=[]
        if mode == 'approval'
        else sorted(alias for alias, (target, _) in aliases.items() if target == canonical and alias != canonical),
        schedule_command=None if mode == 'approval' else canonical,
        args=args,
        cron=schedule,
        command_line=line,
    )
    return item


def render(entries, root, database, python, registry=None, controller_user=None):
    if os.path.lexists(Path(root) / '.local/host-retire'):
        from host_retire_state import registry as retirements

        suspended = {name for retirement in retirements(Path(root)) for name in retirement['schedules']}
        entries = [
            {'name': entry['name'], 'user': entry.get('user', 'root'), 'state': 'absent'}
            if isinstance(entry, dict) and isinstance(entry.get('name'), str) and entry['name'] in suspended
            else entry
            for entry in entries
        ]
    items, failed = [], []
    for index, entry in enumerate(entries):
        label = entry.get('name') if isinstance(entry, dict) else None
        if not isinstance(label, str) or not NAME.fullmatch(label):
            label = None
        try:
            item = normalize(entry, root, database, python, registry)
            if controller_user is not None and 'approval_file' in item and item['user'] != controller_user:
                raise EntryError('Approval reminders must use the controller account that manages the private database')
            items.append(item)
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
            command = item['schedule_command']
            twins = [other['label'] for other in present if other is not item and other['schedule_command'] == command]
            if command is not None and twins:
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


def entry_label(entry, index):
    label = entry.get('name') if isinstance(entry, dict) else None
    return PREFIX + (label if isinstance(label, str) and NAME.fullmatch(label) else f'#{index + 1}')


def render_scoped(entries, local_entries, scope, root, database, python, registry=None, controller_user=None):
    """Render inventory and private local schedules.

    ``all`` plans both lists together. ``local`` plans only the named schedules
    from the private supplement: inventory entries are neither run, rewritten
    nor removed and are listed in ``not_in_scope``.
    """
    if scope == 'all':
        result = render(list(entries) + list(local_entries), root, database, python, registry, controller_user)
        return result | {'scope': 'all', 'not_in_scope': []}
    result = render(local_entries, root, database, python, registry, controller_user)
    names = {entry.get('name') for entry in entries if isinstance(entry, dict)}
    commands = {}
    for entry in entries:
        try:
            item = normalize(entry, root, database, python, registry)
        except EntryError:
            continue
        if item['state'] == 'present' and item.get('schedule_command'):
            commands.setdefault(item['schedule_command'], []).append(item['label'])
    for state in ('absent', 'present'):
        kept = []
        for item in result[state]:
            reason = None
            if item['label'] in names:
                reason = 'Schedule name is also defined in controller_schedules'
            elif state == 'present' and item.get('schedule_command') in commands:
                reason = 'Same command is also scheduled in controller_schedules as: ' + ', '.join(
                    sorted(commands[item['schedule_command']])
                )
            if reason:
                result['failed'].append({'job': item['name'], 'status': 'failed', 'reason': reason})
            else:
                kept.append(item)
        result[state] = kept
    not_in_scope = [{'job': entry_label(entry, index), 'status': 'not_in_scope'} for index, entry in enumerate(entries)]
    return result | {'scope': 'local', 'not_in_scope': not_in_scope}


def local_schedules(root):
    from controller_local_settings import LocalSettingsError, load

    try:
        local = load(root)
    except LocalSettingsError as error:
        raise EntryError(str(error)) from None
    return [] if local is None else local['controller_schedules']


def reminder(path, database, job):
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / 'artifacts/script-library/lib/python'))
    from control_runtime import command_state, registry
    from job_store import Store

    commands, _ = registry()
    status, reason = command_state(commands['schedules'])
    if status == 'skip':
        return 0
    if status != 'ready':
        raise EntryError(reason)
    if not job or not job.startswith('controller.') or not NAME.fullmatch(job.removeprefix('controller.')):
        raise EntryError('Invalid approval job name')
    if os.path.lexists(root / '.local/host-retire'):
        from host_retire_state import blocked_schedule

        if blocked_schedule(root, job.removeprefix('controller.')):
            return 0
    request = Path(path)
    expected = Path(database).parent / 'schedule-approvals'
    if request.parent != expected or not re.fullmatch(r'[A-Za-z0-9_.-]+-[0-9a-f]{64}\.json', request.name):
        raise EntryError('Invalid approval request path')
    fd = os.open(request, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise EntryError('Approval request must be private and owned by the scheduled user')
        data = handle.read(4097)
    digest = hashlib.sha256(data).hexdigest()
    if len(data) > 4096 or request.name != f"{job.removeprefix('controller.')}-{digest}.json":
        raise EntryError('Approval request no longer matches the scheduled reminder')
    fields = json.loads(data)
    command = fields.pop('command')
    if not COMMAND.fullmatch(command):
        raise EntryError('Invalid approval command name')
    args, ticket = fields.pop('args', []), fields.pop('policy', None)
    approval_payload(fields, command)
    check_execution(
        job,
        command,
        args,
        'approval',
        commands[command].get('schedule_policy'),
        is_extension(command, registry_owners(root)),
        ticket,
    )
    scheduled_at = datetime.now().astimezone().isoformat(timespec='minutes')
    summary = (
        f'Einzelfreigabe erforderlich ({command}, {scheduled_at}); nichts ausgeführt.\n'
        f"Ziel: {fields['target']}\nGrund: {fields['reason']}\n"
        f"Erwartete Unterbrechung: {fields['interruption']}\nNötige Schritte: {fields['manual_steps']}"
    )
    with closing(Store(database)) as store:
        store.update(store.begin(job), 'warning', summary, exit_code=0)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--last-weekday', type=int, choices=range(7), help=argparse.SUPPRESS)
    modes.add_argument('--remind', help=argparse.SUPPRESS)
    parser.add_argument('--job', help=argparse.SUPPRESS)
    parser.add_argument('--root', help='Controller project root')
    parser.add_argument('--database', help='Local script-jobs database')
    parser.add_argument('--python', help='Interpreter for script-jobs')
    parser.add_argument(
        '--scope',
        choices=('all', 'local'),
        default='all',
        help='all: inventory and local schedules; local: only named schedules from .local/controller-settings.yml',
    )
    args = parser.parse_args()
    if args.last_weekday is not None:
        return int(not last_weekday(datetime.now().astimezone().date(), args.last_weekday))
    os.umask(0o077)
    if args.remind is not None:
        if not args.database or not PATH.fullmatch(args.database) or '..' in args.database.split('/'):
            raise EntryError('Invalid local job database path')
        return reminder(args.remind, args.database, args.job)
    for value in (args.root, args.database, args.python):
        if not value or not PATH.fullmatch(value) or '..' in value.split('/'):
            raise SystemExit('Paths must be absolute and plain')
    entries = json.load(sys.stdin)
    if not isinstance(entries, list):
        raise SystemExit('controller_schedules must be a list')
    from control_runtime import registry

    commands, aliases = registry()
    entries = render_scoped(
        entries,
        local_schedules(args.root),
        args.scope,
        args.root,
        args.database,
        args.python,
        (commands, aliases, registry_owners(args.root)),
        pwd.getpwuid(os.geteuid()).pw_name,
    )
    print(json.dumps(entries, sort_keys=True))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except EntryError as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError):
        print('Invalid schedule input; no crontab was changed.', file=sys.stderr)
        sys.exit(2)
