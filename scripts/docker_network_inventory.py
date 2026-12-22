#!/usr/bin/env python3
"""Read-only Docker observations; send only normalized, allowlisted fields off-host."""

import ipaddress
import json
import re
import subprocess
import sys


NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,252}\Z')
NETWORK_ID = re.compile(r'[0-9a-f]{64}\Z')
DRIVER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z')
INTERFACE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,14}\Z')
RESERVED = {'bridge', 'host', 'none', 'ingress', 'docker_gwbridge'}
SAFE_OPTIONS = {
    'bridge': {
        'com.docker.network.bridge.name': INTERFACE,
        'com.docker.network.bridge.enable_ip_masquerade': re.compile(r'true|false'),
        'com.docker.network.bridge.enable_icc': re.compile(r'true|false'),
        'com.docker.network.bridge.gateway_mode_ipv4': re.compile(r'nat|nat-unprotected|routed|isolated'),
        'com.docker.network.bridge.gateway_mode_ipv6': re.compile(r'nat|nat-unprotected|routed|isolated'),
        'com.docker.network.driver.mtu': re.compile(r'[0-9]{1,6}'),
    },
    'macvlan': {'parent': INTERFACE, 'macvlan_mode': re.compile(r'bridge|private|vepa|passthru|source')},
    'ipvlan': {
        'parent': INTERFACE,
        'ipvlan_mode': re.compile(r'l2|l3|l3s'),
        'ipvlan_flag': re.compile(r'bridge|private|vepa'),
    },
}


class ObservationError(ValueError):
    """Only fixed, value-free explanations are logged."""


def valid_name(value):
    return isinstance(value, str) and NAME.fullmatch(value) is not None


def string_map(value):
    if value is None:
        return {}
    if not isinstance(value, dict) or not all(
        isinstance(key, str) and isinstance(val, str) for key, val in value.items()
    ):
        raise ObservationError('Invalid Docker metadata')
    return value


def ip_value(raw, subnet=None):
    if not isinstance(raw, str) or '%' in raw:
        raise ObservationError('Invalid IPAM address')
    value = ipaddress.ip_address(raw)
    if subnet is not None and value not in subnet:
        raise ObservationError('IPAM address outside its pool')
    return str(value)


def normalize_pool(raw):
    subnet = raw['Subnet']
    if not isinstance(subnet, str) or '%' in subnet:
        raise ObservationError('Invalid IPAM subnet')
    network = ipaddress.ip_network(subnet)
    pool = {'subnet': str(network)}
    if raw.get('Gateway'):
        pool['gateway'] = ip_value(raw['Gateway'], network)
    if raw.get('IPRange'):
        ip_range = raw['IPRange']
        if not isinstance(ip_range, str) or '%' in ip_range or not ipaddress.ip_network(ip_range).subnet_of(network):
            raise ObservationError('Invalid IPAM allocation range')
        pool['ip_range'] = str(ipaddress.ip_network(ip_range))
    auxiliary = string_map(raw.get('AuxiliaryAddresses'))
    if auxiliary:
        # Docker aux keys are user-defined. Store the reserved IPs only.
        pool['aux_addresses'] = sorted(ip_value(address, network) for address in auxiliary.values())
    return pool


def normalize(raw):
    name = raw['Name']
    if not valid_name(name):
        raise ObservationError('Invalid Docker network name')
    labels = string_map(raw.get('Labels'))
    if (
        name in RESERVED
        or raw.get('Ingress')
        or raw.get('ConfigOnly')
        or any(key.startswith(('com.docker.compose.', 'com.docker.swarm.', 'com.docker.stack.')) for key in labels)
    ):
        return {'excluded': True}
    driver = raw['Driver']
    ipam = raw['IPAM']
    ipam_driver = ipam['Driver']
    scope = raw['Scope']
    if not all(isinstance(value, str) and DRIVER.fullmatch(value) for value in (driver, ipam_driver, scope)):
        raise ObservationError('Invalid network driver or scope')
    flags = {
        key: raw.get(field, default)
        for key, field, default in (
            ('ipv4', 'EnableIPv4', True),
            ('ipv6', 'EnableIPv6', False),
            ('internal', 'Internal', False),
            ('attachable', 'Attachable', False),
        )
    }
    if not all(type(value) is bool for value in flags.values()):
        raise ObservationError('Invalid Docker network flags')
    pools = sorted(
        (normalize_pool(pool) for pool in (ipam.get('Config') or [])),
        key=lambda pool: (ipaddress.ip_network(pool['subnet']).version, pool['subnet']),
    )
    for index, pool in enumerate(pools):
        network = ipaddress.ip_network(pool['subnet'])
        if not flags[f'ipv{network.version}'] or any(
            network.overlaps(ipaddress.ip_network(other['subnet'])) for other in pools[:index]
        ):
            raise ObservationError('Inconsistent or overlapping IPAM pools')
    options = string_map(raw.get('Options'))
    safe = {
        key: value
        for key, value in options.items()
        if key in SAFE_OPTIONS.get(driver, {}) and SAFE_OPTIONS[driver][key].fullmatch(value)
    }
    if driver in {'macvlan', 'ipvlan'} and 'parent' in safe:
        suffix = safe['parent'].rsplit('.', 1)[-1]
        if suffix.isdecimal() and 1 <= int(suffix) <= 4094:
            safe['vlan_id'] = int(suffix)
    spec = {
        'name': name,
        'driver': driver,
        'scope': scope,
        'ipam_driver': ipam_driver,
        **flags,
        'pools': pools,
        'options': safe,
        'unrepresented': bool(
            labels
            or options.keys() - safe.keys()
            or ipam.get('Options')
            or (raw.get('ConfigFrom') or {}).get('Network')
        ),
    }
    containers = sorted(
        {container['Name'] for container in (raw.get('Containers') or {}).values() if valid_name(container.get('Name'))}
    )
    return {'network': spec, 'containers': containers}


def docker(*args):
    result = subprocess.run(  # noqa: S603
        ['docker', 'network', *args],  # noqa: S607
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    if result.returncode:
        raise ObservationError('Docker network read failed')
    return result.stdout


def inspect_ids(ids):
    for network_id in ids:
        if not NETWORK_ID.fullmatch(network_id):
            raise ObservationError('Invalid Docker network ID')
        rows = json.loads(docker('inspect', '--', network_id))
        if not isinstance(rows, list) or len(rows) != 1 or rows[0]['Id'] != network_id:
            raise ObservationError('Docker returned a different network ID')
        yield rows[0]


def collect(names):
    if names:
        observations = {}
        for name in names:
            if not valid_name(name):
                raise ObservationError('Invalid requested network name')
            ids = docker('ls', '--no-trunc', '--quiet', '--filter', f'name=^{re.escape(name)}$').split()
            rows = list(inspect_ids(ids))
            if len(rows) > 1 or any(row['Name'] != name for row in rows):
                raise ObservationError('Docker did not resolve an exact unique name')
            observations[name] = normalize(rows[0]) if rows else None
        return observations

    observations = {}
    for raw in inspect_ids(docker('ls', '--no-trunc', '--quiet').split()):
        try:
            entry = normalize(raw)
        except (ValueError, KeyError, TypeError, AttributeError):
            if not valid_name(raw.get('Name')):
                raise ObservationError('Unusable Docker network metadata') from None
            entry = {'invalid': True}
        if 'excluded' not in entry:
            if raw['Name'] in observations:
                raise ObservationError('Duplicate Docker network name')
            observations[raw['Name']] = entry
    return observations


if __name__ == '__main__':
    try:
        json.dump(collect(sys.argv[1:]), sys.stdout)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        print('Docker-Netzwerkdaten konnten nicht sicher gelesen werden.', file=sys.stderr)
        sys.exit(1)
