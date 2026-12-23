"""Calendar retention backed by independent, local controller receipts."""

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
import sys

from backup_target import TargetError, filesystem_type, mount_id


DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
NEW = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
PRIVATE_STATE = ('.local', 'state', 'ansible-allgm', 'backup-rotation')
LOCAL_FILESYSTEMS = {'ext2', 'ext3', 'ext4', 'xfs', 'btrfs', 'zfs', 'tmpfs', 'overlay', 'f2fs', 'bcachefs'}
BACKUP_ID = re.compile(r'controller-(?:auto|backup)-[0-9]{8}T[0-9]{6}Z-[a-f0-9]{8,12}')
DEFAULT_POLICY = {'days': 30, 'weeks': 12, 'months': 12}
LIMIT = 16 * 1024


def policy_values(value):
    if (
        not isinstance(value, dict)
        or set(value) != DEFAULT_POLICY.keys()
        or any(type(number) is not int or number < 0 for number in value.values())
        or value['days'] < 1
    ):
        raise TargetError('Backup retention needs nonnegative days/weeks/months and at least one day.')
    return value


def keep_reasons(records, policy, now):
    keep, weeks, months = {}, set(), set()
    this_week = now.date() - timedelta(days=now.weekday())
    for index, (name, created) in enumerate(sorted(records, key=lambda row: (row[1], row[0]), reverse=True)):
        reasons = []
        if index == 0:
            reasons.append('Neuester intakter Stand')
        if created >= now - timedelta(days=policy['days']):
            reasons.append('Tagesfrist')
        week_start = created.date() - timedelta(days=created.weekday())
        week_age = (this_week - week_start).days // 7
        if 0 <= week_age < policy['weeks'] and week_start not in weeks:
            weeks.add(week_start)
            reasons.append('Wochenstand')
        month = (created.year, created.month)
        month_age = (now.year - created.year) * 12 + now.month - created.month
        if 0 <= month_age < policy['months'] and month not in months:
            months.add(month)
            reasons.append('Monatsstand')
        if reasons:
            keep[name] = ', '.join(reasons)
    return keep


def private(fd, kind, *, permissions=0o077):
    info = os.fstat(fd)
    if (
        stat.S_IFMT(info.st_mode) != kind
        or info.st_uid != os.geteuid()
        or (kind == stat.S_IFREG and info.st_nlink != 1)
        or info.st_mode & (permissions | 0o7000)
    ):
        raise TargetError('Backup retention requires a private local receipt.')


def independent(fd, destination):
    if os.fstat(fd).st_dev == os.fstat(destination).st_dev:
        raise TargetError('Backup retention receipts cannot live on the backup filesystem.')
    if sys.platform == 'linux' and filesystem_type(fd) not in LOCAL_FILESYSTEMS:
        raise TargetError('Backup retention receipts must be on a local filesystem.')


@contextmanager
def ledger(scope, destination, *, write):
    scope_hash = hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()
    fd = os.open(Path.home(), DIR)
    try:
        private(fd, stat.S_IFDIR, permissions=0o022)
        for index, part in enumerate((*PRIVATE_STATE, scope_hash)):
            try:
                if write:
                    with suppress(FileExistsError):
                        os.mkdir(part, 0o700, dir_fd=fd)
                child = os.open(part, DIR, dir_fd=fd)
            except FileNotFoundError:
                if write:
                    raise
                yield None
                return
            os.close(fd)
            fd = child
            private(fd, stat.S_IFDIR, permissions=0o022 if index < 3 else 0o077)
        independent(fd, destination)
        try:
            lock = os.open('lock', READ | (os.O_CREAT if write else 0), 0o600, dir_fd=fd)
        except FileNotFoundError:
            raise TargetError('Backup retention ledger has no lock.') from None
        with os.fdopen(lock, 'rb') as guard:
            private(guard.fileno(), stat.S_IFREG)
            fcntl.flock(guard, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
            yield fd
    finally:
        os.close(fd)


def check_record(name, data, files, now):
    if (
        not BACKUP_ID.fullmatch(name)
        or not isinstance(data, dict)
        or data.get('version') != 1
        or data.get('backup') != name
        or not isinstance(data.get('files'), dict)
        or set(data['files']) != files
        or any(
            not isinstance(value, str) or not re.fullmatch(r'[a-f0-9]{64}', value) for value in data['files'].values()
        )
    ):
        raise TargetError('Invalid local backup retention receipt.')
    created = datetime.fromisoformat(data['created'])
    if created.tzinfo is None or created > now:
        raise TargetError('Invalid backup retention timestamp.')
    created = created.astimezone(UTC)
    if created.strftime('%Y%m%dT%H%M%SZ') != name.rsplit('-', 2)[-2]:
        raise TargetError('Backup retention timestamp does not match the name.')
    return created


def record_backup(ledger_fd, name, created, hashes):
    data = {'version': 1, 'backup': name, 'created': created.isoformat(), 'files': hashes}
    encoded = json.dumps(data, sort_keys=True).encode()
    temporary = '.pending-' + secrets.token_hex(8)
    with os.fdopen(os.open(temporary, NEW, 0o600, dir_fd=ledger_fd), 'wb') as stream:
        try:
            private(stream.fileno(), stat.S_IFREG)
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
            os.link(temporary, name + '.json', src_dir_fd=ledger_fd, dst_dir_fd=ledger_fd, follow_symlinks=False)
        finally:
            os.unlink(temporary, dir_fd=ledger_fd)
    os.fsync(ledger_fd)


def signature(info):
    return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def verify_files(folder, hashes, check_entry):
    check_entry(folder, stat.S_IFDIR)
    if set(os.listdir(folder)) != hashes.keys():
        raise TargetError('Backup files differ from the local rotation receipt.')
    checked = {}
    for filename, expected in hashes.items():
        with os.fdopen(os.open(filename, READ, dir_fd=folder), 'rb') as handle:
            fd = handle.fileno()
            check_entry(fd, stat.S_IFREG)
            before = signature(os.fstat(fd))
            if hashlib.file_digest(handle, 'sha256').hexdigest() != expected or signature(os.fstat(fd)) != before:
                raise TargetError('Backup data differs from the local rotation receipt.')
            checked[filename] = before
    return checked


def plan(parent, ledger_fd, files, policy, now, check_entry, retired_rules=()):
    report = {'policy': policy_values(policy), 'entries': {}, 'errors': [], 'removed': []}
    receipts = [] if ledger_fd is None else sorted(name for name in os.listdir(ledger_fd) if name.endswith('.json'))
    records, ages = {}, []
    for filename in receipts:
        name = filename.removesuffix('.json')
        try:
            with os.fdopen(os.open(filename, READ, dir_fd=ledger_fd), 'rb') as stream:
                private(stream.fileno(), stat.S_IFREG)
                encoded = stream.read(LIMIT + 1)
            if len(encoded) > LIMIT:
                raise TargetError('Local backup receipt is too large.')
            receipt = json.loads(encoded)
            created = check_record(name, receipt, files, now)
            folder = os.open(name, DIR, dir_fd=parent)
            try:
                verify_files(folder, receipt['files'], check_entry)
            finally:
                os.close(folder)
            records[name] = receipt['files']
            ages.append((name, created))
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            report['errors'].append(name if BACKUP_ID.fullmatch(name) else 'invalid-receipt-name')
    keep = keep_reasons(ages, policy, now)
    for name in os.listdir(parent):
        if BACKUP_ID.fullmatch(name) and name not in records:
            report['entries'][name] = 'geschuetzt'
    for name, created in ages:
        reason = None
        if retired_rules:
            from host_retire_state import archive_reason

            reason = archive_reason(created, retired_rules, now)
        if reason:
            report['entries'][name] = 'stillgelegt'
            report.setdefault('retired', {})[name] = reason
        elif name in keep:
            report['entries'][name] = 'behalten'
        else:
            report['entries'][name] = 'gesperrt' if report['errors'] else 'loeschkandidat'
    return report, records


def remove(parent, name, hashes, check_entry, verify_target):
    verify_target()
    folder = os.open(name, DIR, dir_fd=parent)
    try:
        verified = verify_files(folder, hashes, check_entry)
        for filename, expected in verified.items():
            verify_target()
            if (
                not os.path.samestat(os.fstat(folder), os.stat(name, dir_fd=parent, follow_symlinks=False))
                or signature(os.stat(filename, dir_fd=folder, follow_symlinks=False)) != expected
            ):
                raise TargetError('Backup changed during retention; stopped.')
            os.unlink(filename, dir_fd=folder)
        verify_target()
        if not os.path.samestat(os.fstat(folder), os.stat(name, dir_fd=parent, follow_symlinks=False)):
            raise TargetError('Backup directory changed during retention; stopped.')
        os.rmdir(name, dir_fd=parent)
    finally:
        os.close(folder)


def rotation(parent, scope, files, policy, now, check_entry, verify_target, *, new=None):
    """Without a fully published new backup this is a read-only preview."""
    verify_target()
    retired_rules = ()
    if scope.get('project') and scope.get('host'):
        from host_retire_state import backup_rules

        inactive, retired_rules = backup_rules(scope['project'], scope['host'])
        if new is not None and inactive:
            raise TargetError('Host ist stillgelegt; keine Rotation ausgeführt.')
    with ledger(scope, parent, write=new is not None) as receipts:
        if new is not None:
            name, created, hashes = new
            check_record(
                name, {'version': 1, 'backup': name, 'created': created.isoformat(), 'files': hashes}, files, now
            )
            folder = os.open(name, DIR, dir_fd=parent)
            try:
                verify_files(folder, hashes, check_entry)
            finally:
                os.close(folder)
            record_backup(receipts, name, created, hashes)
        report, records = plan(parent, receipts, files, policy, now, check_entry, retired_rules)
        verify_target()
        if new is None or report['errors']:
            return report
        if report['entries'].get(new[0]) != 'behalten':
            raise TargetError('The newly published backup is not retained; nothing deleted.')
        for name, hashes in records.items():
            if report['entries'][name] == 'loeschkandidat':
                remove(parent, name, hashes, check_entry, verify_target)
                os.unlink(name + '.json', dir_fd=receipts)
                os.fsync(receipts)
                report['removed'].append(name)
        return report


def bound_entry(fd, mount):
    if sys.platform == 'linux' and mount_id(fd) != mount:
        raise TargetError('Backup entry is not on the verified mount.')
