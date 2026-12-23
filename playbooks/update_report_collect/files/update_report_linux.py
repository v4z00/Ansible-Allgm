"""Read Linux data from existing files and in-memory APT metadata."""

from contextlib import suppress
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import time


APT_LISTS = Path('/var/lib/apt/lists')
APT_STAMP = Path('/var/lib/apt/periodic/update-success-stamp')
REBOOT_MARKERS = (Path('/run/reboot-required'), Path('/var/run/reboot-required'))
REBOOT_PROVIDERS = (
    Path('/usr/share/update-notifier/notify-reboot-required'),
    Path('/etc/kernel/postinst.d/reboot-notifier'),
)
DPKG_LOG = Path('/var/log/dpkg.log')


def present(path):
    try:
        path.stat()
    except FileNotFoundError:
        return False
    return True


def reboot_pending(uptime=None):
    for path in REBOOT_MARKERS:
        try:
            marker = path.stat()
        except FileNotFoundError:
            continue
        result = {'pending': True, 'reboot_status': 'ok'}
        age = time.time() - marker.st_mtime
        if stat.S_ISREG(marker.st_mode) and uptime is not None and 0 <= age <= uptime:
            result['marker_time'] = marker.st_mtime
        return result
    if any(present(path) for path in REBOOT_PROVIDERS):
        return {'pending': False, 'reboot_status': 'ok'}
    return {'reboot_status': 'unknown'}


def apt_command(*args):
    return subprocess.run(  # noqa: S603 - Fixed read-only APT commands; no host inputs in argv.
        [
            *args,
            '-o',
            'Dir::Cache::pkgcache=',
            '-o',
            'Dir::Cache::srcpkgcache=',
            '-o',
            'Debug::NoLocking=true',
        ],
        env={**os.environ, 'LC_ALL': 'C'},
        encoding='utf-8',
        errors='replace',
        capture_output=True,
        check=True,
        timeout=30,
    )


def apt_candidates():
    try:
        import apt
    except ImportError:
        result = apt_command('apt', 'list', '--upgradable')
        # APT prints one record per package. Its text output does not reliably
        # include source origins, so only the total is reported by this fallback.
        listing = result.stdout.splitlines()
        if not listing or not listing[0].startswith('Listing...'):
            raise ValueError('Missing APT listing header') from None
        lines = [line for line in listing[1:] if line]
        if any(not re.match(r'^\S+/\S+\s+\S+\s+\S+\s+\[upgradable from:', line) for line in lines):
            raise ValueError('Unexpected APT listing format') from None
        return len(lines), 0, len(lines)

    cache = apt.Cache(memonly=True)
    candidates = [package.candidate for package in cache if package.is_upgradable]
    security = 0
    unclassified = 0
    for version in candidates:
        try:
            origins = version.origins or ()
            if any(
                (origin.origin == 'Ubuntu' and (origin.archive or '').endswith('-security'))
                or (
                    origin.origin == 'Debian'
                    and ((origin.archive or '').endswith('-security') or origin.label == 'Debian-Security')
                )
                for origin in origins
                if origin.trusted
            ):
                security += 1
            elif not origins or any(
                origin.origin not in {'Ubuntu', 'Debian'} or not origin.trusted or not origin.archive
                for origin in origins
            ):
                unclassified += 1
        except (AttributeError, OSError, RuntimeError, ValueError):
            unclassified += 1
    return len(candidates), security, unclassified


def apt_observation():
    if not shutil.which('apt-get'):
        return {'updates_status': 'skip', 'cache_status': 'skip', 'history_status': 'skip'}

    result = {}
    try:
        index_targets = apt_command('apt-get', 'indextargets', '--format', '$(FILENAME)', 'Created-By: Packages')
        paths = {Path(line) for line in index_targets.stdout.splitlines() if line}
        if not paths or any(not path.is_absolute() for path in paths):
            return {'updates_status': 'unknown', 'cache_status': 'unknown'}
        try:
            indexes = [path.stat() for path in paths]
        except FileNotFoundError:
            return {'updates_status': 'unknown', 'cache_status': 'unknown'}
        if any(not stat.S_ISREG(index.st_mode) or not index.st_size for index in indexes):
            return {'updates_status': 'unknown', 'cache_status': 'unknown'}
        # List ctime records a local file change, not a successful APT refresh.
        now = time.time()
        oldest_age = now - min(index.st_ctime for index in indexes)
        result['apt_index_count'] = len(indexes)
        result['cache_status'] = 'ok'
        if oldest_age >= 0:
            result['apt_oldest_index_age_seconds'] = oldest_age
        else:
            result['cache_status'] = 'error'
        stamp = APT_STAMP if all(APT_LISTS in path.parents for path in paths) else None
        if stamp is not None:
            try:
                age = now - stamp.stat().st_mtime
            except FileNotFoundError:
                pass
            except OSError:
                result['cache_status'] = 'error'
            else:
                if age >= 0:
                    result['cache_age_seconds'] = age
                else:
                    result['cache_status'] = 'error'
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'updates_status': 'error', 'cache_status': 'error'}

    try:
        updates, security, unclassified = apt_candidates()
        result.update(
            updates=updates,
            security=security if not unclassified else None,
            security_min=security,
            security_unclassified=unclassified,
            updates_status='ok',
        )
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        result['updates_status'] = 'error'
    return result


def local_timestamp(text):
    wall = time.strptime(text, '%Y-%m-%d %H:%M:%S')
    # dpkg logs carry no UTC offset. Reject wall times with zero or two matches.
    matches = set()
    for dst in (0, 1):
        stamp = time.mktime((*wall[:8], dst))
        if time.localtime(stamp)[:6] == wall[:6]:
            matches.add(stamp)
    return matches.pop() if len(matches) == 1 else None


def last_upgrade(log=DPKG_LOG):
    files = []
    for path in log.parent.iterdir():
        match = re.fullmatch(re.escape(log.name) + r'(?:\.(\d+)(\.gz)?)?', path.name)
        if match:
            files.append((int(match[1] or 0), path, bool(match[2])))

    upgrading = {}
    latest = None
    for _, path, compressed in sorted(files, reverse=True):
        opener = gzip.open if compressed else open
        with opener(path, 'rt', encoding='utf-8') as stream:
            for line in stream:
                fields = line.split()
                if len(fields) != 6:
                    continue
                date, clock, kind, word, package, version = fields
                if kind in {'install', 'upgrade', 'remove', 'purge'}:
                    upgrading.pop(word, None)
                    if kind == 'upgrade' and package != version:
                        upgrading[word] = version
                if (kind, word) == ('status', 'installed') and upgrading.pop(package, None) == version:
                    latest = local_timestamp(f'{date} {clock}')
    return latest


def collect():
    result = {}
    with suppress(OSError):
        result['boot_id'] = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    try:
        result['uptime_seconds'] = float(Path('/proc/uptime').read_text().split()[0])
        result['uptime_status'] = 'ok'
    except (OSError, IndexError, ValueError):
        result['uptime_status'] = 'error'
    try:
        result.update(reboot_pending(result.get('uptime_seconds')))
    except OSError:
        result['reboot_status'] = 'error'
    result.update(apt_observation())
    if result.get('history_status') != 'skip':
        try:
            stamp = last_upgrade()
            result.update(last_update=stamp, history_status='ok' if stamp is not None else 'unknown')
        except (OSError, EOFError, ValueError):
            result['history_status'] = 'error'
    return result


if __name__ == '__main__':
    print(json.dumps(collect()))
