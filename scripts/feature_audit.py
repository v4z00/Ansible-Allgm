#!/usr/bin/env python3
"""Read-only feature audit. Reads local YAML only; never runs inventory plugins."""

import argparse
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import yaml  # noqa: E402 - Import after disabling bytecode writes.
import addon_extensions  # noqa: E402
import controller_local_settings  # noqa: E402
from controller_i18n import cli_args, machine_report, status_text, tr  # noqa: E402


class UniqueLoader(yaml.SafeLoader):
    pass


def unique_mapping(loader, node, deep=False):
    seen = set()
    for key, _value in node.value:
        if key.tag == 'tag:yaml.org,2002:merge':
            continue
        field_key = loader.construct_object(key, deep=deep)
        if field_key in seen:
            raise ValueError('Duplicate YAML key')
        seen.add(field_key)
    loader.flatten_mapping(node)
    return yaml.SafeLoader.construct_mapping(loader, node, deep=deep)


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, unique_mapping)


def read_yaml(path):
    try:
        if not path.is_file():
            return None, 'FEHLENDE_DATEI'
        value = yaml.load(path.read_text(), Loader=UniqueLoader)  # noqa: S506 - UniqueLoader subclasses yaml.SafeLoader.
        return ({} if value is None else value), None
    except (OSError, UnicodeError, ValueError, TypeError, yaml.YAMLError):
        # No exception snippets: they could contain private settings.
        return None, 'UNLESBARE_SETTINGS'


def local_path(root, rel):
    path = (root / rel).resolve()
    if Path(rel).is_absolute() or not path.is_relative_to(root):
        raise ValueError('Pfad ausserhalb des Projekts')
    return path


def _inventory_hints(value, source, hints):
    if isinstance(value, list):
        for item in value:
            _inventory_hints(item, source, hints)
        return
    if not isinstance(value, dict):
        return
    for key, item in value.items():
        if isinstance(key, str) and isinstance(item, dict) and item.get('hosts'):
            if 'proxmox' in key.lower():
                hints.append(
                    {
                        'feature': 'proxmox',
                        'source': source,
                        'reason': tr('feature_audit.proxmox_group'),
                    }
                )
            if 'docker' in key.lower():
                hints.append(
                    {
                        'feature': 'docker',
                        'source': source,
                        'reason': tr('feature_audit.docker_group'),
                    }
                )
        if key == 'tags':
            tags = re.split(r'[,;\s]+', item) if isinstance(item, str) else item
            if isinstance(tags, list):
                hints.extend(
                    {'feature': tag, 'source': source, 'reason': tr('feature_audit.tag')}
                    for tag in tags
                    if tag in {'proxmox', 'docker'}
                )
        _inventory_hints(item, source, hints)


def environment_hints(root):
    hints = []
    cfg, error = read_yaml(root / 'inventory_config.yml')
    if (
        not error
        and isinstance(cfg, dict)
        and (cfg.get('inventory_mode') == 'proxmox' or cfg.get('proxmox_sources') or cfg.get('proxmox_url'))
    ):
        hints.append(
            {
                'feature': 'proxmox',
                'source': 'inventory_config.yml',
                'reason': tr('feature_audit.proxmox_config'),
            }
        )
    for inventory_path in sorted((root / 'inventory').glob('*')):
        if (
            inventory_path.is_symlink()
            or inventory_path.suffix not in {'.yml', '.yaml'}
            or not inventory_path.is_file()
        ):
            continue
        obj, error = read_yaml(inventory_path)
        if error or not isinstance(obj, dict):
            continue
        source = str(inventory_path.relative_to(root))
        plugin = obj.get('plugin', '')
        if isinstance(plugin, str) and 'proxmox' in plugin.lower():
            hints.append(
                {
                    'feature': 'proxmox',
                    'source': source,
                    'reason': tr('feature_audit.proxmox_plugin'),
                }
            )

        _inventory_hints(obj, source, hints)
    unique = {(hint['feature'], hint['source'], hint['reason']): hint for hint in hints}
    return list(unique.values())


def flag_value(value):
    if isinstance(value, bool):
        return 'AKTIV' if value else 'DEAKTIVIERT'
    if isinstance(value, str):
        if value.lower() in {'true', 'yes', 'on', '1'}:
            return 'AKTIV'
        if value.lower() in {'false', 'no', 'off', '0'}:
            return 'DEAKTIVIERT'
        if '{{' in value or '{%' in value:
            return 'DYNAMISCH'
    return 'UNGUELTIGER_TYP'


def _flag_status(value, keys):
    for key in keys:
        if not isinstance(value, dict):
            return 'UNGUELTIGE_STRUKTUR', False
        if key not in value:
            return 'FEHLENDER_SCHALTER', True
        value = value[key]
    return flag_value(value), False


def collect(root, commands, catalog_path=None):
    root = Path(root).resolve()
    catalog_path = Path(catalog_path) if catalog_path else root / 'scripts/feature_catalog.json'
    catalog = json.loads(catalog_path.read_text())
    _, _, features = addon_extensions.merge([], {}, catalog['features'], addon_extensions.load(root))
    expected = {}
    for feature, info in features.items():
        expected[('group_vars/all/settings.yml', ('features', feature))] = {
            'feature': feature,
            'sources': info.get('sources', []),
            'commands': [],
        }
    for name, command in commands.items():
        feature = command.get('feature')
        if not feature:
            continue
        path = command.get('settings', 'group_vars/all/settings.yml')
        keys = tuple(command.get('setting_path', ['features', feature]))
        slot = expected.setdefault((path, keys), {'feature': feature, 'sources': [], 'commands': []})
        slot['commands'].append(name)
        if command.get('feature_default') is True:
            slot['legacy_default'] = True
    cache = {}
    rows = []
    local, local_error = None, False
    try:
        # Only validated, non-overlapping switches from the private supplement count.
        _, local = controller_local_settings.effective_globals(root)
    except controller_local_settings.LocalSettingsError:
        local_error = True
    for (path, keys), info in sorted(expected.items()):
        if path not in cache:
            try:
                cache[path] = read_yaml(local_path(root, path))
            except ValueError:
                cache[path] = (None, 'UNGUELTIGER_PFAD')
        settings, error = cache[path]
        status, missing = (error, False) if error else _flag_status(settings, keys)
        if missing and path == 'group_vars/all/settings.yml' and keys[0] == 'features' and len(keys) == 2:
            if local_error:
                status, missing, path = 'LOKALE_ERGAENZUNG_UNGUELTIG', False, controller_local_settings.RELATIVE
            elif local is not None and keys[1] in local['features']:
                status, missing = flag_value(local['features'][keys[1]]), False
                path = controller_local_settings.RELATIVE
        if missing and info['feature'] not in catalog['features']:
            status = 'DEAKTIVIERT'
        row = dict(info, path=path, key='.'.join(keys), status=status)
        row['warning'] = status not in {'AKTIV', 'DEAKTIVIERT'}
        if missing and info.get('legacy_default'):
            row['note'] = tr('feature_audit.legacy')
        rows.append(row)
    hints = environment_hints(root)
    warnings = []
    for hint in hints:
        row = next(
            (
                entry
                for entry in rows
                if entry['feature'] == hint['feature'] and entry['key'] == 'features.' + hint['feature']
            ),
            None,
        )
        if not row or row['status'] == 'AKTIV':
            continue
        if row['status'] == 'FEHLENDER_SCHALTER':
            reason = tr('feature_audit.unset')
        elif row['status'] == 'FEHLENDE_DATEI':
            reason = tr('feature_audit.missing')
        elif row['status'] == 'DEAKTIVIERT':
            reason = tr('feature_audit.disabled')
        else:
            reason = tr('feature_audit.unclear')
        warnings.append(
            {
                'feature': hint['feature'],
                'message': tr(
                    'feature_audit.site_hint',
                    feature=hint['feature'],
                    key=row['key'],
                    reason=reason,
                ),
                'source': hint['source'],
            }
        )
    return {
        'settings_modified': False,
        'inventory_executed': False,
        'live_hosts_contacted': False,
        'features': rows,
        'environment_hints': hints,
        'environment_warnings': warnings,
        'warning_count': sum(entry['warning'] for entry in rows) + len(warnings),
    }


def display(report):
    print(tr('feature_audit.heading'))
    for row in report['features']:
        print('  ' + row['key'] + ' – ' + status_text(row['status']) + ' [' + row['path'] + ']')
        if row.get('note'):
            print('    ' + row['note'])
    for hint in report['environment_warnings']:
        print(tr('feature_audit.note', message=hint['message'], source=hint['source']))
    print(tr('feature_audit.count', count=report['warning_count']))


def main():
    argv = cli_args(sys.argv[1:], root=Path(__file__).resolve().parents[1])
    parser = argparse.ArgumentParser(description=tr('feature_audit.help'))
    parser.add_argument('--project-root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--strict', action='store_true', help=tr('feature_audit.strict'))
    args = parser.parse_args(argv)
    root = args.project_root.resolve()
    commands = {}
    for registry_path in (root / 'bin/control.d').glob('*.json'):
        for command in json.loads(registry_path.read_text()).get('commands', []):
            commands[command['name']] = command
    report = collect(root, commands)
    if args.json:
        print(json.dumps(machine_report(report), indent=2))
    else:
        display(report)
    return 1 if args.strict and report['warning_count'] else 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(tr('feature_audit.failed')) from exc
