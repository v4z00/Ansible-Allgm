"""Select Linux host backup kinds and sources, and summarize coverage without values.

One function decides for the regular backup, the retention preview and the
status-only coverage check. Group memberships keep the established public
backup interface:

* ``all_linux_systems``: ``cron``
* ``all_script_hosts``: ``fstab`` and ``scripts``
* ``checkmk_proxmox_hosts``: ``root``
* ``bond_monitor_backup_hosts`` with ``bond_monitor_backup_paths``: ``bond-monitor``
* ``certificate_backup_hosts`` with ``certificate_backup_paths``: ``certificates``

``host_backup_paths`` adds or replaces sources and ``host_backup_kinds`` narrows the
selection. Hosts outside ``all_linux_systems`` only receive the kinds of their
backup groups (or an explicit ``host_backup_kinds``). Errors and summaries hold
fixed reasons, kind names and counts only; never paths, values or host names.
"""

from collections.abc import Mapping, Sequence
import re

LINUX = 'all_linux_systems'
# Group -> kinds with their built-in sources (None: built-in cron list).
GROUP_KINDS = (
    (LINUX, 'cron'),
    ('all_script_hosts', 'fstab'),
    ('all_script_hosts', 'scripts'),
    ('checkmk_proxmox_hosts', 'root'),
    ('bond_monitor_backup_hosts', 'bond-monitor'),
    ('certificate_backup_hosts', 'certificates'),
)
BACKUP_GROUPS = tuple(dict.fromkeys(group for group, _ in GROUP_KINDS))
# Dedicated backup groups: membership states the intent to back up this kind.
DEDICATED = {
    'bond-monitor': ('bond_monitor_backup_hosts', 'bond_monitor_backup_paths'),
    'certificates': ('certificate_backup_hosts', 'certificate_backup_paths'),
}
KIND = re.compile(r'[a-z][a-z0-9-]{0,31}')

MISSING_PATHS = 'Backup group paths are missing or invalid'
CONFLICT = 'Group paths and host_backup_paths differ for this kind'
DESELECTED = 'host_backup_kinds omits the kind of a dedicated backup group'
INVALID_SOURCES = 'Configured backup sources are invalid'
INVALID_SELECTION = 'host_backup_kinds is invalid or names a kind without sources'
DISABLED = 'Backup is disabled for a selected host of a backup group'
INVALID_SCRIPT_SWITCH = 'central_script_backup_enabled must be a boolean'
REASONS = (MISSING_PATHS, CONFLICT, DESELECTED, INVALID_SOURCES, INVALID_SELECTION, DISABLED, INVALID_SCRIPT_SWITCH)


def _valid_sources(value, kind):
    if value is None:
        return kind == 'cron'
    if not isinstance(value, (list, tuple)) or not value or len(value) > 256:
        return False
    for path in value:
        if not isinstance(path, str) or not path.startswith('/') or path.strip('/') == '':
            return False
        if '\n' in path or '..' in path.split('/'):
            return False
    return len(set(value)) == len(value)


def _plain(value):
    if isinstance(value, (list, tuple)):
        return [str(item) if isinstance(item, str) else item for item in value]
    return value


def backup_host_selection(host, groups, settings):
    """Return {'sources', 'kinds', 'expected', 'deselected', 'errors'} for one host."""
    members = {group for group in BACKUP_GROUPS if host in (groups.get(group) or [])}
    errors, sources, expected = [], {}, []
    builtin = {
        'cron': None,
        'fstab': ['/etc/fstab'],
        'scripts': [settings.get('script_path') or '/scripte'],
        'root': ['/root'],
    }
    explicit = settings.get('host_backup_paths')
    if explicit is not None and not isinstance(explicit, dict):
        errors.append({'kind': 'configuration', 'reason': INVALID_SOURCES})
        explicit = {}
    explicit = explicit or {}
    for group, kind in GROUP_KINDS:
        if group not in members or kind in expected:
            continue
        expected.append(kind)
        if kind in DEDICATED:
            value = settings.get(DEDICATED[kind][1])
            if value is None and kind in explicit:
                continue  # host_backup_paths alone supplies this kind
            if not _valid_sources(value, kind):
                errors.append({'kind': kind, 'reason': MISSING_PATHS})
                continue
            sources[kind] = _plain(value)
        else:
            sources[kind] = builtin[kind]
    for kind, value in explicit.items():
        if not isinstance(kind, str) or not KIND.fullmatch(kind) or kind == 'openwrt':
            errors.append({'kind': 'configuration', 'reason': INVALID_SOURCES})
            continue
        if not _valid_sources(value, kind):
            errors.append({'kind': kind, 'reason': INVALID_SOURCES})
            sources.pop(kind, None)
            continue
        if kind in DEDICATED and kind in expected and kind in sources and _plain(value) != sources[kind]:
            errors.append({'kind': kind, 'reason': CONFLICT})
            sources.pop(kind, None)
            continue
        sources[kind] = _plain(value)
    failed = {error['kind'] for error in errors}
    selection = settings.get('host_backup_kinds')
    deselected = []
    if selection is None:
        # Linux hosts default to every configured kind; other hosts only to their group kinds.
        kinds = list(sources) if LINUX in members else [kind for kind in expected if kind in sources]
    elif (
        not isinstance(selection, (list, tuple))
        or not all(isinstance(kind, str) and KIND.fullmatch(kind) for kind in selection)
        or len(set(selection)) != len(selection)
        or 'openwrt' in selection
        or any(kind not in sources and kind not in failed for kind in selection)
    ):
        errors.append({'kind': 'configuration', 'reason': INVALID_SELECTION})
        kinds = []
    else:
        kinds = [str(kind) for kind in selection if kind in sources]
        for kind in expected:
            if kind in selection:
                continue
            if kind in DEDICATED:
                errors.append({'kind': kind, 'reason': DESELECTED})
            else:
                deselected.append(kind)
    failed = {error['kind'] for error in errors}
    kinds = [kind for kind in kinds if kind not in failed]
    script_backup_enabled = settings.get('central_script_backup_enabled', True)
    scripts_excluded = script_backup_enabled is False and 'scripts' in kinds
    if script_backup_enabled is False:
        kinds = [kind for kind in kinds if kind != 'scripts']
        errors = [error for error in errors if error['kind'] != 'scripts']
    elif type(script_backup_enabled) is not bool:
        errors.append({'kind': 'scripts', 'reason': INVALID_SCRIPT_SWITCH})
        kinds = [kind for kind in kinds if kind != 'scripts']
    # Refused legacy backup settings stop every kind of this host (target or sources may differ).
    for reason in settings.get('legacy_errors') or []:
        errors.append({'kind': 'configuration', 'reason': str(reason)})
    if settings.get('legacy_errors'):
        kinds = []
    return {
        'sources': {kind: sources[kind] for kind in kinds},
        'kinds': kinds,
        'expected': expected,
        'deselected': deselected,
        'scripts_excluded': scripts_excluded,
        'errors': errors,
    }


# Keys that earlier stand-alone backup playbooks read from playbooks/backup/vars/settings.yml.
LEGACY_KEYS = {
    'backup_root': 'path',
    'backup_retention': 'retention',
    'backup_retention_enabled': 'bool',
    'bond_monitor_backup_paths': 'paths',
    'certificate_backup_paths': 'paths',
    'openwrt_backup_user': 'user',
    'backup_remote_python': 'path',
    'backup_controller_python': 'path',
    'script_path': 'path',
    'controller_backup_paths': 'paths',
}
# Accepted for compatibility; controller-backup replaced their former playbook.
LEGACY_WITHOUT_EFFECT = {'controller_backup_paths'}
LEGACY_UNKNOWN = 'Legacy backup settings contain keys outside the backup contract'
LEGACY_UNRESOLVED = 'Legacy backup settings contain a value that cannot be resolved'
LEGACY_INVALID = 'Legacy backup settings contain an invalid value'
LEGACY_CONFLICT = 'Legacy backup settings differ from the inventory or private settings'
LEGACY_UNSAFE = 'Legacy backup settings file is not a private regular file of the controller'
LEGACY_REASONS = (LEGACY_UNKNOWN, LEGACY_UNRESOLVED, LEGACY_INVALID, LEGACY_CONFLICT, LEGACY_UNSAFE)
SEGMENT = re.compile(r'[A-Za-z0-9_.-]+')
USER = re.compile(r'[a-z_][a-z0-9_-]{0,31}')


def _absolute(value):
    if not isinstance(value, str) or not value.startswith('/') or value == '/':
        return False
    parts = value.split('/')[1:]
    return all(SEGMENT.fullmatch(part) and part not in ('.', '..') for part in parts)


def _legacy_value_ok(kind, value):
    if kind == 'path':
        return _absolute(value)
    if kind == 'bool':
        return isinstance(value, bool)
    if kind == 'user':
        return isinstance(value, str) and USER.fullmatch(value) is not None
    if kind == 'paths':
        return isinstance(value, (list, tuple)) and all(
            isinstance(item, str) and item.startswith('/') for item in value
        )
    if kind == 'retention':
        if not isinstance(value, dict):
            return False
        for name, policy in value.items():
            if not isinstance(name, str) or not KIND.fullmatch(name) or not isinstance(policy, dict):
                return False
            if set(policy) != {'days', 'weeks', 'months'}:
                return False
            if any(type(number) is not int or number < 0 for number in policy.values()) or policy['days'] < 1:
                return False
        return True
    return False


def _rendered(value):
    """Return a plain copy; Ansible resolves lazily templated values on access."""
    if isinstance(value, dict):
        return {str(key): _rendered(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_rendered(item) for item in value]
    if isinstance(value, str):
        return str(value)
    if isinstance(value, bool):
        return bool(value)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, Mapping):
        return {str(key): _rendered(item) for key, item in value.items()}
    if isinstance(value, Sequence):
        return [_rendered(item) for item in value]
    return value


def backup_legacy_settings(values, current, state='present'):
    """Decide which permitted keys of the legacy backup settings file apply.

    ``values`` is the file loaded into a private namespace, ``current`` maps every
    permitted key to its value from inventory or private settings (None: unset).
    Only unset keys are added; identical values are accepted; everything else is
    refused without exposing a value.
    """
    if state == 'unsafe':
        return {'apply': {}, 'errors': [LEGACY_UNSAFE], 'unused': [], 'used': False}
    if state != 'present':
        return {'apply': {}, 'errors': [], 'unused': [], 'used': False}
    if not isinstance(values, dict):
        return {'apply': {}, 'errors': [LEGACY_INVALID], 'unused': [], 'used': False}
    keys = [str(key) for key in values]
    if any(key not in LEGACY_KEYS for key in keys):
        return {'apply': {}, 'errors': [LEGACY_UNKNOWN], 'unused': [], 'used': False}
    apply, errors, unused = {}, [], []
    for key in keys:
        try:
            value = _rendered(values[key])
        except Exception:  # noqa: BLE001 - Any template error is reported without its text.
            errors.append(LEGACY_UNRESOLVED)
            continue
        if not _legacy_value_ok(LEGACY_KEYS[key], value):
            errors.append(LEGACY_INVALID)
            continue
        if key in LEGACY_WITHOUT_EFFECT:
            unused.append(key)
            continue
        existing = current.get(key)
        if existing is None:
            apply[key] = value
        elif _rendered(existing) != value:
            errors.append(LEGACY_CONFLICT)
    errors = sorted(set(errors))
    return {'apply': {} if errors else apply, 'errors': errors, 'unused': unused, 'used': not errors}


def _limit_names(limit):
    for part in re.split(r'[:,]', limit or ''):
        name = part.strip().lstrip('&!')
        if name and not re.search(r'[*?\[\]~^$\\]', name):
            yield name


def backup_coverage_results(hostvars, hosts):
    """Collect the per-host coverage facts of the selection play (no other variables)."""
    results = {}
    for host in hosts:
        try:
            variables = hostvars[host]
            if 'backup_coverage_result' in variables:
                results[host] = dict(variables['backup_coverage_result'])
        except KeyError:
            continue
    return results


def backup_coverage_summary(groups, results, limit):
    """Counts and fixed categories for the coverage check; no host names or values."""
    expected = sorted({host for group in BACKUP_GROUPS for host in (groups.get(group) or [])})
    covered = [host for host in expected if host in results]
    known = set(groups) | set(groups.get('all') or []) | {'localhost'}
    unknown = sum(1 for name in _limit_names(limit) if name not in known)
    kinds, reasons, deselected, scripts_excluded = {}, {}, 0, 0
    for host in covered:
        result = results[host]
        if result.get('disabled'):
            reasons[DISABLED] = reasons.get(DISABLED, 0) + 1
            continue
        for kind in result.get('kinds', []):
            kinds[kind] = kinds.get(kind, 0) + 1
        for error in result.get('errors', []):
            reasons[error['reason']] = reasons.get(error['reason'], 0) + 1
        deselected += len(result.get('deselected', []))
        scripts_excluded += bool(result.get('scripts_excluded'))
    legacy = {}
    for kind, (group, _) in DEDICATED.items():
        members = set(groups.get(group) or [])
        planned = sum(1 for host in covered if kind in results[host].get('kinds', []))
        legacy[group] = {'expected': len(members), 'covered': len(members & set(covered)), 'planned': planned}
    outside = len(expected) - len(covered)
    problems = []
    if not covered:
        problems.append('no_targets')
    if outside:
        problems.append('targets_outside_limit')
    if unknown:
        problems.append('unknown_limit_names')
    if reasons:
        problems.append('kinds_not_planned')
    if any(reason in LEGACY_REASONS for reason in reasons):
        problems.append('legacy_backup_vars_file_not_loaded')
    return {
        'schema': 1,
        'expected_targets': len(expected),
        'selected_targets': len(covered),
        'targets_outside_limit': outside,
        'unknown_limit_names': unknown,
        'planned_kinds': dict(sorted(kinds.items())),
        'deselected_default_kinds': deselected,
        'scripts_excluded': scripts_excluded,
        'reasons': dict(sorted(reasons.items())),
        'legacy_groups': legacy,
        'legacy_backup_vars_used': sum(1 for host in covered if results[host].get('legacy_used')),
        'legacy_backup_keys_without_effect': sum(int(results[host].get('legacy_unused') or 0) for host in covered),
        'problems': problems,
    }


class FilterModule:
    def filters(self):
        return {
            'backup_host_selection': backup_host_selection,
            'backup_coverage_results': backup_coverage_results,
            'backup_legacy_settings': backup_legacy_settings,
            'backup_coverage_summary': backup_coverage_summary,
        }
