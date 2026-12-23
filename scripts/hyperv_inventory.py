"""Read optional Hyper-V inventory data using the controller's WinRM configuration."""

from configparser import ConfigParser, Error as IniError
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from uuid import UUID

from host_retire_state import dynamic_block


class HyperVInventoryError(ValueError):
    pass


HOST_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]*')
DNS_NAME = re.compile(
    r'(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?'
)
GROUP_NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')


def endpoints(config, static):
    sources = config.get('hyperv_sources', {})
    if not isinstance(sources, dict):
        raise HyperVInventoryError('hyperv_sources must map static Windows inventory hosts to source options')
    mapping_host = config.get('hyperv_mapping_host', '')
    if not isinstance(mapping_host, str):
        raise HyperVInventoryError('hyperv_mapping_host must be an inventory host name')
    results = {}
    for name in sorted(set(sources) | ({mapping_host} if sources and mapping_host else set()), key=str):
        if not isinstance(name, str) or not HOST_NAME.fullmatch(name) or name not in static:
            raise HyperVInventoryError('Each Hyper-V source and mapping host must be an exact static inventory host')
        options = sources.get(name)
        if options is None:
            options = {}
        if not isinstance(options, dict) or set(options) - {'account'}:
            raise HyperVInventoryError(f'{name}: only the optional Hyper-V account reference is supported')
        account = options.get('account', '')
        if not isinstance(account, str) or account and not GROUP_NAME.fullmatch(account):
            raise HyperVInventoryError(f'{name}: invalid Hyper-V account reference')
        results[name] = {
            'account': account,
            'read_vms': name in sources,
            'read_mapping': not mapping_host or name == mapping_host,
        }
    return results


def fetch(root, selected):
    ansible = shutil.which('ansible-playbook')
    if not ansible:
        raise HyperVInventoryError('ansible-playbook is required for Hyper-V inventory')
    with tempfile.TemporaryDirectory(prefix='.hyperv-read-', dir=root) as work_dir:
        work = Path(work_dir)
        request = work / 'request.json'
        request.write_text(
            json.dumps({'hyperv_inventory_endpoints': selected, 'hyperv_inventory_output_dir': str(work)}),
            encoding='utf-8',
        )
        command = [
            ansible,
            '-i',
            str(root / 'inventory'),
            str(root / 'playbooks/windows/read_hyperv_inventory.yml'),
            '--limit',
            ','.join(selected),
            '-e',
            '@' + str(request),
        ]
        try:
            result = subprocess.run(  # noqa: S603 - Resolved Ansible executable and a fixed argument layout.
                command,
                cwd=root,
                env={**os.environ, 'ANSIBLE_NOCOLOR': '1'},
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=300,
            )
        except subprocess.TimeoutExpired as exc:
            raise HyperVInventoryError('The Hyper-V inventory read timed out') from exc
        data = {}
        for name in selected:
            path = work / f'{name}.json'
            if not path.is_file():
                raise HyperVInventoryError(
                    f'{name}: no Hyper-V inventory response. Check WinRM, Get-VM and INI access.'
                )
            data[name] = json.loads(path.read_text(encoding='utf-8'))
        if result.returncode:
            raise HyperVInventoryError('Ansible reported an incomplete Hyper-V inventory read')
        return data


def mappings(ini, source):
    parser = ConfigParser(interpolation=None)
    try:
        parser.read_string(ini.lstrip('\ufeff'))
    except IniError as exc:
        raise HyperVInventoryError(f'{source}: invalid Hyper-V INI') from exc
    if parser.defaults():
        raise HyperVInventoryError(f'{source}: Hyper-V INI requires explicit VM sections')
    result = {}
    for section in parser.sections():
        vm_id = str(UUID(section))
        entry = parser[section]
        name, dns_name = entry.get('name', ''), entry.get('dns', '')
        groups = [group.strip() for group in entry.get('groups', '').split(',') if group.strip()]
        if (
            vm_id in result
            or set(entry) - {'name', 'dns', 'groups'}
            or not HOST_NAME.fullmatch(name)
            or not DNS_NAME.fullmatch(dns_name)
            or any(not GROUP_NAME.fullmatch(group) or group in {'all', 'ungrouped'} for group in groups)
        ):
            raise HyperVInventoryError(f'{source}: invalid or duplicate mapping for VM {vm_id}')
        result[vm_id] = (name, dns_name.lower(), sorted(set(groups) | {'hyperv_guests'}))
    return result


def collect(root, config, static, retired=()):
    selected = endpoints(config, static)
    if not selected:
        return {}, {}, []
    responses = fetch(root, selected)
    mapping_host = config.get('hyperv_mapping_host')
    mappings_by_host = {
        name: mappings(responses[name]['ini'], name) for name, options in selected.items() if options['read_mapping']
    }
    hosts, memberships, skipped = {}, {}, []
    guest_ids, guest_names, guest_addresses = set(), set(), set()
    for name, options in selected.items():
        if not options['read_vms']:
            continue
        source_mapping = mappings_by_host[mapping_host or name]
        for vm in responses[name]['vms']:
            vm_id = str(UUID(vm['id']))
            mapped = source_mapping.get(vm_id)
            blocked = dynamic_block(retired, mapped[0] if mapped else None, ['hyperv', name, vm_id])
            if blocked:
                skipped.append({'hyperv_source': name, 'vm_id': vm_id, 'vm_name': vm['name'], 'reason': blocked})
                continue
            if vm_id in guest_ids:
                raise HyperVInventoryError(f'VM {vm_id} appears on multiple Hyper-V sources')
            guest_ids.add(vm_id)
            if vm_id not in source_mapping:
                skipped.append({'hyperv_source': name, 'vm_id': vm_id, 'vm_name': vm['name']})
                continue
            inventory_name, address, groups = source_mapping[vm_id]
            if inventory_name.casefold() in guest_names or address in guest_addresses:
                raise HyperVInventoryError(f'Duplicate Hyper-V inventory name or address for VM {vm_id}')
            guest_names.add(inventory_name.casefold())
            guest_addresses.add(address)
            hosts[inventory_name] = {
                'ansible_host': address,
                'inventory_dns_name': address,
                'inventory_ip_source': 'hyperv_ini',
                'hyperv_source': name,
                'hyperv_vm_id': vm_id,
                'hyperv_vm_name': vm['name'],
                'hyperv_vm_state': vm['state'],
            }
            for group in groups:
                memberships.setdefault(group, {'hosts': {}})['hosts'][inventory_name] = {}
    return hosts, memberships, sorted(skipped, key=lambda row: (row['hyperv_source'], row['vm_id']))
