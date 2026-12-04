#!/usr/bin/env python3
"""Build Windows task and local-admin preferences for an unlinked GPO candidate."""

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import subprocess
import uuid
from xml.etree import ElementTree as ET


ROOT_CLSID = '{CC63F200-7309-4BA0-B154-A71CD118DBCC}'
TASK_CLSID = '{D8896631-B747-47A7-84A6-C155337F3BC8}'
IMMEDIATE_TASK_CLSID = '{9756B581-76EC-4169-9AFC-0CA8D43ADB5F}'
GROUPS_CLSID = '{3125E937-EB16-4B4C-9934-544FC6D24D26}'
GROUP_CLSID = '{6D4A79E4-529C-4481-ABD0-F5BD7EA93BA7}'
LOCAL_ADMINS_SID = 'S-1-5-32-544'
LOCAL_ADMINS_PATH = Path('Machine/Preferences/Groups/Groups.xml')
SCOPE_DIR = {'computer': 'Machine', 'user': 'User'}
DAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')
SEED_NAME = 'Ansible GPO Task Seed'
POWERSHELL = r'%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe'
MAX_INPUT = 1024 * 1024


def require_object(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() or value.keys() - set(required) - set(optional):
        raise ValueError('Missing or unsupported fields in GPO task configuration')
    return value


def slug(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,39}', value):
        raise ValueError('Use an ID of up to 40 lowercase letters, digits and hyphens')
    return value


def clean_text(value, limit):
    if not isinstance(value, str) or len(value) > limit or re.search(r'[\x00-\x1f\x7f]', value):
        raise ValueError('Use printable text within the allowed length')
    return value


def domain_name(value):
    domain = clean_text(value, 253).lower()
    if '.' not in domain or not all(
        re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in domain.split('.')
    ):
        raise ValueError('Use the DNS name of the Active Directory domain')
    return domain


def win_bool(value):
    if type(value) is not bool:
        raise ValueError('An explicit boolean is required')
    return 'true' if value else 'false'


def script_path(domain, relative):
    parts = clean_text(relative, 180).split('/')
    if not all(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_. -]*', part) and not part.endswith(('.', ' ')) for part in parts):
        raise ValueError('Use a relative PowerShell path with forward slash separators')
    if not parts[-1].lower().endswith('.ps1'):
        raise ValueError('The entry point must be a PowerShell script')
    return PureWindowsPath(rf'\\{domain}\SYSVOL\{domain}\scripts', *parts)


def task_element(parent, name, value=None, **attributes):
    element = ET.SubElement(parent, name, attributes)
    element.text = value
    return element


def add_trigger(parent, trigger, scope, principal):
    require_object(trigger, ('type',), ('start', 'days'))
    kind = trigger['type']
    if kind == 'immediate' and len(trigger) == 1:
        node = task_element(parent, 'TimeTrigger')
        task_element(node, 'StartBoundary', '%LocalTimeXmlEx%')
        task_element(node, 'EndBoundary', '%LocalTimeXmlEx%')
        task_element(node, 'Enabled', 'true')
        return
    if kind == 'logon' and scope == 'user' and len(trigger) == 1:
        node = task_element(parent, 'LogonTrigger')
        task_element(node, 'UserId', principal)
        return
    if kind == 'startup' and scope == 'computer' and len(trigger) == 1:
        task_element(parent, 'BootTrigger')
        return
    if kind not in ('daily', 'weekly') or set(trigger) != (
        {'type', 'start', 'days'} if kind == 'weekly' else {'type', 'start'}
    ):
        raise ValueError('Select an immediate task, computer startup, user logon, or a daily/weekly schedule')
    start = clean_text(trigger['start'], 19)
    if not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}', start):
        raise ValueError('A calendar trigger requires a local YYYY-MM-DDTHH:MM:SS start')
    datetime.fromisoformat(start)
    node = task_element(parent, 'CalendarTrigger')
    task_element(node, 'StartBoundary', start)
    if kind == 'daily':
        task_element(task_element(node, 'ScheduleByDay'), 'DaysInterval', '1')
        return
    days = trigger['days']
    if not isinstance(days, list) or not days or any(day not in DAYS for day in days) or len(days) != len(set(days)):
        raise ValueError('Supply distinct English weekday names for the weekly trigger')
    schedule = task_element(node, 'ScheduleByWeek')
    task_element(schedule, 'WeeksInterval', '1')
    weekdays = task_element(schedule, 'DaysOfWeek')
    for day in DAYS:
        if day in days:
            task_element(weekdays, day)


def make_task(profile, domain, spec):
    require_object(
        spec,
        ('id', 'scope', 'script', 'trigger'),
        ('description', 'arguments', 'enabled', 'background', 'timeout_minutes', 'wrapper'),
    )
    identity = slug(spec['id'])
    scope = spec['scope']
    if scope not in ('computer', 'user'):
        raise ValueError('Scope must be computer or user')
    script = script_path(domain, spec['script'])
    description = clean_text(spec.get('description', ''), 250)
    arguments = spec.get('arguments', [])
    if not isinstance(arguments, list) or len(arguments) > 32:
        raise ValueError('Arguments must be a list of at most 32 strings')
    arguments = [clean_text(arg, 256) for arg in arguments]
    minutes = spec.get('timeout_minutes', 15)
    if type(minutes) is not int or not 1 <= minutes <= 720:
        raise ValueError('Timeout must be 1 to 720 minutes')
    enabled = win_bool(spec.get('enabled', True))
    hidden = win_bool(spec.get('background', True))
    user = scope == 'user'
    account = r'%LogonDomain%\%LogonUser%' if user else 'S-1-5-18'
    logon = 'InteractiveToken' if user else 'ServiceAccount'
    name = f'Ansible - {profile} - {identity}'
    if user:
        name += ' - %LogonDomain%-%LogonUser%'
    marker = f'[Ansible-GPP:{profile}:{scope}:{identity}]'
    uid = '{' + str(uuid.uuid5(uuid.NAMESPACE_URL, 'ansible-gpo-task:' + marker)).upper() + '}'
    trigger = require_object(spec['trigger'], ('type',), ('start', 'days'))
    immediate = trigger['type'] == 'immediate'
    node = ET.Element(
        'ImmediateTaskV2' if immediate else 'TaskV2',
        clsid=IMMEDIATE_TASK_CLSID if immediate else TASK_CLSID,
        name=name,
        uid=uid,
        image='2',
        userContext='0',
        removePolicy='0',
        desc=f'{marker} {description}'.strip(),
    )
    props = ET.SubElement(
        node, 'Properties', action='C' if immediate else 'U', name=name, runAs=account, logonType=logon
    )
    task = task_element(props, 'Task', version='1.2')
    registration = task_element(task, 'RegistrationInfo')
    task_element(registration, 'Description', node.get('desc'))
    add_trigger(task_element(task, 'Triggers'), trigger, scope, account)
    principal = task_element(task_element(task, 'Principals'), 'Principal', id='TaskAccount')
    task_element(principal, 'UserId', account)
    task_element(principal, 'LogonType', logon)
    task_element(principal, 'RunLevel', 'LeastPrivilege' if user else 'HighestAvailable')
    settings = task_element(task, 'Settings')
    for field, value in (
        ('MultipleInstancesPolicy', 'IgnoreNew'),
        ('DisallowStartIfOnBatteries', 'false'),
        ('StopIfGoingOnBatteries', 'false'),
        ('StartWhenAvailable', 'true'),
        ('Enabled', enabled),
        ('Hidden', hidden),
        ('ExecutionTimeLimit', f'PT{minutes}M'),
    ):
        task_element(settings, field, value)
    action = task_element(task_element(task, 'Actions', Context='TaskAccount'), 'Exec')
    command = POWERSHELL
    argv = ['-NoLogo', '-NoProfile', '-NonInteractive']
    if hidden == 'true':
        argv += ['-WindowStyle', 'Hidden']
    argv += ['-File', str(script), *arguments]
    if 'wrapper' in spec:
        wrapper = require_object(spec['wrapper'], ('executable',), ('arguments',))
        command = clean_text(wrapper['executable'], 220)
        executable = PureWindowsPath(command)
        if (
            not user
            or hidden != 'true'
            or arguments
            or not re.fullmatch(r'[A-Za-z]:', executable.drive)
            or not executable.is_absolute()
            or len(executable.parts) < 3
            or executable.suffix.lower() != '.exe'
            or any(
                not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_. -]*', part) or part.endswith(('.', ' '))
                for part in executable.parts[1:]
            )
        ):
            raise ValueError('Use an absolute local wrapper executable only for a hidden user task')
        extra = wrapper.get('arguments', [])
        if not isinstance(extra, list) or len(extra) > 16:
            raise ValueError('Wrapper arguments must be a list of at most 16 strings')
        extra = [clean_text(arg, 256) for arg in extra]
        if any(arg.casefold().startswith(('-scriptpath', '/scriptpath')) for arg in extra):
            raise ValueError('The wrapper script path is defined by the task')
        argv = ['-ScriptPath', str(script), *extra]
    task_element(action, 'Command', command)
    task_element(action, 'Arguments', subprocess.list2cmdline(argv))
    return scope, node


def read_native_task(domain, spec, native_root):
    require_object(spec, ('id', 'scope', 'script', 'native'))
    slug(spec['id'])
    scope = spec['scope']
    if scope not in SCOPE_DIR or native_root is None:
        raise ValueError('A native task requires a valid scope and an explicit private source root')
    source = require_object(spec['native'], ('file', 'uid', 'sha256'))
    relative = PurePosixPath(clean_text(source['file'], 240))
    expected_tail = (SCOPE_DIR[scope].casefold(), 'preferences', 'scheduledtasks', 'scheduledtasks.xml')
    if (
        relative.is_absolute()
        or '..' in relative.parts
        or '\\' in str(relative)
        or tuple(part.casefold() for part in relative.parts[-4:]) != expected_tail
    ):
        raise ValueError('Use a relative ScheduledTasks.xml path matching the task scope')
    root = native_root.resolve(strict=True)
    path = root.joinpath(*relative.parts)
    if not path.resolve(strict=True).is_relative_to(root) or any(
        parent.is_symlink() for parent in path.parents if parent.is_relative_to(root)
    ):
        raise ValueError('Native task source must stay within the private source root')
    content = read_bytes(path)
    if hashlib.sha256(content).hexdigest() != source['sha256']:
        raise ValueError('Native task source SHA-256 does not match the reviewed export')
    uid = '{' + str(uuid.UUID(clean_text(source['uid'], 38))).upper() + '}'
    container = ET.fromstring(content)  # noqa: S314 - Parse a hash-checked local export.
    items = [item for item in container if item.get('uid', '').upper() == uid]
    if container.tag != 'ScheduledTasks' or len(items) != 1:
        raise ValueError('Expected one native preference item with the reviewed UID')
    item = items[0]
    expected_clsid = {'TaskV2': TASK_CLSID, 'ImmediateTaskV2': IMMEDIATE_TASK_CLSID}.get(item.tag)
    if (
        expected_clsid is None
        or item.get('clsid', '').upper() != expected_clsid
        or any(
            element.tag.casefold() in {'password', 'cpassword'}
            or any(key.casefold() in {'password', 'cpassword'} for key in element.attrib)
            for element in item.iter()
        )
    ):
        raise ValueError('The native item must be a supported task without stored credentials')
    props = item.find('Properties')
    actions = item.findall('Properties/Task/Actions/*')
    if (
        props is None
        or props.get('action', 'U') not in ('C', 'U', 'R')
        or len(actions) != 1
        or actions[0].tag != 'Exec'
    ):
        raise ValueError('A native task must have one executable action and no deletion action')
    script = str(script_path(domain, spec['script']))
    arguments = actions[0].findtext('Arguments', '')
    execution_path = re.compile(r'(?:^|\s)-(?:File|ScriptPath)\s+(?:"([^"]+)"|([^\s"]+))', re.I)
    referenced = [first or second for first, second in execution_path.findall(arguments)]
    if len(referenced) != 1 or referenced[0].casefold() != script.casefold():
        raise ValueError('The native action must use the declared relative SYSVOL entry point')
    return scope, item


def build_tasks(config, native_root=None):
    require_object(config, ('schema', 'profile', 'domain', 'tasks'))
    if type(config['schema']) is not int or config['schema'] != 1:
        raise ValueError('Unsupported GPO task schema')
    profile = slug(config['profile'])
    domain = domain_name(config['domain'])
    tasks = config['tasks']
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 100:
        raise ValueError('Supply between one and one hundred tasks')
    sections = {}
    identities = set()
    native_ids = set()
    task_names = set()
    for spec in tasks:
        require_object(
            spec,
            ('id', 'scope', 'script'),
            ('native', 'description', 'arguments', 'enabled', 'background', 'timeout_minutes', 'trigger', 'wrapper'),
        )
        if 'native' in spec:
            if 'wrapper' in spec:
                raise ValueError('A reviewed native task already defines its executable')
            scope, item = read_native_task(domain, spec, native_root)
        else:
            scope, item = make_task(profile, domain, spec)
        if spec['id'] in identities:
            raise ValueError('Task IDs must be unique across scopes')
        identities.add(spec['id'])
        native_id = item.get('uid', '').casefold()
        task_name = (scope, item.get('name', '').casefold())
        if not native_id or not task_name[1] or native_id in native_ids or task_name in task_names:
            raise ValueError('Task UIDs and names must be distinct')
        native_ids.add(native_id)
        task_names.add(task_name)
        sections.setdefault(scope, ET.Element('ScheduledTasks', clsid=ROOT_CLSID)).append(item)
    return sections


def build_local_admins(profile, tiers):
    if not isinstance(tiers, list) or not 1 <= len(tiers) <= 50:
        raise ValueError('Supply between one and fifty local administrator tiers')
    root = ET.Element('Groups', clsid=GROUPS_CLSID)
    identities = set()
    for tier in tiers:
        require_object(tier, ('id', 'admin_group', 'computer_group'), ('computer_group_sid', 'action'))
        identity = slug(tier['id'])
        if identity in identities:
            raise ValueError('Local administrator tier IDs must be unique')
        identities.add(identity)
        admin, computer = (clean_text(tier[key], 128) for key in ('admin_group', 'computer_group'))
        for group in (admin, computer):
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*\\[^\\/%:*?"<>|]+', group):
                raise ValueError('Supply domain-qualified AD groups (DOMAIN\\Group)')
        operation = tier.get('action', 'add')
        if operation not in ('add', 'remove'):
            raise ValueError('Local administrator tier action must be add or remove')
        marker = f'ansible-gpo-local-admin:{profile}:{identity}'
        uid = '{' + str(uuid.uuid5(uuid.NAMESPACE_URL, marker)).upper() + '}'
        item = ET.SubElement(
            root,
            'Group',
            clsid=GROUP_CLSID,
            name=f'Ansible - {profile} - {identity}',
            uid=uid,
            image='2',
            userContext='0',
            removePolicy='0',
        )
        properties = ET.SubElement(
            item,
            'Properties',
            action='U',
            groupSid=LOCAL_ADMINS_SID,
            groupName='Administrators (built-in)',
            deleteAllUsers='0',
            deleteAllGroups='0',
        )
        ET.SubElement(ET.SubElement(properties, 'Members'), 'Member', name=admin, action=operation.upper())
        group_filter = ET.SubElement(
            ET.SubElement(item, 'Filters'),
            'FilterGroup',
            name=computer,
            userContext='0',
            primaryGroup='0',
            localGroup='0',
            **{'bool': 'AND', 'not': '0'},
        )
        if 'computer_group_sid' in tier:
            sid = clean_text(tier['computer_group_sid'], 70)
            if not re.fullmatch(r'S-1-5-21(?:-[0-9]{1,10}){4}', sid):
                raise ValueError('Use the AD security group SID for the computer filter')
            group_filter.set('sid', sid)
    return root


def build_preferences(config, native_root=None):
    require_object(config, ('schema', 'profile', 'domain'), ('tasks', 'local_admins'))
    if type(config['schema']) is not int or config['schema'] != 1:
        raise ValueError('Unsupported GPO preference schema')
    domain_name(config['domain'])
    if not {'tasks', 'local_admins'}.intersection(config):
        raise ValueError('Supply at least one preference section')
    sections = (
        build_tasks({key: config[key] for key in ('schema', 'profile', 'domain', 'tasks')}, native_root)
        if 'tasks' in config
        else {}
    )
    groups = build_local_admins(slug(config['profile']), config['local_admins']) if 'local_admins' in config else None
    return sections, groups


def read_bytes(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_INPUT:
        raise ValueError('Input must be a regular file of at most 1 MiB')
    return path.read_bytes()


def preference_path(scope):
    return Path(SCOPE_DIR[scope], 'Preferences', 'ScheduledTasks', 'ScheduledTasks.xml')


def seed_files(seed, sections, groups=None):
    if seed.is_symlink() or not seed.is_dir() or any(item.is_symlink() for item in seed.rglob('*')):
        raise ValueError('Use a regular, dedicated GPMC backup directory')
    children = [item for item in seed.iterdir() if item.is_dir()]
    if len(children) != 1 or not re.fullmatch(r'\{[A-Fa-f0-9-]{36}\}', children[0].name):
        raise ValueError('The seed must contain one GPMC backup GUID')
    folder = Path(children[0].name)
    backup_id = str(uuid.UUID(folder.name))
    prefix = folder / 'DomainSysvol' / 'GPO'
    task_files = {prefix / preference_path(scope) for scope in sections}
    group_file = prefix / LOCAL_ADMINS_PATH if groups is not None else None
    selected_files = task_files | ({group_file} if group_file is not None else set())
    metadata = {Path('manifest.xml'), folder / 'Backup.xml', folder / 'bkupInfo.xml'}
    optional = {folder / 'gpreport.xml', folder / 'DomainSysvol' / 'GPO' / 'GPT.INI'}
    files = {item.relative_to(seed) for item in seed.rglob('*') if not item.is_dir()}
    if not (metadata | selected_files) <= files or files - metadata - selected_files - optional:
        raise ValueError('Use a clean GPMC backup with placeholders for only the selected sections')
    for relative in task_files:
        # Parse an operator-supplied local GPMC backup template.
        root = ET.fromstring(read_bytes(seed / relative))  # noqa: S314
        if (
            root.tag != 'ScheduledTasks'
            or root.get('clsid', '').upper() != ROOT_CLSID
            or len(root) != 1
            or root[0].tag != 'TaskV2'
            or root[0].get('name') != SEED_NAME
            or any('cpassword' in element.attrib for element in root.iter())
            or root.findtext('TaskV2/Properties/Task/Settings/Enabled') != 'false'
        ):
            raise ValueError('Each seed scope must contain only the disabled Ansible GPO Task Seed')
    if group_file is not None:
        # Parse an operator-supplied local GPMC backup template.
        root = ET.fromstring(read_bytes(seed / group_file))  # noqa: S314
        if (
            root.tag != 'Groups'
            or root.get('clsid', '').upper() != GROUPS_CLSID
            or len(root) != 1
            or root[0].tag != 'Group'
            or root[0].get('disabled') != '1'
            or root.find('Group/Properties') is None
            or list(root.findall('.//Member'))
            or any('cpassword' in element.attrib for element in root.iter())
        ):
            raise ValueError('The local administrator seed must contain a single disabled group without members')
    return backup_id, prefix, {relative: read_bytes(seed / relative) for relative in files - selected_files}


def render_xml(root):
    ET.indent(root, space='  ')
    return ET.tostring(root, encoding='utf-8', xml_declaration=True) + b'\n'


def write_package(output, files):
    output.mkdir(mode=0o700)
    try:
        for relative, data in files.items():
            path = output / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as stream:
                stream.write(data)
    except BaseException:
        shutil.rmtree(output)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile', type=Path)
    parser.add_argument(
        '--seed', type=Path, help='a clean GPMC backup with disabled placeholders for the selected sections'
    )
    parser.add_argument('--native-root', type=Path, help='private root for reviewed native task definitions')
    parser.add_argument('--output', type=Path, help='write a candidate into a new directory; default is preview')
    args = parser.parse_args()
    try:
        raw_profile = read_bytes(args.profile)
        if args.profile.name.lower().endswith(('.yml', '.yaml', '.yml.example', '.yaml.example')):
            import yaml

            try:
                config = yaml.safe_load(raw_profile)
            except yaml.YAMLError:
                raise ValueError('Invalid YAML preference configuration') from None
        else:
            config = json.loads(raw_profile)
        sections, groups = build_preferences(config, args.native_root)
        backup_id, prefix, files = seed_files(args.seed, sections, groups) if args.seed else (None, Path(), {})
        for scope, root in sections.items():
            files[prefix / preference_path(scope)] = render_xml(root)
        result = {
            'backup_id': backup_id,
            'written': args.output is not None,
            'tasks': {scope: [item.get('name') for item in root] for scope, root in sections.items()},
        }
        if groups is not None:
            files[prefix / LOCAL_ADMINS_PATH] = render_xml(groups)
            result['local_admins'] = [item.get('name') for item in groups]
        if args.output:
            write_package(args.output, files)
        print(json.dumps(result))
    except (ValueError, ET.ParseError) as error:
        parser.exit(2, f'GPO task candidate could not be built. {error}\n')
    except OSError as error:
        parser.exit(2, f'GPO task candidate could not be written or read ({type(error).__name__}).\n')


if __name__ == '__main__':
    main()
