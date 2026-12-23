"""Private registry shared by inventory generation, backup and the scheduler."""

from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
from uuid import UUID


DIRECTORY = '.local/host-retire'
HOST = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,252}')
RESERVED = {'all', 'ungrouped', 'localhost', 'localhost.localdomain', '127.0.0.1'}
# These base commands predate explicit scheduling policies and can restart a
# service, a container or a system despite the legacy automatic default.
RESTART_COMMANDS = {
    'crl-renew',
    'docker-update',
    'docker-deploy',
    'docker-deploy-all',
    'docker-stop',
    'updates',
    'windows-updates',
    'apache-certificate',
    'windows-gpo',
}
READ_ONLY_SCHEDULES = {'ping', 'docker-check', 'fstab-audit', 'jobs-last', 'resolv-show'}
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
MAX_FILE = 64 * 1024 * 1024


class RetirementError(ValueError):
    """Value-free error suitable for display."""


def valid_host(host):
    return isinstance(host, str) and HOST.fullmatch(host) and host.casefold() not in RESERVED


@contextmanager
def locked(project, *, shared=False):
    fd = os.open(project, DIR)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def protected(info, kind, *, private=False):
    bad = 0o077 if private else 0o022
    owners = {os.geteuid()} if private else {0, os.geteuid()}
    if (
        stat.S_IFMT(info.st_mode) != kind
        or info.st_uid not in owners
        or info.st_mode & (bad | 0o7000)
        or kind == stat.S_IFREG
        and info.st_nlink != 1
    ):
        raise RetirementError('Datei oder Verzeichnis ist nicht ausreichend vor fremdem Zugriff geschützt.')


@contextmanager
def directory(root, parts, *, create=False, private_from=None):
    fd = os.open(root, DIR)
    try:
        for index, name in enumerate(parts):
            if name in ('', '.', '..') or '/' in name:
                raise RetirementError('Ungültiger relativer Pfad.')
            if create:
                with suppress(FileExistsError):
                    os.mkdir(name, 0o700, dir_fd=fd)
            child = os.open(name, DIR, dir_fd=fd)
            os.close(fd)
            fd = child
            protected(os.fstat(fd), stat.S_IFDIR, private=private_from is not None and index >= private_from)
        yield fd
    finally:
        os.close(fd)


def read_at(fd, name, *, private=False):
    try:
        stream = os.fdopen(os.open(name, READ, dir_fd=fd), 'rb')
    except FileNotFoundError:
        return None, None
    with stream:
        info = os.fstat(stream.fileno())
        protected(info, stat.S_IFREG, private=private)
        data = stream.read(MAX_FILE + 1)
        after = os.fstat(stream.fileno())
        if after.st_ctime_ns != info.st_ctime_ns or len(data) > MAX_FILE:
            raise RetirementError('Datei zu groß oder während des Lesens geändert.')
        return data, (stat.S_IMODE(info.st_mode), info.st_uid, info.st_gid)


def replace_at(fd, name, before, after, *, private=False):
    if read_at(fd, name, private=private) != before:
        raise RetirementError('Datei seit der Vorschau geändert; erneut prüfen.')
    content, attrs = after
    if content is None:
        if before[0] is not None:
            os.unlink(name, dir_fd=fd)
    else:
        mode, uid, gid = attrs
        temporary = '.host-retire-' + secrets.token_hex(12)
        try:
            with os.fdopen(os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=fd), 'wb') as stream:
                current = os.fstat(stream.fileno())
                if (current.st_uid, current.st_gid) != (uid, gid):
                    os.fchown(stream.fileno(), uid, gid)
                os.fchmod(stream.fileno(), mode)
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            if read_at(fd, name, private=private) != before:
                raise RetirementError('Datei seit der Vorschau geändert; erneut prüfen.')
            if before[0] is None:
                os.link(temporary, name, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
            else:
                os.replace(temporary, name, src_dir_fd=fd, dst_dir_fd=fd)
        finally:
            with suppress(FileNotFoundError):
                os.unlink(temporary, dir_fd=fd)
    os.fsync(fd)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True) + '\n').encode()


def state_name(host):
    if not valid_host(host):
        raise RetirementError('Ungültiger Inventarname.')
    return host.casefold() + '.json'


def validate(value, filename):
    if (
        not isinstance(value, dict)
        or value.get('schema') != 1
        or state_name(value.get('host')) != filename
        or value.get('phase') not in ('retiring', 'retired', 'restoring', 'restored')
        or not isinstance(value.get('identities'), list)
        or not isinstance(value.get('schedules'), list)
        or not isinstance(value.get('archives'), list)
    ):
        raise RetirementError('Stilllegungsregister ungültig; geschützte Ablage prüfen.')
    return value


def read_state(project, host):
    name = state_name(host)
    try:
        with directory(project, DIRECTORY.split('/'), private_from=1) as fd:
            data, _ = read_at(fd, name, private=True)
    except FileNotFoundError:
        return None, None
    return (data, validate(json.loads(data), name)) if data is not None else (None, None)


def save_state(project, host, previous, state):
    encoded = json_bytes(state)
    if len(encoded) > MAX_FILE:
        raise RetirementError('Stilllegungsjournal zu groß; private Konfiguration prüfen.')
    with directory(project, DIRECTORY.split('/'), create=True, private_from=1) as fd:
        name = state_name(host)
        snapshot = read_at(fd, name, private=True)
        if snapshot[0] != previous:
            raise RetirementError('Stilllegungsjournal wurde inzwischen geändert.')
        attrs = (0o600, os.geteuid(), os.getegid())
        replace_at(fd, name, snapshot, (encoded, attrs), private=True)
    return encoded


def store_patch_objects(project, state):
    """Keep rollback payloads separate from the event/identity journal."""
    data = state | {'patches': []}
    for edit in state['patches']:
        item = edit.copy()
        for side in ('before', 'after'):
            if isinstance(item[side], str):
                continue
            payload = json_bytes(item[side])
            filename = hashlib.sha256(payload).hexdigest()
            with directory(project, (*DIRECTORY.split('/'), 'objects'), create=True, private_from=1) as fd:
                present = read_at(fd, filename, private=True)
                if present[0] is None:
                    replace_at(fd, filename, present, (payload, (0o600, os.geteuid(), os.getegid())), private=True)
                elif present[0] != payload:
                    raise RetirementError('Prüfsumme der geschützten Rückwegdaten stimmt nicht.')
            item[side] = filename
        data['patches'].append(item)
    return data


def patch_objects(project, state):
    if not state or not state['patches']:
        return state
    with directory(project, (*DIRECTORY.split('/'), 'objects'), private_from=1) as fd:
        for edit in state['patches']:
            for side in ('before', 'after'):
                name = edit[side]
                if not isinstance(name, str) or not re.fullmatch(r'[a-f0-9]{64}', name):
                    raise RetirementError('Ungültiger Verweis auf geschützte Rückwegdaten.')
                payload, _ = read_at(fd, name, private=True)
                if payload is None or hashlib.sha256(payload).hexdigest() != name:
                    raise RetirementError('Geschützte Rückwegdaten fehlen oder wurden geändert.')
                edit[side] = json.loads(payload)
    return state


def registry(project):
    result = []
    try:
        with directory(project, DIRECTORY.split('/'), private_from=1) as fd:
            for name in sorted(os.listdir(fd)):
                if name.endswith('.json'):
                    data, _ = read_at(fd, name, private=True)
                    if data is not None:
                        result.append(validate(json.loads(data), name))
    except FileNotFoundError:
        pass
    return result


def active(entries):
    return [entry for entry in entries if entry['phase'] != 'restored']


def identity(values):
    """Use generator-proven fields, never an address or editable display name."""
    proxmox = any(values.get(key) is not None for key in ('proxmox_source', 'proxmox_vmid', 'proxmox_type'))
    hyperv = any(values.get(key) is not None for key in ('hyperv_source', 'hyperv_vm_id'))
    if not (proxmox or hyperv):
        return None
    if proxmox and hyperv:
        raise RetirementError('Mehrere dynamische Quellidentitäten; Zuordnung prüfen.')
    try:
        if proxmox:
            source, kind, vmid = (values[key] for key in ('proxmox_source', 'proxmox_type', 'proxmox_vmid'))
            if not isinstance(source, str) or not source or kind not in ('qemu', 'lxc') or not str(vmid).isdigit():
                raise ValueError
            return ['proxmox', source, kind, int(vmid)]
        source = values['hyperv_source']
        if not valid_host(source):
            raise ValueError
        return ['hyperv', source, str(UUID(values['hyperv_vm_id']))]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise RetirementError('Unvollständige dynamische Quellidentität; Inventory prüfen.') from None


def dynamic_block(entries, name, candidate):
    for entry in entries:
        for previous in entry['identities']:
            if previous == candidate or previous[0] == candidate[0] == 'hyperv' and previous[-1] == candidate[-1]:
                return 'Stillgelegte Quellidentität'
        if name and entry['host'].casefold() == name.casefold():
            return 'Namenskonflikt mit stillgelegtem Inventoryhost; Zuordnung prüfen'
    return None


def backup_rules(project, host):
    # Use the exact archive namespace. Only the dynamic inventory reservation
    # also covers other spellings of the name.
    if not valid_host(host):
        return False, []
    _raw, row = read_state(Path(project), host)
    if row is None or row['host'] != host:
        return False, []
    rules = [(datetime.fromisoformat(item['at']), item['days']) for item in row['archives']]
    return row['phase'] != 'restored', rules


def archive_reason(created, rules, now):
    reasons = []
    for cutoff, days in rules:
        if created <= cutoff:
            if days == 0:
                return 'Stillgelegt; unbefristet geschützt'
            try:
                expired = now >= cutoff + timedelta(days=days)
            except OverflowError:
                expired = False
            reasons.append(expired)
    if reasons:
        return 'Stillgelegt; separate Freigabe erforderlich' if all(reasons) else 'Stillgelegt; Schutzfrist aktiv'
    return None


def blocked_schedule(project, name):
    return any(name in entry['schedules'] for entry in registry(project))


def restart_schedule(command, policy):
    return (
        command in RESTART_COMMANDS
        or policy == 'approval'
        or (isinstance(policy, dict) and 'approval' in policy.get('modes', []))
    )


def narrowable_schedule(command, policy):
    return not restart_schedule(command, policy) and (policy == 'automatic' or command in READ_ONLY_SCHEDULES)


def schedule_target(args):
    """Return one unambiguous supported selector as (index, prefix, pattern)."""
    found = []
    for index, arg in enumerate(args):
        if arg in ('--host', '--limit', '-l') and index + 1 < len(args):
            found.append((index + 1, '', args[index + 1]))
        elif arg.startswith(('--host=', '--limit=', '-l=')):
            prefix, pattern = arg.split('=', 1)
            found.append((index, prefix + '=', pattern))
        elif arg.startswith('-l') and not arg.startswith('--'):
            found.append((index, '-l', arg[2:]))
    return found[0] if len(found) == 1 else None


def target_may_include(args, host, groups):
    selected = schedule_target(args)
    if selected is None or groups is None or inventory_scope_override(args):
        return True
    names = re.split('[,:]', selected[2])
    return any(name in {host, 'all', *groups} or not HOST.fullmatch(name) for name in names)


def inventory_scope_override(args):
    return any(arg.startswith(('-i', '--inventory')) for arg in args)


def approved_schedule_args(project, name, command, args, policy, ticket):
    """Narrow only an exact, ticketed legacy invocation; block uncertain restart scopes."""
    excluded = set()
    position = None
    for entry in registry(project):
        if name in entry['schedules']:
            return None
        host = '' if entry['phase'] == 'restored' else entry['host']
        if restart_schedule(command, policy) and target_may_include(args, host, entry.get('groups')):
            return None
        limit = entry.get('schedule_limits', {}).get(name)
        if limit is None or entry['phase'] == 'restored':
            continue
        if (
            ticket is None
            or not narrowable_schedule(command, policy)
            or invocation_digest(command, args) != limit['invocation']
        ):
            return None
        position = limit['position']
        excluded.add(entry['host'])
    if position is None:
        return args
    selected = schedule_target(args)
    if selected is None or selected[0] != position:
        return None
    _, prefix, pattern = selected
    remaining = [target for target in re.split('[,:]', pattern) if target not in excluded]
    return [*args[:position], prefix + ','.join(remaining), *args[position + 1 :]] if remaining else None


def invocation_digest(command, args):
    return hashlib.sha256(json_bytes([command, args])).hexdigest()


def retired_names(project):
    """Inventory names suppressed while retirement or restoration is incomplete."""
    return {entry['host'] for entry in active(registry(project))}


def job_exclusions(project):
    hosts, schedules = {}, set()
    for row in registry(project):
        schedules.update('controller.' + name for name in row['schedules'])
        until = None if row['phase'] != 'restored' else row.get('resumed_at', row['archives'][-1]['at'])
        hosts[row['host']] = None if until is None else datetime.fromisoformat(until).timestamp()
    return hosts, schedules


def timestamp():
    return datetime.now(UTC).isoformat()
