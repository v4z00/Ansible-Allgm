#!/usr/bin/env python3
"""Maintain only the controller participation variables of one inventory host."""

import argparse
from contextlib import contextmanager, suppress
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile

import yaml

from controller_local_settings import HOST, _loader

SWITCHES = {
    'script_backup': 'central_script_backup_enabled',
    'job_collection': 'central_job_collection_enabled',
}
LABELS = {'script_backup': 'Zentrales Skriptbackup', 'job_collection': 'Zentrale Jobsammlung (inkl. Fehlerabfrage)'}
MODES = {'an': True, 'aus': False}
FILENAME = 'controller-participation.yml'


def inventory_query(project, *args):
    env = os.environ | {'ANSIBLE_LOG_PATH': '/dev/null', 'ANSIBLE_NOCOLOR': '1'}
    result = subprocess.run(  # noqa: S603
        ['ansible-inventory', '--playbook-dir', str(project), *args],  # noqa: S607 - Controller runtime PATH
        cwd=project,
        env=env,
        capture_output=True,
        check=True,
        timeout=60,
    )
    return json.loads(result.stdout)


def inventory_contains(inventory, host):
    return any(host in group.get('hosts', []) for name, group in inventory.items() if name != '_meta')


def inventory_switches(project, host):
    inventory = inventory_query(project, '--list')
    if not inventory_contains(inventory, host):
        raise ValueError('Der Inventarname bezeichnet keinen vorhandenen Host.')
    values = inventory['_meta']['hostvars'].get(host, {})
    effective = {key: values.get(variable, True) for key, variable in SWITCHES.items()}
    if any(type(value) is not bool for value in effective.values()):
        raise ValueError('Die Inventarvariablen müssen YAML-Booleans sein (true oder false).')
    return effective, values.get('host_backup_kinds')


def show_collection_scope(project, host):
    path = project / 'config/script_jobs_controller.json'
    if not path.is_file():
        return
    settings = json.loads(path.read_text())
    regular = settings.get('targets')
    summary = inventory_query(project, '--host', 'localhost').get('script_jobs_targets', regular)
    failure = settings.get('failure_targets') or regular
    patterns = {'Sammler': regular, 'Tagesbericht': summary}
    if settings.get('separate_failure_jobs') or settings.get('alert_jobs'):
        patterns['Fehlerabfrage'] = failure
    resolved = {}
    for label, pattern in patterns.items():
        if not isinstance(pattern, str) or not pattern or '{{' in pattern or '{%' in pattern:
            print(f'{label}: Grund-Zielmenge nicht auflösbar.')
            continue
        if pattern not in resolved:
            resolved[pattern] = inventory_contains(inventory_query(project, '--list', '--limit', pattern), host)
        if resolved[pattern]:
            print(f'{label}: Host im Grund-Zielmuster; der Hostschalter entscheidet über die Teilnahme.')
        else:
            print(f'{label}: Host außerhalb des Grund-Zielmusters; auch „an“ fügt ihn nicht hinzu.')


def safe_directory(path, *, create=False):
    if create:
        with suppress(FileExistsError):
            path.mkdir(mode=0o700)
    if not os.path.lexists(path):
        return
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.geteuid()) or info.st_mode & 0o022:
        raise ValueError('Die Pflegeablage muss ein echtes, vor fremden Schreibzugriffen geschütztes Verzeichnis sein.')


def read_settings(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None, {}
    with os.fdopen(fd, 'rb') as handle:
        info = os.fstat(handle.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid not in (0, os.geteuid())
            or info.st_mode & 0o022
        ):
            raise ValueError('Die Pflegedatei ist keine geschützte reguläre Datei.')
        raw = handle.read(8193)
    if len(raw) > 8192:
        raise ValueError('Die Pflegedatei ist zu groß.')
    try:
        values = yaml.load(raw, Loader=_loader())  # noqa: S506 - repository SafeLoader without tags or aliases
    except (ValueError, yaml.YAMLError, RecursionError):
        raise ValueError('Die Pflegedatei enthält kein gültiges einfaches YAML.') from None
    if (
        not isinstance(values, dict)
        or set(values) - set(SWITCHES.values())
        or any(type(value) is not bool for value in values.values())
    ):
        raise ValueError('Die Pflegedatei darf ausschließlich die beiden booleschen Schalter enthalten.')
    return raw, values


@contextmanager
def project_lock(project):
    fd = os.open(project, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def replace_settings(path, content):
    if content is None:
        path.unlink()
        return
    fd, filename = tempfile.mkstemp(prefix='.participation-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(filename, path)
    finally:
        with suppress(FileNotFoundError):
            os.unlink(filename)


def maintain(project, host, selections, apply):
    with project_lock(project):
        effective, backup_kinds = inventory_switches(project, host)
        base = project / 'host_vars'
        folder = base / host
        path = folder / FILENAME
        safe_directory(base)
        safe_directory(folder)
        if any(os.path.lexists(base / f'{host}{suffix}') for suffix in ('.yml', '.yaml', '.json')):
            raise ValueError('Eine gleichnamige Hostdatei ist vorhanden. Bitte die Variablen dort von Hand pflegen.')
        raw, current = read_settings(path)
        desired = current.copy()
        for key, variable in SWITCHES.items():
            choice = selections.get(key)
            state = 'an' if effective[key] else 'aus'
            target = state if choice is None else choice
            print(f'{LABELS[key]}: {state} → {target}')
            if choice == 'erben':
                desired.pop(variable, None)
            elif choice in MODES:
                desired[variable] = MODES[choice]
        print(f'{host}: {path.relative_to(project)}')
        print('Bestehende Backup-Gruppen und Sammel-Zielmuster gelten weiter.')
        if isinstance(backup_kinds, list) and 'scripts' not in backup_kinds:
            print('Skriptbackup: Die bestehende Auswahl host_backup_kinds enthält scripts nicht.')
        show_collection_scope(project, host)
        if current == desired:
            if any(choice in MODES and effective[key] != MODES[choice] for key, choice in selections.items()):
                raise ValueError('Das Inventar überschreibt die Pflegedatei; bitte Variablenvorrang prüfen.')
            print('Keine Änderung.')
            return
        if not apply:
            print('Vorschau: nichts geschrieben. Mit --apply übernehmen.')
            return
        safe_directory(base, create=True)
        safe_directory(folder, create=True)
        local = project / '.local'
        safe_directory(local, create=True)
        backup_dir = local / 'host-participation-backups'
        safe_directory(backup_dir, create=True)
        with tempfile.NamedTemporaryFile(prefix=f'{host[:100]}-', dir=backup_dir, delete=False) as backup:
            backup.write(raw if raw is not None else b'{}\n')
            backup.flush()
            os.fsync(backup.fileno())
        print(f'Sicherung: {Path(backup.name).relative_to(project)}', flush=True)
        if read_settings(path)[0] != raw:
            raise ValueError('Die Pflegedatei wurde inzwischen geändert; bitte erneut prüfen.')
        content = yaml.safe_dump(desired).encode() if desired else None
        replace_settings(path, content)
        try:
            updated, _ = inventory_switches(project, host)
            if any(choice in MODES and updated[key] != MODES[choice] for key, choice in selections.items()):
                raise ValueError('Die Änderung wird im Inventar überschrieben.')
            if any(choice is None and updated[key] != effective[key] for key, choice in selections.items()):
                raise ValueError('Die unveränderte Einstellung würde im Inventar einen anderen Wert erhalten.')
        except (OSError, ValueError, subprocess.SubprocessError):
            if read_settings(path)[0] == content:
                replace_settings(path, raw)
            raise
        print('Übernommen: ' + ', '.join(f"{LABELS[key]} {'an' if value else 'aus'}" for key, value in updated.items()))


def main():
    parser = argparse.ArgumentParser(description='Zentrales Skriptbackup und Jobsammlung je Inventarhost pflegen.')
    parser.add_argument('--host', required=True, help='Exakter Inventarname')
    for key in SWITCHES:
        parser.add_argument('--' + key.replace('_', '-'), choices=(*MODES, 'erben'), help=LABELS[key])
    parser.add_argument('--apply', action='store_true', help='Geprüfte Änderung mit Sicherung übernehmen')
    args = parser.parse_args()
    if not HOST.fullmatch(args.host) or args.host in ('all', 'ungrouped'):
        parser.error('Erwartet wird ein exakter Inventarname, kein Zielmuster.')
    project = Path(os.environ['CONTROL_PROJECT_ROOT']).resolve()
    try:
        maintain(project, args.host, {key: getattr(args, key) for key in SWITCHES}, args.apply)
    except (OSError, subprocess.SubprocessError):
        parser.exit(1, 'Inventar oder geschützte Pflegeablage konnte nicht verarbeitet werden.\n')
    except ValueError as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
