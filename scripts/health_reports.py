#!/usr/bin/env python3
"""Shared command line, inventory and state orchestration for the read-only health reports."""

import argparse
from collections import Counter
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from importlib import import_module
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'artifacts/script-library/lib/python'))
sys.path.insert(0, str(ROOT / 'update_check'))
import check  # noqa: E402
import health_report_state as history  # noqa: E402
from host_retire_state import locked, retired_names  # noqa: E402
from notify_channels import safe_text  # noqa: E402
from notify_config import private_values  # noqa: E402

SERVICES = {'update-report': ('updates', 'reboot'), 'certificate-report': ('certificates',)}
PLATFORMS = {'all_linux_systems': 'linux', 'all_windows_systems': 'windows'}
STATES = ('ok', 'warn', 'crit', 'unknown', 'error', 'skip')
STATE_LABELS = {
    'ok': 'OK',
    'warn': 'Warnung',
    'crit': 'Kritisch',
    'unknown': 'Unbekannt',
    'error': 'Fehler',
    'skip': 'Übersprungen',
}
SERVICE_LABELS = {'updates': 'Updates', 'reboot': 'Neustart', 'certificates': 'Zertifikate'}
COLORS = {'warn': '\033[33m', 'crit': '\033[31m', 'unknown': '\033[31m', 'error': '\033[31m'}
FAILURES = {'error', 'unknown', 'crit'}
DETAILS = {
    'certificates': ('location', 'expires', 'days', 'command', 'last_known_expires'),
}
UPDATE_DETAILS = (
    'pending',
    'registry_pending',
    'wua_pending',
    'since',
    'since_source',
    'updates',
    'security',
    'security_min',
    'security_unclassified',
    'last_update',
    'uptime_seconds',
    'cache_age_seconds',
    'apt_index_count',
    'apt_oldest_index_age_seconds',
    'boot_id',
    'measured_at',
    'stale',
)
STATE_ERRORS = (OSError, sqlite3.Error, ValueError, TypeError, KeyError)


def inventory_query(project, *args):
    env = os.environ | {
        'ANSIBLE_LOG_PATH': '/dev/null',
        'ANSIBLE_NOCOLOR': '1',
        'ANSIBLE_DEBUG': 'False',
        'ANSIBLE_INVENTORY_EXPORT': 'False',
        'ANSIBLE_INVENTORY_ANY_UNPARSED_IS_FAILED': 'True',
    }
    source = project / 'inventory'
    inventory = []
    if source.exists() and not (
        env.get('ANSIBLE_INVENTORY') or env.get('ANSIBLE_CONFIG') or (project / 'ansible.cfg').is_file()
    ):
        inventory = ['-i', str(source)]
    result = subprocess.run(  # noqa: S603 - fixed executable and inventory-query options
        ['ansible-inventory', '--playbook-dir', str(project), *inventory, *args],  # noqa: S607 - controller runtime PATH
        cwd=project,
        env=env,
        capture_output=True,
        check=True,
        timeout=60,
    )
    return json.loads(result.stdout)


def group_hosts(inventory, group):
    hosts, visited, remaining = set(), set(), [group]
    while remaining:
        group = remaining.pop()
        if group in visited:
            continue
        visited.add(group)
        members = inventory.get(group, {})
        hosts.update(members.get('hosts', []))
        remaining.extend(members.get('children', []))
    return hosts


def limited_hosts(inventory, limit, controller):
    # Apply Ansible's own patterns to the actual inventory topology without rerunning
    # its plugins. Register the implicit localhost for certificate patterns too.
    from ansible.inventory.manager import InventoryManager
    from ansible.parsing.dataloader import DataLoader

    manager = InventoryManager(loader=DataLoader(), sources=[], parse=False)
    groups = {name: members for name, members in inventory.items() if name != '_meta'}
    for group in groups:
        manager.add_group(group)
    for members in groups.values():
        for child in members.get('children', []):
            manager.add_group(child)
    for group, members in groups.items():
        for child in members.get('children', []):
            manager.groups[group].add_child_group(manager.groups[child])
        for host in members.get('hosts', []):
            manager.add_host(host, group=group)
    if controller and 'localhost' not in manager.hosts:
        manager.add_host('localhost', group='ungrouped')
    manager.reconcile_inventory()
    manager.subset(limit)
    return {host.name for host in manager.get_hosts('all')}


def load_inventory(project, report, limit, notify, retired=()):
    inventory = inventory_query(project, '--list')
    variables = inventory['_meta']['hostvars']
    if not isinstance(variables, dict):
        raise ValueError('Inventory hostvars invalid')
    groups = {name: group_hosts(inventory, name) for name in inventory if name not in ('_meta', 'all')}
    membership = {platform: groups.get(group, set()) for group, platform in PLATFORMS.items()}
    controller = report == 'certificate-report'
    candidates = set.union(*membership.values())
    inventory_names = group_hosts(inventory, 'all') | variables.keys()
    candidates.update(name for name in inventory_names if name.casefold() in retired)
    if controller:
        candidates.add('localhost')
    if limit is not None:
        candidates.intersection_update(limited_hosts(inventory, limit, controller))
        if limit.casefold() in retired and not any(name.casefold() == limit.casefold() for name in inventory_names):
            candidates.add(retired[limit.casefold()])
    localhost = {}
    if 'localhost' in candidates or notify:
        try:
            localhost = (
                variables['localhost'] if 'localhost' in variables else inventory_query(project, '--host', 'localhost')
            )
        except (OSError, ValueError, subprocess.SubprocessError):
            localhost = None
    hosts = {}
    ambiguous = set()
    for host in sorted(candidates):
        names = sorted(group for group, members in groups.items() if host in members)
        if host == 'localhost' and controller:
            values, platform = localhost or {}, 'controller'
        else:
            platforms = [platform for platform, members in membership.items() if host in members]
            if len(platforms) != 1:
                ambiguous.add(host)
            values, platform = variables.get(host, {}), platforms[0] if platforms else None
        hosts[host] = dict(values, _report_platform=platform, _report_groups=names, group_names=names)
    return hosts, ambiguous, localhost


def boolean(value):
    if type(value) is bool:
        return value
    if isinstance(value, str):
        if value.lower() in {'true', 'yes', 'on', '1'}:
            return True
        if value.lower() in {'false', 'no', 'off', '0'}:
            return False
    raise ValueError('Ungültiger Schalter')


def participation(report, variables):
    feature = report.replace('-', '_')
    for name in ('central_job_collection_enabled', f'{feature}_enabled'):
        if not boolean(variables.get(name, True)):
            return name
    features = variables.get('features', {})
    if not isinstance(features, dict):
        raise ValueError('Ungültige Features')
    if not boolean(features.get(feature, True)):
        return f'features.{feature}'
    return None


def status_row(service, host, state, message):
    return {
        'host': host,
        'service': service,
        'name': 'Abfrage',
        'state': state,
        'message': message,
        'data': {},
    }


def clean_text(value, secrets):
    text = safe_text(value, secrets)
    text = re.sub(r'([a-z][a-z0-9+.-]*://)[^\s/@]+:[^\s/@]+@', r'\1[redacted]@', text)
    text = re.sub(
        r'(?i)(password|passwd|secret|token|authorization|api[_-]?key)\s*[:=]\s*[^\s,;]+',
        r'\1=[redacted]',
        text,
    )
    return ' '.join(text.split())


def update_evidence(service, data):
    """Add evidence not already described by the update collector."""
    if service == 'reboot':
        status = {True: 'ja', False: 'nein', None: 'unbekannt'}
        return [
            f'{label}: {status[data[field]]}.'
            for field, label in (('registry_pending', 'Registry'), ('wua_pending', 'WUA'))
            if field in data
        ]
    if data.get('stale') is not True:
        return []
    details = []
    total, security = data.get('updates'), data.get('security')
    minimum, unclassified = data.get('security_min'), data.get('security_unclassified')
    if type(total) is int:
        if type(minimum) is int and type(unclassified) is int and unclassified > 0:
            details.append(
                f'{total} offene Updates, davon mindestens {minimum} Sicherheitsupdates; '
                f'{unclassified} nicht klassifiziert.'
            )
        elif type(security) is int:
            details.append(f'{total} offene Updates, davon {security} Sicherheitsupdates.')
        else:
            details.append(f'{total} offene Updates; Sicherheitsanteil nicht bestimmbar.')
    indexes, oldest = data.get('apt_index_count'), data.get('apt_oldest_index_age_seconds')
    if type(indexes) is int and type(oldest) in (int, float):
        details.append(
            f'Älteste lokale APT-Paketliste: {oldest / 3600:.1f} Stunden ({indexes} Indizes; Dateizeitstempel).'
        )
    return details


def validate_row(row, report, secrets, platform=None):
    service, state = row['service'], row['state']
    if service not in SERVICES[report] or state not in STATES:
        raise ValueError('Unknown row service or status')
    name = clean_text(row['name'], secrets)
    message = clean_text(row['message'], secrets)
    if not isinstance(row['name'], str) or not name or not isinstance(row['message'], str) or not message:
        raise ValueError('Invalid row label')
    if not isinstance(row['data'], dict):
        raise ValueError('Invalid row data')
    data = {}
    for field in DETAILS.get(service, UPDATE_DETAILS):
        if field not in row['data']:
            continue
        value = row['data'][field]
        if field in ('registry_pending', 'wua_pending') and value is not None and type(value) is not bool:
            raise ValueError('Invalid reboot evidence')
        if isinstance(value, str):
            value = clean_text(value, secrets)
        elif value is not None and type(value) not in (bool, int, float):
            raise ValueError('Invalid detail')
        elif type(value) is float and not math.isfinite(value):
            raise ValueError('Invalid number')
        data[field] = value
    if report == 'update-report':
        if platform == 'linux' and data.get('stale') is True and 'apt_index_count' not in data:
            # Old snapshots used this field for a package-list timestamp too.
            data.pop('cache_age_seconds', None)
        message = ' '.join((message, *update_evidence(service, data)))
    return {'host': row['host'], 'service': service, 'name': name, 'state': state, 'message': message, 'data': data}


def observe(project, report, hosts, ambiguous, now, previous, settings, retired=()):
    selected, by_host = {}, {}
    for host, values in hosts.items():
        by_host[host] = []
        if host.casefold() in retired:
            state = 'skip'
            message = 'Host im Controller-Stilllegungsregister gesperrt.'
        elif host == 'localhost' and report == 'certificate-report' and settings is None:
            state = 'error'
            message = 'Controller-Hostvariablen nicht lesbar; localhost im Ansible-Inventar prüfen.'
        elif host in ambiguous:
            state = 'error'
            message = 'Host gehört beiden Plattformgruppen an; Inventarzuordnung korrigieren.'
        else:
            try:
                disabled = participation(report, values)
            except ValueError:
                state = 'error'
                message = 'Teilnahmeschalter ungültig; booleschen Inventarwert prüfen.'
            else:
                if not disabled:
                    selected[host] = values
                    continue
                state = 'skip'
                message = f'Deaktiviert durch {disabled}.'
        by_host[host] = [status_row(service, host, state, message) for service in SERVICES[report]]
    if not selected:
        return by_host, []
    secrets = set(private_values(list(hosts.values()) + [settings]))
    for values in hosts.values():
        for name in ('ansible_ssh_pass', 'ansible_become_pass', 'ansible_ssh_private_key'):
            value = values.get(name)
            if isinstance(value, str) and value:
                secrets.add(value)
    errors = []
    try:
        with open(os.devnull, 'w') as quiet, redirect_stdout(quiet), redirect_stderr(quiet):
            collector = import_module(report.replace('-', '_')).collect
            result = collector(project, selected, now, {host: previous.get(host, []) for host in selected})
        if not isinstance(result, list):
            raise ValueError('Expected list of observations')
    except Exception:
        result = []
        errors.append('Berichtssammler fehlgeschlagen; Sammler und Controller-Laufzeit prüfen.')
    malformed = set()
    seen = set()
    for raw in result:
        if not isinstance(raw, dict) or not isinstance(raw.get('host'), str) or raw['host'] not in selected:
            errors.append('Sammler lieferte eine ungültige Hostzuordnung; Sammler prüfen.')
            continue
        host = raw['host']
        try:
            row = validate_row(raw, report, secrets, selected[host].get('_report_platform'))
            identity = history.key(row)
            if identity in seen:
                raise ValueError('Duplicate row')
            seen.add(identity)
            by_host[host].append(row)
        except (ValueError, KeyError, TypeError):
            service = raw.get('service')
            malformed.add((host, service if service in SERVICES[report] else None))
    for host in selected:
        received = {row['service'] for row in by_host[host]}
        for service in SERVICES[report]:
            if (host, service) in malformed or (host, None) in malformed:
                message = 'Messzeile ungültig; Sammler prüfen.'
            elif service not in received:
                message = 'Keine Messung erhalten; Verbindung und Sammler prüfen.'
            else:
                continue
            by_host[host].append(status_row(service, host, 'error', message))
    return by_host, list(dict.fromkeys(errors))


def visible(row, args, now):
    if row['state'] in {'error', 'unknown', 'skip'}:
        return True
    if getattr(args, 'pending', False):
        return history.pending(row) or row['state'] in {'warn', 'crit'}
    days = getattr(args, 'expiring', None)
    if days is not None:
        expires = row['data'].get('expires')
        if type(expires) in (int, float):
            return expires <= now + days * history.DAY
        return row['state'] in {'crit', 'warn'}
    return True


def utc_date(value):
    if type(value) in (int, float):
        try:
            return datetime.fromtimestamp(value, UTC).strftime('%d.%m.%Y %H:%M UTC')
        except (ValueError, OverflowError, OSError):
            pass
    return '—'


def detail_text(row):
    data = row['data']
    if not data:
        return ''
    if row['service'] == 'certificates':
        fields = []
        if data.get('location'):
            fields.append(f'Fundort: {data["location"]}')
        if type(data.get('days')) is int:
            fields.append(f'Resttage: {data["days"]}')
        if data.get('expires') is not None:
            fields.append(f'Ablauf: {utc_date(data["expires"])}')
        elif data.get('last_known_expires') is not None:
            fields.append(f'Alter Messwert, zuletzt bekannter Ablauf: {utc_date(data["last_known_expires"])}')
        return ' · '.join(fields)
    fields = []
    if data.get('stale') is True:
        measured = utc_date(data.get('measured_at'))
        fields.append(f'Alter Messstand vom {measured}' if measured != '—' else 'Alter Messstand')
    if data.get('since') is not None:
        label = {'first_observed': 'Erstmals beobachtet am', 'marker': 'Marker vom'}.get(
            data.get('since_source'), 'Zeitangabe zum Neustartbedarf:'
        )
        fields.append(f'{label} {utc_date(data["since"])}')
    if row['service'] == 'updates' and data.get('last_update') is not None:
        fields.append(f'Letztes Update: {utc_date(data["last_update"])}')
    uptime = data.get('uptime_seconds')
    if type(uptime) in (float, int) and uptime >= 0:
        days, hours = divmod(int(uptime) // 3600, 24)
        duration = f'{days} T. {hours} Std.' if days else f'{hours} Std.' if hours else '< 1 Std.'
        fields.append(f'Laufzeit: {duration}')
    return ' · '.join(fields)


def output(report, rows, errors, args, now):
    rows = sorted(rows, key=history.key)
    counts = Counter(row['state'] for row in rows)
    summary = {state: counts[state] for state in STATES}
    shown = [row for row in rows if visible(row, args, now)]
    if args.json:
        public = [
            {**row, 'data': {key: value for key, value in row['data'].items() if key != 'boot_id'}} for row in shown
        ]
        print(
            json.dumps(
                {'report': report, 'timestamp': now, 'rows': public, 'summary': summary, 'errors': errors},
                ensure_ascii=False,
                allow_nan=False,
            )
        )
        return
    color = sys.stdout.isatty() and 'NO_COLOR' not in os.environ
    host_width = max([len('Host'), *(len(row['host']) for row in shown)])
    service_width = max([len('Dienst'), *(len(SERVICE_LABELS[row['service']]) for row in shown)])
    status_width = max([len('Status'), *(len(STATE_LABELS[row['state']]) for row in shown)])
    print(f'{"Host":<{host_width}}  {"Dienst":<{service_width}}  {"Status":<{status_width}}  Prüfung / Befund')
    for row in shown:
        state = f'{STATE_LABELS[row["state"]]:<{status_width}}'
        service = SERVICE_LABELS[row['service']]
        if color and row['state'] in COLORS:
            state = COLORS[row['state']] + state + '\033[0m'
        details = detail_text(row)
        print(
            f'{row["host"]:<{host_width}}  {service:<{service_width}}  {state}  '
            f'{row["name"]}: {row["message"]}' + (f' ({details})' if details else '')
        )
    print(
        f'{len(shown)} von {len(rows)} Messzeilen · '
        + ', '.join(f'{STATE_LABELS[state]}: {count}' for state, count in summary.items())
    )
    for error in errors:
        text = f'FEHLER: {error}'
        print('\033[31m' + text + '\033[0m' if color else text, file=sys.stderr)


def execute(project, args):
    with ExitStack() as stack:
        try:
            stack.enter_context(locked(project, shared=True))
            retired = {host.casefold(): host for host in retired_names(project)}
        except (OSError, ValueError):
            output(
                args.report,
                [],
                ['Stilllegungsregister konnte nicht sicher gelesen werden; keine Hostabfrage.'],
                args,
                time.time(),
            )
            return 2
        return execute_report(project, args, retired)


def execute_report(project, args, retired):
    report = args.report
    try:
        hosts, ambiguous, settings = load_inventory(project, report, args.limit, args.notify, retired)
    except Exception:
        output(
            report,
            [],
            ['Inventar konnte nicht ausgewertet werden; Ansible-Konfiguration und Zielmuster prüfen.'],
            args,
            time.time(),
        )
        return 2
    if not hosts and args.limit is not None:
        output(
            report, [], ['Keine passenden Hosts in den Plattformgruppen; Inventar und Limit prüfen.'], args, time.time()
        )
        return 1

    errors = []
    previous = {}
    with ExitStack() as stack:
        store = None
        try:
            path = history.database_path(project)
            if args.record or args.notify:
                store = stack.enter_context(history.writer(path, report))
                previous = history.saved(store.db, report, 'evidence')
            else:
                previous = history.read_previous(path, report)
        except STATE_ERRORS:
            errors.append('Jobdatenbank oder Berichtssperre nicht verfügbar; Pfad, Rechte und laufende Jobs prüfen.')
            store = None
        now = time.time()
        by_host, collection_errors = observe(project, report, hosts, ambiguous, now, previous, settings, retired)
        errors.extend(collection_errors)
        rows = [row for batch in by_host.values() for row in batch]
        if args.record or args.notify:
            if store is not None:
                try:
                    history.record(store, report, by_host, previous, now, args.limit is not None)
                except STATE_ERRORS:
                    errors.append('Messstand konnte nicht gespeichert werden; Jobdatenbank prüfen.')
            try:
                # The adapter gets this run's evaluated rows including skips and failures.
                snapshot = import_module('health_checkmk').write_snapshot
                snapshot(project, report, rows, now)
            except Exception:
                errors.append('Checkmk-Snapshot konnte nicht geschrieben werden; Controller-Ablage prüfen.')
            if args.notify and store is not None:
                try:
                    if settings is None or list(check.notification_secret_errors(project)):
                        raise ValueError('Unsafe notification settings')
                    errors.extend(history.notify(store, report, rows, settings, now))
                except (*STATE_ERRORS, check.AuditError):
                    errors.append('Benachrichtigung konnte nicht verarbeitet werden; Kanäle und Jobdatenbank prüfen.')
    output(report, rows, errors, args, now)
    return int(bool(errors) or any(row['state'] in FAILURES for row in rows))


def nonnegative_days(value):
    if not value.isascii() or not value.isdecimal() or len(value) > 9:
        raise argparse.ArgumentTypeError('TAGE muss eine nichtnegative ganze Zahl sein.')
    return int(value)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    report = args.pop(0)
    parser = argparse.ArgumentParser(prog=f'bin/control {report}', allow_abbrev=False)
    parser.add_argument('-l', '--limit', metavar='MUSTER', help='Ansible-Hostmuster')
    parser.add_argument('--json', action='store_true', help='JSON statt Tabelle')
    parser.add_argument('--record', action='store_true', help='Messstand und Checkmk-Snapshot speichern')
    parser.add_argument('--notify', action='store_true', help='Speichern und fällige Nachrichten senden')
    if report == 'update-report':
        parser.add_argument('--pending', action='store_true', help='Ausstehende Updates, Neustarts und Prüfprobleme')
    else:
        parser.add_argument('--expiring', metavar='TAGE', type=nonnegative_days, help='Ablauf bis einschließlich TAGE')
    options = parser.parse_args(args)
    if options.limit is not None and not options.limit.strip():
        parser.error('--limit darf nicht leer sein.')
    options.report = report
    os.umask(0o077)
    project = Path(os.environ.get('CONTROL_PROJECT_ROOT', ROOT)).resolve()
    return execute(project, options)


if __name__ == '__main__':
    raise SystemExit(main())
