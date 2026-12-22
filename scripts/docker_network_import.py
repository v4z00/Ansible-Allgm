#!/usr/bin/env python3
"""Plan and publish additive Docker network definitions on the controller."""

import argparse
from contextlib import contextmanager, suppress
import fcntl
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile

from docker_network_inventory import normalize, valid_name


ROOT = Path(__file__).resolve().parents[1]
NAME = 'docker-networks.json'
MAX_STORE = 8 * 1024 * 1024
EMPTY = {'schema': 1, 'hosts': {}}
MODES = {'external', 'managed'}
INVENTORY_FIELDS = {
    'name',
    'driver',
    'state',
    'internal',
    'enable_ipv6',
    'subnet',
    'gateway',
    'ipv6_subnet',
    'ipv6_gateway',
}


class ImportError(ValueError):
    """Value-free error or references to reviewed names only."""


def json_bytes(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=True).encode()


def unique_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ImportError('Doppelte JSON-Schluessel in Docker-Netzwerkdaten.')
    return result


def validated_spec(name, spec):
    # Round-trip through the same normalization as the Docker collector. The
    # private store is declarative input; its contents never become task args
    # before being validated.
    if type(spec['unrepresented']) is not bool:
        raise ValueError('invalid flag')
    pools = []
    for pool in spec['pools']:
        pools.append(
            {
                'Subnet': pool['subnet'],
                'Gateway': pool.get('gateway'),
                'IPRange': pool.get('ip_range'),
                'AuxiliaryAddresses': dict(enumerate(pool.get('aux_addresses', []))),
            }
        )
    for pool in pools:
        pool['AuxiliaryAddresses'] = {str(key): value for key, value in pool['AuxiliaryAddresses'].items()}
    normalized = normalize(
        {
            'Name': name,
            'Driver': spec['driver'],
            'Scope': spec['scope'],
            'EnableIPv4': spec['ipv4'],
            'EnableIPv6': spec['ipv6'],
            'Internal': spec['internal'],
            'Attachable': spec['attachable'],
            'Labels': {'private-metadata': 'present'} if spec['unrepresented'] else {},
            'Options': {key: value for key, value in spec['options'].items() if key != 'vlan_id'},
            'IPAM': {'Driver': spec['ipam_driver'], 'Config': pools},
        }
    )
    if normalized.get('network') != spec:
        raise ValueError('noncanonical definition')
    return spec


def managed_definition(spec):
    """Only import networks fully reproducible by the established deploy task."""
    if (
        spec['driver'] != 'bridge'
        or spec['scope'] != 'local'
        or spec['ipam_driver'] != 'default'
        or not spec['ipv4']
        or spec['attachable']
        or spec['unrepresented']
        or spec['options']
    ):
        return None
    families = {ipaddress.ip_network(pool['subnet']).version: pool for pool in spec['pools']}
    if (
        families.keys() != ({4, 6} if spec['ipv6'] else {4})
        or len(families) != len(spec['pools'])
        or any(set(pool) != {'subnet', 'gateway'} for pool in spec['pools'])
    ):
        return None
    definition = {'name': spec['name'], 'driver': 'bridge', 'internal': spec['internal'], 'enable_ipv6': spec['ipv6']}
    for family, pool in families.items():
        network = ipaddress.ip_network(pool['subnet'])
        gateway = ipaddress.ip_address(pool['gateway'])
        if gateway == network.network_address or (family == 4 and gateway == network.broadcast_address):
            return None
        prefix = 'ipv6_' if family == 6 else ''
        definition.update({prefix + key: value for key, value in pool.items()})
    return definition


@contextmanager
def store_directory(create=False):
    directory = ROOT / '.local'
    if create:
        directory.mkdir(mode=0o700, exist_ok=True)
    try:
        fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        yield None
        return
    try:
        yield fd
    finally:
        os.close(fd)


def require_private_directory(directory):
    info = os.fstat(directory)
    if info.st_uid not in {0, os.geteuid()} or info.st_mode & 0o022:
        raise ImportError('.local muss dem Controller-Konto gehoeren und darf nicht fremd beschreibbar sein.')


def read_store(directory):
    if directory is None:
        return EMPTY
    try:
        fd = os.open(NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except FileNotFoundError:
        return EMPTY
    with os.fdopen(fd, 'rb') as handle:
        require_private_directory(directory)
        info = os.fstat(handle.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid not in {0, os.geteuid()}
            or info.st_mode & 0o077
        ):
            raise ImportError('Docker-Netzwerkablage muss eine private, regulaere Datei ohne weitere Links sein.')
        raw = handle.read(MAX_STORE + 1)
    if len(raw) > MAX_STORE:
        raise ImportError('Docker-Netzwerkablage ist zu gross.')
    data = json.loads(raw, object_pairs_hook=unique_pairs)
    if set(data) != {'schema', 'hosts'} or type(data['schema']) is not int or data['schema'] != 1:
        raise ValueError('invalid store schema')
    for host, records in data['hosts'].items():
        if not valid_name(host):
            raise ValueError('invalid host')
        for name, record in records.items():
            spec = validated_spec(name, record['network'])
            if set(record) != {'mode', 'network'} or record['mode'] not in MODES:
                raise ValueError('invalid import record')
            if record['mode'] == 'managed' and managed_definition(spec) is None:
                raise ValueError('unsupported managed definition')
    return data


def publish(expected, data):
    raw = json_bytes(data) + b'\n'
    if len(raw) > MAX_STORE:
        raise ImportError('Docker-Netzwerkablage waere zu gross.')
    with store_directory(create=True) as directory:
        require_private_directory(directory)
        fcntl.flock(directory, fcntl.LOCK_EX)
        if read_store(directory) != expected:
            raise ImportError('Docker-Netzwerkablage wurde gleichzeitig geaendert. Neue Vorschau erforderlich.')
        temporary = '.docker-networks.' + secrets.token_hex(16)
        try:
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
            with os.fdopen(fd, 'wb') as handle:
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, NAME, src_dir_fd=directory, dst_dir_fd=directory)
            os.fsync(directory)
        finally:
            with suppress(FileNotFoundError):
                os.unlink(temporary, dir_fd=directory)


def inventory_by_name(items):
    if not isinstance(items, list):
        raise ImportError('docker_networks muss eine Liste sein.')
    found = {}
    for item in items:
        name = item['name']
        if not valid_name(name) or name in found or item.get('state', 'present') not in {'absent', 'present'}:
            raise ImportError('docker_networks enthaelt einen ungueltigen oder doppelten Eintrag.')
        found[name] = item
    return found


def differences(expected, observed):
    return sorted(key for key in expected.keys() | observed.keys() if expected.get(key) != observed.get(key))


def inventory_diff(item, spec):
    expected = {
        'driver': item.get('driver', 'bridge'),
        'internal': str(item.get('internal', False)).lower() in {'true', 'yes', 'on', '1'},
        'ipv6': str(item.get('enable_ipv6', False)).lower() in {'true', 'yes', 'on', '1'},
    }
    pool4 = {'subnet': item.get('subnet'), 'gateway': item.get('gateway')}
    expected['pools'] = [pool4]
    if expected['ipv6']:
        expected['pools'].append({'subnet': item.get('ipv6_subnet'), 'gateway': item.get('ipv6_gateway')})
    return differences(expected, {key: spec[key] for key in expected})


def text(de, en):
    return en if os.environ.get('CONTROLLER_LANG') == 'en' else de


def describe_network(spec, live):
    print(f"    {text('Treiber', 'Driver')}: {spec['driver']} · {text('Bereich', 'Scope')}: {spec['scope']}")
    print(
        f"    IPAM: {spec['ipam_driver']} · IPv4: {'+' if spec['ipv4'] else '–'} · IPv6: {'+' if spec['ipv6'] else '–'}"
    )
    if spec['internal'] or spec['attachable']:
        print(f"    {text('Intern', 'Internal')}: {spec['internal']} · Attachable: {spec['attachable']}")
    for pool in spec['pools']:
        detail = f"{pool['subnet']} · Gateway: {pool.get('gateway', '–')}"
        if pool.get('ip_range'):
            detail += f" · {text('IP-Bereich', 'IP range')}: {pool['ip_range']}"
        if pool.get('aux_addresses'):
            detail += f" · {text('Reserviert', 'Reserved')}: {', '.join(pool['aux_addresses'])}"
        print('    ' + detail)
    if spec['options']:
        options = ', '.join(f'{key}={value}' for key, value in sorted(spec['options'].items()))
        print(f"    {text('Optionen', 'Options')}: {options}")
    if spec['unrepresented']:
        print('    ' + text('Weitere Metadaten ausgeblendet.', 'Other metadata hidden.'))
    names = sorted(value for value in live.get('containers', []) if valid_name(value))
    print(
        f"    {text('Verbundene Container (nur beobachtet)', 'Connected containers (observation only)')}: "
        f'{", ".join(names) or "–"}'
    )


def preview(hosts, store, requested, mode, *, show=True):
    additions = {}
    satisfied = set()
    candidates = []
    for host, row in sorted(hosts.items()):
        if not valid_name(host):
            raise ImportError('Ungeeigneter Inventory-Hostname fuer den Import.')
        if show:
            print(f"\n{text('Zielhost', 'Target host')} [{host}]")
        inventory = inventory_by_name(row['inventory'])
        existing = store['hosts'].get(host, {})
        observed = row['observed']
        for name in sorted(inventory.keys() | existing.keys() | observed.keys()):
            if not valid_name(name):
                raise ImportError('Ungeeigneter Netzwerkname fuer den Import.')
            key = f'{host}/{name}'
            configured = inventory.get(name)
            current = existing.get(name)
            live = observed.get(name)
            spec = validated_spec(name, live['network']) if live and 'network' in live else None
            select = key in requested
            if configured is not None and current is not None:
                status = text('Konflikt: Inventory und Import überlappen', 'Conflict: inventory and import overlap')
            elif configured is not None and configured.get('state') == 'absent':
                status = text('Gesperrt: Inventory state=absent', 'Blocked: inventory state=absent')
                if live:
                    status += text(' (auf dem Docker-Host vorhanden)', ' (exists on Docker host)')
            elif configured is not None:
                drift = inventory_diff(configured, spec) if spec else [text('fehlt/unbrauchbar', 'missing/unusable')]
                status = (
                    text('Inventory: Abweichung: ', 'Inventory: drift: ') + ', '.join(drift)
                    if drift
                    else text('Inventory: stimmt überein', 'Inventory: matches')
                )
            elif current is not None:
                drift = (
                    differences(current['network'], spec) if spec else [text('fehlt/unbrauchbar', 'missing/unusable')]
                )
                kind = current['mode']
                if drift:
                    status = text(f'Importiert ({kind}): Abweichung: ', f'Imported ({kind}): drift: ') + ', '.join(
                        drift
                    )
                elif select and current['mode'] != mode:
                    status = text(f'Konflikt: bereits als {kind} importiert', f'Conflict: already imported as {kind}')
                else:
                    status = text(f'Bereits importiert ({kind})', f'Already imported ({kind})')
                    if select:
                        satisfied.add(key)
            elif spec is None:
                status = text('Gesperrt: unbrauchbare Docker-Metadaten', 'Blocked: unusable Docker metadata')
            elif mode == 'managed' and managed_definition(spec) is None:
                status = text('Gesperrt: im Deployment nicht vollständig abbildbar', 'Blocked: not fully representable')
            else:
                candidates.append(key)
                status = text(f'Neu ({mode})', f'New ({mode})')
                if select:
                    status += text(' · ausgewählt', ' · selected')
                if select:
                    additions.setdefault(host, {})[name] = {'mode': mode, 'network': spec}
                    satisfied.add(key)
            if show:
                print(f'  {name}: {status}')
                if spec is not None:
                    describe_network(spec, live)
    if requested - satisfied:
        raise ImportError('Mindestens eine Auswahl fehlt, weicht ab oder kann nicht additiv uebernommen werden.')
    return additions, candidates


def capture(data, path):
    # Keep only fields needed for comparison, never arbitrary hostvars.
    rows = {
        host: {
            'observed': json.loads(row['observed']),
            'inventory': [
                {key: value for key, value in item.items() if key in INVENTORY_FIELDS}
                for item in inventory_by_name(row['inventory']).values()
            ],
        }
        for host, row in data.items()
    }
    if path.name != 'observed.json' or not path.parent.name.startswith('allgm-docker-networks-'):
        raise ImportError('Ungueltige temporaere Docker-Inventurablage.')
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ImportError('Docker-Inventurablage ist nicht privat.')
        fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        with os.fdopen(fd, 'wb') as handle:
            handle.write(json_bytes(rows))
    finally:
        os.close(directory)


def effective(data):
    with store_directory() as directory:
        store = read_store(directory)
    records = store['hosts'].get(data['host'], {})
    if records and records.keys() & inventory_by_name(data['inventory']).keys():
        raise ImportError('Namenskonflikt zwischen docker_networks und importierten Docker-Netzen.')
    json.dump(
        {
            'external': [record['network'] for record in records.values() if record['mode'] == 'external'],
            'managed': [
                managed_definition(record['network']) for record in records.values() if record['mode'] == 'managed'
            ],
            'observed': {name: record['network'] for name, record in records.items()},
        },
        sys.stdout,
    )


def drift(data):
    observed = json.loads(data['observed'])
    missing, errors = [], []
    for name, expected in data['expected'].items():
        current = observed[name]
        if current is None and data['allow_missing']:
            missing.append(name)
            continue
        network = current.get('network') if current is not None else None
        fields = differences(expected, validated_spec(name, network)) if network is not None else ['missing/ineligible']
        if fields:
            errors.append(f'{name}: Docker-Netzwerk weicht ab: {", ".join(fields)}')
    if errors:
        print('\n'.join(errors))
        return 1
    json.dump(missing, sys.stdout)
    return 0


def import_arguments(argv, interactive):
    parser = argparse.ArgumentParser(description='Preview and explicitly adopt existing Docker networks.')
    parser.add_argument('--limit', required=not interactive, help='Ansible inventory target or pattern')
    parser.add_argument('-i', '--inventory', action='append', default=[])
    parser.add_argument('--vault-id', action='append', default=[])
    parser.add_argument('--ask-vault-pass', action='store_true')
    parser.add_argument('--select', action='append', default=[], metavar='HOST/NETWORK')
    parser.add_argument('--managed', action='store_true')
    parser.add_argument('--apply', metavar='PLAN_SHA256')
    args = parser.parse_args(argv)
    if interactive:
        print(text('Docker-Netze übernehmen', 'Adopt Docker networks'))
        print(text('  1) Gruppe docker_deployment_hosts', '  1) Group docker_deployment_hosts'))
        print(text('  2) Anderer Host oder andere Gruppe', '  2) A specific host or group'))
        choice = input(text('Ziel wählen (Enter = Abbruch): ', 'Choose a target (Enter cancels): ')).strip()
        if choice == '1':
            args.limit = 'docker_deployment_hosts'
        elif choice == '2':
            args.limit = input(text('Host oder Gruppe: ', 'Host or group: ')).strip()
        elif choice:
            parser.error(text('Bitte 1, 2 oder Enter eingeben.', 'Choose 1, 2 or Enter.'))
        if not args.limit:
            return None
    if not args.limit.strip(' ,:') or args.limit.startswith('-'):
        parser.error('specify an explicit --limit')
    if any(len(pair.split('/')) != 2 or not all(map(valid_name, pair.split('/'))) for pair in args.select):
        parser.error('--select requires HOST/NETWORK')
    if args.apply and (not args.select or not re.fullmatch(r'[0-9a-f]{64}', args.apply)):
        parser.error('--apply requires a plan SHA-256 and --select HOST/NETWORK')
    return args


def take_snapshot(args):
    with store_directory() as directory:
        store = read_store(directory)

    with tempfile.TemporaryDirectory(prefix='allgm-docker-networks-') as path:
        result = Path(path) / 'observed.json'
        command = ['ansible-playbook', str(ROOT / 'playbooks/docker/import_networks.yml'), f'--limit={args.limit}']
        command.extend(f'--inventory={inventory}' for inventory in args.inventory)
        command.extend(f'--vault-id={vault_id}' for vault_id in args.vault_id)
        if args.ask_vault_pass:
            command.append('--ask-vault-pass')
        command.extend(['--extra-vars', json.dumps({'docker_network_import_result': str(result)})])
        proc = subprocess.run(  # noqa: S603
            command, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False
        )
        if proc.returncode or not result.is_file():
            raise ImportError(
                'Keine vollstaendige Docker-Inventur. Ansible-Zielauswahl, Verbindung und Docker pruefen.'
            )
        hosts = json.loads(result.read_bytes(), object_pairs_hook=unique_pairs)
    if not hosts:
        raise ImportError('Keine Docker-Zielhosts ausgewaehlt.')
    return hosts, store


def apply_additions(store, additions):
    updated = {**store['hosts']}
    for host, records in additions.items():
        updated[host] = {**updated.get(host, {}), **records}
    publish(store, {'schema': 1, 'hosts': updated})
    count = sum(map(len, additions.values()))
    print(text(f'Übernommen: {count} Docker-Netzdefinition(en).', f'Adopted: {count} Docker network definition(s).'))


def interactive_selection(args, hosts, store, candidates):
    if not candidates:
        print(text('\nKeine neuen Netze. Nichts geschrieben.', '\nNo new networks. Nothing written.'))
        return 0
    print(text('\nAls extern übernehmbare Netze:', '\nNetworks available for external adoption:'))
    for number, name in enumerate(candidates, 1):
        print(f'  {number}) {name}')
    raw = input(text('Nummern durch Komma trennen (Enter = Abbruch): ', 'Comma-separated numbers (Enter cancels): '))
    if not raw.strip():
        return cancelled()
    numbers = [int(value) for value in raw.split(',') if value.strip().isascii() and value.strip().isdigit()]
    if len(numbers) != len(raw.split(',')) or any(not 1 <= number <= len(candidates) for number in numbers):
        raise ImportError(text('Ungültige Netzauswahl. Nichts geschrieben.', 'Invalid selection. Nothing written.'))
    selected = {candidates[number - 1] for number in numbers}
    additions, _ = preview(hosts, store, selected, 'external', show=False)
    print(text('\nAusgewählt:', '\nSelected:'))
    for name in sorted(selected):
        print(f'  {name}')
    print(
        text(
            'Speichert externe Definitionen für docker-check. Docker-Netze und Container bleiben unverändert.',
            'Saves external definitions for docker-check. Docker networks and containers remain unchanged.',
        )
    )
    confirmation = text('ja', 'yes')
    if input(text('Auswahl speichern? [ja/NEIN]: ', 'Save the selection? [yes/NO]: ')).strip().lower() != confirmation:
        return cancelled()
    fresh_hosts, fresh_store = take_snapshot(args)
    fresh, _ = preview(fresh_hosts, fresh_store, selected, 'external', show=False)
    if fresh != additions:
        raise ImportError(text('Plan hat sich geändert. Nichts geschrieben.', 'The plan changed. Nothing written.'))
    apply_additions(fresh_store, fresh)
    return 0


def cancelled():
    print(text('Abgebrochen. Nichts geschrieben.', 'Cancelled. Nothing written.'))
    return 0


def run_import(argv):
    interactive = not argv and sys.stdin.isatty() and sys.stdout.isatty()
    args = import_arguments(argv, interactive)
    if args is None:
        return cancelled()
    requested = set(args.select)
    mode = 'managed' if args.managed else 'external'
    hosts, store = take_snapshot(args)
    additions, candidates = preview(hosts, store, requested, mode)
    if interactive:
        return interactive_selection(args, hosts, store, candidates)
    if not additions:
        print(
            text(
                '\nKeine neuen ausgewählten Definitionen; nichts geschrieben.', '\nNo new selections; nothing written.'
            )
        )
        return 0
    plan = hashlib.sha256(json_bytes({'mode': mode, 'select': sorted(requested), 'additions': additions})).hexdigest()
    print(f'\nPlan SHA-256: {plan}', flush=True)
    if args.apply is not None:
        if not secrets.compare_digest(args.apply, plan):
            raise ImportError('Plan hat sich geaendert oder Hash stimmt nicht. Nichts geschrieben.')
        apply_additions(store, additions)
    return 0


if __name__ == '__main__':
    try:
        args = sys.argv[1:]
        if args == ['effective']:
            effective(json.load(sys.stdin))
        elif args == ['drift']:
            sys.exit(drift(json.load(sys.stdin)))
        elif len(args) == 2 and args[0] == 'capture':
            capture(json.load(sys.stdin), Path(args[1]))
        else:
            sys.exit(run_import(args))
    except ImportError as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
    except (EOFError, KeyboardInterrupt):
        sys.exit(cancelled())
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        print('Docker-Netzwerkdaten oder lokale Ablage konnten nicht sicher verarbeitet werden.', file=sys.stderr)
        sys.exit(1)
