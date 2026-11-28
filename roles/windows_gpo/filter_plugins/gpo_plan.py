"""Compile typed, environment-neutral GPO profiles; no inventory discovery or I/O."""
import ipaddress
import re
import uuid

# Settings with None/missing values remain unmanaged. False is an explicit value.
CATALOG = {
    'winrm_basic': (r'HKLM\Software\Policies\Microsoft\Windows\WinRM\Service', 'AllowBasic'),
    'winrm_unencrypted': (r'HKLM\Software\Policies\Microsoft\Windows\WinRM\Service', 'AllowUnencryptedTraffic'),
    'smb_client_signing': (r'HKLM\SYSTEM\CurrentControlSet\Services\LanmanWorkstation\Parameters', 'RequireSecuritySignature'),
    'smb_server_signing': (r'HKLM\SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters', 'RequireSecuritySignature'),
}
NTLM_KEY = r'HKLM\SYSTEM\CurrentControlSet\Control\Lsa\MSV1_0'
LSA = r'HKLM\SYSTEM\CurrentControlSet\Control\Lsa'
DEFENDER = r'HKLM\Software\Policies\Microsoft\Windows Defender\Real-Time Protection'
RDP = r'HKLM\Software\Policies\Microsoft\Windows NT\Terminal Services'
FIREWALL = r'HKLM\Software\Policies\Microsoft\WindowsFirewall'
LAPS = r'HKLM\Software\Microsoft\Windows\CurrentVersion\Policies\LAPS'
FVE = r'HKLM\Software\Policies\Microsoft\FVE'
POWERSHELL = r'HKLM\Software\Policies\Microsoft\Windows\PowerShell'
NTLM_MODES = {'allow': 0, 'audit': 1, 'deny': 2}

CATALOG.update({
    'disable_lm_hashes': (LSA, 'NoLMHash'),
    'restrict_anonymous': (LSA, 'RestrictAnonymous'),
    'restrict_anonymous_sam': (LSA, 'RestrictAnonymousSAM'),
    'force_advanced_audit': (LSA, 'SCENoApplyLegacyAuditPolicy'),
    'rdp_nla': (RDP, 'UserAuthentication'),
    'rdp_disable_password_saving': (RDP, 'DisablePasswordSaving'),
    'updates_exclude_drivers': (
        r'HKLM\Software\Policies\Microsoft\Windows\WindowsUpdate', 'ExcludeWUDriversInQualityUpdate'),
})
INVERTED = {
    'defender_behavior_monitoring': (DEFENDER, 'DisableBehaviorMonitoring'),
    'defender_scan_downloads': (DEFENDER, 'DisableIOAVProtection'),
    'defender_on_access_protection': (DEFENDER, 'DisableOnAccessProtection'),
    'rdp_enabled': (RDP, 'fDenyTSConnections'),
}
MODES = {
    'ntlm_outgoing': (NTLM_KEY, 'RestrictSendingNTLMTraffic', NTLM_MODES),
    'lan_manager_authentication': (
        LSA, 'LmCompatibilityLevel', {'ntlmv2_only': 3, 'refuse_lm_and_ntlmv1': 5}),
    'powershell_execution_policy': (
        POWERSHELL, 'ExecutionPolicy', {'remote_signed': 'RemoteSigned', 'all_signed': 'AllSigned'}),
}
DOMAIN_ONLY = {'ldap_server_signing', 'laps_ad', 'bitlocker_ad_escrow'}
COMPOUND = {'firewall_baseline'} | DOMAIN_ONLY


def entry(feature, key, name, value):
    setting = {'feature': feature, 'key': key, 'name': name, 'value': value}
    if isinstance(value, str):
        setting['type'] = 'String'
    else:
        setting['type'] = 'DWord'
    return setting


def encode_switch(feature, value, key, name, *, inverted=False):
    if type(value) is not bool:
        raise ValueError(f'{feature} requires a boolean')
    return entry(feature, key, name, int(value != inverted))


def bounded_int(value, low, high, field):
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f'{field} must be an integer from {low} through {high}')
    return int(value)


def compile_compound(feature, value):
    if feature == 'laps_ad':
        if not isinstance(value, dict) or set(value) != {
            'password_length', 'password_complexity', 'history_size',
            'post_authentication_actions', 'post_authentication_reset_hours',
        }:
            raise ValueError('Set the complete Windows LAPS AD profile')
        data = {
            'BackupDirectory': 2,
            'ADPasswordEncryptionEnabled': 1,
            'PasswordLength': bounded_int(value['password_length'], 8, 64, 'LAPS password length'),
            'PasswordComplexity': bounded_int(value['password_complexity'], 1, 5, 'LAPS password complexity'),
            'ADEncryptedPasswordHistorySize': bounded_int(value['history_size'], 0, 12, 'LAPS history size'),
            'PostAuthenticationResetDelay': bounded_int(value['post_authentication_reset_hours'], 0, 24, 'LAPS reset hours'),
        }
        action = value['post_authentication_actions']
        if isinstance(action, bool) or not isinstance(action, int) or action not in (1, 3, 5, 11):
            raise ValueError('Use a supported Windows LAPS post-authentication action')
        data['PostAuthenticationActions'] = int(action)
        return [entry(feature, LAPS, name, datum) for name, datum in data.items()]
    if value is not True:
        raise ValueError(f'{feature} accepts true or an unmanaged null')
    if feature == 'ldap_server_signing':
        return [entry(feature, r'HKLM\SYSTEM\CurrentControlSet\Services\NTDS\Parameters', 'LDAPServerIntegrity', 2)]
    if feature == 'bitlocker_ad_escrow':
        return [entry(feature, FVE, name, 1) for name in (
            'OSRecovery', 'OSActiveDirectoryBackup', 'OSActiveDirectoryInfoToStore', 'OSRequireActiveDirectoryBackup')]
    return [entry(feature, FIREWALL + '\\' + profile, name, setting)
            for profile in ('DomainProfile', 'PrivateProfile', 'PublicProfile')
            for name, setting in (('EnableFirewall', 1), ('DefaultInboundAction', 1), ('DefaultOutboundAction', 0))]


def compile_settings(settings, transports, scope):
    if not isinstance(settings, dict) or set(settings) - CATALOG.keys() - INVERTED.keys() - MODES.keys() - COMPOUND:
        raise ValueError('Unknown GPO setting')
    values = []
    for feature, value in settings.items():
        if value is None or (feature == 'ntlm_outgoing' and value == 'unmanaged'):
            continue
        if feature in DOMAIN_ONLY and scope == 'workgroup':
            raise ValueError(f'{feature} requires an Active Directory target')
        if scope == 'workgroup' and feature == 'winrm_basic' and value is False and 'basic' in transports:
            raise ValueError('Verify an alternative WinRM connection before disabling Basic')
        if feature in CATALOG:
            values.append(encode_switch(feature, value, *CATALOG[feature]))
        elif feature in INVERTED:
            values.append(encode_switch(feature, value, *INVERTED[feature], inverted=True))
        elif feature in MODES:
            key, name, modes = MODES[feature]
            if not isinstance(value, str) or value not in modes:
                raise ValueError(f'Invalid {feature} mode')
            if feature == 'ntlm_outgoing' and value == 'deny' and (
                not transports or any(t not in ('kerberos', 'certificate') for t in transports)
            ):
                raise ValueError('Prepare and verify a non-NTLM management path before denying NTLM')
            if feature == 'powershell_execution_policy':
                values.append(entry(feature, key, 'EnableScripts', 1))
            values.append(entry(feature, key, name, modes[value]))
        else:
            values.extend(compile_compound(feature, value))
    return values


def initial_backup(value):
    if not isinstance(value, dict) or set(value) != {'path', 'id'}:
        raise ValueError('Provide the reviewed GPO backup directory and exact backup id')
    path = value['path']
    if (not isinstance(path, str) or not re.fullmatch(r'[A-Za-z]:\\[^<>:"|?*\x00-\x1f]+', path)
            or '..' in re.split(r'[\\/]', path) or '/' in path):
        raise ValueError('Use a fully qualified local GPO backup directory on the management host')
    identity = value['id']
    if not isinstance(identity, str) or not re.fullmatch(r'[a-fA-F0-9-]{36}', identity):
        raise ValueError('Use the explicit GUID of the reviewed GPO backup')
    return {'path': path, 'id': str(uuid.UUID(identity))}


def plan(profiles, prefix='Ansible: ', transport='ntlm', scope='domain'):
    if not isinstance(prefix, str) or not prefix.strip() or len(prefix) > 80 or re.search(r'[\x00-\x1f]', prefix):
        raise ValueError('A short, printable GPO prefix is required')
    if not isinstance(profiles, list) or len(profiles) > 40:
        raise ValueError('A bounded list of GPO profiles is required')
    if scope not in ('domain', 'workgroup'):
        raise ValueError('Use a domain or workgroup policy scope')
    raw_transports = transport if isinstance(transport, list) else [transport]
    if any(not isinstance(value, str) for value in raw_transports):
        raise ValueError('Invalid WinRM transport')
    transports = [value.lower() for value in raw_transports]
    output = []
    ids = set()
    names = set()
    local_keys = set()
    for profile in profiles:
        if not isinstance(profile, dict) or set(profile) - {'id', 'name', 'settings', 'initial_backup'}:
            raise ValueError('Unknown GPO profile fields')
        identity = profile.get('id', '')
        name = profile.get('name', '')
        if not isinstance(identity, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', identity):
            raise ValueError('Stable GPO profile id required')
        if not isinstance(name, str) or not name.strip() or len(name) > 100 or re.search(r'[\x00-\x1f]', name):
            raise ValueError('Printable GPO topic name required')
        full = prefix + name
        if identity in ids or full.casefold() in names:
            raise ValueError('Duplicate GPO profile')
        ids.add(identity)
        names.add(full.casefold())
        values = compile_settings(profile.get('settings', {}), transports, scope)
        if scope == 'workgroup':
            for value in values:
                key = (value['key'].casefold(), value['name'].casefold())
                if key in local_keys:
                    raise ValueError('Select only one Workgroup profile per setting')
                local_keys.add(key)
        topic = {'id': identity, 'name': full, 'values': values}
        if profile.get('initial_backup') is not None:
            if scope != 'domain':
                raise ValueError('An initial GPO backup requires a domain GPO')
            topic['initial_backup'] = initial_backup(profile['initial_backup'])
        if values or 'initial_backup' in topic:
            output.append(topic)
    return {'schema': 1, 'profiles': output}


def winrm_https_firewall(config):
    if not isinstance(config, dict):
        raise ValueError('WinRM HTTPS firewall configuration must be a mapping')
    if not config:
        return {}
    if set(config) != {'gpo_name', 'remote_addresses'}:
        raise ValueError('Set the existing GPO name and the permitted controller addresses')

    name = config['gpo_name']
    if not isinstance(name, str) or not name or name != name.strip() or len(name) > 200 or re.search(r'[\\\x00-\x1f\x7f]', name):
        raise ValueError('The WinRM HTTPS firewall requires an unqualified GPO display name')

    sources = config['remote_addresses']
    if not isinstance(sources, list) or not 1 <= len(sources) <= 64:
        raise ValueError('Specify 1 to 64 IPv4/IPv6 controller addresses or networks')
    addresses = set()
    for source in sources:
        if not isinstance(source, str) or not re.fullmatch(r'[0-9a-fA-F.:]+(?:/[0-9]{1,3})?', source):
            raise ValueError('WinRM HTTPS sources must be explicit IP addresses or CIDR networks')
        try:
            network = ipaddress.ip_network(source)
        except ValueError:
            raise ValueError('Invalid WinRM HTTPS source address or CIDR network') from None
        if network.prefixlen == 0 or network.network_address.is_unspecified:
            raise ValueError('WinRM HTTPS must be limited to explicit controller sources')
        addresses.add(str(network.network_address) if network.num_addresses == 1 else str(network))
    return {'gpo_name': name, 'remote_addresses': sorted(addresses)}


class FilterModule:
    def filters(self):
        return {'windows_gpo_plan': plan, 'windows_gpo_winrm_https_plan': winrm_https_firewall}
