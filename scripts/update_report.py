"""Read-only update and restart observations for the controller report."""

from contextlib import suppress
from datetime import UTC, datetime
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile


DAY = 86400
HOUR = 3600
TIMEOUT = 300
PLAYBOOK = 'playbooks/update_report_collect/read.yml'
NAMES = {'updates': 'Updates', 'reboot': 'Neustartbedarf'}
FIELDS = ('pending', 'since', 'since_source', 'updates', 'security', 'last_update', 'uptime_seconds')
THRESHOLDS = {
    'reboot_warn_days': 7,
    'reboot_crit_days': 14,
    'security_warn': 1,
    'security_crit': 10,
    'updates_warn': 25,
    'updates_crit': 100,
    'cache_warn_hours': 48,
}
HOST = re.compile(r'[A-Za-z0-9_:][A-Za-z0-9_.:@-]*')
BOOT = re.compile(r'(?:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}|win:[0-9]+)')
STATUSES = {'ok', 'error', 'skip', 'unknown'}
STATES = ('skip', 'ok', 'unknown', 'warn', 'error', 'crit')
SINCE_SOURCES = ('first_observed', 'marker')
UNKNOWN_RESPONSE = 'Keine auswertbare Ansible-Antwort; Inventar, Laufzeit und Verbindung prüfen.'
UNREACHABLE = 'Host über Ansible nicht erreichbar; Verbindung und Anmeldung prüfen.'
WINDOWS_POLICY = 'Windows-Verbindungsrichtlinie nicht erfüllt; WinRM-HTTPS, Zertifikat und Anmeldung prüfen.'


def _read_probe(path, host):
    try:
        with path.open(encoding='utf-8') as stream:
            response = json.loads(stream.read(65536))
        if not isinstance(response, dict) or response.get('host') != host:
            return None
        if not (response.get('failed') or response.get('policy_error') or response.get('unreachable')):
            payload = response.get('payload')
            if isinstance(payload, str):
                payload = json.loads(payload)
            if not isinstance(payload, dict):
                return None
            response['payload'] = payload
        return response
    except (OSError, ValueError):
        return None


def _query(project, hosts):
    ansible = shutil.which('ansible-playbook')
    if not ansible and (project / '.venv/bin/ansible-playbook').is_file():
        ansible = str(project / '.venv/bin/ansible-playbook')
    if not ansible:
        return {}, 'ansible-playbook fehlt; Controller-Laufzeit prüfen.'

    with tempfile.TemporaryDirectory(prefix='allgm-update-report-') as directory:
        work = Path(directory)
        targets = {host: {'id': index, 'platform': platform} for index, (host, platform) in enumerate(hosts.items())}
        request = work / 'request.json'
        request.write_text(
            json.dumps(
                {
                    '_update_report_directory': directory,
                    '_update_report_targets': targets,
                }
            ),
            encoding='utf-8',
        )
        limit = work / 'limit'
        limit.write_text(''.join(f'~^{re.escape(host)}$\n' for host in targets), encoding='utf-8')
        command = [ansible, PLAYBOOK, '--limit', '@' + str(limit), '-e', '@' + str(request)]
        if not (
            os.environ.get('ANSIBLE_INVENTORY')
            or os.environ.get('ANSIBLE_CONFIG')
            or (project / 'ansible.cfg').is_file()
        ):
            command.extend(('-i', str(project / 'inventory')))
        roles_path = os.pathsep.join(filter(None, (str(project / 'roles'), os.environ.get('ANSIBLE_ROLES_PATH'))))
        env = {
            **os.environ,
            'ANSIBLE_ROLES_PATH': roles_path,
            'ANSIBLE_HOST_KEY_CHECKING': 'True',
            'ANSIBLE_CALLBACKS_ENABLED': 'default',
            'ANSIBLE_STDOUT_CALLBACK': 'default',
            'ANSIBLE_LOG_PATH': os.devnull,
            'ANSIBLE_DEBUG': 'False',
            'SCRIPT_JOBS_CALLBACK': '0',
            'ANSIBLE_INVENTORY_ANY_UNPARSED_IS_FAILED': 'True',
        }
        missing = UNKNOWN_RESPONSE
        try:
            with subprocess.Popen(  # noqa: S603 - Resolved Ansible executable and fixed arguments.
                command,
                cwd=project,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                umask=0o007,
            ) as process:
                try:
                    process.wait(timeout=TIMEOUT)
                except subprocess.TimeoutExpired:
                    missing = 'Zeitlimit der Ansible-Abfrage erreicht; Verbindung und Zielsystem prüfen.'
                    with suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            missing = 'Ansible-Abfrage konnte nicht starten; Controller-Laufzeit prüfen.'

        results = {}
        for host, target in targets.items():
            platform = target['platform']
            probes = ('windows', 'windows_search') if platform == 'windows' else ('linux',)
            results[host] = {probe: _read_probe(work / f'{target["id"]}-{probe}.json', host) for probe in probes}
    return results, missing


def _number(value, *, count=False, maximum=None):
    if type(value) not in (int, float) or not (0 <= value < math.inf):
        return None
    if count and type(value) is not int:
        return None
    if maximum is not None and value > maximum:
        return None
    return value


def _data(raw, now):
    data = dict.fromkeys(FIELDS)
    if type(raw.get('pending')) is bool:
        data['pending'] = raw['pending']
    for field in ('updates', 'security'):
        data[field] = _number(raw.get(field), count=True)
    if data['updates'] is None or (data['security'] is not None and data['security'] > data['updates']):
        data['security'] = None
    if data['updates'] is not None:
        minimum = _number(raw.get('security_min'), count=True, maximum=data['updates'])
        if minimum is not None:
            unclassified = _number(raw.get('security_unclassified'), count=True, maximum=data['updates'] - minimum)
            if unclassified is not None:
                data.update(security_min=minimum, security_unclassified=unclassified)
    if count := _number(raw.get('apt_index_count'), count=True):
        data['apt_index_count'] = count
        if (oldest := _number(raw.get('apt_oldest_index_age_seconds'))) is not None:
            data['apt_oldest_index_age_seconds'] = oldest
    for field in ('registry_pending', 'wua_pending'):
        if field in raw:
            data[field] = raw[field] if type(raw[field]) is bool else None
    for field in ('uptime_seconds', 'cache_age_seconds', 'last_update'):
        value = _number(raw.get(field), maximum=now + TIMEOUT if field == 'last_update' else None)
        if value is not None:
            data[field] = value
    boot = raw.get('boot_id')
    if isinstance(boot, str) and BOOT.fullmatch(boot):
        data['boot_id'] = boot
    return data


def _thresholds(variables):
    limits = {}
    for key, default in THRESHOLDS.items():
        value = variables.get('update_report_' + key, default)
        if type(value) not in (str, int, float):
            raise ValueError
        value = float(value)
        if not 0 < value < math.inf or (key.startswith(('security_', 'updates_')) and not value.is_integer()):
            raise ValueError
        limits[key] = value
    for field in ('updates', 'security', 'reboot'):
        suffix = '_days' if field == 'reboot' else ''
        if limits[field + '_crit' + suffix] < limits[field + '_warn' + suffix]:
            raise ValueError
    return limits


def _row(host, service, state, message, data):
    return dict(host=host, service=service, name=NAMES[service], state=state, message=message, data=data.copy())


def _previous(previous, service):
    for row in previous:
        if row.get('service') == service and isinstance(row.get('data'), dict):
            return row['data']
    return {}


def _unavailable(host, service, message, previous, now):
    old = _previous(previous, service)
    data = _data(old, now)
    if old:
        since = _number(old.get('since'), maximum=now)
        source = old.get('since_source')
        if since is not None and source in SINCE_SOURCES:
            data.update(since=since, since_source=source)
        data.update(stale=True, measured_at=_number(old.get('measured_at'), maximum=now))
        message += ' Angezeigte Messdaten sind der letzte bekannte Stand (veraltet).'
    return _row(host, service, 'error', message, data)


def _status(raw, field):
    status = raw.get(field)
    return status if isinstance(status, str) and status in STATUSES else 'error'


def _level(value, warn, crit):
    if value >= crit:
        return 'crit'
    return 'warn' if value >= warn else 'ok'


def _windows_reboot_evidence(registry, wua, registry_issue, wua_issue):
    states = []
    evidence = {}
    for name, response, issue in (('registry', registry, registry_issue), ('wua', wua, wua_issue)):
        flag = response.get(f'{name}_pending')
        status = response.get(f'{name}_reboot_status', 'unknown')
        if issue or status == 'error':
            states.append('error')
        elif status == 'ok' and type(flag) is bool:
            states.append('ok')
        else:
            states.append('unknown')
        evidence[f'{name}_pending'] = flag if states[-1] == 'ok' else None
    flags = tuple(evidence.values())
    if True in flags:
        return dict(evidence, pending=True, reboot_status='ok')
    if flags == (False, False):
        return dict(evidence, pending=False, reboot_status='ok')
    return dict(evidence, pending=None, reboot_status='error' if 'error' in states else 'unknown')


def _reboot(host, platform, raw, data, limits, previous, now):
    status = _status(raw, 'reboot_status')
    if status == 'skip':
        return _row(host, 'reboot', 'skip', 'Neustartabfrage für dieses System deaktiviert.', data)
    if status == 'unknown':
        if platform == 'windows':
            message = 'Neustartbedarf unbekannt; Windows-Neustartmarker und WUA-Flag im SYSTEM-Kontext prüfen.'
        else:
            message = (
                'Kein unterstützter Neustartmarker nachweisbar; Kernel- und Bibliothekswechsel manuell prüfen '
                'oder einen unterstützten Neustartmarker bereitstellen.'
            )
        return _row(host, 'reboot', 'unknown', message, data)
    if status != 'ok' or data['pending'] is None:
        action = (
            'Windows-Neustartmarker und WUA-Flag im SYSTEM-Kontext prüfen.'
            if platform == 'windows'
            else 'Leserechte für die Linux-Neustartmarker prüfen.'
        )
        message = f'Neustartindikatoren konnten nicht vollständig gelesen werden; {action}'
        return _row(host, 'reboot', 'error', message, data)
    if data['pending'] is False:
        return _row(host, 'reboot', 'ok', 'Kein Neustartbedarf in den geprüften Indikatoren.', data)

    old = _previous(previous, 'reboot')
    since, source = now, 'first_observed'
    marker = _number(raw.get('marker_time'), maximum=now)
    if marker is not None and data['uptime_seconds'] is not None and now - marker <= data['uptime_seconds']:
        since, source = marker, 'marker'
    if data.get('boot_id') and old.get('boot_id') == data['boot_id'] and old.get('pending') is True:
        observed = _number(old.get('since'), maximum=now)
        old_source = old.get('since_source')
        if observed is not None and observed < since and old_source in SINCE_SOURCES:
            since, source = observed, old_source
    data.update(since=since, since_source=source)
    age = (now - since) / DAY
    state = _level(age, limits['reboot_warn_days'], limits['reboot_crit_days'])
    if source == 'marker':
        date = datetime.fromtimestamp(since, UTC).strftime('%d.%m.%Y %H:%M UTC')
        evidence = f'Marker vom {date}'
    else:
        evidence = f'erstmals vor {age:.1f} Tagen beobachtet'
    message = f'Neustartbedarf: {evidence}; freigegebenen Neustart einplanen.'
    return _row(host, 'reboot', state, message, data)


def _updates(host, platform, raw, data, limits):
    status = _status(raw, 'updates_status')
    if status == 'skip':
        return _row(host, 'updates', 'skip', 'Für diesen Paketmanager ist keine Updateabfrage eingerichtet.', data)
    states = [status]
    messages = []
    if status == 'ok' and data['updates'] is not None:
        source = 'APT-Listen' if platform == 'linux' else 'lokale WUA-Metadaten'
        messages.append(f'{data["updates"]} offene Updates ({source}).')
        states.append(_level(data['updates'], limits['updates_warn'], limits['updates_crit']))
        if data['security'] is None:
            if 'security_min' in data:
                minimum = data['security_min']
                messages.append(
                    f'Davon mindestens {minimum} Sicherheitsupdates; '
                    f'{data["security_unclassified"]} nicht klassifiziert.'
                )
                states.append(_level(minimum, limits['security_warn'], limits['security_crit']))
            else:
                messages.append('Sicherheitsanteil nicht bestimmbar; Updateklassifizierung prüfen.')
        else:
            messages.append(f'Davon {data["security"]} Sicherheitsupdates.')
            states.append(_level(data['security'], limits['security_warn'], limits['security_crit']))
    elif status == 'unknown':
        messages.append('Keine auswertbaren lokalen Updatelisten; Updatequellen und letzten Suchlauf prüfen.')
    else:
        states.append('error')
        messages.append('Updateabfrage fehlgeschlagen; Paketmanager bzw. WUA-Zugriff prüfen.')

    if platform == 'linux':
        cache = _status(raw, 'cache_status')
        age = data.get('cache_age_seconds')
        oldest = data.get('apt_oldest_index_age_seconds')
        threshold = limits['cache_warn_hours'] * HOUR
        if oldest is not None:
            elapsed = f'{oldest / DAY:.1f} Tagen' if oldest >= DAY else f'{oldest / HOUR:.1f} Stunden'
            messages.append(
                f'Älteste lokale APT-Paketliste seit {elapsed} unverändert '
                f'({data["apt_index_count"]} Indizes; lokaler Dateizeitstempel).'
            )
        if age is not None:
            messages.append(f'APT-Erfolgsstempel {age / HOUR:.1f} Stunden alt.')
            if age >= threshold:
                states.append('warn')
                messages.append('APT-Quellen und den letzten Aktualisierungslauf prüfen.')
        elif oldest is not None:
            messages.append('Letzte erfolgreiche APT-Aktualisierung ohne Erfolgsstempel nicht belegt.')
            if oldest >= threshold:
                states.append('warn')
                messages.append('APT-Quellen und den letzten Aktualisierungslauf prüfen.')
        else:
            states.append('unknown' if cache in ('ok', 'unknown') else 'error')
            messages.append('Alter der APT-Listen nicht bestimmbar; Listen und Berechtigungen prüfen.')
        if cache == 'error' and (age is not None or oldest is not None):
            states.append('error')
            messages.append('APT-Zeitstempel unplausibel oder nicht vollständig lesbar; Systemzeit und Listen prüfen.')
    elif (stamp := _number(raw.get('search_cache_time'), maximum=data['measured_at'])) is not None:
        age = data['measured_at'] - stamp
        data['cache_age_seconds'] = age
        messages.append(f'Letzte erfolgreiche automatische WUA-Suche vor {age / HOUR:.1f} Stunden.')
    elif status == 'ok':
        states.append('unknown')
        messages.append('Alter der WUA-Metadaten unbekannt; letzten Suchlauf prüfen.')

    for field, key, label in (
        ('history_status', 'last_update', 'Letzte erfolgreiche Updateinstallation'),
        ('uptime_status', 'uptime_seconds', 'Uptime'),
    ):
        status = _status(raw, field)
        if data[key] is None or status != 'ok':
            messages.append(f'{label} nicht ermittelbar; Historie bzw. Systemzugriff prüfen.')
            if status in ('ok', 'error'):
                states.append('error')

    state = max(states, key=STATES.index)
    if state in ('warn', 'crit') and data['updates']:
        messages.append('Offene Updates bewerten und ein Wartungsfenster planen.')
    return _row(host, 'updates', state, ' '.join(messages), data)


def _reason(probe, missing, *, windows_search=False):
    if probe is None:
        return missing
    if probe.get('unreachable'):
        return UNREACHABLE
    if probe.get('policy_error'):
        return WINDOWS_POLICY
    if probe.get('failed'):
        if windows_search:
            return 'WUA-Suche fehlgeschlagen; lokalen Windows-Token, Richtlinie und WUA prüfen.'
        return 'Hostabfrage fehlgeschlagen; Laufzeit, Berechtigungen und Richtlinie prüfen.'
    return None


def collect(project: Path, hosts: dict[str, dict], now: float, previous: dict) -> list[dict]:
    """Return one updates and one reboot row per preselected inventory host."""
    project = project.resolve()
    targets, limits, excluded = {}, {}, {}
    for host, variables in hosts.items():
        enabled = variables.get('update_report_enabled', True)
        if enabled is False or str(enabled).lower() in {'false', 'off', 'no', '0'}:
            excluded[host] = ('skip', 'Updatebericht für diesen Host deaktiviert.')
            continue
        platform = variables.get('_report_platform')
        if not HOST.fullmatch(host) or platform not in ('linux', 'windows'):
            excluded[host] = ('error', 'Ungültiges Inventarziel oder Plattform; Hostzuordnung prüfen.')
            continue
        try:
            limits[host] = _thresholds(variables)
        except (ValueError, OverflowError):
            excluded[host] = ('error', 'Ungültige update_report-Grenzwerte; Werte und Reihenfolge prüfen.')
            continue
        targets[host] = platform

    probes, missing = _query(project, targets) if targets else ({}, UNKNOWN_RESPONSE)
    rows = []
    for host in hosts:
        if host in excluded:
            state, message = excluded[host]
            rows.extend(_row(host, service, state, message, _data({}, now)) for service in NAMES)
            continue
        history = previous.get(host, [])
        platform = targets[host]
        result = probes.get(host, {})
        facts = result.get(platform)
        issue = _reason(facts, missing)
        search = result.get('windows_search') if platform == 'windows' else facts
        search_issue = _reason(search, missing, windows_search=platform == 'windows')
        if facts and (facts.get('unreachable') or facts.get('policy_error')):
            search_issue = issue
        raw = dict(facts['payload']) if issue is None else {}
        search_data = search['payload'] if search_issue is None else {}
        if platform == 'windows':
            raw.update(_windows_reboot_evidence(raw, search_data, issue, search_issue))
        if search_issue is None:
            for key in (
                'updates',
                'security',
                'security_min',
                'security_unclassified',
                'updates_status',
                'search_cache_time',
            ):
                if key in search_data:
                    raw[key] = search_data[key]
        data = _data(raw, now)
        data['measured_at'] = now
        if search_issue:
            rows.append(_unavailable(host, 'updates', search_issue, history, now))
        else:
            rows.append(_updates(host, platform, raw, data.copy(), limits[host]))
        if issue and not (platform == 'windows' and data['pending'] is True):
            rows.append(_unavailable(host, 'reboot', issue, history, now))
        else:
            rows.append(_reboot(host, platform, raw, data, limits[host], history, now))
    return rows
