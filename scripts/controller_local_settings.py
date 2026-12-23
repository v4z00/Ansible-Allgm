#!/usr/bin/env python3
"""Private, additive controller settings in ``.local/controller-settings.yml``.

The optional file supplements unchanged inventory settings. It never replaces a
value: feature switches, settings and first-level keys of the listed mappings
are only added when the inventory does not define them, and every overlap is a
conflict. Additional controller schedules live in their own list and are
identified by unique names.

Messages name keys and fixed reasons only. They never contain values, source
paths, file contents or parser excerpts.

Usage: ``controller_local_settings.py [--root DIR] check`` validates the file and
its inventory conflicts and prints a value-free summary.
"""

import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import stat
import sys

RELATIVE = '.local/controller-settings.yml'
DIRECTORY, NAME = RELATIVE.split('/')
# Controller backup source entry (root, relative path, category).
LOCAL_SOURCE = ('project', RELATIVE, 'settings')
SCHEMA = 1
LIMIT = 64 * 1024
TOP_LEVEL = {'schema', 'features', 'settings', 'hosts', 'controller_schedules'}
IDENTIFIER = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,63}')
KIND = re.compile(r'[a-z][a-z0-9-]{0,31}')
FSTYPE = re.compile(r'[a-z0-9][a-z0-9._+-]{0,31}')
SCHEDULE_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')
HOST = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,252}')
# Per-host additions (inventory hostname -> these settings only).
HOST_SETTINGS = {'host_backup_paths': 'sources', 'host_backup_kinds': 'kinds'}
POLICY_KEYS = ('days', 'weeks', 'months')
TEMPLATE_MARKERS = ('{{', '{%', '{#')
# Value types of the declarative settings that may be supplemented.
SETTINGS = {
    'backup_root': 'path',
    'backup_target_source': 'text',
    'backup_target_fstype': 'fstype',
    'backup_smb_group_access': 'bool',
    'backup_retention': 'retention',
    'backup_retention_enabled': 'bool',
    'host_backup_paths': 'sources',
    'host_backup_kinds': 'kinds',
    'controller_backup_target': 'path',
    'controller_backup_target_source': 'text',
    'controller_backup_target_fstype': 'fstype',
    'controller_backup_smb_group_access': 'bool',
    'controller_backup_retention': 'policy',
    'controller_backup_retention_enabled': 'bool',
    'host_retire_backup_retention_days': 'retire_days',
}
# Mappings whose missing first-level keys can be added to an inventory mapping.
ADDITIVE_MAPPINGS = {'backup_retention', 'host_backup_paths'}
_CACHE = {}


class LocalSettingsError(ValueError):
    """Rejected local settings; the message contains no configuration values."""

    def __init__(self, message, key=None):
        self.key = key
        super().__init__(f'{RELATIVE}: {message}' + (f' ({key})' if key else ''))


def _key_label(key):
    return key if isinstance(key, str) and IDENTIFIER.fullmatch(key) else None


# --------------------------------------------------------------------- reading


def _trusted_owners(root):
    owners = {os.geteuid(), 0}
    with contextlib.suppress(OSError):
        owners.add(os.stat(root).st_uid)
    return owners


def read_private(root):
    """Return the raw file bytes, or None when no local supplement exists."""
    root = Path(root)
    owners = _trusted_owners(root)
    try:
        info = os.lstat(root / DIRECTORY)
    except FileNotFoundError:
        return None
    if not stat.S_ISDIR(info.st_mode):
        if os.path.lexists(root / RELATIVE):
            raise LocalSettingsError('Die Ablage .local ist kein echtes Verzeichnis.')
        return None
    try:
        directory = os.open(root / DIRECTORY, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        raise LocalSettingsError('Die Ablage .local ist nicht lesbar.') from None
    try:
        try:
            fd = os.open(NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        except FileNotFoundError:
            # No supplement: .local keeps whatever mode other tools gave it (unchanged behavior).
            return None
        except OSError:
            raise LocalSettingsError('Die Datei ist nicht lesbar oder ein symbolischer Link.') from None
        info = os.fstat(directory)
        if info.st_uid not in owners or info.st_mode & 0o022:
            os.close(fd)
            raise LocalSettingsError(
                'Die Ablage .local muss dem Controller-Konto gehören und darf nicht fremd beschreibbar sein.'
            )
        with os.fdopen(fd, 'rb') as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise LocalSettingsError('Die Datei muss eine reguläre Datei ohne weitere Links sein.')
            if info.st_uid not in owners or info.st_mode & 0o077:
                raise LocalSettingsError('Die Datei muss privat sein (Modus 0600 oder 0400, Controller-Konto).')
            data = handle.read(LIMIT + 1)
    finally:
        os.close(directory)
    if len(data) > LIMIT:
        raise LocalSettingsError('Die Datei ist größer als 64 KiB.')
    return data


def _loader():
    import yaml

    class Loader(yaml.SafeLoader):
        """Plain YAML only: no tags, aliases or duplicate keys."""

        def compose_node(self, parent, index):
            if self.check_event(yaml.AliasEvent):
                raise LocalSettingsError('YAML-Aliasse sind nicht zulässig.')
            return super().compose_node(parent, index)

        def construct_mapping(self, node, deep=False):
            keys = set()
            for key_node, _ in node.value:
                key = self.construct_object(key_node, deep=True)
                if not isinstance(key, str):
                    raise LocalSettingsError('Schlüssel müssen Text sein.')
                if key in keys:
                    raise LocalSettingsError('Doppelter Schlüssel.', _key_label(key))
                keys.add(key)
            return super().construct_mapping(node, deep=deep)

    def reject_tag(loader, suffix, node):
        raise LocalSettingsError('YAML-Tags (auch !vault) sind nicht zulässig.')

    Loader.add_multi_constructor('!', reject_tag)
    Loader.add_multi_constructor('tag:', reject_tag)
    for tag in ('tag:yaml.org,2002:timestamp', 'tag:yaml.org,2002:binary', 'tag:yaml.org,2002:set'):
        Loader.add_constructor(tag, lambda loader, node: reject_tag(loader, None, node))
    return Loader


def parse(data):
    import yaml

    try:
        text = data.decode('utf-8')
    except UnicodeDecodeError:
        raise LocalSettingsError('Die Datei ist kein UTF-8.') from None
    if text.lstrip().startswith('$ANSIBLE_VAULT'):
        raise LocalSettingsError('Verschlüsselte Dateien sind nicht zulässig; die Datei bleibt privat lesbar.')
    try:
        document = yaml.load(text, Loader=_loader())  # noqa: S506 - SafeLoader subclass without tags
    except LocalSettingsError:
        raise
    except yaml.YAMLError as error:
        mark = getattr(error, 'problem_mark', None)
        where = f' Zeile {mark.line + 1}' if mark is not None else ''
        raise LocalSettingsError('Ungültiges YAML' + where + '.') from None
    except (RecursionError, ValueError, TypeError):
        raise LocalSettingsError('Ungültiges YAML.') from None
    return validate(document)


# ------------------------------------------------------------------ validation


def _text(value, key, pattern=None):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 1024
        or value != value.strip()
        or not value.isprintable()
        or any(marker in value for marker in TEMPLATE_MARKERS)
    ):
        raise LocalSettingsError('Erwartet wird ein einzeiliger Text ohne Jinja-Ausdruck.', key)
    if pattern is not None and not pattern.fullmatch(value):
        raise LocalSettingsError('Der Wert hat ein ungültiges Format.', key)
    return value


def _path(value, key):
    _text(value, key)
    parts = value.split('/')
    if not value.startswith('/') or value == '/' or '..' in parts or '.' in parts or '' in parts[1:]:
        raise LocalSettingsError('Erwartet wird ein normalisierter absoluter Pfad.', key)
    return value


def _policy(value, key):
    if (
        not isinstance(value, dict)
        or set(value) != set(POLICY_KEYS)
        or any(type(number) is not int or not 0 <= number <= 100000 for number in value.values())
        or value['days'] < 1
    ):
        raise LocalSettingsError('Aufbewahrung braucht days (mindestens 1), weeks und months als Ganzzahlen.', key)
    return value


def _mapping(value, key):
    if not isinstance(value, dict) or not value:
        raise LocalSettingsError('Erwartet wird eine nicht leere Zuordnung.', key)
    for kind in value:
        if not isinstance(kind, str) or not KIND.fullmatch(kind):
            raise LocalSettingsError('Sicherungsarten heißen wie [a-z][a-z0-9-]*.', key)
    return value


def _value(kind, value, key):
    if kind == 'bool':
        if type(value) is not bool:
            raise LocalSettingsError('Erwartet wird true oder false.', key)
    elif kind == 'text':
        _text(value, key)
    elif kind == 'path':
        _path(value, key)
    elif kind == 'fstype':
        _text(value, key, FSTYPE)
    elif kind == 'policy':
        _policy(value, key)
    elif kind == 'retention':
        for policy in _mapping(value, key).values():
            _policy(policy, key)
    elif kind == 'retire_days':
        if type(value) is not int or not 0 <= value <= 100000:
            raise LocalSettingsError('Erwartet wird eine Ganzzahl von 0 bis 100000 Tagen.', key)
    elif kind == 'sources':
        for sources in _mapping(value, key).values():
            if sources is None:
                continue
            if not isinstance(sources, list) or not sources or len(sources) > 64:
                raise LocalSettingsError('Quellen sind eine Liste absoluter Pfade (oder null).', key)
            for source in sources:
                _path(source, key)
            if len(set(sources)) != len(sources):
                raise LocalSettingsError('Quellen sind doppelt angegeben.', key)
    elif kind == 'kinds':
        if not isinstance(value, list) or not value or len(set(map(str, value))) != len(value):
            raise LocalSettingsError('Erwartet wird eine Liste eindeutiger Sicherungsarten.', key)
        for item in value:
            _text(item, key, KIND)
    return value


def _section(document, key, empty):
    value = document.get(key)
    return empty if value is None else value


def validate(document):
    """Validate the structure and return a normalized dictionary."""
    if not isinstance(document, dict):
        raise LocalSettingsError('Erwartet wird eine Zuordnung mit schema: 1.')
    unknown = [key for key in document if key not in TOP_LEVEL]
    if unknown:
        raise LocalSettingsError('Unbekannter Abschnitt.', _key_label(unknown[0]))
    if document.get('schema') != SCHEMA or type(document.get('schema')) is not int:
        raise LocalSettingsError('schema: 1 ist erforderlich.')
    features = _section(document, 'features', {})
    if not isinstance(features, dict):
        raise LocalSettingsError('features muss eine Zuordnung sein.')
    for key, value in features.items():
        if not isinstance(key, str) or not IDENTIFIER.fullmatch(key):
            raise LocalSettingsError('Ungültiger Feature-Name.')
        if type(value) is not bool:
            raise LocalSettingsError('Feature-Schalter sind true oder false.', 'features.' + key)
    settings = _section(document, 'settings', {})
    if not isinstance(settings, dict):
        raise LocalSettingsError('settings muss eine Zuordnung sein.')
    for key, value in settings.items():
        if key not in SETTINGS:
            raise LocalSettingsError('Diese Einstellung kann nicht lokal ergänzt werden.', _key_label(key))
        _value(SETTINGS[key], value, key)
    hosts = _section(document, 'hosts', {})
    if not isinstance(hosts, dict):
        raise LocalSettingsError('hosts muss eine Zuordnung von Inventarnamen sein.')
    for host, values in hosts.items():
        if not isinstance(host, str) or not HOST.fullmatch(host):
            raise LocalSettingsError('Ungültiger Hostname unter hosts.')
        if not isinstance(values, dict) or not values:
            raise LocalSettingsError('Ein Hosteintrag braucht host_backup_paths oder host_backup_kinds.', 'hosts')
        for key, value in values.items():
            if key not in HOST_SETTINGS:
                raise LocalSettingsError('Diese Einstellung kann nicht je Host ergänzt werden.', _key_label(key))
            _value(HOST_SETTINGS[key], value, key)
    schedules = _section(document, 'controller_schedules', [])
    if not isinstance(schedules, list):
        raise LocalSettingsError('controller_schedules muss eine Liste sein.')
    names = set()
    for entry in schedules:
        name = entry.get('name') if isinstance(entry, dict) else None
        if not isinstance(name, str) or not SCHEDULE_NAME.fullmatch(name):
            raise LocalSettingsError('Jeder Zeitplan braucht einen eindeutigen gültigen Namen.', 'controller_schedules')
        if name in names:
            raise LocalSettingsError('Zeitplanname ist doppelt.', 'controller_schedules.' + name)
        names.add(name)
    return {
        'features': dict(features),
        'settings': dict(settings),
        'hosts': {host: dict(values) for host, values in hosts.items()},
        'controller_schedules': list(schedules),
    }


def load(root):
    """Return the validated supplement, or None if the file does not exist."""
    data = read_private(root)
    if data is None:
        return None
    key = (str(Path(root).resolve()), data)
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = parse(data)
    return _CACHE[key]


# --------------------------------------------------------------------- merging


def contributed_keys(local):
    """Top-level inventory variables that the supplement changes."""
    keys = set(local['settings'])
    if local['features']:
        keys.add('features')
    return keys


def contributions(base, local):
    """Return {variable: effective value} for every supplemented variable.

    ``base`` holds the inventory values at the level of the group ``all``. Any
    overlap is rejected; nothing in ``base`` is replaced.
    """
    result = {}
    if local['features']:
        current = base.get('features', {})
        if current is None:
            current = {}
        if not isinstance(current, dict):
            raise LocalSettingsError('features ist im Inventar keine Zuordnung; nichts ergänzt.', 'features')
        for key in local['features']:
            if key in current:
                raise LocalSettingsError('Feature ist bereits im Inventar definiert.', 'features.' + key)
        result['features'] = {**current, **local['features']}
    for key, value in local['settings'].items():
        if key not in base:
            result[key] = value
            continue
        current = base[key]
        if key not in ADDITIVE_MAPPINGS or not isinstance(current, dict):
            raise LocalSettingsError('Einstellung ist bereits im Inventar definiert.', key)
        overlap = [item for item in value if item in current]
        if overlap:
            raise LocalSettingsError('Eintrag ist bereits im Inventar definiert.', f'{key}.{overlap[0]}')
        result[key] = {**current, **value}
    return result


def host_keys(local):
    """Variables supplemented for individual hosts."""
    return {key for values in local['hosts'].values() for key in values}


def level_contributions(level, local):
    """Add the supplement to values a more specific level already defines.

    ``level`` holds the variables one group, host or playbook ``group_vars`` file
    defines. A feature or listed mapping defined there keeps all of its entries and
    receives only the missing supplemented keys, so it never hides them. Any other
    supplemented variable defined there, or any overlapping entry, is a conflict.
    """
    result = {}
    for key in sorted(contributed_keys(local) & set(level)):
        current = level[key]
        added = local['features'] if key == 'features' else local['settings'][key]
        if key != 'features' and key not in ADDITIVE_MAPPINGS:
            raise LocalSettingsError('Einstellung ist zusätzlich spezifischer definiert.', key)
        if current is None:
            current = {}
        if not isinstance(current, dict):
            raise LocalSettingsError('Spezifischer definierter Wert ist keine Zuordnung.', key)
        overlap = sorted(item for item in added if item in current)
        if overlap:
            raise LocalSettingsError('Eintrag ist bereits spezifischer definiert.', f'{key}.{overlap[0]}')
        result[key] = {**current, **added}
    return result


def host_contributions(host, own, inherited, local):
    """Per-host additions on top of the host's own or inherited values."""
    entry = local['hosts'].get(host)
    if not entry:
        return {}
    result = {}
    for key, added in entry.items():
        current = own[key] if key in own else inherited.get(key)
        if key == 'host_backup_kinds':
            if current is not None:
                raise LocalSettingsError('host_backup_kinds ist für diesen Host bereits definiert.', key)
            result[key] = added
            continue
        if current is None:
            current = {}
        if not isinstance(current, dict):
            raise LocalSettingsError('Vorhandener Wert ist keine Zuordnung.', key)
        overlap = sorted(item for item in added if item in current)
        if overlap:
            raise LocalSettingsError('Eintrag ist für diesen Host bereits definiert.', f'{key}.{overlap[0]}')
        result[key] = {**current, **added}
    return result


def inventory_group_conflicts(local, values):
    """Supplemented variables in inventory-file vars of a group other than all.

    Those rank below group_vars/all; supplementing them at a higher level would
    change which value wins, so they are refused.
    """
    return sorted(contributed_keys(local) & set(values))


def schedule_names(entries):
    return {entry['name'] for entry in entries if isinstance(entry, dict) and isinstance(entry.get('name'), str)}


def schedule_conflicts(local, inventory_entries):
    if not isinstance(inventory_entries, list):
        return []
    return sorted(schedule_names(local['controller_schedules']) & schedule_names(inventory_entries))


# --------------------------------------------------- literal inventory reading


def _literal_loader():
    import yaml

    class Loader(yaml.SafeLoader):
        pass

    # Vault and other tags become opaque markers; they are never evaluated.
    Loader.add_multi_constructor('!', lambda loader, suffix, node: Opaque())
    return Loader


class Opaque:
    """Placeholder for a tagged inventory value that is not evaluated."""


def global_files(root):
    """Files Ansible loads for the group ``all`` below ``group_vars``."""
    base = Path(root) / 'group_vars'
    if not base.is_dir():
        base = Path(root) / 'inventory/group_vars'
    found = []
    for suffix in ('', '.yml', '.yaml', '.json'):
        candidate = base / ('all' + suffix)
        if candidate.is_file():
            found.append(candidate)
    directory = base / 'all'
    if directory.is_dir():
        for path in sorted(directory.rglob('*')):
            relative = path.relative_to(directory).parts
            if any(part.startswith('.') or part.endswith('~') for part in relative):
                continue
            if path.is_file() and path.suffix in ('', '.yml', '.yaml', '.json'):
                found.append(path)
    return found


def literal_globals(root):
    """Merged literal values of ``group_vars/all`` (later files win, like Ansible)."""
    import yaml

    values = {}
    for path in global_files(root):
        try:
            raw = path.read_bytes()
            if raw.lstrip().startswith(b'$ANSIBLE_VAULT'):
                continue
            data = yaml.load(raw.decode('utf-8'), Loader=_literal_loader())  # noqa: S506 - SafeLoader subclass
        except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError):
            continue
        if isinstance(data, dict):
            values.update(data)
    return values


def effective_globals(root, base=None):
    """Return (values, local) with supplemented values merged into literal inventory values."""
    values = literal_globals(root) if base is None else dict(base)
    local = load(root)
    if local is None:
        return values, None
    values.update(contributions(values, local))
    return values, local


def effective_value(root, key, base=None):
    """Return the effective literal top-level value (None if undefined or not literal)."""
    values, _ = effective_globals(root, base)
    value = values.get(key)
    return None if isinstance(value, Opaque) else value


# ------------------------------------------------------------------------- CLI


def _literal_values(path):
    import yaml

    try:
        raw = path.read_bytes()
        if raw.lstrip().startswith(b'$ANSIBLE_VAULT'):
            return {}
        data = yaml.load(raw.decode('utf-8'), Loader=_literal_loader())  # noqa: S506 - SafeLoader subclass
    except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def scoped_values(root):
    """Yield (kind, group or host name, merged literal values) except for group all."""
    merged = {}
    for kind in ('group_vars', 'host_vars'):
        base = Path(root) / kind
        if not base.is_dir():
            base = Path(root) / 'inventory' / kind
        if not base.is_dir():
            continue
        for path in sorted(base.rglob('*')):
            relative = path.relative_to(base).parts
            if kind == 'group_vars' and relative[0] in ('all', 'all.yml', 'all.yaml', 'all.json'):
                continue
            if any(part.startswith('.') or part.endswith('~') for part in relative):
                continue
            if path.is_file() and path.suffix in ('', '.yml', '.yaml', '.json'):
                name = relative[0] if len(relative) > 1 else Path(relative[0]).stem
                merged.setdefault((kind, name), {}).update(_literal_values(path))
    for (kind, name), values in sorted(merged.items()):
        yield kind, name, values


def scoped_conflicts_in(root, local):
    """Readable group_vars/host_vars files that conflict with the supplement."""
    conflicts = []
    for kind, label, values in scoped_values(root):
        try:
            own = values | level_contributions(values, local)
            if kind == 'host_vars':
                host_contributions(label, own, {}, local)
        except LocalSettingsError as error:
            conflicts.append(error.key or kind)
    return sorted(set(conflicts))


def summary(root):
    values, local = effective_globals(root)
    if local is None:
        return {'present': False}
    shadowed = scoped_conflicts_in(root, local)
    if shadowed:
        raise LocalSettingsError(
            'Gruppen- oder Hostvariablen überschneiden sich mit der Ergänzung.', ', '.join(shadowed)
        )
    return {
        'present': True,
        'path': RELATIVE,
        'features': sorted(local['features']),
        'settings': sorted(local['settings']),
        'hosts': {host: sorted(values) for host, values in sorted(local['hosts'].items())},
        'controller_schedules': sorted(schedule_names(local['controller_schedules'])),
        'schedule_conflicts': schedule_conflicts(local, values.get('controller_schedules')),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        '--root', default=os.environ.get('CONTROL_PROJECT_ROOT', str(Path(__file__).resolve().parents[1]))
    )
    parser.add_argument('action', choices=['check'])
    args = parser.parse_args(argv)
    try:
        report = summary(Path(args.root))
    except LocalSettingsError as error:
        print(str(error), file=sys.stderr)
        return 2
    print(json.dumps(report, sort_keys=True))
    if report.get('schedule_conflicts'):
        print(
            f'{RELATIVE}: Zeitplanname auch in controller_schedules definiert ('
            + ', '.join(report['schedule_conflicts'])
            + ').',
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError, KeyError):
        print(f'{RELATIVE}: Prüfung fehlgeschlagen.', file=sys.stderr)
        sys.exit(2)
