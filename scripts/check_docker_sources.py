#!/usr/bin/env python3
"""Read-only controller-side checks. Never print rendered Compose/env data."""

import fnmatch
import ipaddress
import json
from pathlib import Path
import subprocess
import sys

try:
    import yaml
except ImportError:
    print('FEHLER: PyYAML fehlt im Python des Ansible-Controllers.')
    sys.exit(1)


class DuplicateKey(ValueError):
    pass


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        seen = set()
        # Check explicit keys before expanding YAML merges. Explicit overrides
        # of inherited anchor keys remain legal; repeated explicit keys do not.
        for key, _ in node.value:
            if key.tag == 'tag:yaml.org,2002:merge':
                continue
            value = self.construct_object(key, deep=deep)
            if value in seen:
                raise DuplicateKey(f'Doppelter YAML-Schluessel in Zeile {key.start_mark.line + 1}.')
            seen.add(value)
        self.flatten_mapping(node)
        return super().construct_mapping(node, deep=deep)


def parse_address(raw):
    if not isinstance(raw, str) or '%' in raw:
        raise ValueError('IP-Adresse muss ohne Zonenkennung angegeben sein.')
    return ipaddress.ip_address(raw)


def check_address(address, pools, location, name, error):
    matching = [(network, reserved) for network, reserved in pools if address in network]
    if len(matching) != 1:
        error(f'{location}: feste IPv{address.version}-Adresse passt nicht eindeutig zu einem Subnetz in {name}.')
        return
    network, reserved = matching[0]
    if (
        address in reserved
        or address == network.network_address
        or (address.version == 4 and address == network.broadcast_address)
    ):
        error(f'{location}: feste IPv{address.version}-Adresse in {name} ist reserviert.')


def docker_pools(pools):
    if not isinstance(pools, list) or not pools:
        raise ValueError('IPAM.Config fehlt.')
    parsed = []
    for pool in pools:
        subnet, gateway = pool['Subnet'], pool['Gateway']
        if not isinstance(subnet, str) or '%' in subnet:
            raise ValueError('Subnetz fehlt oder ist ungueltig.')
        network = ipaddress.ip_network(subnet)
        auxiliary = pool.get('AuxiliaryAddresses', {})
        reserved = {parse_address(raw) for raw in [gateway, *auxiliary.values()]}
        if any(address not in network for address in reserved):
            raise ValueError('Reservierte Adresse passt nicht zum Subnetz.')
        if any(network.overlaps(other) for other, _ in parsed):
            raise ValueError('Ueberlappende IPAM-Pools.')
        parsed.append((network, reserved))
    return parsed


def check_live(config, emit):
    errors = 0

    def error(message):
        nonlocal errors
        errors += 1
        emit('FEHLER: ' + message)

    for name, assignments in config['pending'].items():
        try:
            observed = json.loads(config['live_ipam'][name])
            if observed['Name'] != name:
                raise ValueError('Docker hat den Namen nicht exakt aufgeloest.')
            pools = docker_pools(observed['Pools'])
        except (ValueError, TypeError, KeyError, AttributeError):
            error(f'{name}: IPAM-Daten des exakt benannten externen Netzes fehlen oder sind unbrauchbar.')
            continue
        for location, raw in assignments:
            check_address(ipaddress.ip_address(raw), pools, location, name, error)
    if not errors:
        emit('GEPRUEFT: feste Adressen in externen Netzen anhand der Docker-IPAM-Daten.')
    return 1 if errors else 0


def check(config, emit=print, pending=None):
    errors = 0
    warnings = 0

    def error(message):
        nonlocal errors
        errors += 1
        emit('FEHLER: ' + message)

    def warn(message):
        nonlocal warnings
        warnings += 1
        emit('WARNUNG: ' + message)

    host = config['host']
    base = Path(config['base']) / host
    if not base.is_dir():
        error('Compose-Quellverzeichnis fuer diesen Host fehlt.')
        return 1
    desired = {}
    absent = set()
    imported = {network['name']: network['pools'] for network in config.get('external_ipam', [])}
    ranges = []
    for item in config['networks']:
        name = item['name']
        if item.get('state', 'present') == 'absent':
            absent.add(name)
            continue
        families = [(4, '')]
        if str(item.get('enable_ipv6', False)).lower() in ('true', 'yes', '1', 'on'):
            families.append((6, 'ipv6_'))
        desired[name] = []
        for version, prefix in families:
            network = ipaddress.ip_network(item[prefix + 'subnet'])
            gateway = ipaddress.ip_address(item[prefix + 'gateway'])
            desired[name].append((network, {gateway}))
            for other_name, other in ranges:
                if other.version == version and network.overlaps(other):
                    error(f'Hostlokal ueberlappende IPAM-Netze: {other_name} / {item["name"]}.')
            ranges.append((item['name'], network))

    files = sorted(
        p
        for p in base.rglob('*')
        if p.is_file() and any(fnmatch.fnmatchcase(p.name, pattern) for pattern in config['patterns'])
    )
    if not files:
        error('Keine Compose-Dateien fuer diesen Host gefunden.')
        return 1
    allocated = {}
    directories = set()
    for path in files:
        label = str(path.relative_to(base))
        if path.parent in directories:
            error(f'{label}: mehrere eigenstaendige Compose-Dateien im selben Projektordner.')
        directories.add(path.parent)
        try:
            # UniqueLoader subclasses yaml.SafeLoader.
            yaml.load(path.read_text(encoding='utf-8'), Loader=UniqueLoader)  # noqa: S506
        except DuplicateKey as exc:
            error(f'{label}: {exc}')
            continue
        except yaml.YAMLError as exc:
            mark = getattr(exc, 'problem_mark', None)
            location = f' (Zeile {mark.line + 1})' if mark else ''
            error(f'{label}: YAML ungueltig{location}; Inhalte bleiben verborgen.')
            continue
        except (OSError, ValueError, TypeError):
            error(f'{label}: Quelldatei konnte nicht sicher gelesen werden.')
            continue
        try:
            # config validates and renders, but does not start/pull containers
            # or inspect/create Docker networks. Resolved secrets stay in RAM.
            proc = subprocess.run(  # noqa: S603 - Run the controller Docker CLI with a separate Compose file argument.
                ['docker', 'compose', '-f', str(path.resolve()), 'config', '--format', 'json'],  # noqa: S607
                cwd=path.parent,
                capture_output=True,
                text=True,
                timeout=60,
            )
        except (OSError, subprocess.TimeoutExpired):
            error(f'{label}: Docker Compose CLI fehlt oder Zeitlimit erreicht.')
            continue
        if proc.returncode:
            error(
                f'{label}: docker compose config fehlgeschlagen (Code {proc.returncode}); Rohfehler wegen '
                'moeglicher Secrets nicht ausgegeben.'
            )
            continue
        if proc.stderr.strip():
            warn(
                f'{label}: Compose meldet Warnungen; Rohtext wegen moeglicher Secrets verborgen. Lokal mit '
                'config -q pruefen.'
            )
            # Missing interpolation variables produce only a Compose warning.
            # Treat this as a failed preflight rather than accepting empty values.
            error(f'{label}: Compose-Warnungen muessen vor einem sauberen Prueflauf geklaert werden.')
        try:
            rendered = json.loads(proc.stdout)
            networks = rendered.get('networks', {})
            for service, definition in rendered.get('services', {}).items():
                for key, assignment in (definition.get('networks') or {}).items():
                    assignment = assignment or {}
                    net = networks[key]
                    external = net.get('external', False)
                    name = net.get('name', key)
                    fixed = {version: assignment.get(f'ipv{version}_address') for version in (4, 6)}
                    if external:
                        has_fixed = any(fixed.values())
                        if name in absent:
                            error(f'{label}/{service}: externes Netz {name} ist mit state: absent definiert.')
                            continue
                        if has_fixed and (not isinstance(net.get('name'), str) or not name):
                            error(f'{label}/{service}: aufgeloester Name fuer externes Netz mit fester Adresse fehlt.')
                            continue
                        if name not in desired and name not in imported and not has_fixed:
                            warn(f'{label}: externes Netz {name} nicht in docker_networks; IPAM nicht geprueft.')
                        ipam = desired.get(name, [])
                        if has_fixed and name in imported:
                            ipam = docker_pools(
                                [
                                    {
                                        'Subnet': pool['subnet'],
                                        'Gateway': pool['gateway'],
                                        'AuxiliaryAddresses': dict(enumerate(pool.get('aux_addresses', []))),
                                    }
                                    for pool in imported[name]
                                ]
                            )
                        allocation_scope = ('external', name)
                    else:
                        ipam = []
                        for pool in net.get('ipam', {}).get('config', []):
                            network = ipaddress.ip_network(pool['subnet'])
                            gateway = ipaddress.ip_address(pool['gateway']) if pool.get('gateway') else None
                            ipam.append((network, {gateway}))
                        allocation_scope = (str(path.parent), key)
                    location = f'{label}/{service}'
                    for version, raw in fixed.items():
                        if not raw:
                            continue
                        address = parse_address(raw)
                        if address.version != version:
                            error(f'{label}/{service}: IPv{version}-Adresse hat falsche Adressfamilie.')
                            continue
                        if external and name not in desired and name not in imported and pending is not None:
                            pending.setdefault(name, []).append((location, str(address)))
                        elif not any(network.version == version for network, _ in ipam):
                            error(f'{location}: kein explizites IPv{version}-Subnetz fuer feste Adresse in {name}.')
                        else:
                            check_address(address, ipam, location, name, error)
                        allocation_key = (allocation_scope, address)
                        if allocation_key in allocated:
                            error(
                                f'{label}/{service}: feste IPv{version}-Adresse in {name} bereits durch '
                                f'{allocated[allocation_key]} belegt.'
                            )
                        allocated[allocation_key] = location
        except (ValueError, TypeError, KeyError, AttributeError):
            error(f'{label}: gerenderte Netzwerkdaten ungueltig; Inhalte bleiben verborgen.')
            continue
        emit(f'GEPRUEFT: {label}')
    emit(f'{host}: {len(files)} Compose-Dateien; {errors} Fehler; {warnings} Warnungen.')
    if pending and not errors:
        emit('Feste Adressen in externen Netzen werden noch anhand der Docker-IPAM-Daten geprueft.')
    return 1 if errors else 0


def main():
    config = json.load(sys.stdin)
    if config.get('mode') == 'live':
        return check_live(config, print)
    pending = {} if config.get('collect_external') else None
    status = check(config, pending=pending)
    if status == 0 and pending:
        # Ansible keeps stderr under no_log; stdout is the operator report.
        json.dump(pending, sys.stderr)
    return status


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception:
        # Config/parser exceptions can contain secrets. Do not print tracebacks.
        print('FEHLER: Pruefeingabe oder interne Auswertung ungueltig; keine Konfigurationsinhalte ausgegeben.')
        sys.exit(1)
