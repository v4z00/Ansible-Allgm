"""Check an exact Linux mount and manage its readiness marker through a pinned fd."""

from contextlib import contextmanager
import errno
import os
from pathlib import Path, PurePosixPath
import re
import stat


MARKER = '.mount_ok'


class TargetError(ValueError):
    """A safe, operator-facing reason that never includes mount source details."""


def normalize_targets(values):
    if not isinstance(values, list):
        raise TargetError('backup_targets must be a list of paths or objects.')
    result = []
    paths = set()
    for value in values:
        target = {'path': value} if isinstance(value, str) else value
        if not isinstance(target, dict) or target.keys() - {'path', 'source', 'fstype'} or 'path' not in target:
            raise TargetError('A backup target needs path and optional source and fstype.')
        if any(
            not isinstance(text, str) or not text.strip() or any(not char.isprintable() for char in text)
            for text in target.values()
        ):
            raise TargetError('Backup target values must be nonempty single-line strings.')
        path = target['path']
        if (
            not path.startswith('/')
            or path.startswith('//')
            or path == '/'
            or str(PurePosixPath(path)) != path
            or '..' in PurePosixPath(path).parts
        ):
            raise TargetError('A backup target must be a canonical absolute non-root mount path.')
        if path in paths:
            raise TargetError('Duplicate backup target path.')
        paths.add(path)
        result.append(dict(target))
    return result


def open_directory(path):
    flags = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open('/', flags)
    try:
        for part in PurePosixPath(path).parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
    except BaseException:
        os.close(fd)
        raise
    return fd


def mount_id(fd):
    for line in Path(f'/proc/self/fdinfo/{fd}').read_text(encoding='ascii').splitlines():
        if line.startswith('mnt_id:'):
            return line.split()[1]
    raise TargetError('Cannot identify the opened mount.')


def unescape(value):
    return re.sub(r'\\([0-7]{3})', lambda match: chr(int(match[1], 8)), value)


def mount_entry(fd):
    mount = mount_id(fd)
    with open('/proc/self/mountinfo', encoding='utf-8', errors='surrogateescape') as stream:
        for line in stream:
            fields = line.rstrip('\n').split(' ')
            if fields[0] == mount:
                return fields
    raise TargetError('Cannot identify the opened mount.')


def filesystem_type(fd):
    fields = mount_entry(fd)
    return fields[fields.index('-', 6) + 1]


def verify_mount(fd, target):
    mount = mount_id(fd)
    path = target['path']
    root = open_directory('/')
    try:
        root_mount = mount_id(root)
    finally:
        os.close(root)
    with open('/proc/self/mountinfo', encoding='utf-8', errors='surrogateescape') as stream:
        entries = {}
        for line in stream:
            fields = line.rstrip('\n').split(' ')
            if fields[0] in (mount, root_mount):
                entries[fields[0]] = fields
            if len(entries) == 2:
                break
    fields = entries.get(mount)
    if fields is None or unescape(fields[4]) != path:
        raise TargetError('The path is not an exact mounted backup target.')
    if root_mount not in entries:
        raise TargetError('Cannot identify the root filesystem.')
    if fields[2] == entries[root_mount][2]:
        raise TargetError('The backup mount uses the root filesystem.')
    fstype, source, options = fields[fields.index('-', 6) + 1 :]
    if 'source' in target and target['source'] != unescape(source):
        raise TargetError('Mounted source differs from the expected source.')
    if 'fstype' in target and target['fstype'] != fstype:
        raise TargetError('Mounted filesystem type differs from the expected type.')
    if 'ro' in fields[5].split(',') or 'ro' in options.split(','):
        raise TargetError('The backup mount is read-only.')
    visible = open_directory(path)
    try:
        if mount_id(visible) != mount or not os.path.samestat(os.fstat(visible), os.fstat(fd)):
            raise TargetError('The backup mount changed during the check.')
    finally:
        os.close(visible)
    return mount


def require_smb_root(fd, target):
    if not target.get('source') or target.get('fstype') != 'cifs':
        raise TargetError('SMB group access requires an exact source and filesystem type cifs.')
    info = os.fstat(fd)
    if os.geteuid() != 0 or (info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)) != (0, 0, 0o770):
        raise TargetError('SMB group access requires a root:root mount with mode 0770 and a root caller.')
    return verify_mount(fd, target)


def marker_fd(fd, read_only):
    if not read_only:
        try:
            return os.open(MARKER, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        except FileExistsError:
            pass
    # O_PATH inspects a marker without opening a device, waiting on a FIFO or following a link.
    try:
        return os.open(MARKER, os.O_PATH | os.O_NOFOLLOW, dir_fd=fd)
    except FileNotFoundError:
        if not read_only:
            raise
        return None


def ensure_marker(fd, mount, *, read_only=False):
    marker = marker_fd(fd, read_only)
    if marker is None:
        return
    try:
        if not stat.S_ISREG(os.fstat(marker).st_mode) or mount_id(marker) != mount:
            raise TargetError('.mount_ok must be a regular file on the same mount.')
    finally:
        os.close(marker)


@contextmanager
def checked_target(target, *, read_only=False, mount_fd=None, smb_group=False):
    """Keep the verified mount pinned while a caller performs directory-relative work."""
    if not hasattr(os, 'O_PATH'):
        raise TargetError('Backup target checks require Linux mount namespaces.')
    try:
        fd = open_directory(target['path']) if mount_fd is None else os.dup(mount_fd)
    except OSError as error:
        raise TargetError(f'Cannot open the backup mount: {error.strerror}.') from None
    try:
        try:
            mount = require_smb_root(fd, target) if smb_group else verify_mount(fd, target)
            if not os.access(f'/proc/self/fd/{fd}', os.W_OK | os.X_OK, effective_ids=True):
                raise TargetError('The job user cannot write to the backup mount.')
            # Even a lazy unmount cannot redirect this relative create to the underlying directory.
            if read_only:
                ensure_marker(fd, mount, read_only=True)
            else:
                ensure_marker(fd, mount)
            verify_mount(fd, target)
        except OSError as error:
            reason = error.strerror or errno.errorcode.get(error.errno, 'I/O error')
            raise TargetError(f'Cannot access the backup mount or .mount_ok: {reason}.') from None
        yield fd
    finally:
        os.close(fd)


def check_target(target, *, read_only=False, mount_fd=None, smb_group=False):
    """Check a normalized target and create .mount_ok only within its verified mount."""
    with checked_target(target, read_only=read_only, mount_fd=mount_fd, smb_group=smb_group):
        pass
