"""Discover and prepare controller-only host retirement edits."""

import base64
from configparser import Error as IniError, RawConfigParser
from copy import deepcopy
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import yaml

from controller_local_settings import _loader
from host_retire_state import (
    RetirementError,
    directory,
    identity,
    inventory_scope_override,
    invocation_digest,
    narrowable_schedule,
    read_at,
    replace_at,
    restart_schedule,
    schedule_target,
    target_may_include,
)


YAML_SUFFIXES = {'.yml', '.yaml', '.json'}
HEALTH_SCOPE = '.local/health-checkmk/config.json'
PUBLIC_LABEL = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.:@-]{0,127}')
MAPS = {
    'script_jobs_source_overrides',
    'script_jobs_liveness_jobs',
}
HOST_LISTS = {'fail2ban_proxmox_backup_hosts'}
PATTERNS = {'script_jobs_targets', 'script_jobs_failure_targets'}
JOB_LABELS = {'script_jobs_report_labels'}
NO_TARGET = 'all:!all'


def inventory_sources(project):
    parser = RawConfigParser()
    config = Path(os.environ.get('ANSIBLE_CONFIG', project / 'ansible.cfg')).absolute()
    if config != project / 'ansible.cfg':
        raise RetirementError('Prüfe die Inventoryquelle; externe Ansible-Konfiguration wird nicht bearbeitet.')
    try:
        with directory(project, ()) as fd:
            data, _ = read_at(fd, 'ansible.cfg')
        if data is not None:
            parser.read_string(data.decode())
        configured = os.environ.get('ANSIBLE_INVENTORY') or parser.get('defaults', 'inventory', fallback='')
    except (IniError, UnicodeError):
        raise RetirementError('Prüfe die lokale Inventory-Einstellung in ansible.cfg.') from None
    sources = []
    for location in configured.split(','):
        path = project / location.strip()
        if not path.is_relative_to(project) or path.resolve() != path or path == project:
            raise RetirementError('Nur eindeutige YAML-Inventoryquellen unter dem Controller-Projekt verwenden.')
        relative = path.relative_to(project)
        if relative not in (Path('inventory'), Path('inventory.yml'), Path('inventory.yaml')) and (
            relative.parent != Path('inventory') or relative.suffix not in YAML_SUFFIXES
        ):
            raise RetirementError('Inventoryquelle nicht zentral verwaltet; kläre ihre Hostzuordnung manuell.')
        sources.append(relative.as_posix())
    return list(dict.fromkeys(sources))


def inventory(project, *options):
    sources = inventory_sources(project)
    source_args = [arg for relative in sources for arg in ('-i', str(project / relative))]
    with tempfile.TemporaryDirectory(prefix='host-retire-inventory-') as scratch:
        env = os.environ | {
            'ANSIBLE_HOME': scratch,
            'ANSIBLE_LOCAL_TEMP': scratch,
            'ANSIBLE_LOG_PATH': '/dev/null',
            'ANSIBLE_NOCOLOR': '1',
            'ANSIBLE_INVENTORY_CACHE': 'False',
            'ANSIBLE_CACHE_PLUGIN': 'memory',
            'ANSIBLE_INVENTORY_ANY_UNPARSED_IS_FAILED': 'True',
            'ANSIBLE_INVENTORY_ENABLED': 'yaml',
            'SCRIPT_JOBS_CALLBACK': '0',
        }
        result = subprocess.run(  # noqa: S603
            ['ansible-inventory', '--playbook-dir', str(project), *source_args, *(options or ('--list',))],  # noqa: S607
            cwd=project,
            env=env,
            capture_output=True,
            check=True,
            timeout=60,
        )
    return json.loads(result.stdout)


def unique_json(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise RetirementError('Doppelter JSON-Schlüssel.')
    return result


class Vault(str):
    """Keep inline encrypted values encrypted while editing adjacent keys."""


def parse_document(raw, path):
    if path.suffix == '.json':
        return json.loads(raw, object_pairs_hook=unique_json)
    loader = _loader()
    loader.add_constructor('!vault', lambda parser, node: Vault(parser.construct_scalar(node)))
    if raw.lstrip().startswith(b'$ANSIBLE_VAULT;'):
        raise RetirementError('Vollständig verschlüsselte Datei auf Hostzuordnungen prüfen.')
    return yaml.load(raw, Loader=loader)  # noqa: S506 - strict SafeLoader subclass


def emit_document(data, path, *, original, raw):
    if path.suffix == '.json':
        return (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode()

    class Dumper(yaml.SafeDumper):
        pass

    Dumper.add_representer(Vault, lambda emitter, value: emitter.represent_scalar('!vault', str(value), style='|'))
    text = raw.decode('utf-8')
    edits = []

    def last_content(node):
        if isinstance(node, yaml.MappingNode) and node.value and not node.flow_style:
            return last_content(node.value[-1][1])
        if isinstance(node, yaml.SequenceNode) and node.value and not node.flow_style:
            return last_content(node.value[-1])
        end = node.end_mark.index
        if isinstance(node, yaml.ScalarNode) and node.style in ('|', '>') and text[end - 1 : end] == '\n':
            return end - 1
        return end

    def line_after(start):
        end = text.find('\n', start)
        return len(text) if end < 0 else end + 1

    def walk(node, previous, current):
        if previous == current:
            return
        start, end = node.start_mark.index, last_content(node)
        if (
            isinstance(node, yaml.MappingNode)
            and not node.flow_style
            and current
            and isinstance(current, dict)
            and current.keys() <= previous.keys()
        ):
            for key, child in node.value:
                if key.value not in current:
                    first = key.start_mark.index - key.start_mark.column
                    edits.append((first, line_after(last_content(child)), ''))
                else:
                    walk(child, previous[key.value], current[key.value])
            return
        block = not getattr(node, 'flow_style', True) and node.start_mark.line != node.end_mark.line
        changed = (
            yaml.dump(
                current,
                Dumper=Dumper,
                sort_keys=False,
                default_flow_style=not block,
                allow_unicode=True,
                width=1000000,
            )
            .removesuffix('...\n')
            .rstrip('\n')
        )
        changed = changed.replace('\n', '\n' + ' ' * node.start_mark.column)
        edits.append((start, end, changed))

    walk(yaml.compose(text, Loader=_loader()), original, data)
    for start, end, replacement in sorted(edits, reverse=True):
        text = text[:start] + replacement + text[end:]
    encoded = text.encode()
    if parse_document(encoded, path) != data:
        raise RetirementError('YAML-Änderung kann die unveränderten Inhalte nicht sicher erhalten.')
    return encoded


def snapshot(roots, scope, relative):
    path = Path(relative)
    if not path.parts or path.is_absolute() or '..' in path.parts:
        raise RetirementError('Ungültiger relativer Pfad.')
    try:
        with directory(roots[scope], path.parts[:-1]) as fd:
            return read_at(fd, path.name)
    except FileNotFoundError:
        return None, None


def pack(snapshot_value):
    data, attrs = snapshot_value
    return [None, None] if data is None else [base64.b64encode(data).decode('ascii'), list(attrs)]


def unpack(value):
    data, attrs = value
    return (None, None) if data is None else (base64.b64decode(data, validate=True), tuple(attrs))


def changes_between(base, new):
    return [
        (start, end, new[first:last])
        for action, start, end, first, last in SequenceMatcher(None, base, new, autojunk=False).get_opcodes()
        if action != 'equal'
    ]


def merge_restore(before, after, current):
    """Reverse disjoint line edits without overwriting later controller changes."""
    if current == after:
        return before
    if current == before:
        return current
    if any(item[0] is None for item in (before, after, current)) or after[1] != current[1]:
        raise RetirementError('Datei oder Dateirechte inzwischen geändert; Restore manuell abgleichen.')
    # Avoid quadratic merges over large unrelated documents.
    if max(len(item[0]) for item in (before, after, current)) > 1024 * 1024:
        raise RetirementError('Geänderte Datei ist für automatischen Abgleich zu groß.')
    base = after[0].splitlines(keepends=True)
    wanted = changes_between(base, before[0].splitlines(keepends=True))
    intervening = changes_between(base, current[0].splitlines(keepends=True))
    combined = intervening.copy()
    for edit in wanted:
        if edit in intervening:
            continue
        start, end, _ = edit
        for left, right, _ in intervening:
            if (
                max(start, left) < min(end, right)
                or start == end
                and left <= start <= right
                or left == right
                and start <= left <= end
            ):
                raise RetirementError('Überlappende Änderungen; Restore manuell abgleichen.')
        combined.append(edit)
    for start, end, replacement in sorted(combined, reverse=True):
        base[start:end] = replacement
    return b''.join(base), current[1]


def restoration(edit, current):
    before, after = unpack(edit['before']), unpack(edit['after'])
    if edit['path'] != HEALTH_SCOPE or current in (before, after):
        return merge_restore(before, after, current)
    if current[0] is None or current[1] != after[1]:
        raise RetirementError('Health-Checkmk-Scope inzwischen deaktiviert oder Rechte geändert; bitte abgleichen.')
    from health_checkmk import normalize_config

    original, retired, live = (
        normalize_config(json.loads(item[0], object_pairs_hook=unique_json)) for item in (before, after, current)
    )
    for host in original['hosts'].keys() - retired['hosts'].keys():
        value = original['hosts'][host]
        if host in live['hosts'] and live['hosts'][host] != value:
            raise RetirementError('Health-Checkmk-Hostname ist bereits anders vergeben; bitte abgleichen.')
        live['hosts'][host] = value
    normalize_config(live)
    return (json.dumps(live, ensure_ascii=False, indent=2) + '\n').encode(), current[1]


def execute_patch(roots, edit, restore=False):
    scope, relative = edit['scope'], edit['path']
    path = Path(relative)
    current = snapshot(roots, scope, relative)
    before, after = unpack(edit['before']), unpack(edit['after'])
    if restore:
        desired = restoration(edit, current)
    else:
        if current == after:
            return
        if current != before:
            raise RetirementError('Datei seit der Vorschau geändert; erneut prüfen.')
        desired = after
    if desired == current:
        return
    if scope == 'project' and relative == HEALTH_SCOPE:
        # Health Checkmk shares the storage lock with readers/configuration.
        # Only the scope changes; historical measurements remain untouched.
        from health_checkmk import normalize_config, storage

        with storage(roots['project'], write=True) as fd:
            normalize_config(json.loads(desired[0], object_pairs_hook=unique_json))
            replace_at(fd, path.name, current, desired, private=True)
        return
    with directory(roots[scope], path.parts[:-1], create=restore and current[0] is None) as fd:
        replace_at(fd, path.name, current, desired)


def memberships(tree, host):
    """Find exact host memberships in Ansible YAML inventory group mappings."""
    for node in tree.values():
        if not isinstance(node, dict):
            continue
        hosts = node.get('hosts', {})
        if isinstance(hosts, dict) and host in hosts:
            yield hosts
        if isinstance(node.get('children'), dict):
            yield from memberships(node['children'], host)


def group_variables(tree):
    for node in tree.values():
        if not isinstance(node, dict):
            continue
        if isinstance(node.get('vars'), dict):
            yield node['vars']
        if isinstance(node.get('children'), dict):
            yield from group_variables(node['children'])


def target_without(pattern, host):
    # Rewrite only a plain union of explicitly enumerated targets. For
    # intersections, exclusions and Jinja leave the inventory to enforce scope.
    if not isinstance(pattern, str) or not re.fullmatch(r'[\w.,:\-]+', pattern):
        return pattern
    pieces = re.split('[,:]', pattern)
    if host not in pieces:
        return pattern
    return ','.join(piece for piece in pieces if piece and piece != host) or NO_TARGET


def affected_schedule(entry, host, groups, commands):
    from controller_schedules import NAME

    if not isinstance(entry, dict) or entry.get('state', 'present') == 'absent':
        return None
    args = entry.get('args', [])
    if not isinstance(args, list) or not all(isinstance(arg, str) for arg in args):
        raise RetirementError('Zeitplan mit unbekannter Zielauswahl manuell prüfen.')
    approval = entry.get('approval', {})
    explicit = isinstance(approval, dict) and approval.get('target') == host
    registry, aliases, literal_hosts = commands
    command = entry.get('command')
    if not isinstance(command, str):
        return None
    command, fixed = aliases.get(command, (command, []))
    args = fixed + args
    selected = schedule_target(args)
    names = re.split('[,:]', selected[2]) if selected else []
    policy = registry.get(command, {}).get('schedule_policy')
    risky = restart_schedule(command, policy)
    if not (explicit or host in names or risky and target_may_include(args, host, groups)):
        return None
    if not isinstance(entry.get('name'), str) or not NAME.fullmatch(entry['name']):
        raise RetirementError('Betroffener Zeitplan hat keinen gültigen Namen.')
    safe = narrowable_schedule(command, policy)
    if (
        safe
        and not explicit
        and entry.get('mode', 'automatic') == 'automatic'
        and selected
        and (selected[1] in ('--limit=', '-l=', '-l') or selected[0] and args[selected[0] - 1] in ('--limit', '-l'))
        and not inventory_scope_override(args)
        and set(names) <= literal_hosts
        and len(set(names) - {host}) > 0
    ):
        return {
            'invocation': invocation_digest(command, args),
            'position': selected[0],
            'targets': sorted(set(names) - {host}),
        }
    return {'targets': labels(names)}


def register_schedule(schedules, name, action):
    previous = schedules.get(name)
    schedules[name] = (
        action
        if previous is None or previous == action
        else {
            'targets': sorted(set(previous['targets']) | set(action['targets'])),
        }
    )


def remove_labels(data, host):
    if not isinstance(data, dict):
        return
    if isinstance(data.get('hosts'), dict):
        data['hosts'].pop(host, None)
    if isinstance(data.get('jobs'), dict):
        for key in list(data['jobs']):
            if isinstance(key, str) and key.startswith(host + '/'):
                data['jobs'].pop(key)


def settings(data, host, groups, commands, schedules, *, job_config=False):
    if job_config:
        for key in ('source_overrides', 'liveness_jobs'):
            if isinstance(data.get(key), dict):
                data[key].pop(host, None)
        remove_labels(data.get('labels'), host)
    for key in MAPS:
        if isinstance(data.get(key), dict):
            data[key].pop(host, None)
    for key in HOST_LISTS:
        if isinstance(data.get(key), list):
            data[key] = [item for item in data[key] if item != host]
    for key in PATTERNS | ({'targets', 'failure_targets'} if job_config else set()):
        if key in data:
            data[key] = target_without(data[key], host)
    for key in JOB_LABELS:
        remove_labels(data.get(key), host)
    original = data.get('controller_schedules', [])
    if not isinstance(original, list):
        raise RetirementError('Zeitpläne müssen als Liste vorliegen.')
    for entry in original:
        action = affected_schedule(entry, host, groups, commands)
        if action is not None:
            register_schedule(schedules, entry['name'], action)


def files_below(root, relative):
    path = root / relative
    try:
        with directory(root, Path(relative).parts):
            for entry in sorted(path.iterdir()):
                sub = entry.relative_to(root).as_posix()
                if entry.name.startswith('.') or entry.name.endswith('~'):
                    continue
                if entry.is_symlink() or entry.is_file():
                    if entry.suffix in YAML_SUFFIXES | {''}:
                        yield sub
                elif entry.is_dir():
                    yield from files_below(root, sub)
    except FileNotFoundError:
        return


def labels(items):
    return sorted({item for item in items if isinstance(item, str) and PUBLIC_LABEL.fullmatch(item)})


def describe(items):
    return ', '.join(labels(items)) or 'keine'


def as_dict(value):
    return value if isinstance(value, dict) else {}


def as_list(value):
    return value if isinstance(value, list) else []


def backup_details(host, groups, values, legacy):
    import sys

    plugin = Path(__file__).resolve().parents[1] / 'playbooks/backup/filter_plugins'
    sys.path.insert(0, str(plugin))
    try:
        from backup_selection import backup_host_selection, backup_legacy_settings

        if legacy:
            defaults = backup_legacy_settings(legacy, values)
            values = values | defaults['apply'] | {'legacy_errors': defaults['errors']}
        selection = backup_host_selection(host, {group: [host] for group in groups}, values)
    except (ImportError, ValueError, TypeError):
        return ['Backup-Auswahl: nicht eindeutig auswertbar; prüfe die aktive Backupkonfiguration.']
    return [
        'Backup-Arten wirksam: ' + describe(selection['kinds']),
        'Backup-Arten aus Gruppen: ' + describe(selection['expected']),
        'Backup-Arten mit Konfigurationsfehler: ' + describe(item['kind'] for item in selection['errors']),
    ]


def assignment_details(roots, host, groups, values):
    details, notices = ['Inventory-Gruppen: ' + describe(groups)], []

    def load(relative):
        try:
            data, _ = snapshot(roots, 'project', relative)
            return as_dict(parse_document(data, Path(relative))) if data is not None else {}
        except (OSError, ValueError, yaml.YAMLError):
            notices.append(f'{relative}: Zuordnungen nicht sicher lesbar; manuell prüfen.')
            return {}

    local = load('.local/controller-settings.yml')
    local_host = as_dict(as_dict(local.get('hosts')).get(host))
    values = local_host | values
    legacy = load('playbooks/backup/vars/settings.yml')
    details.extend(backup_details(host, groups, values, legacy))
    for title, key in (
        ('Teilnahme zentrales Skriptbackup', 'central_script_backup_enabled'),
        ('Teilnahme zentrale Jobsammlung', 'central_job_collection_enabled'),
    ):
        switch = values.get(key, True)
        status = ('an' if switch else 'aus') if type(switch) is bool else 'Wert manuell prüfen'
        details.append(f'{title}: {status}')

    jobs = load('config/script_jobs_controller.json')
    for title, pattern in (
        ('Sammler', jobs.get('targets')),
        ('Tagesbericht', values.get('script_jobs_targets', jobs.get('targets'))),
        (
            'Fehlerabfrage',
            (jobs.get('failure_targets') or jobs.get('targets'))
            if jobs.get('alert_jobs') or jobs.get('separate_failure_jobs')
            else None,
        ),
    ):
        if not pattern:
            scope = 'nicht eingerichtet'
        elif isinstance(pattern, str) and re.fullmatch(r'[\w.,:\-]+', pattern):
            requested = set(re.split('[,:]', pattern))
            scope = 'Host ausgewählt' if requested & {host, 'all', *groups} else 'Host nicht ausgewählt'
        else:
            scope = 'dynamisches Zielmuster; Auswahl manuell prüfen'
        details.append(f'Jobsammlung {title}: {scope}')
    sets = as_dict(values.get('script_jobs_sets'))
    selected_sets = labels(as_list(values.get('script_jobs_selected_sets')))
    entries = as_list(values.get('script_jobs')).copy()
    for name in selected_sets:
        entries.extend(as_list(sets.get(name)))
    profiles = labels(as_list(values.get('script_jobs_systemd_selected_profiles')))
    systemd = as_dict(values.get('script_jobs_systemd_profiles'))
    services = []
    for name in profiles:
        profile = systemd.get(name)
        services.extend(as_list(profile) if isinstance(profile, list) else as_list(as_dict(profile).get('services')))
    details.extend(
        (
            'Script-Job-Sets: ' + describe(selected_sets),
            'Script-Job-IDs (Cron): ' + describe(as_dict(item).get('name') for item in entries),
            'Script-Job-systemd-Profile: ' + describe(profiles),
            'Script-Job-IDs (systemd): '
            + describe(as_dict(item).get('job', as_dict(item).get('name')) for item in services),
            'Jobsammler: Host-Pfadzuordnung '
            + ('vorhanden' if host in as_dict(jobs.get('source_overrides')) else 'keine'),
        )
    )

    docker = as_dict(load('.local/docker-networks.json').get('hosts'))
    declared = values.get('docker_networks')
    networks = list(as_dict(docker.get(host))) + list(as_dict(declared))
    networks.extend(as_dict(entry).get('name') for entry in as_list(declared))
    details.append('Docker-Netznamen: ' + describe(networks))
    certificate_groups = {
        'certificate_backup_hosts',
        'crl_distribution_hosts',
        'checkmk_webserver_hosts',
    } & set(groups)
    if 'certificates' in as_dict(values.get('host_backup_paths')):
        certificate_groups.add('host_backup_paths:certificates')
    details.append('Zertifikatszuordnungen: ' + describe(certificate_groups))
    health = as_dict(load(HEALTH_SCOPE).get('hosts'))
    details.append(
        'Controller-Checkmk-Dienste im Hostscope: ' + describe(as_list(as_dict(health.get(host)).get('services')))
    )
    source = values.get('script_jobs_source_root', '/root/skripte-config')
    inspect_script_source(source, host, details, notices)
    if source != '/root/script-config':
        inspect_script_source('/root/script-config', host, details, notices)
    return details, notices


def inspect_script_source(source, host, details, notices):
    if not isinstance(source, str) or not source.startswith('/') or '..' in Path(source).parts:
        notices.append('Private Controller-Skriptquelle: Zuordnung nicht eindeutig; manuell prüfen.')
        return
    path = Path(source) / host
    try:
        if path.resolve() != path:
            raise RetirementError('Verlinkte Skriptquelle.')
        path.lstat()
    except FileNotFoundError:
        return
    except (OSError, ValueError, RuntimeError):
        notices.append('Private Controller-Skriptquelle: Pfad oder Eigentümer nicht verifizierbar; manuell prüfen.')
        return
    # A deployment manifest describes copies and hashes, not exclusive ownership
    # of the underlying private source or the right to remove it.
    details.append('Private Controller-Skriptquelle: Hostablage vorhanden; Bereitstellung über das Inventory entfällt.')
    notices.append('Prüfe die private Skriptquelle auf geteilte oder separat verwaltete Dateien.')


def key_matches(path, name):
    # Delegate standard hash/host matching to OpenSSH. Never rewrite its file
    # directly: ownership, shared aliases and trust markers are checked below.
    result = subprocess.run(  # noqa: S603
        ['ssh-keygen', '-F', name, '-f', str(path)],  # noqa: S607
        capture_output=True,
        encoding='utf-8',
        check=False,
        timeout=15,
    )
    if result.returncode not in (0, 1) or result.stderr:
        raise RetirementError('OpenSSH konnte known_hosts nicht eindeutig prüfen.')
    return {int(number) - 1 for number in re.findall(r'^# Host .* found: line (\d+)', result.stdout, re.M)}


def host_names(host, values):
    names = {host}
    for key in ('ansible_host', 'inventory_dns_name'):
        alias = values.get(key)
        if isinstance(alias, str) and re.fullmatch(r'[A-Za-z0-9_.:-]+', alias):
            names.add(alias)
    port = values.get('ansible_port', values.get('ansible_ssh_port', 22))
    if str(port).isdigit() and 1 <= int(port) <= 65535 and int(port) != 22:
        names |= {f'[{name}]:{port}' for name in names}
    return {name.casefold() for name in names}


def known_hosts(roots, host, hostvars, other_hosts, notices):
    relative = '.ssh/known_hosts'
    old = snapshot(roots, 'home', relative)
    if old[0] is None:
        return old, old
    names = host_names(host, hostvars)
    own_names = names.copy()
    for name, values in other_hosts.items():
        if name != host:
            names -= host_names(name, values)
    if names != own_names:
        notices.add('known_hosts: Von weiteren Inventoryhosts genutzte Namen oder Adressen manuell prüfen.')
    lines = old[0].splitlines(keepends=True)
    matches = set()
    for name in names:
        matches |= key_matches(roots['home'] / relative, name)
    candidates = {}
    retained_keys = set()
    for index, line in enumerate(lines):
        fields = line.split()
        if len(fields) < 3 or fields[0].startswith(b'#'):
            continue
        marker = fields[0].startswith(b'@')
        names_field = fields[1] if marker else fields[0]
        key = tuple(fields[2:4] if marker else fields[1:3])
        aliases = names_field.decode('ascii', errors='replace').lower().split(',')
        if index in matches and not marker and (names_field.startswith(b'|1|') or set(aliases) <= names):
            candidates[index] = key
        else:
            retained_keys.add(key)
            if index in matches:
                notices.add('known_hosts: geteilte Aliasse, Hostmuster oder Vertrauensmarker manuell prüfen.')
    remove = {index for index, key in candidates.items() if key not in retained_keys}
    if candidates.keys() - remove:
        notices.add('known_hosts: mehrfach verwendete Schlüssel manuell prüfen.')
    if snapshot(roots, 'home', relative) != old:
        raise RetirementError('known_hosts während der Vorschau geändert.')
    return old, (b''.join(line for index, line in enumerate(lines) if index not in remove), old[1])


def file_plan(roots, host, hostvars, other_hosts, groups, commands, *, inventory_allowed=True):
    root = roots['project']
    notices, schedules, identities, edits, errors = set(), {}, set(), [], []
    seen = set()

    def add(scope, relative, before, after, reason):
        if before != after:
            edits.append(
                {
                    'scope': scope,
                    'path': relative,
                    'before': pack(before),
                    'after': pack(after),
                    'reason': reason,
                }
            )

    def document(relative, kind):
        if relative in seen:
            return
        seen.add(relative)
        try:
            old = snapshot(roots, 'project', relative)
            if old[0] is None:
                return
            data = parse_document(old[0], Path(relative))
            if not isinstance(data, dict):
                if data is not None:
                    errors.append(f'{relative}: Dateiformat oder dynamisches Plugin manuell prüfen.')
                return
            original = deepcopy(data)
            schedule_names = {}
            if kind == 'inventory':
                if 'plugin' in data:
                    errors.append(f'{relative}: Fremdes Inventory-Plugin nicht verändert; Herkunft prüfen.')
                    return
                found = list(memberships(data, host))
                for hosts in found:
                    if relative in {'inventory/20_proxmox.yml', 'inventory/25_hyperv.yml'}:
                        item = identity(hosts[host] or {})
                        if item:
                            identities.add(tuple(item))
                    if inventory_allowed:
                        hosts.pop(host)
                for values in group_variables(data):
                    settings(values, host, groups, commands, schedule_names)
            elif kind == 'config':
                if isinstance(data.get('host_overrides'), dict):
                    data['host_overrides'].pop(host, None)
            elif kind in {'local', 'docker'}:
                if data.get('schema') != 1 or not isinstance(data.get('hosts', {}), dict):
                    raise RetirementError('Unbekanntes Format der Hostzuordnungen.')
                data.get('hosts', {}).pop(host, None)
                if kind == 'local':
                    settings(data, host, groups, commands, schedule_names)
            elif kind == 'health':
                from health_checkmk import normalize_config

                normalize_config(data)
                data['hosts'].pop(host, None)
            else:
                settings(data, host, groups, commands, schedule_names, job_config=kind == 'jobs')
            for name, action in schedule_names.items():
                register_schedule(schedules, name, action)
            if data != original:
                updated = emit_document(data, Path(relative), original=original, raw=old[0])
                add('project', relative, old, (updated, old[1]), kind)
        except (ImportError, OSError, ValueError, yaml.YAMLError, AttributeError, RecursionError):
            errors.append(f'{relative}: Datei nicht sicher bearbeitbar; Format und Eigentümer prüfen.')

    sources = inventory_sources(root)
    for relative in sources:
        if relative != 'inventory':
            document(relative, 'inventory')
    try:
        if 'inventory' in sources:
            with directory(root, ('inventory',)):
                paths = sorted((root / 'inventory').iterdir())
        else:
            paths = []
        for path in paths:
            if path.suffix in YAML_SUFFIXES and not path.name.startswith('.'):
                document(path.relative_to(root).as_posix(), 'inventory')
            elif (
                not path.name.startswith('.')
                and path.name not in {'host_vars', 'group_vars'}
                and (path.is_file() or path.is_symlink())
            ):
                errors.append('inventory: Weiteres Inventoryformat erkannt; Quelle manuell prüfen.')
    except FileNotFoundError:
        if (root / 'inventory').is_file():
            errors.append('inventory: Einzeldatei muss als YAML-Inventory eingebunden werden.')
    except OSError:
        errors.append('inventory: Inventory-Verzeichnis nicht sicher lesbar.')
    for relative, kind in (
        ('inventory_config.yml', 'config'),
        ('.local/controller-settings.yml', 'local'),
        ('.local/docker-networks.json', 'docker'),
        ('config/script_jobs_controller.json', 'jobs'),
        ('playbooks/backup/vars/settings.yml', 'settings'),
        (HEALTH_SCOPE, 'health'),
    ):
        document(relative, kind)
    for prefix in ('', 'inventory/'):
        try:
            group_base = prefix + 'group_vars'
            mirror_groups = (
                prefix and (root / group_base).is_symlink() and (os.readlink(root / group_base) == '../group_vars')
            )
            for relative in () if mirror_groups else files_below(root, group_base):
                document(relative, 'settings')
            mirror_hosts = (
                prefix
                and (root / (prefix + 'host_vars')).is_symlink()
                and (os.readlink(root / (prefix + 'host_vars')) == '../host_vars')
            )
            if mirror_hosts:
                continue
            localhost = prefix + 'host_vars/localhost'
            for suffix in sorted(YAML_SUFFIXES):
                document(localhost + suffix, 'settings')
            for relative in files_below(root, localhost):
                document(relative, 'settings')
        except (OSError, ValueError):
            errors.append('group_vars: Verlinkte oder ungeschützte Verzeichnisse manuell prüfen.')
        base = prefix + 'host_vars/'
        try:
            relatives = [base + host + suffix for suffix in sorted(YAML_SUFFIXES)]
            stem = root / (base + host)
            if stem.is_dir() and not stem.is_symlink():
                relatives.extend(files_below(root, base + host))
            else:
                relatives.append(base + host)
            for relative in relatives:
                old = snapshot(roots, 'project', relative)
                if old[0] is not None and inventory_allowed:
                    add('project', relative, old, (None, None), 'host_vars')
        except (OSError, ValueError):
            errors.append(f'{base}{host}: Pfad oder Eigentümer nicht eindeutig; manuell prüfen.')
    try:
        before, after = known_hosts(roots, host, hostvars, other_hosts, notices)
        add('home', '.ssh/known_hosts', before, after, 'SSH')
    except (OSError, ValueError, subprocess.SubprocessError):
        errors.append('known_hosts: Datei oder OpenSSH-Abfrage nicht sicher; manuell prüfen.')
    return edits, schedules, [list(item) for item in sorted(identities)], sorted(notices), sorted(set(errors))
