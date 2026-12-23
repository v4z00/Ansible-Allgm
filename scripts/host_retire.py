#!/usr/bin/env python3
"""Vorschau, Stilllegung und Wiederaufnahme genau eines Inventoryhosts."""

import argparse
from contextlib import suppress
import hashlib
import hmac
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

import yaml

from controller_local_settings import effective_globals
from control_runtime import registry as command_registry
from host_retire_files import (
    assignment_details,
    execute_patch,
    file_plan,
    inventory,
    parse_document,
    restoration,
    snapshot,
)
from host_retire_state import (
    RetirementError,
    identity,
    json_bytes,
    locked,
    patch_objects,
    read_state,
    save_state,
    store_patch_objects,
    registry as retirement_registry,
    timestamp,
    valid_host,
)


MANUAL = (
    'Prüfe DNS, AD, VM/Container, Storage, Zertifikate, Schlüssel und Widerrufe gesondert.',
    'Prüfe freie Cron-/systemd-Jobs, externe Sammler, eigene Inventory-Quellen und Add-on-Zuordnungen.',
    'Prüfe GPO-/Signaturbelege, zusätzliche SSH-Truststores und geteilte Adressen gesondert.',
    'Lokale Agenten und Skripte auf dem Ziel bei Bedarf gesondert deinstallieren.',
)
CHECKMK_HOST_KEYS = (
    'ansible_host',
    'checkmk_hostname',
    'checkmk_target_folder',
    'checkmk_default_folder',
    'checkmk_alias',
    'checkmk_exclude',
    'group_names',
)
CHECKMK_RUNTIME_KEYS = (
    'checkmk_server_url',
    'checkmk_site',
    'checkmk_api_user',
    'checkmk_api_password',
    'features',
    'tls_validate_certs',
    'tls_validate_certs_default',
)
CHECKMK_DONE = {'removed', 'absent', 'skip'}
FAILURES = {'manual', 'error'}
COMPONENTS = {
    'inventory': 'Inventar, Gruppen und Backup-/Zertifikatsgruppen',
    'host_vars': 'Hostvariablen, Backupteilnahme, Skript- und Zertifikatszuordnungen',
    'config': 'Host-Overrides der Inventory-Erzeugung',
    'local': 'Private Controller-Zuordnungen und Backuppläne',
    'jobs': 'Controller-Jobsammlung, Zielmuster und Hostzuordnungen',
    'settings': 'Inventarweite Backup-, Job- und Zertifikatseinstellungen',
    'docker': 'Lokale Docker-Netzdefinitionen',
    'health': 'Checkmk-Scope der Controller-Gesundheitsberichte',
    'SSH': 'Eindeutige Controller-known_hosts-Einträge',
}


def memberships(tree):
    names = {name for item in tree.values() if isinstance(item, dict) for name in item.get('hosts', [])}
    complete = tree.get('_meta', {}).get('hostvars', {})
    return {name: complete.get(name, {}) for name in names}


def groups_for(tree, host):
    included = {name for name, group in tree.items() if isinstance(group, dict) and host in group.get('hosts', [])}
    while True:
        parents = {
            name
            for name, group in tree.items()
            if isinstance(group, dict) and included.intersection(group.get('children', []))
        }
        if parents <= included:
            return included
        included.update(parents)


def source_dependency(roots, host):
    path = 'inventory_config.yml'
    raw, _ = snapshot(roots, 'project', path)
    if raw is None:
        return False
    data = parse_document(raw, Path(path))
    return host in (data.get('hyperv_sources') or {}) or data.get('hyperv_mapping_host') == host


def live_checkmk(variables, saved, global_values):
    if saved is None:
        return global_values | variables
    ambient = variables if variables is not None else global_values
    current = {key: ambient[key] for key in CHECKMK_RUNTIME_KEYS if key in ambient}
    # An unavailable private value must not silently change the intended site.
    # Non-secret control settings remain available if originally host-specific.
    return saved | current


def checkmk_plan(project, host, variables, previous):
    if previous.get('result', {}).get('status') in CHECKMK_DONE:
        return previous['result']
    if previous.get('retry') and previous.get('ready'):
        return previous['ready'] | {
            'retry': previous['retry'],
            'message': 'Setze die bereits begonnene, belegte Checkmk-Löschung fort.',
        }
    try:
        import retire_checkmk
    except ImportError:
        return {'status': 'error', 'message': 'Installiere den fehlenden Checkmk-Adapter und wiederhole den Schritt.'}
    try:
        result = retire_checkmk.plan(project, host, variables)
    except (OSError, ValueError, TypeError):
        return {'status': 'error', 'message': 'Prüfe Checkmk-Endpunkt und private Steuerwerte; wiederhole den Schritt.'}
    if previous.get('identity') and result.get('identity') and result['identity'] != previous['identity']:
        return {'status': 'manual', 'message': 'Prüfe den inzwischen geänderten Checkmk-Host manuell.'}
    if result['status'] == 'skip' and previous.get('result', {}).get('status') in FAILURES:
        return {'status': 'error', 'message': 'Stelle die ursprünglich benötigte private Checkmk-Konfiguration bereit.'}
    return result


def checkmk_duplicate(host, variables, hosts):
    name = variables.get('checkmk_hostname', host)
    if not isinstance(name, str):
        return False
    return any(
        other != host and isinstance(value, str) and value.strip().casefold() == name.strip().casefold()
        for other, values in hosts.items()
        for value in (values.get('checkmk_hostname', other),)
    )


def checkmk_in_scope(variables):
    features = variables.get('features', {})
    flag = features.get('checkmk') if isinstance(features, dict) else None
    excluded = variables.get('checkmk_exclude', False)
    if str(flag).casefold() in {'false', 'no', 'off', '0'} or str(excluded).casefold() in {'true', 'yes', 'on', '1'}:
        return False
    return flag is not None or any(variables.get(key) for key in CHECKMK_RUNTIME_KEYS[:4])


def checkmk_apply(project, plan, variables):
    task = plan['checkmk']
    if task['status'] not in {'ready', 'absent', 'skip'}:
        return task
    if plan['mode'] == 'retry' and task['status'] in {'absent', 'skip'}:
        # Already completed steps are not reopened by later local retries.
        return task
    try:
        import retire_checkmk

        return retire_checkmk.apply(project, plan['host'], variables, task)
    except (ImportError, OSError, ValueError, TypeError):
        return {'status': 'error', 'message': 'Prüfe Checkmk-Zugriff und Status; wiederhole den Schritt.'}


def key_of(edit):
    return edit['scope'], edit['path']


def schedule_commands(literal_hosts):
    commands, aliases = command_registry()
    return commands, aliases, literal_hosts


def configuration(project):
    values, _ = effective_globals(project)
    return values


def notification_settings(project, values):
    sys.path.insert(0, str(project / 'artifacts/script-library/lib/python'))
    try:
        from notify_config import resolve

        config = resolve(values, ['update_notice'], preview=True)
        channels = set(config['notification_routes']['update_notice']) & {'ntfy', 'mail'}
        if channels:
            config = resolve(values, ['update_notice'])
        return sorted(channels), config, None
    except (ImportError, OSError, ValueError, TypeError):
        return [], None, 'Benachrichtigung: Prüfe die private ntfy-/Mail-Konfiguration.'


def notify(plan, config, failed, updated, checkmk_status):
    channels = plan['notification']
    if not channels:
        return
    from notify_channels import Message, SENDERS

    host, mode = plan['host'], plan['mode']
    title = {'retire': 'Stilllegung', 'retry': 'Fortsetzung', 'restore': 'Wiederaufnahme'}[mode]
    outcome = 'Teilfehler. Prüfe das geschützte Journal am Controller.' if failed else 'Änderungen übernommen.'
    lines = [outcome, f'Lokale Zuordnungen übernommen: {updated} von {len(plan["edits"])}.']
    if checkmk_status:
        status = {
            'removed': 'entfernt',
            'absent': 'bereits abwesend',
            'skip': 'übersprungen',
            'manual': 'manuell prüfen',
            'error': 'Teilfehler',
        }
        lines.append('Checkmk: ' + status.get(checkmk_status, 'prüfen') + '.')
    if plan['schedules'] or plan['schedule_limits']:
        lines.append(f'Zeitpläne: {len(plan["schedules"])} gesperrt, {len(plan["schedule_limits"])} eingegrenzt.')
    if failed:
        flag = '--restore' if mode == 'restore' else '--retry'
        lines.append(f'Neue Vorschau: bin/control host-retire --host {host} {flag}')
    lines.append('Manuell: Prüfe DNS, AD, externe Zuordnungen sowie Agenten und Skripte am ausgeschiedenen Host.')
    message = Message(
        f'{title}: {host}',
        '\n'.join(lines),
        source=socket.gethostname(),
        severity='critical' if failed else 'info',
    )
    for channel in channels:
        try:
            sender = SENDERS[channel](config['notification_channels'][channel], config['tls_validate_certs'])
            sent = sender.send(message)
            status = 'done' if sent.ok else 'error'
        except (OSError, ValueError, TypeError):
            status = 'error'
        yield channel, status


def control_identity(variables):
    saved = {key: variables[key] for key in CHECKMK_HOST_KEYS + CHECKMK_RUNTIME_KEYS if key in variables}
    saved.pop('checkmk_api_user', None)
    saved.pop('checkmk_api_password', None)
    url = saved.get('checkmk_server_url')
    if isinstance(url, str) and ('@' in url or '?' in url or '#' in url):
        saved.pop('checkmk_server_url')
    if isinstance(saved.get('features'), dict):
        saved['features'] = {key: value for key, value in saved['features'].items() if key == 'checkmk'}
    if isinstance(saved.get('tls_validate_certs'), dict):
        saved['tls_validate_certs'] = {
            key: value
            for key, value in saved['tls_validate_certs'].items()
            if key in {'checkmk_managed_host', 'checkmk_agent_activation'}
        }
    return saved


def make_plan(roots, host, mode, old, state):
    project = roots['project']
    if state is not None and state['host'] != host:
        raise RetirementError('Dieser Name kollidiert mit einer registrierten Schreibweise; prüfe den exakten Namen.')
    if mode == 'retire' and state and state['phase'] != 'restored':
        raise RetirementError('Stilllegung ist registriert. Prüfe --retry oder --restore.')
    delivery_retry = bool(
        mode == 'restore' and state and state['phase'] == 'restored' and state.get('notifications_pending')
    )
    if mode != 'retire' and (not state or state['phase'] == 'restored' and not delivery_retry):
        raise RetirementError('Keine aktive Stilllegung für diesen exakten Namen gefunden.')
    if mode == 'retry' and state['phase'] == 'restoring':
        raise RetirementError('Wiederaufnahme ist begonnen. Prüfe --restore.')
    plan = {
        'host': host,
        'mode': mode,
        'edits': [],
        'errors': [],
        'notices': [],
        'schedules': [],
        'schedule_limits': {},
        'schedule_targets': {},
        'identities': [],
        'journal': hashlib.sha256(old or b'').hexdigest(),
        'details': [],
        'delivery_retry': delivery_retry,
    }
    if mode == 'restore':
        plan['details'] = state.get('details', [])
        if delivery_retry:
            plan['notices'].append('Controller-Konfiguration bereits wieder aufgenommen; nur Zustellung wiederholen.')
            return plan, {}
        current_hosts = memberships(inventory(project))
        current_vars = current_hosts.get(host)
        current_source = identity(current_vars or {})
        if (
            any(name != host and name.casefold() == host.casefold() for name in current_hosts)
            or (
                current_vars is not None
                and current_vars.get('ansible_host') != state.get('host_identity', {}).get('ansible_host')
            )
            or (current_source and current_source not in state['identities'])
        ):
            raise RetirementError('Inventoryname wurde inzwischen neu zugeordnet; kläre den Wiederaufnahmekonflikt.')
        for edit in state['patches']:
            try:
                current = snapshot(roots, *key_of(edit))
                desired = restoration(edit, current)
                if current != desired:
                    plan['edits'].append(edit | {'current': digest_snapshot(current)})
            except (ImportError, OSError, ValueError):
                plan['errors'].append(f'{edit["path"]}: Geänderte Datei zuerst manuell abgleichen.')
        plan['schedules'] = state['schedules']
        plan['schedule_limits'] = state.get('schedule_limits', {})
        plan['schedule_targets'] = state.get('schedule_targets', {})
        plan['notices'] += [
            'Zeitpläne bleiben deaktiviert. Beantrage für Neustartjobs eine neue Freigabe mit Zielen und Zeitpunkt.',
            'Checkmk wird nicht automatisch neu angelegt. Prüfe die vorhandene Aufnahmefunktion.',
            'Der Rotationsschutz alter Sicherungen bleibt erhalten.',
        ]
        return plan, {}

    tree = inventory(project)
    all_hosts = memberships(tree)
    live = all_hosts.get(host)
    if mode == 'retire' and live is None:
        raise RetirementError('Exakter Inventoryname fehlt. Prüfe die Schreibweise und die aktive Inventoryquelle.')
    if any(name != host and name.casefold() == host.casefold() for name in all_hosts):
        raise RetirementError('Mehrdeutige Inventorynamen. Kläre zuerst die Namenskollision.')
    group_names = sorted(groups_for(tree, host))
    plan['groups'] = group_names
    variables = (live or {}) | {'group_names': group_names}
    previous_vars = state.get('host_identity', {}) if mode == 'retry' else None
    if previous_vars is not None:
        # Do not adopt a new host which appeared under the retired name.
        for key in ('ansible_host', 'checkmk_hostname', 'checkmk_alias'):
            if live is not None and key in live and key in previous_vars and live[key] != previous_vars[key]:
                raise RetirementError('Inventarname ist inzwischen anders zugeordnet; kläre den Namenskonflikt.')
        variables = previous_vars | variables
    expected_source = identity(live or {})
    try:
        dependency = source_dependency(roots, host)
    except (OSError, ValueError, yaml.YAMLError):
        dependency = True
    if dependency:
        plan['errors'].append(
            'Inventoryquelle: Hyper-V-Quell-/Mappinghost oder unlesbare Quelle; löse die Abhängigkeit.'
        )
    registered = {entry['host'] for entry in retirement_registry(project)}
    literal_hosts = (all_hosts.keys() | registered) - tree.keys()
    result = file_plan(
        roots,
        host,
        variables,
        all_hosts,
        group_names,
        schedule_commands(literal_hosts),
        inventory_allowed=not dependency,
    )
    plan['edits'], actions, plan['identities'], plan['notices'], errors = result
    details, source_notices = assignment_details(roots, host, group_names, variables)
    plan['details'] = details
    plan['notices'].extend(source_notices)
    plan['schedules'] = sorted(name for name, action in actions.items() if 'invocation' not in action)
    plan['schedule_limits'] = {name: action for name, action in sorted(actions.items()) if 'invocation' in action}
    plan['schedule_targets'] = {name: actions[name]['targets'] for name in plan['schedules']}
    for action in plan['schedule_limits'].values():
        action['targets'] = sorted(set(action['targets']) - registered)
    plan['errors'].extend(errors)
    if (
        expected_source
        and expected_source not in plan['identities']
        and (mode != 'retry' or expected_source not in state['identities'])
    ):
        plan['errors'].append(
            'Dynamische Quellidentität nicht anhand des erzeugten Inventory belegbar; prüfe die Quelle.'
        )
        plan['edits'] = [edit for edit in plan['edits'] if edit['reason'] not in {'inventory', 'host_vars', 'config'}]
    if mode == 'retry':
        actual = plan['identities']
        if any(item not in state['identities'] for item in actual):
            raise RetirementError('Dynamische Quellidentität hat sich geändert; kläre den Namenskonflikt.')
        plan['identities'] = state['identities']
        plan['schedules'] = sorted(set(plan['schedules']) | set(state['schedules']))
        plan['schedule_limits'] = state.get('schedule_limits', {}) | plan['schedule_limits']
        plan['schedule_targets'] = state.get('schedule_targets', {}) | plan['schedule_targets']
        plan['groups'] = sorted(set(group_names) | set(state.get('groups', [])))
        if live is None:
            plan['details'] = state.get('details', details)
        # Keep the original reviewed snapshot across interruption. If a
        # collaborator edited this path, don't accept new ownership by retry.
        pending = {key_of(edit): edit for edit in state['patches'] if edit.get('status') != 'done'}
        fresh = []
        for edit in plan['edits']:
            if key_of(edit) in pending:
                continue
            if edit['reason'] in {'inventory', 'host_vars'} and not expected_source:
                plan['errors'].append(f'{edit["path"]}: Neu aufgetauchte Zuordnung; Eigentümer manuell prüfen.')
            else:
                fresh.append(edit)
        plan['edits'] = fresh + list(pending.values())
    global_values = configuration(project)
    if mode == 'retry':
        days = state['archives'][-1]['days']
    else:
        default_days = (live or {}).get('host_retire_backup_retention_days', 365)
        days = global_values.get('host_retire_backup_retention_days', default_days)
    if type(days) is not int or not 0 <= days <= 100000:
        raise RetirementError('host_retire_backup_retention_days muss eine Ganzzahl von 0 bis 100000 sein.')
    plan['days'] = days
    if mode == 'retry' and live is None:
        with suppress(OSError, ValueError, subprocess.SubprocessError):
            global_values.update(inventory(project, '--host', 'localhost'))
    local_vars = live_checkmk(variables if live is not None else None, previous_vars, global_values)
    plan['host_identity'] = control_identity(local_vars)
    previous_checkmk = state.get('checkmk', {}) if mode == 'retry' else {}
    if checkmk_in_scope(local_vars) and checkmk_duplicate(host, local_vars, all_hosts):
        plan['checkmk'] = {'status': 'manual', 'message': 'Kläre den doppelt zugeordneten Checkmk-Namen manuell.'}
    elif previous_vars and any(
        key in previous_vars and previous_vars[key] != local_vars.get(key)
        for key in ('checkmk_server_url', 'checkmk_site')
    ):
        plan['checkmk'] = {'status': 'manual', 'message': 'Prüfe den inzwischen geänderten Checkmk-Endpunkt.'}
    else:
        plan['checkmk'] = checkmk_plan(project, host, local_vars, previous_checkmk)
    return plan, local_vars


def digest_snapshot(current):
    data, attrs = current
    return [hashlib.sha256(data).hexdigest() if data is not None else None, attrs]


def preview(plan):
    host, mode = plan['host'], plan['mode']
    print(f'Vorschau: {host} – ' + {'retire': 'Stilllegung', 'retry': 'Fortsetzung', 'restore': 'Wiederaufnahme'}[mode])
    for edit in plan['edits']:
        print(f'  {edit["scope"]}/{edit["path"]}: {COMPONENTS[edit["reason"]]}')
    for line in plan['details']:
        print('  ' + line)
    if mode != 'restore':
        for source in plan['identities']:
            print('  Dynamisches Inventory dauerhaft sperren: ' + ' / '.join(map(str, source)))
        days = plan['days']
        term = f'{days} Tage ab Stilllegung' if days else 'unbefristet'
        print(f'  Host-Backuparchive vor Rotation schützen ({term}); danach separate Freigabe.')
        print(
            f'  Sicherungsnamensräume: Confbackups/autobackup/{host}, '
            f'Confbackups/openwrt/autobackup/{host}, Cert/autobackup/{host}.'
        )
        print('  Jobsammlung und neue Jobberichte ausschließen; Laufhistorie erhalten.')
        print(f'  Checkmk: {plan["checkmk"]["message"]}')
    for name in plan['schedules']:
        affected = ', '.join(plan['schedule_targets'].get(name, [])) or 'Standard-/komplexe Auswahl'
        print(f'  Zeitplan {name}: {affected} gesperrt; „schedules“ kann den verwalteten Cron-Eintrag entfernen.')
    for name, action in plan['schedule_limits'].items():
        if name not in plan['schedules']:
            if mode == 'restore':
                print(f'  Zeitplan {name}: hebt diese sichere Eingrenzung nach geprüfter Wiederaufnahme auf.')
            else:
                targets = ', '.join(action['targets']) or 'keinen Host'
                print(f'  Zeitplan {name}: geprüfter Cron-Aufruf nur noch für {targets}.')
    for message in plan['errors'] + plan['notices'] + list(MANUAL):
        print('  ' + message)
    found = {edit['reason'] for edit in plan['edits']}
    for key in sorted(COMPONENTS.keys() - found):
        print(f'  {COMPONENTS[key]}: keine geplante Änderung; überspringen.')
    proof = hashlib.sha256(json_bytes(plan)).hexdigest()
    print(f'PLAN_SHA256: {proof}', flush=True)
    return proof


def record(state, step, status, message=None):
    event = {'at': timestamp(), 'step': step, 'status': status}
    if message:
        event['message'] = message
    state['events'].append(event)


def apply(roots, plan, old, state, variables, notification):
    host, mode = plan['host'], plan['mode']
    project = roots['project']
    state = state or {'host': host, 'schema': 1, 'events': [], 'archives': []}
    if not plan['delivery_retry']:
        state['phase'] = 'restoring' if mode == 'restore' else 'retiring'
    if mode == 'retire':
        state['archives'].append({'at': timestamp(), 'days': plan['days']})
        state.update(
            patches=[],
            identities=plan['identities'],
            checkmk={},
            host_identity=plan['host_identity'],
            details=plan['details'],
        )
    state['schedules'] = sorted(set(state.get('schedules', [])) | set(plan['schedules']))
    state['schedule_limits'] = state.get('schedule_limits', {}) | plan['schedule_limits']
    state['schedule_targets'] = state.get('schedule_targets', {}) | plan['schedule_targets']
    if mode != 'restore':
        state['groups'] = plan['groups']
    steps = {key_of(edit): edit for edit in state['patches']}
    if mode != 'restore':
        steps.update((key_of(edit), edit | {'status': 'pending'}) for edit in plan['edits'])
        state['patches'] = list(steps.values())
        if plan['checkmk'].get('identity'):
            state['checkmk']['identity'] = plan['checkmk']['identity']
            if not state['checkmk'].get('ready'):
                state['checkmk']['ready'] = {key: plan['checkmk'][key] for key in ('status', 'identity', 'message')}

    def persist(previous):
        return save_state(project, host, previous, store_patch_objects(project, state))

    record(state, mode, 'started')
    old = persist(old)
    failed = bool(plan['errors'])
    checkmk_status = None
    updated = 0
    for message in plan['errors']:
        record(state, 'plan', 'error', message)
    if mode != 'restore':
        result = checkmk_apply(project, plan, variables)
        checkmk_status = result['status']
        if result.get('retry'):
            state['checkmk']['retry'] = result['retry']
        elif result['status'] in CHECKMK_DONE:
            state['checkmk'].pop('retry', None)
        state['checkmk']['result'] = result
        failed |= result['status'] in FAILURES
        record(state, 'Checkmk', result['status'], result['message'])
        old = persist(old)
        print(f'Checkmk: {result["message"]}', flush=True)
    for edit in plan['edits']:
        try:
            if mode == 'restore' and digest_snapshot(snapshot(roots, *key_of(edit))) != edit['current']:
                raise RetirementError('Dateiänderung seit der Vorschau.')
            execute_patch(roots, edit, restore=mode == 'restore')
            status, message = 'done', 'Übernommen.'
            updated += 1
        except (ImportError, OSError, ValueError):
            failed = True
            status, message = 'error', 'Änderung nicht übernommen. Prüfe Datei, Rechte und Überschneidungen.'
        if mode != 'restore':
            steps[key_of(edit)]['status'] = status
        record(state, '/'.join(key_of(edit)), status, message)
        old = persist(old)
        print(f'{edit["path"]}: {message}', flush=True)
    try:
        visible = host in memberships(inventory(project))
        verified = visible == (mode == 'restore')
    except (OSError, ValueError, subprocess.SubprocessError):
        verified = False
    if not verified:
        failed = True
        goal = 'wieder vorhanden' if mode == 'restore' else 'ausgetragen'
        message = f'Host nicht nachweislich {goal} im wirksamen Inventory. Prüfe alle aktiven Quellen.'
        record(state, 'Inventoryprüfung', 'error', message)
        print(message, flush=True)
    if not failed and not plan['delivery_retry']:
        state['phase'] = 'restored' if mode == 'restore' else 'retired'
        if mode == 'restore':
            state['resumed_at'] = timestamp()
    record(state, mode, 'error' if failed else 'done')
    if not plan.get('notification_error'):
        state['notifications_pending'] = plan['notification'].copy()
    old = persist(old)
    for channel, status in notify(plan, notification, failed, updated, checkmk_status):
        record(state, f'Benachrichtigung/{channel}', status)
        if status == 'error':
            print(f'Benachrichtigung {channel}: Zustellung fehlgeschlagen. Prüfe den Kanal.')
            failed = True
        else:
            state['notifications_pending'].remove(channel)
            print(f'Benachrichtigung {channel}: zugestellt.')
        old = persist(old)
    if failed:
        action = '--restore' if mode == 'restore' else '--retry'
        print(f'Teilfehler: Prüfe die Hinweise und erstelle eine neue Vorschau mit --host {host} {action}.')
    else:
        print(f'{host}: {"Controller-Konfiguration wieder aufgenommen" if mode == "restore" else "stillgelegt"}.')
    return int(failed)


class SingleHost(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error('--host genau einmal angeben.')
        setattr(namespace, self.dest, values)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--host', required=True, action=SingleHost, help='Genau ein exakter Inventoryname')
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--retry', action='store_const', dest='mode', const='retry')
    modes.add_argument('--restore', action='store_const', dest='mode', const='restore')
    parser.set_defaults(mode='retire')
    parser.add_argument('--apply', nargs='?', const='', metavar='PLAN_SHA256')
    args = parser.parse_args(argv)
    if not valid_host(args.host):
        parser.error('Erwartet wird ein exakter Inventoryname; keine Muster oder Gruppen.')
    if args.apply not in (None, '') and not re.fullmatch(r'[0-9a-f]{64}', args.apply):
        parser.error('Verwende den PLAN_SHA256 aus der Vorschau.')
    project = Path(os.environ.get('CONTROL_PROJECT_ROOT', Path(__file__).resolve().parents[1])).resolve()
    roots = {'project': project, 'home': Path.home()}
    try:
        with locked(project, shared=args.apply is None):
            old, state = read_state(project, args.host)
            state = patch_objects(project, state)
            plan, variables = make_plan(roots, args.host, args.mode, old, state)
            channels, notification, error = notification_settings(project, configuration(project))
            if plan['delivery_retry'] and not error:
                channels = sorted(set(channels) & set(state['notifications_pending']))
            plan['notification'] = channels
            plan['notification_error'] = bool(error)
            if error:
                plan['errors'].append(error)
            elif not channels:
                plan['notices'].append(
                    'Benachrichtigung: ntfy/Mail für update_notice nicht konfiguriert; überspringen.'
                )
            else:
                plan['notices'].append('Ergebnis nach Anwendung senden: ' + ', '.join(channels) + '.')
            proof = preview(plan)
            if args.apply is None:
                return int(bool(plan['errors']) or plan.get('checkmk', {}).get('status') in FAILURES)
            if args.apply == '':
                if not sys.stdin.isatty() or input(f'Tippe {args.host} zur Bestätigung: ').strip() != args.host:
                    raise RetirementError('Nicht angewendet. Bestätige im Terminal oder nutze --apply PLAN_SHA256.')
            elif not hmac.compare_digest(args.apply, proof):
                raise RetirementError('Vorschau geändert. Prüfe den neuen Plan vor dem Anwenden.')
            return apply(roots, plan, old, state, variables, notification)
    except RetirementError as error:
        print(f'{error}', file=sys.stderr)
    except (OSError, ValueError, subprocess.SubprocessError, EOFError):
        print('Prüfe das Inventory und die geschützte Stilllegungsablage auf Teilschritte.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
