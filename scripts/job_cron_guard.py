#!/usr/bin/env python3
"""Reject duplicate cron jobs; migrate only an explicitly supplied exact command."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path


class CronError(ValueError):
    """Safe error to show without logging crontab contents."""


def managed_entry(lines, name):
    tag = '#Ansible: script-jobs:' + name
    hits = [index for index, line in enumerate(lines) if line.strip() == tag]
    if not hits:
        return None
    index = hits[0]
    if len(hits) != 1 or index + 1 >= len(lines) or not cron_command(lines[index + 1].strip()):
        raise CronError('Managed cron marker is duplicated or not followed by a job; review the crontab.')
    return index


def cron_command(line):
    if not line or line.startswith('#') or re.match(r'^[A-Za-z_][A-Za-z0-9_]*\s*=', line):
        return ''
    parts = line.split(None, 1) if line.startswith('@') else line.split(None, 5)
    return parts[-1] if len(parts) == (2 if line.startswith('@') else 6) else ''


def invocation_pattern(names):
    alternatives = '|'.join(map(re.escape, names))
    return re.compile(r'(?<![A-Za-z0-9_.-])(?:' + alternatives + r')(?![A-Za-z0-9_.-])')


def plan(text, name, script, legacy=None, planned_absent=(), aliases=()):
    lines = text.splitlines(keepends=True)
    matches = []
    removed = []
    marker = None
    own = managed_entry(lines, name)
    ignored = {managed_entry(lines, entry) for entry in planned_absent}
    old_tag = '#Ansible: ' + name.removeprefix('controller:')
    pattern = invocation_pattern((script, *aliases))
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith('#Ansible: '):
            marker = index
            continue
        command = cron_command(stripped)
        if not command:
            continue
        previous_marker, marker = marker, None
        if index - 1 == own or index - 1 in ignored:
            continue
        if not pattern.search(command):
            continue
        if legacy is None or command != legacy:
            raise CronError('Cron conflict: review and supply the exact legacy command.')
        if name.startswith('controller:') and stripped.split(None, 1)[0] == '@reboot':
            raise CronError('Cron conflict: a legacy @reboot job is never adopted.')
        if previous_marker is not None:
            if previous_marker != index - 1 or lines[previous_marker].strip() != old_tag:
                raise CronError('Cron conflict: the exact command has a foreign or ambiguous Ansible marker.')
            removed.append(previous_marker)
        matches.append(index)
    if len(matches) > 1:
        raise CronError('Cron conflict: multiple legacy invocations require manual review.')
    removed.extend(matches)
    return ''.join(line for i, line in enumerate(lines) if i not in removed), len(matches)


def reconcile(text, name, command, schedule, state):
    lines = text.splitlines(keepends=True)
    index = managed_entry(lines, name)
    replacement = []
    if state == 'present':
        if not command or any(char in command for char in '\n\r\0'):
            raise CronError('A single managed cron command is required.')
        timing = (
            '@' + schedule['special_time']
            if schedule.get('special_time')
            else ' '.join(str(schedule.get(key, '*')) for key in ('minute', 'hour', 'day', 'month', 'weekday'))
        )
        replacement = [f'#Ansible: script-jobs:{name}\n', f'{timing} {command}\n']
    if index is None:
        prefix = text + '\n' if text and not text.endswith('\n') else text
        return prefix + ''.join(replacement) if replacement else text
    lines[index : index + 2] = replacement
    return ''.join(lines)


def write_change(read, write, original, staged, final):
    if final == original:
        return False
    expected = original
    for candidate in (staged, final):
        if candidate == expected:
            continue
        if read() != expected:
            raise CronError('Crontab changed during review; check the current entries before retrying.')
        try:
            write(candidate)
            if read() != candidate:
                raise CronError('Could not verify the new crontab.')
        except (OSError, subprocess.SubprocessError, CronError):
            current = read()
            if current != original:
                if current not in (expected, candidate):
                    raise CronError(
                        'Crontab changed concurrently; no entries were overwritten during recovery.'
                    ) from None
                try:
                    write(original)
                    if read() != original:
                        raise CronError('Crontab recovery did not match.')
                except (OSError, subprocess.SubprocessError, CronError):
                    raise CronError('Could not restore the previous crontab; review both entries manually.') from None
            raise CronError(
                'Could not write or verify the managed crontab entry.'
                if candidate == staged
                else 'Legacy entry could not be removed; previous crontab restored.'
            ) from None
        expected = candidate
    return True


def validate_schedule(value):
    if not isinstance(value, dict):
        raise ValueError('Cron mapping required')
    if value.get('special_time'):
        if value['special_time'] not in ('reboot', 'hourly', 'daily', 'weekly', 'monthly', 'yearly', 'annually'):
            raise ValueError('Invalid special time')
        if any(k in value for k in ('minute', 'hour', 'day', 'month', 'weekday')):
            raise ValueError('Special time cannot be combined with calendar fields')
        return
    definitions = {
        'minute': (0, 59, {}),
        'hour': (0, 23, {}),
        'day': (1, 31, {}),
        'month': (
            1,
            12,
            {
                n: i + 1
                for i, n in enumerate(
                    ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec')
                )
            },
        ),
        'weekday': (0, 7, {n: i for i, n in enumerate(('sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'))}),
    }
    for key, (low, high, aliases) in definitions.items():
        expression = str(value.get(key, '*')).lower()
        for part in expression.split(','):
            base, *step = part.split('/')
            if len(step) > 1 or step and (not step[0].isdigit() or int(step[0]) < 1):
                raise ValueError('Invalid Cron step')
            if base == '*':
                continue
            bounds = base.split('-')
            if len(bounds) > 2:
                raise ValueError('Invalid Cron range')
            numbers = []
            for bound in bounds:
                if bound in aliases:
                    n = aliases[bound]
                elif bound.isdigit():
                    n = int(bound)
                else:
                    raise ValueError('Invalid Cron field')
                if not low <= n <= high:
                    raise ValueError('Cron field outside range')
                numbers.append(n)
            if len(numbers) == 2 and numbers[0] > numbers[1]:
                raise ValueError('Invalid Cron range order')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--user', required=True)
    p.add_argument('--name', required=True)
    p.add_argument('--script')
    p.add_argument('--script-aliases', default='[]')
    p.add_argument('--legacy')
    p.add_argument('--schedule-json')
    p.add_argument('--planned-absent', default='[]')
    p.add_argument('--state', choices=('present', 'absent'))
    p.add_argument('--job')
    p.add_argument('--preview', action='store_true')
    a = p.parse_args()
    schedule = json.loads(a.schedule_json) if a.schedule_json else {}
    if a.state != 'absent':
        validate_schedule(schedule)
        if not a.script:
            raise CronError('A conflict token is required for a present cron job.')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', a.user) or not re.fullmatch(r'[A-Za-z0-9_.:-]+', a.name):
        raise ValueError('Invalid user')
    planned_absent = json.loads(a.planned_absent)
    aliases = json.loads(a.script_aliases)
    if not isinstance(aliases, list) or not all(
        isinstance(alias, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*', alias) for alias in aliases
    ):
        raise CronError('Invalid cron command aliases.')
    if (
        not isinstance(planned_absent, list)
        or any(
            not isinstance(name, str) or not re.fullmatch(r'controller:[A-Za-z0-9_.-]+', name)
            for name in planned_absent
        )
        or (planned_absent and not a.preview)
    ):
        raise CronError('Invalid planned removals for cron preview.')

    def read():
        # Use the controller crontab CLI with a separate user argument.
        result = subprocess.run(  # noqa: S603
            ['crontab', '-u', a.user, '-l'],  # noqa: S607 - Use the controller's standard crontab CLI.
            env=os.environ | {'LC_ALL': 'C'},
            capture_output=True,
            text=True,
        )
        if result.returncode and 'no crontab' not in result.stderr.lower():
            raise ValueError('Cannot inspect crontab')
        return result.stdout

    # Refuse an in-place code/Cron switch while this exact script is executing.
    proc = Path('/proc')
    if a.script and proc.is_dir():
        for entry in proc.iterdir():
            if not entry.name.isdigit() or int(entry.name) == os.getpid():
                continue
            try:
                argv = (entry / 'cmdline').read_bytes().split(b'\0')
                candidates = argv[:2]
                if any(Path(x.decode(errors='replace')).name == a.script for x in candidates):
                    raise RuntimeError('Target job is currently running')
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                continue
    # System crontabs/periodic jobs are outside this managed user-crontab migration.
    # Refuse a duplicate rather than modifying a foreign schedule.
    references = []
    system = [Path('/etc/crontab')] + list(Path('/etc/cron.d').glob('*')) if a.script else ()
    names = (a.script or '', *aliases)
    pattern = invocation_pattern(names)
    for file in system:
        if not file.is_file():
            continue
        for line in file.read_text(errors='replace').splitlines():
            if line.strip() and not line.lstrip().startswith('#') and pattern.search(line):
                references.append(file)
    for directory in ('/etc/cron.hourly', '/etc/cron.daily', '/etc/cron.weekly', '/etc/cron.monthly'):
        for file in Path(directory).glob('*'):
            if a.script and file.is_file() and (file.name in names or pattern.search(file.read_text(errors='replace'))):
                references.append(file)
    if a.script and references:
        raise ValueError('Conflicting system Cron invocation requires explicit separate migration')

    def changes(text):
        if a.state == 'absent':
            updated = reconcile(text, a.name, None, {}, 'absent')
            return updated, updated
        plan(text, a.name, a.script, a.legacy, planned_absent, aliases)
        if a.state is None:
            return text, text
        staged = reconcile(text, a.name, a.job, schedule, 'present')
        final, _ = plan(staged, a.name, a.script, a.legacy, planned_absent, aliases)
        return staged, final

    if a.preview or a.state is None:
        original = read()
        _, final = changes(original)
        print(f'Cron entry changed: {int(final != original)}')
        return

    def write(text):
        subprocess.run(  # noqa: S603 - Separate validated user argument.
            ['crontab', '-u', a.user, '-'],  # noqa: S607 - Use the controller's standard crontab CLI.
            input=text,
            text=True,
            check=True,
            capture_output=True,
        )

    lock = Path('/tmp') / (  # noqa: S108 - The lock is opened with O_NOFOLLOW on Debian and checked for expected ownership.
        'script-cron-' + str(os.getuid()) + '-' + hashlib.sha256(a.user.encode()).hexdigest() + '.lock'
    )
    descriptor = os.open(str(lock), os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    info = os.fstat(descriptor)
    if info.st_uid != os.geteuid() or not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
        os.close(descriptor)
        raise ValueError('Cron lock owner mismatch')
    with os.fdopen(descriptor, 'w') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        original = read()
        staged, final = changes(original)
        print(f'Cron entry changed: {int(write_change(read, write, original, staged, final))}')


if __name__ == '__main__':
    try:
        main()
    except CronError as error:
        print(error, file=sys.stderr)
        sys.exit(1)
    except Exception:
        print('Cron conflict or inspection error; no blind overwrite performed.', file=sys.stderr)
        sys.exit(1)
