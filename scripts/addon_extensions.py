"""Use declarative settings and command extensions owned by installed add-ons."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


MODULE = re.compile(r'[A-Za-z][A-Za-z0-9_-]*')
COMMAND = re.compile(r'[a-z][a-z0-9_-]*')
SETTING = re.compile(r'[A-Za-z_][A-Za-z0-9_-]*(?:\.[A-Za-z_][A-Za-z0-9_-]*)*')
DIRECTORY = 'scripts/addon_extensions'
KEYS = {'settings', 'features', 'check_hooks', 'menu_entries', 'requires_controller'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def document(path):
    return json.loads(path.read_text(encoding='utf-8'))


def version(value):
    require(isinstance(value, str) and re.fullmatch(r'\d+\.\d+\.\d+', value), 'Expected a semantic controller version.')
    return tuple(map(int, value.split('.')))


def metadata(meta):
    settings = meta.get('settings', {})
    require(isinstance(settings, dict) and settings.keys() <= {'contract', 'catalog'}, 'Invalid add-on settings.')
    contract, catalog = settings.get('contract', []), settings.get('catalog', {})
    features, hooks, menu = meta.get('features', {}), meta.get('check_hooks', {}), meta.get('menu_entries', [])
    require(
        isinstance(contract, list) and isinstance(catalog, dict) and isinstance(features, dict),
        'Invalid add-on settings.',
    )
    for rule in contract:
        require(
            isinstance(rule, dict)
            and SETTING.fullmatch(rule.get('key', ''))
            and rule.get('type') in {'string', 'integer', 'boolean', 'list', 'mapping', 'duration', 'scalar_id', 'any'}
            and type(rule.get('required', False)) is bool,
            'Invalid add-on settings contract field.',
        )
    names = [row['key'].casefold() for row in contract]
    require(len(names) == len(set(names)), 'Duplicate add-on settings contract field.')
    for key, info in catalog.items():
        require(SETTING.fullmatch(key) and isinstance(info, dict), 'Invalid add-on settings catalog field.')
    for key, info in features.items():
        require(COMMAND.fullmatch(key) and isinstance(info, dict), 'Invalid add-on feature.')
    require(isinstance(hooks, dict) and hooks.keys() <= {'dns', 'wan'}, 'Invalid add-on check hooks.')
    for commands in hooks.values():
        require(
            isinstance(commands, list) and all(isinstance(cmd, str) and COMMAND.fullmatch(cmd) for cmd in commands),
            'Check hooks must use registered command names.',
        )
    require(isinstance(menu, list), 'Invalid add-on menu entries.')
    for entry in menu:
        require(
            isinstance(entry, dict)
            and entry.keys() == {'command', 'label'}
            and isinstance(entry['command'], str)
            and COMMAND.fullmatch(entry['command'])
            and isinstance(entry['label'], str)
            and 0 < len(entry['label']) < 160
            and entry['label'].isprintable(),
            'Invalid add-on menu entry.',
        )
    if 'requires_controller' in meta:
        version(meta['requires_controller'])
    return contract, catalog, features


def merge(contracts, catalog, features, extensions):
    """Keep local settings fields, catalog entries and feature names disjoint between modules."""
    contracts, catalog, features = list(contracts), dict(catalog), dict(features)
    occupied = {key.casefold() for key in catalog} | {row['key'].casefold() for row in contracts}
    occupied.update('features.' + key.casefold() for key in features)
    types = {row['key'].casefold(): row['type'] for row in contracts}
    for meta in extensions:
        rules, fields, flags = metadata(meta)
        incoming = {row['key'].casefold() for row in rules} | {key.casefold() for key in fields}
        incoming.update('features.' + key.casefold() for key in flags)
        require(not occupied & incoming, f"Add-on settings collision: {', '.join(sorted(occupied & incoming))}")
        for key in incoming:
            parts = key.split('.')
            parents = ('.'.join(parts[:index]) for index in range(1, len(parts)))
            require(
                not any(types.get(parent, 'mapping') != 'mapping' for parent in parents)
                and not any(existing.startswith(key + '.') for existing in occupied),
                f'Add-on settings path collision: {key}',
            )
        occupied.update(incoming)
        types.update({row['key'].casefold(): row['type'] for row in rules})
        types.update({'features.' + key.casefold(): 'boolean' for key in flags})
        contracts.extend(rules)
        catalog.update(fields)
        features.update(flags)
        explicit = {row['key'] for row in rules}
        for key, info in flags.items():
            path = 'features.' + key
            if path not in explicit:
                contracts.append({'key': path, 'type': 'boolean', 'required': False})
            catalog.setdefault(path, info)
    return contracts, catalog, features


def load(root):
    directory = root / DIRECTORY
    if not directory.exists():
        return []
    require(
        directory.is_dir() and not directory.is_symlink() and not directory.parent.is_symlink(),
        'Invalid add-on descriptor directory.',
    )
    receipt = document(root / '.controller-install.json')
    result = []
    for path in sorted(directory.glob('*.json')):
        relative = path.relative_to(root).as_posix()
        owner = receipt.get('owners', {}).get(relative)
        require(
            not path.is_symlink()
            and MODULE.fullmatch(path.stem)
            and owner == path.stem
            and receipt.get('modules', {}).get(owner, {}).get('kind') == 'addon'
            and receipt['files'].get(relative) == hashlib.sha256(path.read_bytes()).hexdigest(),
            'Unverified installed add-on descriptor.',
        )
        meta = document(path)
        require(meta.get('name') == owner, 'Installed add-on descriptor has the wrong owner.')
        metadata(meta)
        result.append(meta)
    return result


def settings(root, contract, catalog):
    rules, fields, _ = merge(contract['fields'], catalog['fields'], {}, load(root))
    return {**contract, 'fields': rules}, {**catalog, 'fields': fields}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=('dns', 'wan', 'menu'))
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        for meta in load(args.root):
            if args.kind == 'menu':
                for entry in meta.get('menu_entries', []):
                    print(entry['command'], entry['label'], sep='\t')
            else:
                for command in meta.get('check_hooks', {}).get(args.kind, []):
                    print(command)
    except (OSError, TypeError, KeyError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
