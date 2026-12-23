#!/usr/bin/env python3
"""Publish recorded controller health reports as Checkmk piggyback local checks."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack, contextmanager, suppress
from datetime import UTC, datetime
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import shlex
import stat
import sys
import time
import unicodedata


SERVICES = {
    'updates': 'Ausstehende Updates',
    'reboot': 'Neustartbedarf',
    'certificates': 'Zertifikatsablauf',
}
REPORTS = {
    'update-report': ('updates', 'reboot'),
    'certificate-report': ('certificates',),
}
DEFAULT_MAX_AGE = {'update-report': 8 * 86400, 'certificate-report': 2 * 86400}
STATES = {'ok': 0, 'warn': 1, 'crit': 2, 'unknown': 3, 'error': 3}
SEVERITY = {0: 0, 1: 1, 3: 2, 2: 3}
HOST = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,252}')
DIRECTORY = 'health-checkmk'
CONFIG = 'config.json'
SNAPSHOT = 'snapshot.json'
DEPLOYMENT = 'deployment.json'
ENTRY = 'controller_health'
SIZE_LIMIT = 16 * 1024 * 1024
DETAIL_LIMIT = 3500
FUTURE_TOLERANCE = 300


class DeploymentError(ValueError):
    """A fixed, safe diagnostic for an ownership or configuration conflict."""


def valid_host(value):
    return isinstance(value, str) and HOST.fullmatch(value) is not None


def valid_timestamp(value):
    return type(value) in (float, int) and 0 <= value <= 253402300799 and math.isfinite(value)


def clean_text(value, limit):
    # Strip control/format characters and all Unicode line separators. The
    # local check format also treats literal backslash-n as a line break.
    safe = ''.join(
        ' ' if character.isspace() or unicodedata.category(character).startswith('C') else character
        for character in value[: limit * 2].replace('\\', '/')
    )
    return ' '.join(safe.split()).replace('<<<', '‹‹‹')[:limit]


def normalize_config(config):
    if not isinstance(config, dict) or set(config) != {'hosts', 'max_age_seconds'}:
        raise ValueError('Ungültige Checkmk-Konfiguration.')
    ages = config['max_age_seconds']
    if (
        not isinstance(ages, dict)
        or set(ages) != set(REPORTS)
        or any(not isinstance(age, int) or isinstance(age, bool) or age <= 0 for age in ages.values())
        or not isinstance(config['hosts'], dict)
    ):
        raise ValueError('Ungültige Checkmk-Hosts oder Messwert-Gültigkeit.')
    aliases = Counter()
    for host, entry in config['hosts'].items():
        if (
            not valid_host(host)
            or not isinstance(entry, dict)
            or set(entry) != {'alias', 'services'}
            or not (valid_host(entry['alias']) or (host == 'localhost' and entry['alias'] is None))
            or not isinstance(entry['services'], list)
            or not all(isinstance(service, str) and service in SERVICES for service in entry['services'])
            or len(entry['services']) != len(set(entry['services']))
        ):
            raise ValueError('Ungültiger Checkmk-Hostname, Alias oder Dienst.')
        if entry['alias'] is not None:
            aliases[entry['alias'].lower()] += 1
    if any(count > 1 for count in aliases.values()):
        raise ValueError('Mehrfach verwendeter Checkmk-Alias.')
    return config


def report_participation(report, variables):
    """Return the controlling disabled switch, or None for a participating host."""

    def enabled(value):
        if type(value) is bool:
            return value
        if isinstance(value, str):
            if value.lower() in {'true', 'yes', 'on', '1'}:
                return True
            if value.lower() in {'false', 'no', 'off', '0'}:
                return False
        raise ValueError('Ungültiger Schalter')

    feature = report.replace('-', '_')
    for name in ('central_job_collection_enabled', f'{feature}_enabled'):
        if not enabled(variables.get(name, True)):
            return name
    features = variables.get('features', {})
    if not isinstance(features, dict):
        raise ValueError('Ungültige Features')
    if not enabled(features.get(feature, True)):
        return f'features.{feature}'
    return None


def inventory_scope(hostvars, hosts, max_age_seconds):
    """Reduce inventory to non-secret names and enabled service identifiers."""
    if not isinstance(max_age_seconds, dict):
        raise ValueError('Messwert-Gültigkeiten je Bericht angeben.')
    inventory = {}
    eligible = set(hosts)
    for host in sorted(eligible | {'localhost'}):
        values = hostvars.get(host, {})
        selected = []
        for report, services in REPORTS.items():
            if host == 'localhost' and host not in eligible and report != 'certificate-report':
                continue
            try:
                if report_participation(report, values):
                    continue
            except ValueError:
                # The report publishes an UNKNOWN observation for this host.
                pass
            selected.extend(services)
        alias = None if host == 'localhost' else values.get('checkmk_hostname', host)
        if selected or host == 'localhost' or valid_host(alias):
            inventory[host] = {'alias': alias, 'services': selected}
    return normalize_config({'hosts': inventory, 'max_age_seconds': DEFAULT_MAX_AGE | max_age_seconds})


def secure_stat(fd, directory):
    info = os.fstat(fd)
    if directory:
        valid = stat.S_ISDIR(info.st_mode) and not info.st_mode & 0o022
    else:
        valid = stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and not info.st_mode & 0o077
    if not valid or info.st_uid not in (0, os.geteuid()):
        raise ValueError('Checkmk-Ablage ist keine geschützte lokale Ablage.')


@contextmanager
def storage(project, *, create=False, write=False):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:

        def open_directory(path, parent_fd=None):
            fd = os.open(path, flags, dir_fd=parent_fd)
            stack.callback(os.close, fd)
            return fd

        parent = open_directory(project)
        try:
            if create:
                with suppress(FileExistsError):
                    os.mkdir('.local', 0o700, dir_fd=parent)
            local = open_directory('.local', parent)
            if create:
                secure_stat(local, directory=True)
                with suppress(FileExistsError):
                    os.mkdir(DIRECTORY, 0o700, dir_fd=local)
            directory = open_directory(DIRECTORY, local)
        except FileNotFoundError:
            yield None
            return
        secure_stat(local, directory=True)
        secure_stat(directory, directory=True)
        fcntl.flock(directory, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        yield directory


def decode_json(raw):
    def unique_keys(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError('Doppelte Schlüssel in Checkmk-Daten.')
        return result

    if len(raw) > SIZE_LIMIT:
        raise ValueError('Checkmk-Daten überschreiten die Maximalgröße.')
    return json.loads(raw, object_pairs_hook=unique_keys)


def read_json(directory, name):
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'rb') as handle:
        secure_stat(handle.fileno(), directory=False)
        value = decode_json(handle.read(SIZE_LIMIT + 1))
    if not isinstance(value, dict):
        raise ValueError('Ungültige Checkmk-Daten.')
    return value


def replace_json(directory, name, value):
    data = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True).encode()
    if len(data) > SIZE_LIMIT:
        raise ValueError('Checkmk-Daten überschreiten die Maximalgröße.')
    temp = '.health-' + secrets.token_hex(16)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, name, src_dir_fd=directory, dst_dir_fd=directory)
    finally:
        with suppress(FileNotFoundError):
            os.unlink(temp, dir_fd=directory)


def find_config(directory):
    if directory is not None:
        value = read_json(directory, CONFIG)
        if value is not None:
            return normalize_config(value)
    return None


def measurement(value):
    if not isinstance(value, dict):
        return None
    when, state, text = (value.get(key) for key in ('when', 'state', 'text'))
    if (
        not valid_timestamp(when)
        or type(state) is not int
        or state not in (-1, 0, 1, 2, 3)
        or not isinstance(text, str)
    ):
        return None
    return when, state, clean_text(text, DETAIL_LIMIT)


def read_snapshot(directory):
    try:
        return read_json(directory, SNAPSHOT) or {}
    except (OSError, ValueError, RecursionError):
        # A lost or damaged snapshot means UNKNOWN for the configured scope.
        return {}


def service_snapshot(snapshot, host, service):
    services = snapshot.get(host)
    return measurement(services.get(service)) if isinstance(services, dict) else None


def aggregate(rows):
    results = sorted(rows, key=lambda row: (-SEVERITY[row[0]], row[1]))
    if results:
        return results[0][0], ' | '.join(text for _, text in results)[:DETAIL_LIMIT]
    return -1, ''


def describe(name, text, data):
    label = clean_text(name, 180)
    message = clean_text(text, 1000) or 'Keine Details gemeldet; Bericht prüfen.'
    details = []
    for field, title in (('expires', 'Ablauf'), ('since', 'Seit'), ('last_update', 'Letztes Update')):
        value = data.get(field)
        if valid_timestamp(value):
            date = datetime.fromtimestamp(value, UTC).strftime('%Y-%m-%d %H:%M UTC')
            details.append(f'{title}: {date}')
    return (f'{label}: ' if label else '') + message + (f' ({", ".join(details)})' if details else '')


def write_snapshot(project: Path, report: str, rows: list[dict], now: float):
    """Merge a recorded report into the explicitly installed controller scope."""
    if report not in REPORTS or not valid_timestamp(now):
        raise ValueError('Ungültiger Checkmk-Bericht oder Messzeitpunkt.')
    with storage(project, write=True) as directory:
        config = find_config(directory)
        if config is None:
            return
        grouped = defaultdict(list)
        invalid = False
        for row in rows:
            if not isinstance(row, dict) or not valid_host(row.get('host')):
                invalid = True
                continue
            host = row['host']
            service = row.get('service')
            entry = config['hosts'].get(host)
            if entry is None:
                continue
            if service not in REPORTS[report]:
                invalid = True
                continue
            if service not in entry['services']:
                continue
            values = grouped[host, service]
            state, name, text = (row.get(key) for key in ('state', 'name', 'message'))
            if (
                not isinstance(state, str)
                or state not in (*STATES, 'skip')
                or not isinstance(name, str)
                or not isinstance(text, str)
                or not isinstance(row.get('data'), dict)
            ):
                invalid = True
                values.append((3, 'Messwert ungültig; Bericht und Einstellungen prüfen.'))
            elif state != 'skip':
                values.append((STATES[state], describe(name, text, row['data'])))
        if grouped:
            previous = read_snapshot(directory)
            snapshot = {}
            for host, entry in config['hosts'].items():
                for service in entry['services']:
                    old = service_snapshot(previous, host, service)
                    key = (host, service)
                    if key in grouped and (old is None or old[0] <= now or old[0] > now + FUTURE_TOLERANCE):
                        state, text = aggregate(grouped[key])
                        value = {'when': now, 'state': state, 'text': text}
                    elif old is not None:
                        value = {'when': old[0], 'state': old[1], 'text': old[2]}
                    else:
                        continue
                    snapshot.setdefault(host, {})[service] = value
            replace_json(directory, SNAPSHOT, snapshot)
        if invalid:
            raise ValueError('Ungültige Checkmk-Berichtszeilen; gültige Messwerte wurden übernommen.')


def piggyback_lines(project, now):
    with storage(project) as directory:
        config = find_config(directory)
        if config is None:
            return
        snapshot = read_snapshot(directory)
    max_age = {
        service: config['max_age_seconds'][report] for report, services in REPORTS.items() for service in services
    }
    emitted = False
    for host, entry in sorted(config['hosts'].items(), key=lambda item: item[1]['alias'] or ''):
        lines = []
        for service in entry['services']:
            stored = service_snapshot(snapshot, host, service)
            if stored is None or stored[0] > now + FUTURE_TOLERANCE:
                state, text = 3, 'Kein gültiger Messwert; Bericht mit --record oder --notify ausführen.'
            elif stored[1] == -1:
                continue
            elif now - stored[0] > max_age[service]:
                state, text = 3, 'Messwert veraltet; Bericht mit --record oder --notify erneut ausführen.'
            else:
                _, state, text = stored
            lines.append(f'{state} "{SERVICES[service]}" - {text}')
        if entry['alias'] is None:
            yield from lines
        elif lines:
            emitted = True
            yield f'<<<<{entry["alias"]}>>>>'
            yield '<<<local:sep(0)>>>'
            yield from lines
            yield '<<<<>>>>'
    # Subsequent local checks still belong to the controller's local section.
    if emitted:
        yield '<<<local:sep(0)>>>'


def replace_scope(directory, current, config, previous):
    if config is None:
        for name in (CONFIG, SNAPSHOT):
            with suppress(FileNotFoundError):
                os.unlink(name, dir_fd=directory)
        return
    old_hosts = current['hosts'] if current is not None else {}
    retained = {}
    for host, entry in config['hosts'].items():
        old = old_hosts.get(host)
        services = previous.get(host)
        if old is not None and entry['alias'] == old['alias'] and isinstance(services, dict):
            retained[host] = {
                service: services[service]
                for service in entry['services']
                if service in old['services'] and service in services
            }
    replace_json(directory, SNAPSHOT, retained)
    replace_json(directory, CONFIG, config)


@contextmanager
def agent_directory(path, *, create=False):
    if path.anchor != '/' or '..' in path.parts or path == Path('/'):
        raise DeploymentError('Das Checkmk-Agentverzeichnis muss ein eindeutiger absoluter Pfad sein.')
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        fd = os.open('/', flags)
        stack.callback(os.close, fd)
        for part in path.parts[1:]:
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    yield None
                    return
                with suppress(FileExistsError):
                    os.mkdir(part, 0o755, dir_fd=fd)
                child = os.open(part, flags, dir_fd=fd)
            stack.callback(os.close, child)
            secure_stat(child, directory=True)
            fd = child
        yield fd


def existing_entry(directory, expected, owned):
    if directory is None:
        return False
    try:
        info = os.stat(ENTRY, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return False
    if (
        not owned
        or not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) != 0o755
    ):
        raise DeploymentError('Vorhandener lokaler Check ist nicht eindeutig verwaltet.')
    fd = os.open(ENTRY, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, 'rb') as handle:
        opened = os.fstat(handle.fileno())
        if (
            not os.path.samestat(info, opened)
            or info.st_mode != opened.st_mode
            or info.st_uid != opened.st_uid
            or info.st_nlink != opened.st_nlink
            or handle.read(len(expected) + 1) != expected
        ):
            raise DeploymentError('Vorhandener lokaler Check ist nicht eindeutig verwaltet.')
    return True


def install_entry(directory, content):
    temp = '.health-' + secrets.token_hex(16)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(content)
            handle.flush()
            os.fchmod(handle.fileno(), 0o755)
            os.fsync(handle.fileno())
        # Unlike replace(), a link cannot clobber an object installed concurrently.
        os.link(temp, ENTRY, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
    finally:
        os.unlink(temp, dir_fd=directory)


def deployment_plan(project, directory, local_dir, config, apply):
    receipt = read_json(directory, DEPLOYMENT) if directory is not None else None
    if config is None and receipt is None:
        return False
    wrapper = (
        '#!/bin/sh\n# Ansible-Allgm controller health check\n'
        f'exec /usr/bin/python3 {shlex.quote(str(project / "scripts/health_checkmk.py"))}'
        f' --project {shlex.quote(str(project))} render\n'
    ).encode()
    digest = hashlib.sha256(wrapper).hexdigest()
    if receipt is not None:
        path = receipt.get('agent_local_dir')
        if not isinstance(path, str) or receipt != {'agent_local_dir': path, 'sha256': digest}:
            raise DeploymentError('Nachweis des verwalteten Checkmk-Einstiegs ist ungültig.')
        if config is not None and Path(path) != local_dir:
            raise DeploymentError('Vor dem Pfadwechsel den verwalteten Check deaktivieren.')
        local_dir = Path(path)

    current = find_config(directory)
    previous = read_json(directory, SNAPSHOT) if directory is not None else None
    if receipt is None and (current is not None or previous is not None):
        raise DeploymentError('Vorhandene Checkmk-Ablage hat keinen Installationsnachweis.')
    with agent_directory(local_dir) as agent:
        exists = existing_entry(agent, wrapper, receipt is not None)
        if not apply:
            return config is None or config != current or not exists
        if config is None:
            replace_scope(directory, current, None, previous)
            if exists and existing_entry(agent, wrapper, owned=True):
                os.unlink(ENTRY, dir_fd=agent)
            os.unlink(DEPLOYMENT, dir_fd=directory)
            return True
        if not exists:
            if receipt is None:
                replace_json(directory, DEPLOYMENT, {'agent_local_dir': str(local_dir), 'sha256': digest})
            if agent is None:
                with agent_directory(local_dir, create=True) as created:
                    install_entry(created, wrapper)
            else:
                install_entry(agent, wrapper)
        if current != config:
            replace_scope(directory, current, config, previous or {})
        return current != config or not exists


def configure(project, local_dir, config, *, apply):
    if not project.is_absolute() or '..' in project.parts:
        raise DeploymentError('Das Controller-Projekt erfordert einen eindeutigen absoluten Pfad.')
    if config is not None:
        normalize_config(config)
    with storage(project, write=apply) as directory:
        changed = deployment_plan(project, directory, local_dir, config, apply and directory is not None)
        if directory is not None or not apply or not changed:
            return changed
    with storage(project, create=True, write=True) as directory:
        return deployment_plan(project, directory, local_dir, config, True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--agent-local-dir', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true')
    mode.add_argument('--apply', action='store_true')
    parser.add_argument('action', choices=('render', 'configure', 'disable'))
    args = parser.parse_args()
    try:
        if args.action == 'render':
            for line in piggyback_lines(args.project, time.time()):
                print(line)
        else:
            if args.agent_local_dir is None or not (args.check or args.apply):
                parser.error('Für die Einrichtung --agent-local-dir und --check oder --apply angeben.')
            config = decode_json(sys.stdin.buffer.read(SIZE_LIMIT + 1)) if args.action == 'configure' else None
            if args.action == 'configure' and config is None:
                raise DeploymentError('Für die Aktivierung ist eine Checkmk-Konfiguration nötig.')
            changed = configure(args.project, args.agent_local_dir, config, apply=args.apply)
            print('changed' if changed else 'unchanged')
    except DeploymentError as error:
        parser.exit(1, f'{error}\n')
    except (OSError, ValueError, RecursionError):
        if args.action == 'render':
            print('3 "Controller-Hostberichte" - Geschützte Checkmk-Konfiguration nicht lesbar.')
            return 0
        parser.exit(1, 'Checkmk-Ablage oder Agent-Einstieg nicht sicher verwaltbar; Pfade und Rechte prüfen.\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
