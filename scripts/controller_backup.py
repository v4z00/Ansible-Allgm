#!/usr/bin/env python3
"""Back up and restore the controller's private configuration and state.

The backup is written only after the shared ``backup-target-check`` accepted the
target. File contents never appear in the output; vault files are copied byte
for byte. Restore previews by default and writes only with ``--apply``.

By default every backup file and directory must be private (no group or other
bits). ``--smb-group-access`` (or ``controller_backup_smb_group_access: true``)
accepts an unencrypted backup on an existing CIFS share whose client-side modes
cannot be narrowed, e.g. ``nounix,file_mode=0770,dir_mode=0770``: only for an
explicit mount source with fstype ``cifs``, only as root and only for
``root:root`` objects without other bits. The manifest SHA-256 is then stored
in a root-only local receipt outside the share. Restoring such a backup
requires that independent hash; manifest and archive are read once into private
local memory or temporary storage and verified there before any processing.
"""

import argparse
from contextlib import nullcontext
from contextlib import contextmanager, suppress
import datetime
import errno
import hashlib
import hmac
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import shutil
import socket
import sqlite3
import stat
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'artifacts/script-library/lib/python')]
from backup_target import TargetError, checked_target, mount_id, normalize_targets, verify_mount  # noqa: E402
from backup_retention import DEFAULT_POLICY, bound_entry, policy_values, rotation  # noqa: E402
from host_retire_state import locked  # noqa: E402
from controller_local_settings import (  # noqa: E402
    LOCAL_SOURCE,
    LocalSettingsError,
    Opaque,
    contributed_keys,
    effective_globals,
    literal_globals,
)

FORMAT = 1
ARCHIVE = 'controller.tar.gz'
MANIFEST = 'manifest.json'
PREFIX = 'controller-backup-'
ROOTS = ('project', 'home', 'system')
VAULT_HEADER = b'$ANSIBLE_VAULT;'
SQLITE_HEADER = b'SQLite format 3\x00'
ACCESS_NAMES = {'secrets.yml', 'credentials.yml', 'host_credentials.yml', 'access.yml'}

# (root, relative path, category). Directories are walked without following links.
SOURCES = (
    ('project', 'group_vars', 'inventory'),
    ('project', 'host_vars', 'inventory'),
    ('project', 'inventory', 'inventory'),
    ('project', 'inventory.yml', 'inventory'),
    ('project', 'inventory_config.yml', 'inventory'),
    ('project', 'playbooks/backup/vars/settings.yml', 'settings'),
    LOCAL_SOURCE,
    ('project', '.local/docker-networks.json', 'settings'),
    ('project', '.local/host-retire', 'settings'),
    ('project', '.local/health-checkmk/config.json', 'settings'),
    ('project', 'config', 'settings'),
    ('project', 'ansible.cfg', 'access'),
    ('project', 'versions.txt', 'addons'),
    ('project', 'update_check/state', 'addons'),
    ('project', '.controller-install.json', 'metadata'),
    ('home', '.local/state/ansible-allgm/gpo', 'gpo_receipts'),
    ('home', '.ssh', 'access'),
    ('home', '.docker/config.json', 'docker'),
    ('system', 'etc/ansible-controller', 'trust'),
    ('system', 'var/lib/script-jobs', 'jobs'),
    ('system', 'root/script-config', 'jobs'),
    ('system', 'root/skripte-config', 'jobs'),
    ('system', 'root/ansible-local', 'addons'),
    ('system', 'etc/docker', 'docker'),
)
# Only these local files below config/ belong to the operator; the rest is shipped code.
CONFIG_PATTERN = '*.json'
SKIPPED_SUFFIXES = ('.lock', '-wal', '-shm', '-journal', '.pyc')
# Owner (uid, gid) required for objects on a group-accessible SMB target.
SMB_OWNER = (0, 0)
SMB_FSTYPE = 'cifs'
# Root-only receipts with the manifest hash, below the operator's home (not on the target).
RECEIPT_DIR = ('.local', 'state', 'ansible-allgm', 'controller-backup')
MANIFEST_LIMIT = 64 * 1024 * 1024
HEX64 = frozenset('0123456789abcdef')
# Directory fsync is not implemented on every network filesystem.
DIR_FSYNC_UNSUPPORTED = {errno.EINVAL, getattr(errno, 'ENOTSUP', errno.EOPNOTSUPP), errno.EOPNOTSUPP}


class BackupError(Exception):
    """Operator-facing message without file contents."""


def now():
    return datetime.datetime.now(datetime.UTC)


def roots(args):
    return {
        'project': Path(args.project).resolve(),
        'home': Path.home().resolve(),
        'system': Path(args.system_root).resolve(),
    }


def sha256_file(handle):
    digest = hashlib.sha256()
    for chunk in iter(lambda: handle.read(1024 * 1024), b''):
        digest.update(chunk)
    handle.seek(0)
    return digest.hexdigest()


def safe_relative(text):
    path = PurePosixPath(text)
    if not text or path.is_absolute() or '..' in path.parts or '.' in path.parts or str(path) != text:
        raise BackupError(f'Unsicherer Pfad in der Sicherung: {text}')
    return path


def safe_link(path, target, base):
    return not PurePosixPath(target).is_absolute() and Path(os.path.normpath(path.parent / target)).is_relative_to(base)


# --------------------------------------------------------------------------- backup


def literal_value(project, key):
    """Read one literal value from settings.yml without evaluating Jinja or vault tags.

    A value missing there can come from the private additive supplement
    (``.local/controller-settings.yml``); any overlap with group_vars/all is refused.
    """
    path = project / 'group_vars/all/settings.yml'
    data = {}
    if path.is_file():
        import yaml

        class Loader(yaml.SafeLoader):
            pass

        Loader.add_multi_constructor('!', lambda loader, suffix, node: None)
        try:
            data = yaml.load(path.read_text(encoding='utf-8'), Loader=Loader)  # noqa: S506 - SafeLoader subclass
        except yaml.YAMLError:
            raise BackupError('group_vars/all/settings.yml ist kein gueltiges YAML.') from None
        if not isinstance(data, dict):
            data = {}
    try:
        base = literal_globals(project) | data
        values, local = effective_globals(project, base)
    except LocalSettingsError as error:
        raise BackupError(str(error)) from None
    if local is None or key not in contributed_keys(local):
        return data.get(key)
    value = values.get(key)
    return None if isinstance(value, Opaque) else value


def literal_setting(project, key):
    value = literal_value(project, key)
    return value if isinstance(value, str) and value.strip() else None


def literal_flag(project, key):
    """Only a literal YAML ``true`` enables an opt-in."""
    return literal_value(project, key) is True


def resolve_target(args, project):
    target = args.target or literal_setting(project, 'controller_backup_target')
    if not target:
        raise BackupError('Kein Sicherungsziel: --target PFAD angeben (oder controller_backup_target setzen).')
    if '{{' in target or '{%' in target or not target.startswith('/'):
        raise BackupError('Das Sicherungsziel muss ein aufgeloester absoluter Pfad ohne Jinja-Ausdruck sein.')
    source = args.source or literal_setting(project, 'controller_backup_target_source')
    fstype = args.fstype or literal_setting(project, 'controller_backup_target_fstype')
    for value in (source, fstype):
        if value and ('{{' in value or '{%' in value):
            raise BackupError('Quelle und Dateisystemtyp des Ziels muessen aufgeloeste Werte sein.')
    group = bool(args.smb_group_access) or literal_flag(project, 'controller_backup_smb_group_access')
    if group:
        if not source:
            raise BackupError(
                'SMB-Gruppenzugriff erfordert eine explizite Mountquelle '
                '(--source oder controller_backup_target_source).'
            )
        if fstype != SMB_FSTYPE:
            raise BackupError('SMB-Gruppenzugriff ist nur fuer den Dateisystemtyp cifs zulaessig (--fstype cifs).')
        if os.geteuid() != SMB_OWNER[0]:
            raise BackupError('SMB-Gruppenzugriff erfordert root.')
    return target, source, fstype, group


def token_files(text):
    """Token files referenced by versions.txt (module|version|url|token-file)."""
    found = []
    for line in text.splitlines():
        fields = line.split('|')
        if line.lstrip().startswith('#') or len(fields) < 4 or not fields[3].strip():
            continue
        found.append(fields[3].strip())
    return found


def token_sources(text, project, home):
    result = []
    for token in token_files(text):
        candidate = Path(token)
        if not candidate.is_absolute():
            candidate = project / candidate
        candidate = Path(os.path.normpath(candidate))
        for name, base in (('project', project), ('home', home)):
            if candidate.is_relative_to(base):
                result.append((name, candidate.relative_to(base).as_posix(), 'access'))
                break
        else:
            result.append(('system', candidate.as_posix().lstrip('/'), 'access'))
    return result


def versions_text(project):
    path = project / 'versions.txt'
    return path.read_text(encoding='utf-8') if path.is_file() else ''


def categorize(default, logical, head):
    if logical.endswith('group_vars/all/settings.yml'):
        return 'settings'
    if head.startswith(VAULT_HEADER):
        return 'vault'
    if PurePosixPath(logical).name in ACCESS_NAMES:
        return 'access'
    return default


def walk(base, relative):
    """Yield (relative path, lstat) for a source without following symlinks."""
    start = base / relative
    try:
        info = start.lstat()
    except FileNotFoundError:
        return
    yield relative, info
    if not stat.S_ISDIR(info.st_mode):
        return
    for directory, dirs, files in os.walk(start, followlinks=False):
        dirs.sort()
        for name in sorted(dirs) + sorted(files):
            if name == '__pycache__':
                continue
            path = Path(directory) / name
            yield path.relative_to(base).as_posix(), path.lstat()
        dirs[:] = [name for name in dirs if name != '__pycache__']


def collect(layout):
    seen, entries, skipped = set(), [], []
    sources = list(SOURCES) + token_sources(versions_text(layout['project']), layout['project'], layout['home'])
    for root, relative, category in sources:
        base = layout[root]
        # A configured leaf can be a supported link, but never walk through a linked parent.
        destination(f'{root}/{relative}', layout)
        for rel, info in walk(base, relative):
            source = base / rel
            real = os.path.normpath(source)
            if real in seen:
                continue
            seen.add(real)
            logical = f'{root}/{rel}'
            # Only top-level local JSON below config/; subfolders hold shipped code.
            if relative == 'config' and rel != 'config' and not allowed(logical, ()):
                continue
            if rel.endswith(SKIPPED_SUFFIXES):
                continue
            entry = {
                'path': logical,
                'mode': stat.S_IMODE(info.st_mode),
                'uid': info.st_uid,
                'gid': info.st_gid,
                'mtime': int(info.st_mtime),
                'category': category,
            }
            if stat.S_ISDIR(info.st_mode):
                entry['type'] = 'dir'
            elif stat.S_ISLNK(info.st_mode):
                target = os.readlink(source)
                if not safe_link(source, target, base):
                    skipped.append(logical)
                    continue
                entry.update(type='symlink', target=target)
            elif stat.S_ISREG(info.st_mode):
                entry['type'] = 'file'
                entry['mode'] &= 0o700
            else:
                skipped.append(logical)
                continue
            entries.append((entry, source))
    return entries, skipped


def snapshot(source, spool):
    """Copy a file into the spool; SQLite databases through the online backup API."""
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as handle:
        identity = os.fstat(handle.fileno())
        if not stat.S_ISREG(identity.st_mode):
            raise BackupError('Eine Quelldatei ist nicht mehr regulaer.')
        head = handle.read(64)
        if head.startswith(SQLITE_HEADER):
            with tempfile.TemporaryDirectory() as directory:
                copy = Path(directory) / 'db'
                src = sqlite3.connect(f'{source.as_uri()}?mode=ro', uri=True)
                dst = sqlite3.connect(copy)
                try:
                    src.backup(dst)
                finally:
                    dst.close()
                    src.close()
                if not os.path.samestat(identity, source.lstat()):
                    raise BackupError('Eine Datenbank wurde waehrend der Sicherung ersetzt.')
                with copy.open('rb') as database:
                    shutil.copyfileobj(database, spool)
        else:
            handle.seek(0)
            shutil.copyfileobj(handle, spool)
    spool.seek(0)
    return head


def tarinfo(entry):
    info = tarfile.TarInfo(entry['path'])
    info.mode, info.uid, info.gid, info.mtime = entry['mode'], entry['uid'], entry['gid'], entry['mtime']
    info.uname = info.gname = ''
    if entry['type'] == 'dir':
        info.type = tarfile.DIRTYPE
    elif entry['type'] == 'symlink':
        info.type, info.linkname = tarfile.SYMTYPE, entry['target']
    return info


def metadata(layout):
    project = layout['project']
    version = project / 'VERSION.txt'
    # Module and version only; URLs and token paths stay inside the archive.
    modules = [
        '|'.join(line.split('|')[:2])
        for line in versions_text(project).splitlines()
        if line.strip() and not line.lstrip().startswith('#')
    ]
    return {
        'controller_version': version.read_text(encoding='utf-8').strip() if version.is_file() else None,
        'modules': modules,
        'host': socket.gethostname(),
        'roots': {name: str(path) for name, path in layout.items()},
        'python': sys.version.split()[0],
    }


@contextmanager
def open_target(target, source, fstype, *, read_only=False):
    settings = {'path': target}
    settings.update({key: value for key, value in (('source', source), ('fstype', fstype)) if value is not None})
    try:
        settings = normalize_targets([settings])[0]
        with checked_target(settings, **({'read_only': True} if read_only else {})) as mount:
            fd = os.open('.', os.O_RDONLY | os.O_DIRECTORY, dir_fd=mount)
            try:
                yield fd, lambda: verify_mount(fd, settings)
            finally:
                os.close(fd)
    except TargetError as error:
        raise BackupError(f'Sicherungsziel nicht bereit: {error}') from None


PRIVATE_ERROR = 'Die Sicherung benoetigt Dateien und Verzeichnisse ohne Gruppen- oder Fremdzugriff.'
GROUP_ERROR = (
    'SMB-Gruppenzugriff erlaubt nur root:root ohne Fremd- oder Sonderrechte; vorhandene Rechte werden nicht geaendert.'
)


def require_owned(fd, kind, group=False):
    """Return the effective mode of an fd or refuse it.

    Private objects belong to the effective user and carry no group or other
    bits. With ``group`` an object may additionally carry group bits when it is
    owned by ``SMB_OWNER`` (uid and gid), the caller is that uid and neither
    other nor setuid/setgid/sticky bits are present.
    """
    info = os.fstat(fd)
    if not kind(info.st_mode) or info.st_uid != os.geteuid():
        raise BackupError(GROUP_ERROR if group else PRIVATE_ERROR)
    mode = stat.S_IMODE(info.st_mode)
    if not group and not mode & 0o077:
        return mode
    if (
        group
        and (info.st_uid, info.st_gid) == SMB_OWNER
        and os.geteuid() == SMB_OWNER[0]
        and not mode & (0o007 | 0o7000)
    ):
        return mode
    raise BackupError(GROUP_ERROR if group else PRIVATE_ERROR)


def require_private(fd, kind):
    require_owned(fd, kind)


def apply_mode(fd, mode, group=False):
    """Request a mode; on CIFS ``nounix`` this may silently have no effect."""
    try:
        os.fchmod(fd, mode)
    except OSError as error:
        if not group or error.errno not in (errno.EPERM, errno.EACCES, *DIR_FSYNC_UNSUPPORTED):
            raise


def sync_directory(fd, group=False, notes=None):
    try:
        os.fsync(fd)
    except OSError as error:
        if not group or error.errno not in DIR_FSYNC_UNSUPPORTED:
            raise
        if notes is not None:
            notes.add('Verzeichnis-fsync wird vom Ziel nicht unterstuetzt; Dateien wurden einzeln synchronisiert.')


def write_private(name, data, dir_fd, group=False):
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dir_fd)
    with os.fdopen(fd, 'wb') as handle:
        apply_mode(handle.fileno(), 0o600, group)
        mode = require_owned(handle.fileno(), stat.S_ISREG, group)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    return mode


def require_share_root(target_fd):
    """The mount root of a group-accessible target is checked, never changed."""
    info = os.fstat(target_fd)
    if (
        not stat.S_ISDIR(info.st_mode)
        or (info.st_uid, info.st_gid) != SMB_OWNER
        or stat.S_IMODE(info.st_mode) & (0o007 | 0o7000)
    ):
        raise BackupError('Das SMB-Ziel muss root:root gehoeren und darf keine Fremd- oder Sonderrechte haben.')


def cleanup_partial(target_fd, partial, work_fd):
    """Remove only what this run created; anything foreign stays and is reported."""
    try:
        if work_fd is not None:
            for name in (ARCHIVE, MANIFEST):
                with suppress(FileNotFoundError):
                    os.unlink(name, dir_fd=work_fd)
            current = os.stat(partial, dir_fd=target_fd, follow_symlinks=False)
            if not os.path.samestat(os.fstat(work_fd), current):
                raise OSError(errno.ESTALE, 'partial directory was replaced')
        os.rmdir(partial, dir_fd=target_fd)
    except FileNotFoundError:
        pass
    except OSError:
        print(f'Hinweis: unvollstaendiger Rest blieb auf dem Ziel erhalten: {partial}', file=sys.stderr)


def on_target_device(fd, target_fd):
    return os.fstat(fd).st_dev == os.fstat(target_fd).st_dev


def receipt_directory():
    """Open (and create privately) the local receipt directory without following links."""
    fd = os.open(Path.home(), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in RECEIPT_DIR:
            with suppress(FileExistsError):
                os.mkdir(part, 0o700, dir_fd=fd)
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        require_owned(fd, stat.S_ISDIR)
        return fd
    except BaseException:
        os.close(fd)
        raise


def write_receipt(final, record, target_fd):
    """Store the manifest hash root-only and outside the backup target."""
    fd = receipt_directory()
    try:
        if not independent_receipt(fd, target_fd):
            raise BackupError('Der lokale Beleg darf nicht auf dem Sicherungsziel liegen.')
        name = f'{final}.json'
        file_fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        with os.fdopen(file_fd, 'wb') as handle:
            os.fchmod(handle.fileno(), 0o600)
            require_owned(handle.fileno(), stat.S_ISREG)
            handle.write(json.dumps(record, indent=1, sort_keys=True).encode() + b'\n')
            handle.flush()
            os.fsync(handle.fileno())
        sync_directory(fd, group=True)
        return Path.home().joinpath(*RECEIPT_DIR, name)
    finally:
        os.close(fd)


def retention_config(project):
    specific = literal_value(project, 'controller_backup_retention')
    if specific is None:
        shared = literal_value(project, 'backup_retention')
        if shared is None:
            shared = {}
        if not isinstance(shared, dict):
            raise BackupError('backup_retention muss eine Zuordnung von Sicherungsarten zu Regeln sein.')
        specific = next((shared[key] for key in ('controller', 'scripts', 'default') if key in shared), DEFAULT_POLICY)
    enabled = literal_value(project, 'controller_backup_retention_enabled')
    if enabled is None:
        enabled = literal_value(project, 'backup_retention_enabled')
    if enabled is not None and type(enabled) is not bool:
        raise BackupError('Die Freigabe fuer Controller-Retention muss ein YAML-Boolean sein.')
    return policy_values(specific), enabled is not False


def controller_rotation(layout, target, source, fstype, group, fd, verify, policy, *, new=None):
    mounted = mount_id(fd) if sys.platform == 'linux' else None
    scope = {
        'kind': 'controller',
        'roots': {key: str(path) for key, path in layout.items()},
        'target': target,
        'source': source,
        'fstype': fstype,
        'host': socket.gethostname(),
        'group': group,
    }

    def check_entry(entry, kind):
        bound_entry(entry, mounted)
        try:
            require_owned(entry, stat.S_ISDIR if kind == stat.S_IFDIR else stat.S_ISREG, group)
        except BackupError as error:
            raise TargetError(str(error)) from None
        if kind == stat.S_IFREG and os.fstat(entry).st_nlink != 1:
            raise TargetError('Verlinkte Dateien koennen nicht automatisch entfernt werden.')

    return rotation(fd, scope, {ARCHIVE, MANIFEST}, policy, now(), check_entry, verify, new=new)


def backup(args):
    layout = roots(args)
    target, source, fstype, group = resolve_target(args, layout['project'])
    if args.rotate or args.retention_preview:
        policy, rotation_enabled = retention_config(layout['project'])
    if args.retention_preview:
        with open_target(target, source, fstype, read_only=True) as (target_fd, verify):
            if group:
                require_share_root(target_fd)
            report = controller_rotation(layout, target, source, fstype, group, target_fd, verify, policy)
        print(json.dumps(report | {'preview': True, 'enabled': rotation_enabled}, sort_keys=True))
        return 2 if report['errors'] else 0
    entries, skipped = collect(layout)
    if not entries:
        raise BackupError('Keine Controller-Daten gefunden, nichts geschrieben.')
    created = now().replace(microsecond=0)
    stamp = created.strftime('%Y%m%dT%H%M%SZ')
    final = f'{PREFIX}{stamp}-{secrets.token_hex(4)}'
    partial = f'.{final}.partial'
    notes = set()
    receipt = None
    with open_target(target, source, fstype) as (target_fd, verify):
        if group:
            require_share_root(target_fd)
        os.mkdir(partial, 0o700, dir_fd=target_fd)
        work_fd = None
        try:
            work_fd = os.open(partial, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=target_fd)
            apply_mode(work_fd, 0o700, group)
            modes = {'dir': require_owned(work_fd, stat.S_ISDIR, group)}
            records, modes['archive'] = write_archive(entries, work_fd, group)
            archive_hash, archive_size = digest_at(work_fd, ARCHIVE)
            manifest = archive_manifest(layout, created, records, skipped, archive_hash, archive_size)
            if group:
                manifest['access'] = 'smb-group'
            manifest_bytes = json.dumps(manifest, indent=1, sort_keys=True).encode()
            modes['manifest'] = write_private(MANIFEST, manifest_bytes, work_fd, group)
            sync_directory(work_fd, group, notes)
            # Only a complete backup gets its final name.
            verify()
            os.rename(partial, final, src_dir_fd=target_fd, dst_dir_fd=target_fd)
        except BaseException:
            cleanup_partial(target_fd, partial, work_fd)
            raise
        finally:
            if work_fd is not None:
                os.close(work_fd)
        sync_directory(target_fd, group, notes)
        manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
        if group:
            record = {
                'format': 1,
                'backup': final,
                'created': manifest['created'],
                'target': target,
                'fstype': fstype,
                'access': 'smb-group',
                'manifest_sha256': manifest_hash,
                'archive_sha256': archive_hash,
                'archive_size': archive_size,
            }
            try:
                receipt = write_receipt(final, record, target_fd)
            except (BackupError, OSError) as error:
                detail = error if isinstance(error, BackupError) else type(error).__name__
                raise BackupError(
                    f'Sicherung {final} erstellt, lokaler Beleg fehlt ({detail}). '
                    f'Manifest-SHA256 separat und vertrauenswuerdig notieren: {manifest_hash}'
                ) from None
        if args.rotate and rotation_enabled:
            report = controller_rotation(
                layout,
                target,
                source,
                fstype,
                group,
                target_fd,
                verify,
                policy,
                new=(final, created, {ARCHIVE: archive_hash, MANIFEST: manifest_hash}),
            )
            print(json.dumps(report, sort_keys=True))
            if report['errors']:
                raise BackupError(
                    f'Sicherung {final} erstellt; Retention wegen ungueltiger Belege oder Nutzdaten gestoppt.'
                )
    # Only the backup name: the mount path stays out of CLI, cron and job logs.
    print(f'Controller-Sicherung erstellt: {final} (im geprueften Sicherungsziel)')
    for category, count in manifest['categories'].items():
        print(f'  {category}: {count}')
    if skipped:
        print(f'  uebersprungene Dateien oder unsichere Links: {len(skipped)}')
    print(f'Manifest-SHA256: {manifest_hash}')
    if group:
        print(
            'SMB-Gruppenzugriff, unverschluesselt: effektive Rechte '
            + ', '.join(f'{name} {mode:04o}' for name, mode in modes.items())
        )
        print(f'Lokaler Beleg (nur root): {receipt}')
        print('Wiederherstellung nur mit --smb-group-access und --receipt BELEG oder --manifest-sha256.')
    for note in sorted(notes):
        print(f'Hinweis: {note}')
    return 0


def archive_manifest(layout, created, records, skipped, archive_hash, archive_size):
    counts = {}
    for record in records:
        counts[record['category']] = counts.get(record['category'], 0) + 1
    return {
        'format': FORMAT,
        'created': created.isoformat(timespec='seconds'),
        **metadata(layout),
        'archive': {'name': ARCHIVE, 'sha256': archive_hash, 'size': archive_size},
        'categories': dict(sorted(counts.items())),
        'entries': records,
        'skipped': skipped,
    }


def write_archive(entries, work_fd, group=False):
    fd = os.open(ARCHIVE, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=work_fd)
    with os.fdopen(fd, 'wb') as raw:
        apply_mode(raw.fileno(), 0o600, group)
        mode = require_owned(raw.fileno(), stat.S_ISREG, group)
        return write_archive_stream(entries, raw), mode


def write_archive_stream(entries, raw):
    records = []
    with tarfile.open(fileobj=raw, mode='w:gz') as archive:
        for entry, path in entries:
            info = tarinfo(entry)
            if entry['type'] != 'file':
                archive.addfile(info)
                records.append(entry)
                continue
            with tempfile.SpooledTemporaryFile(max_size=16 * 1024 * 1024) as spool:
                head = snapshot(path, spool)
                entry['category'] = categorize(entry['category'], entry['path'], head)
                entry['sha256'] = sha256_file(spool)
                spool.seek(0, os.SEEK_END)
                info.size = entry['size'] = spool.tell()
                spool.seek(0)
                archive.addfile(info, spool)
            records.append(entry)
    raw.flush()
    os.fsync(raw.fileno())
    return records


def digest_at(dir_fd, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
    with os.fdopen(fd, 'rb') as handle:
        value = sha256_file(handle)
        handle.seek(0, os.SEEK_END)
        return value, handle.tell()


def anonymous_file(dir_fd):
    """Require unnamed files; even a killed acceptance process leaves no archive."""
    if not hasattr(os, 'O_TMPFILE'):
        raise BackupError('Die Sicherungsabnahme erfordert anonyme Linux-Dateien.')
    fd = os.open('.', os.O_TMPFILE | os.O_EXCL | os.O_RDWR, 0o600, dir_fd=dir_fd)
    return os.fdopen(fd, 'w+b')


def acceptance_roundtrip(target, source, fstype, layout, restored):
    entries, skipped = collect(layout)
    # Pin and verify the actual mount. Read-only validation does not create .mount_ok.
    with (
        open_target(target, source, fstype, read_only=True) as (mount, verify),
        anonymous_file(mount) as raw,
        anonymous_file(mount) as record,
    ):
        for handle in (raw, record):
            require_owned(handle.fileno(), stat.S_ISREG)
            if os.fstat(handle.fileno()).st_nlink != 0 or mount_id(handle.fileno()) != mount_id(mount):
                raise BackupError('Die anonyme Testdatei liegt nicht auf dem geprueften Mount.')
        records = write_archive_stream(entries, raw)
        size = raw.tell()
        raw.seek(0)
        digest = sha256_file(raw)
        manifest = archive_manifest(layout, now().replace(microsecond=0), records, skipped, digest, size)
        payload = json.dumps(manifest, sort_keys=True).encode()
        expected = hashlib.sha256(payload).hexdigest()
        record.write(payload)
        record.flush()
        os.fsync(record.fileno())
        verify()
        record.seek(0)
        readback = record.read(len(payload) + 1)
        if hashlib.sha256(readback).hexdigest() != expected or sha256_file(raw) != digest:
            raise BackupError('Integritaetspruefung der anonymen Testsicherung fehlgeschlagen.')
        for apply in (False, True):
            raw.seek(0)
            restore_contents(restored, json.loads(readback), raw, {'settings'}, apply=apply)
        verify()
    return expected


# --------------------------------------------------------------------------- restore


def valid_hash(value):
    return isinstance(value, str) and len(value) == 64 and set(value) <= HEX64


def expected_manifest_hash(value, receipt, directory, backup_fd):
    """The independent manifest hash from --manifest-sha256 or a private local receipt."""
    if receipt:
        fd = os.open(receipt, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as handle:
            require_owned(handle.fileno(), stat.S_ISREG)
            if not independent_receipt(handle.fileno(), backup_fd):
                raise BackupError('Der Beleg muss lokal liegen und darf nicht vom Sicherungsziel stammen.')
            record = json.loads(read_once(handle.fileno(), 1024 * 1024))
        if not isinstance(record, dict) or record.get('backup') != Path(directory).name:
            raise BackupError('Der Beleg gehoert nicht zu dieser Sicherung.')
        value = record.get('manifest_sha256', '')
    if value is not None and not valid_hash(value):
        raise BackupError('Der Manifest-Hash muss aus 64 Kleinbuchstaben-Hexzeichen bestehen.')
    return value


def independent_receipt(fd, backup_fd):
    if on_target_device(fd, backup_fd):
        return False
    if sys.platform != 'linux':
        return True
    try:
        mount = mount_id(fd)
        with open('/proc/self/mountinfo', encoding='utf-8', errors='surrogateescape') as stream:
            for line in stream:
                fields = line.split()
                if fields[0] == mount:
                    return fields[fields.index('-', 6) + 1] not in {'cifs', 'smb3'}
    except (OSError, TargetError):
        return False
    return False


def read_once(fd, limit):
    """Read a regular file fully into memory, refusing anything larger than the limit."""
    data = bytearray()
    while chunk := os.read(fd, 1024 * 1024):
        data += chunk
        if len(data) > limit:
            raise BackupError('Manifest ist unerwartet gross.')
    return bytes(data)


def load_backup(directory, expected=None, group=False, receipt=None):
    """Verify a backup and return its manifest and a private local copy of the archive.

    Manifest and archive are read exactly once from the backup location. All
    checks and later processing use these bytes, so a concurrent change on a
    shared target cannot slip in after verification. A group-accessible backup
    is accepted only with ``group`` and an independent manifest hash.
    """
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir() or directory.name.endswith('.partial'):
        raise BackupError('Sicherung nicht gefunden oder unvollstaendig.')
    dir_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        require_owned(dir_fd, stat.S_ISDIR, group)
        expected = expected_manifest_hash(expected, receipt, directory, dir_fd)
        if group and expected is None:
            raise BackupError(
                'Sicherung mit Gruppenzugriff: unabhaengigen Manifest-Hash mit --receipt BELEG '
                'oder --manifest-sha256 angeben.'
            )
        fd = os.open(MANIFEST, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
        try:
            require_owned(fd, stat.S_ISREG, group)
            manifest_bytes = read_once(fd, MANIFEST_LIMIT)
        finally:
            os.close(fd)
        if expected is not None and not hmac.compare_digest(hashlib.sha256(manifest_bytes).hexdigest(), expected):
            raise BackupError('Integritaetspruefung fehlgeschlagen: Manifest weicht vom unabhaengigen Hash ab.')
        manifest = json.loads(manifest_bytes)
        if (
            not isinstance(manifest, dict)
            or manifest.get('format') != FORMAT
            or not isinstance(manifest.get('archive'), dict)
            or manifest['archive'].get('name') != ARCHIVE
            or not valid_hash(manifest['archive'].get('sha256'))
            or type(manifest['archive'].get('size')) is not int
        ):
            raise BackupError('Unbekanntes Sicherungsformat.')
        if manifest.get('access') == 'smb-group' and not group:
            raise BackupError('Diese SMB-Sicherung erfordert --smb-group-access und einen unabhaengigen Manifest-Hash.')
        size = manifest['archive']['size']
        local = tempfile.TemporaryFile()  # noqa: SIM115 - The restore caller owns the verified copy.
        try:
            fd = os.open(ARCHIVE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
            with os.fdopen(fd, 'rb') as archive:
                require_owned(archive.fileno(), stat.S_ISREG, group)
                digest, copied = hashlib.sha256(), 0
                while chunk := archive.read(1024 * 1024):
                    copied += len(chunk)
                    if copied > size:
                        break
                    digest.update(chunk)
                    local.write(chunk)
            if copied != size or not hmac.compare_digest(digest.hexdigest(), manifest['archive']['sha256']):
                raise BackupError('Integritaetspruefung fehlgeschlagen: Archiv weicht vom Manifest ab.')
            local.flush()
            local.seek(0)
        except BaseException:
            local.close()
            raise
    finally:
        os.close(dir_fd)
    return manifest, local


def allowed(logical, tokens):
    root, _, rest = logical.partition('/')
    if root not in ROOTS or not rest:
        return False
    if root == 'project' and rest.startswith('config/'):
        path = PurePosixPath(rest)
        return path.parent.as_posix() == 'config' and path.match(CONFIG_PATTERN)
    for source_root, relative, _category in SOURCES:
        if source_root == root and (rest == relative or rest.startswith(relative + '/')):
            return True
    return logical in tokens


def read_members(manifest, raw):
    """Validate every member against the manifest and return verified contents."""
    entries = {entry['path']: entry for entry in manifest['entries']}
    if len(entries) != len(manifest['entries']):
        raise BackupError('Doppelte Eintraege im Manifest.')
    contents, versions = {}, None
    with tarfile.open(fileobj=raw, mode='r:gz') as archive:
        names = []
        for member in archive:
            names.append(member.name)
            entry = entries.get(member.name)
            safe_relative(member.name)
            if entry is None:
                raise BackupError(f'Archiveintrag ohne Manifest: {member.name}')
            kind = {tarfile.DIRTYPE: 'dir', tarfile.SYMTYPE: 'symlink', tarfile.REGTYPE: 'file'}.get(member.type)
            if kind != entry['type']:
                raise BackupError(f'Typ weicht vom Manifest ab: {member.name}')
            if kind == 'file':
                data = archive.extractfile(member).read()
                if hashlib.sha256(data).hexdigest() != entry['sha256'] or len(data) != entry['size']:
                    raise BackupError(f'Integritaetspruefung fehlgeschlagen: {member.name}')
                contents[member.name] = data
                if member.name == 'project/versions.txt':
                    versions = data.decode('utf-8')
            elif kind == 'symlink' and member.linkname != entry['target']:
                raise BackupError(f'Link weicht vom Manifest ab: {member.name}')
    if sorted(names) != sorted(entries):
        raise BackupError('Archiv und Manifest enthalten unterschiedliche Eintraege.')
    return entries, contents, versions


def restored_tokens(versions, manifest):
    """Token files are restorable only when the archived versions.txt references them."""
    if not versions:
        return set()
    project, home = Path(manifest['roots']['project']), Path(manifest['roots']['home'])
    return {f'{root}/{relative}' for root, relative, _ in token_sources(versions, project, home)}


def destination(logical, layout):
    root, _, rest = logical.partition('/')
    base = layout[root]
    path = base.joinpath(*safe_relative(rest).parts)
    # No existing component below the mapped root may be a symlink.
    current = base
    for part in safe_relative(rest).parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise BackupError(f'Zielpfad enthaelt einen symbolischen Link: {logical}')
    return path


def plan(entries, contents, layout, tokens, categories):
    actions = []
    for logical in sorted(entries):
        entry = dict(entries[logical])
        if categories and entry['category'] not in categories:
            continue
        if not allowed(logical, tokens):
            raise BackupError(f'Pfad liegt ausserhalb der Controller-Sicherung: {logical}')
        path = destination(logical, layout)
        root = logical.split('/')[0]
        for parent in PurePosixPath(logical).parents:
            declared = entries.get(parent.as_posix())
            if declared and declared['type'] != 'dir':
                raise BackupError(f'Archiveintrag liegt unter einem Link oder einer Datei: {logical}')
        if entry['type'] == 'symlink':
            if not safe_link(path, entry['target'], layout[root]):
                raise BackupError(f'Unsicheres Linkziel: {logical}')
        elif entry['type'] == 'file':
            # Controller data may contain credentials even in files not labelled as secrets.
            entry['mode'] &= 0o700
        else:
            entry['mode'] &= 0o777
        if root in ('home', 'project'):
            owner = layout[root].stat()
            entry.update(uid=owner.st_uid, gid=owner.st_gid)
        exists = path.is_symlink() or path.exists()
        owner_same = (
            not exists
            or os.geteuid() != 0
            or ((path.lstat().st_uid, path.lstat().st_gid) == (entry['uid'], entry['gid']))
        )
        if not exists:
            action = 'create'
        elif entry['type'] == 'dir':
            if path.is_symlink() or not path.is_dir():
                raise BackupError(f'Ziel ist kein Verzeichnis: {logical}')
            action = 'identical' if owner_same and stat.S_IMODE(path.lstat().st_mode) == entry['mode'] else 'mode'
        elif entry['type'] == 'symlink':
            if not path.is_symlink():
                raise BackupError(f'Ziel ist kein symbolischer Link: {logical}')
            action = 'identical' if owner_same and os.readlink(path) == entry['target'] else 'replace'
        else:
            if path.is_symlink() or not path.is_file():
                raise BackupError(f'Ziel ist keine regulaere Datei: {logical}')
            same = hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(contents[logical]).digest()
            mode_same = stat.S_IMODE(path.stat().st_mode) == entry['mode']
            action = 'identical' if same and mode_same and owner_same else ('replace' if not same else 'mode')
        actions.append((action, entry, path))
    return actions


def apply_owner(path, entry, notes):
    if os.geteuid() == 0:
        os.chown(path, entry['uid'], entry['gid'], follow_symlinks=False)
    elif path.lstat().st_uid != entry['uid']:
        notes.add('Eigentuemer nur als root wiederherstellbar; Rechte (Modus) wurden gesetzt.')


def keep_previous(actions, layout):
    replaced = [(entry, path) for action, entry, path in actions if action == 'replace' and entry['type'] == 'file']
    if not replaced:
        return None
    parent = destination('project/.local/controller-restore/run', layout).parent
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        require_private(fd, stat.S_ISDIR)
    finally:
        os.close(fd)
    folder = Path(tempfile.mkdtemp(prefix=now().strftime('%Y%m%dT%H%M%SZ-'), dir=parent))
    for entry, path in replaced:
        copy = folder / entry['path']
        copy.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(copy, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as handle:
            handle.write(path.read_bytes())
    return folder


def write_file(path, data, entry, notes):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.restore-')
    try:
        with os.fdopen(fd, 'wb') as handle:
            if os.geteuid() == 0:
                os.fchown(handle.fileno(), entry['uid'], entry['gid'])
            elif os.geteuid() != entry['uid']:
                notes.add('Eigentuemer nur als root wiederherstellbar; Rechte (Modus) wurden gesetzt.')
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, entry['mode'])
        os.utime(temporary, (entry['mtime'], entry['mtime']))
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def restore(args):
    layout = roots(args)
    if args.smb_group_access and os.geteuid() != SMB_OWNER[0]:
        raise BackupError('SMB-Gruppenzugriff erfordert root.')
    manifest, raw = load_backup(args.backup, args.manifest_sha256, bool(args.smb_group_access), args.receipt)
    with raw:
        return restore_contents(layout, manifest, raw, set(args.category or ()), apply=args.apply)


def restore_contents(layout, manifest, raw, categories, *, apply):
    entries, contents, versions = read_members(manifest, raw)
    tokens = restored_tokens(versions, manifest)
    actions = plan(entries, contents, layout, tokens, categories)
    summary = {}
    for action, entry, _path in actions:
        summary.setdefault(entry['category'], {}).setdefault(action, 0)
        summary[entry['category']][action] += 1
    mode = 'Wiederherstellung' if apply else 'Vorschau (keine Aenderung)'
    print(f'{mode}: Sicherung {manifest["created"]}, Integritaet geprueft ({len(entries)} Eintraege)')
    for category, counts in sorted(summary.items()):
        print(f'  {category}: ' + ', '.join(f'{name} {count}' for name, count in sorted(counts.items())))
    for action, entry, _path in actions:
        if action != 'identical' and not apply:
            print(f'  {action:9} {entry["path"]}')
    if not apply:
        print('Zum Schreiben erneut mit --apply aufrufen.')
        return 0
    notes = set()
    previous = keep_previous(actions, layout)
    pending = [(entry, path) for action, entry, path in actions if action != 'identical']
    directories = [(entry, path) for entry, path in pending if entry['type'] == 'dir']
    # Create directories writable first; their recorded modes follow after the contents.
    for _entry, path in directories:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    for entry, path in pending:
        if entry['type'] == 'symlink':
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if path.is_symlink():
                path.unlink()
            os.symlink(entry['target'], path)
            apply_owner(path, entry, notes)
        elif entry['type'] == 'file':
            write_file(path, contents[entry['path']], entry, notes)
    for entry, path in sorted(directories, key=lambda item: item[0]['path'], reverse=True):
        os.chmod(path, entry['mode'])
        os.utime(path, (entry['mtime'], entry['mtime']))
        apply_owner(path, entry, notes)
    if any(entry['category'] == 'docker' for action, entry, _ in actions if action != 'identical'):
        notes.add('Docker-Konfiguration geschrieben; Dienste wurden nicht neu gestartet.')
    if previous:
        print(f'Ersetzte Dateien vorher gesichert unter: {previous}')
    print('Wiederherstellung abgeschlossen. Keine Dienste oder Systeme neu gestartet.')
    for note in sorted(notes):
        print(f'Hinweis: {note}')
    return 0


# --------------------------------------------------------------------------- CLI


def parser():
    main = argparse.ArgumentParser(description=__doc__)
    sub = main.add_subparsers(dest='action', required=True)
    for name in ('backup', 'restore'):
        command = sub.add_parser(name)
        command.add_argument('--project', default=os.environ.get('CONTROL_PROJECT_ROOT', str(ROOT)))
        command.add_argument('--system-root', default='/', help=argparse.SUPPRESS)
        command.add_argument(
            '--smb-group-access',
            action='store_true',
            help='Gruppenzugriff root:root auf einem CIFS-Ziel zulassen (unverschluesselt, nur root)',
        )
    create = sub.choices['backup']
    create.add_argument('--target', help='Absoluter Mountpunkt des Sicherungsziels')
    create.add_argument('--source', help='Erwartete Mountquelle laut mountinfo')
    create.add_argument('--fstype', help='Erwarteter Dateisystemtyp')
    retention = create.add_mutually_exclusive_group()
    retention.add_argument(
        '--rotate', action='store_true', help='Automatischen Stand belegen und Aufbewahrung anwenden'
    )
    retention.add_argument('--retention-preview', action='store_true', help='Nur belegte Loeschkandidaten anzeigen')
    back = sub.choices['restore']
    back.add_argument('backup', help='Verzeichnis einer Controller-Sicherung')
    back.add_argument('--apply', action='store_true', help='Wiederherstellung schreiben (sonst nur Vorschau)')
    back.add_argument('--category', action='append', help='Nur diese Kategorie(n) wiederherstellen')
    proof = back.add_mutually_exclusive_group()
    proof.add_argument('--manifest-sha256', help='Unabhaengig notierter SHA-256 des Manifests')
    proof.add_argument('--receipt', help='Lokaler root-only Beleg der Sicherung mit dem Manifest-Hash')
    return main


def main(argv=None):
    args = parser().parse_args(argv)
    os.umask(0o077)
    try:
        project = Path(args.project).resolve()
        guard = locked(project, shared=args.action == 'backup' or not args.apply) if project.is_dir() else nullcontext()
        with guard:
            return backup(args) if args.action == 'backup' else restore(args)
    except (BackupError, TargetError) as error:
        print(f'Abbruch: {error}', file=sys.stderr)
        return 2
    except (OSError, tarfile.TarError, ValueError, KeyError, TypeError, sqlite3.Error) as error:
        print(f'Abbruch: {type(error).__name__} bei der Controller-Sicherung.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
