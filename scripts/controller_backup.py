#!/usr/bin/env python3
"""Back up and restore the controller's private configuration and state.

The backup is written only after the shared ``backup-target-check`` accepted the
target. File contents never appear in the output; vault files are copied byte
for byte. Restore previews by default and writes only with ``--apply``.
"""

import argparse
from contextlib import contextmanager
import datetime
import hashlib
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
sys.path.insert(0, str(ROOT / 'artifacts/script-library/lib/python'))
from backup_target import TargetError, checked_target, normalize_targets, verify_mount  # noqa: E402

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


def literal_setting(project, key):
    """Read one literal string from settings.yml without evaluating Jinja or vault tags."""
    path = project / 'group_vars/all/settings.yml'
    if not path.is_file():
        return None
    import yaml

    class Loader(yaml.SafeLoader):
        pass

    Loader.add_multi_constructor('!', lambda loader, suffix, node: None)
    data = yaml.load(path.read_text(encoding='utf-8'), Loader=Loader)  # noqa: S506 - SafeLoader subclass
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, str) and value.strip() else None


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
    return target, source, fstype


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
def open_target(target, source, fstype):
    settings = {'path': target}
    settings.update({key: value for key, value in (('source', source), ('fstype', fstype)) if value is not None})
    try:
        settings = normalize_targets([settings])[0]
        with checked_target(settings) as mount:
            fd = os.open('.', os.O_RDONLY | os.O_DIRECTORY, dir_fd=mount)
            try:
                yield fd, lambda: verify_mount(fd, settings)
            finally:
                os.close(fd)
    except TargetError as error:
        raise BackupError(f'Sicherungsziel nicht bereit: {error}') from None


def require_private(fd, kind):
    info = os.fstat(fd)
    if not kind(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise BackupError('Die Sicherung benoetigt Dateien und Verzeichnisse ohne Gruppen- oder Fremdzugriff.')


def write_private(name, data, dir_fd):
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dir_fd)
    with os.fdopen(fd, 'wb') as handle:
        require_private(handle.fileno(), stat.S_ISREG)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def backup(args):
    layout = roots(args)
    target, source, fstype = resolve_target(args, layout['project'])
    entries, skipped = collect(layout)
    if not entries:
        raise BackupError('Keine Controller-Daten gefunden, nichts geschrieben.')
    stamp = now().strftime('%Y%m%dT%H%M%SZ')
    final = f'{PREFIX}{stamp}-{secrets.token_hex(4)}'
    partial = f'.{final}.partial'
    with open_target(target, source, fstype) as (target_fd, verify):
        os.mkdir(partial, 0o700, dir_fd=target_fd)
        work_fd = os.open(partial, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=target_fd)
        try:
            os.fchmod(work_fd, 0o700)
            require_private(work_fd, stat.S_ISDIR)
            records = write_archive(entries, work_fd)
            archive_hash, archive_size = digest_at(work_fd, ARCHIVE)
            counts = {}
            for record in records:
                counts[record['category']] = counts.get(record['category'], 0) + 1
            manifest = {
                'format': FORMAT,
                'created': now().isoformat(timespec='seconds'),
                **metadata(layout),
                'archive': {'name': ARCHIVE, 'sha256': archive_hash, 'size': archive_size},
                'categories': dict(sorted(counts.items())),
                'entries': records,
                'skipped': skipped,
            }
            write_private(MANIFEST, json.dumps(manifest, indent=1, sort_keys=True).encode(), work_fd)
            os.fsync(work_fd)
        finally:
            os.close(work_fd)
        # Only a complete backup gets its final name.
        verify()
        os.rename(partial, final, src_dir_fd=target_fd, dst_dir_fd=target_fd)
        os.fsync(target_fd)
    print(f'Controller-Sicherung erstellt: {Path(target) / final}')
    for category, count in sorted(counts.items()):
        print(f'  {category}: {count}')
    if skipped:
        print(f'  uebersprungene Dateien oder unsichere Links: {len(skipped)}')
    return 0


def write_archive(entries, work_fd):
    records = []
    fd = os.open(ARCHIVE, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=work_fd)
    with os.fdopen(fd, 'wb') as raw:
        require_private(raw.fileno(), stat.S_ISREG)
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


# --------------------------------------------------------------------------- restore


def load_backup(directory):
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir() or directory.name.endswith('.partial'):
        raise BackupError('Sicherung nicht gefunden oder unvollstaendig.')
    dir_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        require_private(dir_fd, stat.S_ISDIR)
        fd = os.open(MANIFEST, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
        with os.fdopen(fd, 'rb') as handle:
            require_private(handle.fileno(), stat.S_ISREG)
            manifest = json.loads(handle.read())
        if manifest.get('format') != FORMAT or manifest.get('archive', {}).get('name') != ARCHIVE:
            raise BackupError('Unbekanntes Sicherungsformat.')
        fd = os.open(ARCHIVE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
        raw = os.fdopen(fd, 'rb')
        try:
            require_private(raw.fileno(), stat.S_ISREG)
            archive_hash = sha256_file(raw)
            archive_size = os.fstat(raw.fileno()).st_size
            if (archive_hash, archive_size) != (manifest['archive']['sha256'], manifest['archive']['size']):
                raise BackupError('Integritaetspruefung fehlgeschlagen: Archiv weicht vom Manifest ab.')
        except BaseException:
            raw.close()
            raise
    finally:
        os.close(dir_fd)
    return manifest, raw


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
    manifest, raw = load_backup(args.backup)
    with raw:
        entries, contents, versions = read_members(manifest, raw)
    tokens = restored_tokens(versions, manifest)
    actions = plan(entries, contents, layout, tokens, set(args.category or ()))
    summary = {}
    for action, entry, _path in actions:
        summary.setdefault(entry['category'], {}).setdefault(action, 0)
        summary[entry['category']][action] += 1
    mode = 'Wiederherstellung' if args.apply else 'Vorschau (keine Aenderung)'
    print(f'{mode}: Sicherung {manifest["created"]}, Integritaet geprueft ({len(entries)} Eintraege)')
    for category, counts in sorted(summary.items()):
        print(f'  {category}: ' + ', '.join(f'{name} {count}' for name, count in sorted(counts.items())))
    for action, entry, _path in actions:
        if action != 'identical' and not args.apply:
            print(f'  {action:9} {entry["path"]}')
    if not args.apply:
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
    create = sub.choices['backup']
    create.add_argument('--target', help='Absoluter Mountpunkt des Sicherungsziels')
    create.add_argument('--source', help='Erwartete Mountquelle laut mountinfo')
    create.add_argument('--fstype', help='Erwarteter Dateisystemtyp')
    back = sub.choices['restore']
    back.add_argument('backup', help='Verzeichnis einer Controller-Sicherung')
    back.add_argument('--apply', action='store_true', help='Wiederherstellung schreiben (sonst nur Vorschau)')
    back.add_argument('--category', action='append', help='Nur diese Kategorie(n) wiederherstellen')
    return main


def main(argv=None):
    args = parser().parse_args(argv)
    os.umask(0o077)
    try:
        return backup(args) if args.action == 'backup' else restore(args)
    except BackupError as error:
        print(f'Abbruch: {error}', file=sys.stderr)
        return 2
    except (OSError, tarfile.TarError, ValueError, KeyError, sqlite3.Error) as error:
        print(f'Abbruch: {type(error).__name__} bei der Controller-Sicherung.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
