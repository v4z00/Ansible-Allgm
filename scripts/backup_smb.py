"""Publish host backups on an explicitly verified, root-owned CIFS mount."""

from contextlib import contextmanager, suppress
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat

from backup_target import TargetError, checked_target, filesystem_type, mount_id, open_directory, require_smb_root
from backup_retention import rotation


DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
READ = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
CREATE = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
SMB_TYPES = {'cifs', 'smb3'}


def require_entry(fd, mount, kind, *, shared=False):
    info = os.fstat(fd)
    owner_mode = 0o700 if kind == stat.S_IFDIR else 0o600
    if (
        stat.S_IFMT(info.st_mode) != kind
        or (info.st_uid, info.st_gid) != (0, 0)
        or stat.S_IMODE(info.st_mode) & owner_mode != owner_mode
        or stat.S_IMODE(info.st_mode) & ~(0o770 if shared else 0o700)
        or (kind == stat.S_IFREG and info.st_nlink != 1)
        or mount_id(fd) != mount
    ):
        raise TargetError('Unsafe backup entry: wrong mount, owner, mode or file type.')


@contextmanager
def destination_dir(root, parts, mount, *, create=False):
    fd = os.dup(root)
    try:
        for part in parts:
            if part in {'', '.', '..'} or '/' in part:
                raise TargetError('Invalid backup destination component.')
            if create:
                with suppress(FileExistsError):
                    os.mkdir(part, 0o700, dir_fd=fd)
            child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
            require_entry(fd, mount, stat.S_IFDIR, shared=True)
        yield fd
    finally:
        os.close(fd)


def verify_destination(root, parts, target, mount, fd):
    if require_smb_root(root, target) != mount:
        raise TargetError('The backup mount changed during publication.')
    with destination_dir(root, parts, mount) as current:
        if not os.path.samestat(os.fstat(fd), os.fstat(current)):
            raise TargetError('The backup directory changed during publication.')


def copy_payload(stage, stage_mount, dest, mount, name, expected):
    with os.fdopen(os.open(name, READ, dir_fd=stage), 'rb') as source:
        require_entry(source.fileno(), stage_mount, stat.S_IFREG)
        with os.fdopen(os.open(name, CREATE, 0o600, dir_fd=dest), 'wb') as output:
            require_entry(output.fileno(), mount, stat.S_IFREG, shared=True)
            shutil.copyfileobj(source, output)
            output.flush()
            os.fsync(output.fileno())
    with os.fdopen(os.open(name, READ, dir_fd=dest), 'rb') as published:
        require_entry(published.fileno(), mount, stat.S_IFREG, shared=True)
        if hashlib.file_digest(published, 'sha256').hexdigest() != expected:
            raise TargetError('Published backup payload hash does not match.')


def retention(target, parts, root, parent, mount, scope, files, policy, now, new=None):
    def check_entry(fd, kind):
        require_entry(fd, mount, kind, shared=True)

    def verify():
        verify_destination(root, parts, target, mount, parent)

    return rotation(parent, scope, files, policy, now, check_entry, verify, new=new)


def preview(target, parts, scope, files, policy, now):
    with checked_target(target, read_only=True, smb_group=True) as root:
        mount = mount_id(root)
        try:
            with destination_dir(root, parts, mount) as parent:
                return retention(target, parts, root, parent, mount, scope, files, policy, now)
        except FileNotFoundError:
            # There is no backup namespace to inspect; create nothing.
            return {'policy': policy, 'entries': {}, 'errors': [], 'removed': []}


def publish(target, parts, stage, record, expected_mount, *, scope=None, policy=None, now=None):
    """Reserve a unique directory; only the last, exclusive manifest marks completion."""
    identifier = record['id']
    if set(record['files']) not in ({'backup.tar.gz'}, {'backup.tar.gz', 'packages.txt'}):
        raise TargetError('Unexpected backup payload.')
    result = {'entries': {}, 'errors': [], 'removed': []}
    stage_fd = open_directory(str(stage))
    try:
        stage_mount = mount_id(stage_fd)
        require_entry(stage_fd, stage_mount, stat.S_IFDIR)
        if filesystem_type(stage_fd) in SMB_TYPES:
            raise TargetError('Backup staging must be private and local.')
        with checked_target(target, smb_group=True) as root:
            mount = mount_id(root)
            if mount != expected_mount:
                raise TargetError('The backup mount changed before publication.')
            with destination_dir(root, parts, mount, create=True) as parent:
                os.mkdir(identifier, 0o700, dir_fd=parent)  # No overwrite, even for empty directories.
                with destination_dir(parent, (identifier,), mount) as dest:
                    for name, expected in record['files'].items():
                        copy_payload(stage_fd, stage_mount, dest, mount, name, expected)
                    verify_destination(root, (*parts, identifier), target, mount, dest)
                    data = json.dumps(record, indent=2).encode()
                    with os.fdopen(os.open('manifest.json', CREATE, 0o600, dir_fd=dest), 'wb') as manifest:
                        require_entry(manifest.fileno(), mount, stat.S_IFREG, shared=True)
                        manifest.write(data)
                        manifest.flush()
                        os.fsync(manifest.fileno())
                    verify_destination(root, (*parts, identifier), target, mount, dest)
                    with os.fdopen(os.open('manifest.json', READ, dir_fd=dest), 'rb') as manifest:
                        require_entry(manifest.fileno(), mount, stat.S_IFREG, shared=True)
                        if manifest.read(len(data) + 1) != data:
                            raise TargetError('Published backup manifest does not match.')
                if scope is not None:
                    hashes = record['files'] | {'manifest.json': hashlib.sha256(data).hexdigest()}
                    result = retention(
                        target,
                        parts,
                        root,
                        parent,
                        mount,
                        scope,
                        set(hashes),
                        policy,
                        now,
                        new=(identifier, now, hashes),
                    )
    finally:
        os.close(stage_fd)
    return Path(target['path']).joinpath(*parts, identifier), result
