"""Compile typed, environment-neutral GPO profiles; no inventory discovery or I/O."""

import ipaddress
import re
import uuid

# Settings with None/missing values remain unmanaged. False is an explicit value.
CATALOG = {
    'winrm_basic': (r'HKLM\Software\Policies\Microsoft\Windows\WinRM\Service', 'AllowBasic'),
    'winrm_unencrypted': (r'HKLM\Software\Policies\Microsoft\Windows\WinRM\Service', 'AllowUnencryptedTraffic'),
    'smb_client_signing': (
        r'HKLM\SYSTEM\CurrentControlSet\Services\LanmanWorkstation\Parameters',
        'RequireSecuritySignature',
    ),
    'smb_server_signing': (
        r'HKLM\SYSTEM\CurrentControlSet\Services\LanmanServer\Parameters',
        'RequireSecuritySignature',
    ),
}
NTLM_KEY = r'HKLM\SYSTEM\CurrentControlSet\Control\Lsa\MSV1_0'
LSA = r'HKLM\SYSTEM\CurrentControlSet\Control\Lsa'
DEFENDER = r'HKLM\Software\Policies\Microsoft\Windows Defender\Real-Time Protection'
RDP = r'HKLM\Software\Policies\Microsoft\Windows NT\Terminal Services'
FIREWALL = r'HKLM\Software\Policies\Microsoft\WindowsFirewall'
LAPS = r'HKLM\Software\Microsoft\Windows\CurrentVersion\Policies\LAPS'
FVE = r'HKLM\Software\Policies\Microsoft\FVE'
POWERSHELL = r'HKLM\Software\Policies\Microsoft\Windows\PowerShell'
SCHANNEL_PROTOCOLS = r'HKLM\SYSTEM\CurrentControlSet\Control\SecurityProviders\SCHANNEL\Protocols'
CIPHER_POLICY = r'HKLM\Software\Policies\Microsoft\Cryptography\Configuration\SSL\00010002'
SECURITY_POLICY_AREAS = tuple(
    area.casefold()
    for area in (
        r'HKLM\Software\Policies\Microsoft\Windows Defender',
        r'HKLM\Software\Policies\Microsoft\FVE',
        r'HKLM\Software\Policies\Microsoft\Biometrics',
        r'HKLM\Software\Policies\Microsoft\PassportForWork',
        r'HKLM\Software\Policies\Microsoft\Cryptography\AutoEnrollment',
        r'HKLM\Software\Policies\Microsoft\Windows\System',
        r'HKLM\Software\Policies\Microsoft\Windows\WindowsUpdate',
        r'HKLM\Software\Policies\Microsoft\Power\PowerSettings',
        r'HKLM\Software\Policies\Microsoft\Windows NT\Terminal Services',
        r'HKLM\Software\Policies\Microsoft\Windows\FileHistory',
        r'HKLM\Software\Policies\Microsoft\Windows\OneDrive',
        r'HKLM\Software\Policies\Microsoft\Windows\Windows Search',
        r'HKLM\Software\Policies\Microsoft\Windows\WinRM\Service\WinRS',
        r'HKLM\Software\Policies\Mozilla\Firefox',
        r'HKLM\Software\Policies\Microsoft\Windows NT\MitigationOptions',
        r'HKLM\Software\Policies\Microsoft\Edge',
        r'HKLM\Software\Policies\Google\Chrome',
        r'HKLM\Software\Microsoft\Windows\CurrentVersion\Policies\CredUI',
        r'HKLM\Software\Microsoft\Windows\CurrentVersion\WinBio\Credential Provider',
    )
)
NTLM_MODES = {'allow': 0, 'audit': 1, 'deny': 2}

CATALOG.update(
    {
        'disable_lm_hashes': (LSA, 'NoLMHash'),
        'restrict_anonymous': (LSA, 'RestrictAnonymous'),
        'restrict_anonymous_sam': (LSA, 'RestrictAnonymousSAM'),
        'force_advanced_audit': (LSA, 'SCENoApplyLegacyAuditPolicy'),
        'rdp_nla': (RDP, 'UserAuthentication'),
        'rdp_disable_password_saving': (RDP, 'DisablePasswordSaving'),
        'updates_exclude_drivers': (
            r'HKLM\Software\Policies\Microsoft\Windows\WindowsUpdate',
            'ExcludeWUDriversInQualityUpdate',
        ),
    }
)
INVERTED = {
    'defender_behavior_monitoring': (DEFENDER, 'DisableBehaviorMonitoring'),
    'defender_scan_downloads': (DEFENDER, 'DisableIOAVProtection'),
    'defender_on_access_protection': (DEFENDER, 'DisableOnAccessProtection'),
    'rdp_enabled': (RDP, 'fDenyTSConnections'),
}
MODES = {
    'ntlm_outgoing': (NTLM_KEY, 'RestrictSendingNTLMTraffic', NTLM_MODES),
    'lan_manager_authentication': (LSA, 'LmCompatibilityLevel', {'ntlmv2_only': 3, 'refuse_lm_and_ntlmv1': 5}),
    'powershell_execution_policy': (
        POWERSHELL,
        'ExecutionPolicy',
        {'remote_signed': 'RemoteSigned', 'all_signed': 'AllSigned'},
    ),
}
DOMAIN_ONLY = {'ldap_server_signing', 'laps_ad', 'bitlocker_ad_escrow'}
COMPOUND = {'firewall_baseline', 'tls_protocols', 'tls_cipher_suite_order', 'security_registry'} | DOMAIN_ONLY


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


def tls_protocols(feature, protocols):
    if (
        not isinstance(protocols, dict)
        or not protocols
        or set(protocols) - {'tls_1_0', 'tls_1_1', 'tls_1_2', 'tls_1_3'}
    ):
        raise ValueError('Select explicitly named TLS protocol versions')
    values = []
    for protocol, directions in protocols.items():
        if not isinstance(directions, dict) or not directions or set(directions) - {'client', 'server'}:
            raise ValueError('Select TLS client and/or server with a boolean setting')
        version = protocol.removeprefix('tls_').replace('_', '.')
        for direction, enabled in directions.items():
            key = f'{SCHANNEL_PROTOCOLS}\\TLS {version}\\{direction.title()}'
            values.append(encode_switch(feature, enabled, key, 'Enabled'))
    return values


def tls_cipher_suite_order(feature, suites):
    if (
        not isinstance(suites, list)
        or not suites
        or any(not isinstance(suite, str) or not re.fullmatch(r'(?:TLS|SSL)_[A-Z0-9_]+', suite) for suite in suites)
    ):
        raise ValueError('Provide an ordered list of TLS cipher suite names')
    order = ','.join(suites) + ','
    if len(suites) != len(set(suites)) or len(order) > 1023:
        raise ValueError('Cipher suites must be unique and the policy string may contain at most 1023 characters')
    return [entry(feature, CIPHER_POLICY, 'Functions', order)]


def security_registry(feature, settings):
    if not isinstance(settings, list) or not settings or len(settings) > 160:
        raise ValueError('Supply a bounded list of explicit security registry policy values')
    values = []
    for setting in settings:
        if not isinstance(setting, dict) or set(setting) != {'key', 'name', 'value'}:
            raise ValueError('Each security registry policy value requires a key, name and value')
        key, name, value = setting['key'], setting['name'], setting['value']
        if not isinstance(key, str) or not re.fullmatch(r'HKLM(?:\\[A-Za-z0-9 ._(){},-]+)+', key, re.I):
            raise ValueError('Security registry policy keys must be namespaced HKLM paths')
        folded = key.casefold()
        if not any(folded == area or folded.startswith(area + '\\') for area in SECURITY_POLICY_AREAS):
            raise ValueError('Use a supported security registry policy family')
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_. -]{1,128}', name) or not name.strip():
            raise ValueError('Security registry policy values require a literal registry value name')
        if isinstance(value, str):
            if len(value) > 4096 or re.search(r'[\x00-\x1f]', value):
                raise ValueError('Security registry policy strings must be short and printable')
        else:
            value = bounded_int(value, 0, 0xFFFFFFFF, 'Security registry DWORD')
        values.append(entry(feature, key, name, value))
    return values


def compile_compound(feature, value):
    structured = {
        'tls_protocols': tls_protocols,
        'tls_cipher_suite_order': tls_cipher_suite_order,
        'security_registry': security_registry,
    }
    if feature in structured:
        return structured[feature](feature, value)
    if feature == 'laps_ad':
        required = {
            'password_length',
            'password_complexity',
            'history_size',
            'post_authentication_actions',
            'post_authentication_reset_hours',
        }
        optional = {
            'password_age_days',
            'administrator_account',
            'encryption_principal_sid',
            'encryption_principal',
            'backup_dsrm',
            'expiration_protection',
            'passphrase_length',
        }
        if not isinstance(value, dict) or not required <= value.keys() <= required | optional:
            raise ValueError('Set the complete Windows LAPS AD profile using supported keys')
        data = {
            'BackupDirectory': 2,
            'ADPasswordEncryptionEnabled': 1,
            'PasswordLength': bounded_int(value['password_length'], 8, 64, 'LAPS password length'),
            'PasswordComplexity': bounded_int(value['password_complexity'], 1, 8, 'LAPS password complexity'),
            'ADEncryptedPasswordHistorySize': bounded_int(value['history_size'], 0, 12, 'LAPS history size'),
            'PostAuthenticationResetDelay': bounded_int(
                value['post_authentication_reset_hours'], 0, 24, 'LAPS reset hours'
            ),
        }
        action = value['post_authentication_actions']
        if isinstance(action, bool) or not isinstance(action, int) or action not in (1, 3, 5, 11):
            raise ValueError('Use a supported Windows LAPS post-authentication action')
        data['PostAuthenticationActions'] = int(action)
        if 'password_age_days' in value:
            data['PasswordAgeDays'] = bounded_int(value['password_age_days'], 1, 365, 'LAPS password age in days')
        if 'passphrase_length' in value:
            data['PassphraseLength'] = bounded_int(value['passphrase_length'], 3, 10, 'LAPS passphrase length')
        if 'administrator_account' in value:
            account = value['administrator_account']
            if not isinstance(account, str) or not re.fullmatch(
                r'(?=.*[^. ])[^\x00-\x1f"/\\\[\]:;|=,+*?<>@]{1,20}', account
            ):
                raise ValueError('Set a valid local Windows LAPS account name')
            data['AdministratorAccountName'] = account
        if 'encryption_principal_sid' in value:
            sid = value['encryption_principal_sid']
            if not isinstance(sid, str) or not re.fullmatch(r'S-1-5-21(?:-[0-9]{1,10}){4}', sid, re.I):
                raise ValueError('Set the AD security group SID returned by the LAPS AD playbook')
            data['ADPasswordEncryptionPrincipal'] = sid
        if 'encryption_principal' in value:
            principal = value['encryption_principal']
            if (
                'encryption_principal_sid' in value
                or not isinstance(principal, str)
                or not re.fullmatch(r'(?:[\w.-]+\\[^\\/@\x00-\x1f]{1,128}|[^\\/@\s]{1,128}@[\w.-]+)', principal)
            ):
                raise ValueError('Specify one fully qualified LAPS encryption principal or its SID')
            data['ADPasswordEncryptionPrincipal'] = principal
        if 'expiration_protection' in value:
            if not isinstance(value['expiration_protection'], bool):
                raise ValueError('Set expiration_protection to a boolean')
            data['PasswordExpirationProtectionEnabled'] = int(value['expiration_protection'])
        if 'backup_dsrm' in value:
            if not isinstance(value['backup_dsrm'], bool):
                raise ValueError('Set backup_dsrm to a boolean')
            data['ADBackupDSRMPassword'] = int(value['backup_dsrm'])
        return [entry(feature, LAPS, name, datum) for name, datum in data.items()]
    if value is not True:
        raise ValueError(f'{feature} accepts true or an unmanaged null')
    if feature == 'ldap_server_signing':
        return [entry(feature, r'HKLM\SYSTEM\CurrentControlSet\Services\NTDS\Parameters', 'LDAPServerIntegrity', 2)]
    if feature == 'bitlocker_ad_escrow':
        return [
            entry(feature, FVE, name, 1)
            for name in (
                'OSRecovery',
                'OSActiveDirectoryBackup',
                'OSActiveDirectoryInfoToStore',
                'OSRequireActiveDirectoryBackup',
            )
        ]
    return [
        entry(feature, FIREWALL + '\\' + profile, name, setting)
        for profile in ('DomainProfile', 'PrivateProfile', 'PublicProfile')
        for name, setting in (('EnableFirewall', 1), ('DefaultInboundAction', 1), ('DefaultOutboundAction', 0))
    ]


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
            if (
                feature == 'ntlm_outgoing'
                and value == 'deny'
                and (not transports or any(t not in ('kerberos', 'certificate') for t in transports))
            ):
                raise ValueError('Prepare and verify a non-NTLM management path before denying NTLM')
            if feature == 'powershell_execution_policy':
                values.append(entry(feature, key, 'EnableScripts', 1))
            values.append(entry(feature, key, name, modes[value]))
        else:
            values.extend(compile_compound(feature, value))
    identities = {(v['key'].casefold(), v['name'].casefold()) for v in values}
    if len(identities) != len(values):
        raise ValueError('Select one source per registry setting in a profile')
    return values


def initial_backup(value):
    if not isinstance(value, dict) or set(value) != {'path', 'id'}:
        raise ValueError('Provide the reviewed GPO backup directory and exact backup id')
    path = value['path']
    if (
        not isinstance(path, str)
        or not re.fullmatch(r'[A-Za-z]:\\[^<>:"|?*\x00-\x1f]+', path)
        or '..' in re.split(r'[\\/]', path)
        or '/' in path
    ):
        raise ValueError('Use a fully qualified local GPO backup directory on the management host')
    identity = value['id']
    if not isinstance(identity, str) or not re.fullmatch(r'[a-fA-F0-9-]{36}', identity):
        raise ValueError('Use the explicit GUID of the reviewed GPO backup')
    return {'path': path, 'id': str(uuid.UUID(identity))}


def initial_source(value):
    if not isinstance(value, dict) or set(value) != {'id', 'computer_version', 'user_version'}:
        raise ValueError('Provide the reviewed GPO id and both revisions')
    identity = value['id']
    if not isinstance(identity, str) or not re.fullmatch(r'[a-fA-F0-9-]{36}', identity):
        raise ValueError('Use the explicit GUID of the reviewed source GPO')
    return {
        'id': str(uuid.UUID(identity)),
        **{field: bounded_int(value[field], 0, 65535, field) for field in ('computer_version', 'user_version')},
    }


AUDIT_MODES = {'none': 4, 'success': 1, 'failure': 2, 'success_and_failure': 3}
AUDIT_SUBCATEGORIES = {'logon': '0cce9215-69ae-11d9-bed3-505054503030'}
SID = r'S-1-(?:0|[1-9][0-9]{0,14})(?:-(?:0|[1-9][0-9]{0,9})){1,15}'


def native_settings(profile):
    native = {}
    if profile.get('advanced_audit') is not None:
        rules = profile['advanced_audit']
        if not isinstance(rules, dict) or not 1 <= len(rules) <= 128:
            raise ValueError('Supply audit subcategory GUIDs and audit modes')
        audit = {}
        for guid, mode in rules.items():
            if isinstance(guid, str):
                guid = AUDIT_SUBCATEGORIES.get(guid.lower(), guid)
            if (
                not isinstance(guid, str)
                or not re.fullmatch(r'0cce[0-9a-f]{4}-69ae-11d9-bed3-505054503030', guid, re.I)
                or not isinstance(mode, str)
                or mode not in AUDIT_MODES
                or guid.lower() in audit
            ):
                raise ValueError('Use unique Windows audit subcategory GUIDs and supported audit modes')
            audit[guid.lower()] = AUDIT_MODES[mode]
        native['advanced_audit'] = audit
    if profile.get('user_rights') is not None:
        rules = profile['user_rights']
        if not isinstance(rules, dict) or not 1 <= len(rules) <= 64:
            raise ValueError('Supply user-right names and the full SID list per right')
        rights = {}
        for name, principals in rules.items():
            if principals is None:
                continue
            if (
                not isinstance(name, str)
                or not re.fullmatch(r'Se[A-Za-z]{2,56}(?:Right|Privilege)', name)
                or name.lower() in rights
                or not isinstance(principals, list)
                or len(principals) > 128
                or any(
                    not isinstance(principal, str)
                    or not re.fullmatch(rf'(?:{SID}|(?:[A-Za-z0-9_.-]+\\)?[A-Za-z0-9_$ .-]{{1,128}})', principal)
                    or principal.upper().startswith(('S-', 'CHANGE_ME'))
                    and not re.fullmatch(SID, principal)
                    for principal in principals
                )
                or len(set(principals)) != len(principals)
            ):
                raise ValueError('Use unique Windows user-right names and lists of unique SIDs')
            rights[name.lower()] = {'name': name, 'sids': principals}
        native['user_rights'] = list(rights.values())
    if profile.get('ps_wrapper') is not None:
        wrapper = profile['ps_wrapper']
        if not isinstance(wrapper, dict) or not {'source', 'destination'} <= wrapper.keys() <= {
            'source',
            'destination',
            'item_id',
            'sha256',
            'register_extension',
        }:
            raise ValueError('Supply the PS Wrapper source and destination')
        source, destination = wrapper['source'], wrapper['destination']
        if (
            not isinstance(source, str)
            or not re.fullmatch(r'(?:[\w-][\w .-]*\\)*[\w-][\w .-]*\.exe', source, re.I)
            or any(part.endswith(('.', ' ')) for part in source.split('\\'))
            or not isinstance(destination, str)
            or not re.fullmatch(
                r'(?:[A-Za-z]:|%ProgramFiles%|%SystemRoot%)\\(?:[\w-][\w .-]*\\)*[\w-][\w .-]*\.exe', destination, re.I
            )
            or any(part.endswith(('.', ' ')) for part in destination.split('\\'))
        ):
            raise ValueError('Use a relative SYSVOL executable and an absolute local executable destination')
        if 'sha256' in wrapper and (
            not isinstance(wrapper['sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', wrapper['sha256'], re.I)
        ):
            raise ValueError('Use the SHA-256 of the approved PS Wrapper executable')
        if 'register_extension' in wrapper:
            if type(wrapper['register_extension']) is not bool:
                raise ValueError('Set register_extension to a boolean')
            if not wrapper['register_extension'] and 'item_id' not in wrapper:
                raise ValueError('Preserving extension registration requires an existing GPO and Files item GUID')
        guid = wrapper.get('item_id', str(uuid.uuid5(uuid.NAMESPACE_URL, 'ansible-gpo-wrapper:' + profile['id'])))
        if not isinstance(guid, str) or not re.fullmatch(r'[0-9a-fA-F-]{36}', guid):
            raise ValueError('Use a valid PS Wrapper preference item GUID')
        native['ps_wrapper'] = {**wrapper, 'item_id': '{' + str(uuid.UUID(guid)).upper() + '}'}
    return native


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
        if not isinstance(profile, dict) or set(profile) - {
            'id',
            'name',
            'prefix',
            'adopt_existing',
            'require_existing',
            'settings',
            'initial_backup',
            'initial_source',
            'advanced_audit',
            'user_rights',
            'ps_wrapper',
            'expected_gpo_id',
        }:
            raise ValueError('Unknown GPO profile fields')
        identity = profile.get('id', '')
        name = profile.get('name', '')
        if not isinstance(identity, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', identity):
            raise ValueError('Stable GPO profile id required')
        if not isinstance(name, str) or not name.strip() or len(name) > 100 or re.search(r'[\x00-\x1f]', name):
            raise ValueError('Printable GPO topic name required')
        profile_prefix = profile.get('prefix', prefix)
        if not isinstance(profile_prefix, str) or len(profile_prefix) > 80 or re.search(r'[\x00-\x1f]', profile_prefix):
            raise ValueError('A short, printable GPO profile prefix is required')
        full = profile_prefix + name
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
        if scope == 'domain':
            topic['prefix'] = profile_prefix
        for flag in ('adopt_existing', 'require_existing'):
            if flag in profile:
                if type(profile[flag]) is not bool:
                    raise ValueError(f'GPO profile {flag} requires a boolean')
                topic[flag] = profile[flag]
        seeds = [
            (field, compile_seed)
            for field, compile_seed in (
                ('initial_backup', initial_backup),
                ('initial_source', initial_source),
            )
            if profile.get(field) is not None
        ]
        if len(seeds) > 1:
            raise ValueError('Choose a GPO backup or a reviewed live source, one per profile')
        for field, compile_seed in seeds:
            if scope != 'domain':
                raise ValueError('A GPO template requires a domain GPO')
            topic[field] = compile_seed(profile[field])
        native = native_settings(profile)
        if native:
            if scope != 'domain' or seeds:
                raise ValueError('Native settings require an Ansible-owned domain GPO without an import')
            topic['native'] = native
            if not full.startswith(prefix) or native.get('ps_wrapper', {}).get('register_extension') is False:
                # Existing-only operations still need an owned object after the old inventory flags are removed.
                topic['require_existing'] = True
        if 'expected_gpo_id' in profile:
            expected = profile['expected_gpo_id']
            # The exact GUID is the binding evidence, so previously bound names without prefix stay valid.
            if (
                scope != 'domain'
                or seeds
                or not profile.get('require_existing')
                or not isinstance(expected, str)
                or not re.fullmatch(r'[0-9a-fA-F-]{36}', expected)
            ):
                raise ValueError('Only an existing domain GPO can be bound by exact GUID')
            topic['expected_gpo_id'] = str(uuid.UUID(expected))
        if values or native or seeds or topic.get('require_existing'):
            output.append(topic)
    return {'schema': 1, 'profiles': output}


def backup_names(names, profiles, prefix, transport, enabled):
    if not isinstance(names, list):
        raise ValueError('GPO backup names must be a list of exact display names')
    if not names and enabled is True:
        targets = plan(profiles, prefix, transport)['profiles']
        names = [
            target['name']
            for target in targets
            if target['name'].startswith(prefix) and (target['values'] or target.get('native'))
        ]
    if any(not isinstance(name, str) or not name.strip() for name in names) or len(
        {name.casefold() for name in names}
    ) != len(names):
        raise ValueError('Select distinct, non-empty exact GPO display names')
    return names


def winrm_https_firewall(config):
    if not isinstance(config, dict):
        raise ValueError('WinRM HTTPS firewall configuration must be a mapping')
    if not config:
        return {}
    if not {'gpo_name', 'remote_addresses'} <= set(config) <= {'gpo_name', 'remote_addresses', 'profile_id'}:
        raise ValueError('Set the existing GPO name and the permitted controller addresses')

    name = config['gpo_name']
    if (
        not isinstance(name, str)
        or not name
        or name != name.strip()
        or len(name) > 200
        or re.search(r'[\\\x00-\x1f\x7f]', name)
    ):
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
    result = {'gpo_name': name, 'remote_addresses': sorted(addresses)}
    if 'profile_id' in config:
        profile_id = config['profile_id']
        if not isinstance(profile_id, str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', profile_id):
            raise ValueError('Specify the stable profile ID of the owned firewall GPO')
        result['profile_id'] = profile_id
    return result


class FilterModule:
    def filters(self):
        return {
            'windows_gpo_plan': plan,
            'windows_gpo_backup_selection': backup_names,
            'windows_gpo_winrm_https_plan': winrm_https_firewall,
        }
