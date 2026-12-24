"""Verify first-party controller inputs and provision SHA-256-addressed copies."""

import argparse
from contextlib import contextmanager
from datetime import UTC, datetime
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[1]
NAME = r'[A-Za-z0-9][A-Za-z0-9_.-]*'
SHA256 = r'[0-9a-f]{64}'
DESTINATION = re.compile(rf'(?:(?P<user>{NAME})@)?(?P<host>{NAME}|\[?[0-9a-fA-F:]+\]?)')
REMOTE_PATH = re.compile(rf'/(?:{NAME}/)*{NAME}')


class SourceError(ValueError):
    """A trusted-source error safe for controller logs."""


def ssh_destination(value):
    if not isinstance(value, str) or not (parsed := DESTINATION.fullmatch(value)):
        raise SourceError('Expected an SSH alias, IP address or USER@HOST, without an SSH port.')
    host = parsed['host'].strip('[]')
    if ':' in host:
        try:
            ipaddress.IPv6Address(host)
        except ValueError:
            raise SourceError('Set the SSH port in OpenSSH configuration, not in the destination.') from None
    elif parsed['host'] != host:
        raise SourceError('Invalid SSH destination.')
    return f'{parsed["user"]}@{host}' if parsed['user'] else host


def ssh_config_options(value):
    if not value:
        return []
    path = Path(value)
    if not path.is_absolute() or path.resolve() != path:
        raise SourceError('Use an absolute, non-symlink SSH configuration path.')
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise SourceError('Use an SSH configuration owned by the controller account and protected against writes.')
    return ['-F', str(path)]


def ssh_command(destination, arguments, *, config=None):
    return [
        'ssh',
        *ssh_config_options(config),
        '-T',
        '-a',
        '-x',
        '-oBatchMode=yes',
        '-oStrictHostKeyChecking=yes',
        '-oUpdateHostKeys=no',
        '-oVerifyHostKeyDNS=no',
        '-oKnownHostsCommand=none',
        '-oControlPath=none',
        '-oClearAllForwardings=yes',
        '-oConnectTimeout=10',
        '--',
        ssh_destination(destination),
        shlex.join(arguments),
    ]


def ssh_read(destination, path, operation):
    if not isinstance(path, str) or not REMOTE_PATH.fullmatch(path):
        raise SourceError('The SSH source must name an absolute file path.')
    try:
        arguments = {
            'file': ['cat', '--', path],
            'sha256': ['sha256sum', '--', path],
            'certificate': ['openssl', 'x509', '-in', path, '-outform', 'PEM'],
            'fingerprint': ['openssl', 'x509', '-in', path, '-noout', '-sha256', '-fingerprint'],
        }[operation]
    except KeyError:
        raise SourceError('Unsupported SSH source operation.') from None
    result = subprocess.run(  # noqa: S603 - Fixed commands, checked path, and quoted SSH arguments.
        ssh_command(destination, arguments),
        capture_output=True,
        timeout=120,
        check=False,
    )
    if result.returncode:
        if (
            b'Host key verification failed' in result.stderr
            or b'REMOTE HOST IDENTIFICATION HAS CHANGED' in result.stderr
        ):
            raise SourceError('SSH source host key verification failed.')
        raise SourceError('The trusted SSH source is unreachable or could not read the file.')
    if not result.stdout:
        raise SourceError('The SSH source returned no data.')
    if operation == 'sha256':
        return checked_sha256(result.stdout.split(maxsplit=1)[0].decode('ascii'))
    if operation == 'fingerprint':
        return checked_sha256(result.stdout.decode('ascii').strip().partition('=')[2].replace(':', '').lower())
    return result.stdout


def checked_sha256(value):
    if not isinstance(value, str) or not re.fullmatch(SHA256, value):
        raise SourceError('Expected a lowercase 64-digit SHA-256.')
    return value


def verify_override(digest, pin):
    checked_sha256(digest)
    if pin not in (None, '') and checked_sha256(pin) != digest:
        raise SourceError('Artifact SHA-256 does not match the explicit pin.')
    return digest


def file_sha256(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
            raise SourceError('The artifact source is not a nonempty regular file.')
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def matches(path, pin):
    try:
        return file_sha256(path) == pin
    except (OSError, SourceError):
        return False


@contextmanager
def locked_cache(root):
    cache = root / 'artifacts/.trusted-source'
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = cache.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise SourceError('The controller source cache must be private and owned by the controller account.')
    fd = os.open(cache / 'lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'rb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield cache


def cache_path(cache, digest, name):
    parts = PurePosixPath(name).parts
    if not parts or PurePosixPath(name).as_posix() != name or not all(re.fullmatch(NAME, part) for part in parts):
        raise SourceError('Invalid artifact cache name.')
    return cache / checked_sha256(digest) / name


def audit(cache, source, name, version, digest):
    cache_path(cache, digest, name)
    if not re.fullmatch(NAME, source) or (version is not None and not re.fullmatch(NAME, version)):
        raise SourceError('Invalid artifact source or version label.')
    row = {
        'time': datetime.now(UTC).isoformat(),
        'source': source,
        'artifact': name,
        'version': version,
        'sha256': digest,
    }
    fd = os.open(cache / 'sources.jsonl', os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a', encoding='utf-8') as log:
        print(json.dumps(row), file=log)


def stage_local(root, path, name, pin=None, *, preview=False):
    digest = verify_override(file_sha256(path), pin)
    if preview:
        return {'sha256': digest}
    with locked_cache(root) as cache:
        target = cache_path(cache, digest, name)
        if not matches(target, digest):
            with TemporaryDirectory(dir=cache) as workspace:
                staged = Path(workspace) / 'artifact'
                shutil.copyfile(path, staged)
                if not matches(staged, digest):
                    raise SourceError('The controller artifact changed during verification.')
                staged.chmod(0o600)
                target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                staged.replace(target)
        audit(cache, 'controller-file', name, None, digest)
    return {'path': str(target), 'sha256': digest}


def zip_version(path):
    try:
        with ZipFile(path) as archive:
            entries = [entry for entry in archive.infolist() if entry.filename == 'version.json']
            if len(entries) != 1 or entries[0].file_size > 4096:
                raise SourceError('The verified archive needs one small version.json or an explicit version.')
            version = json.loads(archive.read(entries[0]))['version']
    except (BadZipFile, KeyError, TypeError, json.JSONDecodeError):
        raise SourceError('The verified archive version metadata is invalid.') from None
    if not isinstance(version, str) or not re.fullmatch(NAME, version):
        raise SourceError('The verified archive version metadata is invalid.')
    return version


def stage_ssh(root, destination, path, name, pin=None, *, version=None, archive_version=False, preview=False):
    digest = verify_override(ssh_read(destination, path, 'sha256'), pin)
    if preview:
        return {'sha256': digest}
    with locked_cache(root) as cache:
        target = cache_path(cache, digest, name)
        if not matches(target, digest):
            payload = ssh_read(destination, path, 'file')
            if hashlib.sha256(payload).hexdigest() != digest:
                raise SourceError('The SSH artifact changed during verification.')
            with TemporaryDirectory(dir=cache) as workspace:
                staged = Path(workspace) / 'artifact'
                staged.write_bytes(payload)
                staged.chmod(0o600)
                target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                staged.replace(target)
        if archive_version and version is None:
            version = zip_version(target)
        audit(cache, 'ssh', name, version, digest)
    result = {'path': str(target), 'sha256': digest}
    if archive_version:
        result['version'] = version
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    try:
        request = json.load(sys.stdin)
        if request.get('ssh'):
            result = stage_ssh(
                ROOT,
                request['ssh'],
                request['path'],
                request['name'],
                request.get('pin'),
                version=request.get('version'),
                archive_version=request.get('archive_version', False),
                preview=args.preview,
            )
        else:
            result = stage_local(ROOT, Path(request['path']), request['name'], request.get('pin'), preview=args.preview)
        print(json.dumps(result))
    except SourceError as error:
        parser.exit(1, f'{error}\n')
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        parser.exit(1, 'Could not verify the configured source file or explicit SHA-256 pin.\n')


if __name__ == '__main__':
    main()
