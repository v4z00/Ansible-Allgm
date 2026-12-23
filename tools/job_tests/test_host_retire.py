import json
import hashlib
import os
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import host_retire  # noqa: E402
import host_retire_state  # noqa: E402
import retire_checkmk  # noqa: E402


HOST = 'retired-guest'
OTHER = 'keep-guest'
ADDRESS = '192.0.2.23'  # TEST-NET; the target is never contacted.
NOTIFICATION_SETTINGS = host_retire.notification_settings


def write(path, content):
    if not path.parent.exists():
        missing = [parent for parent in path.parents if not parent.exists()]
        for parent in reversed(missing):
            parent.mkdir(mode=0o700)
    path.write_text(content)
    path.chmod(0o600)
    return path


def files(root):
    return {
        path.relative_to(root).as_posix(): (path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
        for path in root.rglob('*')
        if path.is_file()
    }


@pytest.fixture
def controller(tmp_path, monkeypatch):
    if not shutil.which('ansible-inventory'):
        pytest.skip('Ansible runtime not installed')
    project = tmp_path / 'project'
    home = tmp_path / 'home'
    project.mkdir(mode=0o700)
    home.mkdir(mode=0o700)
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('CONTROL_PROJECT_ROOT', str(project))
    config = write(project / 'ansible.cfg', '[defaults]\ninventory = inventory\n')
    monkeypatch.setenv('ANSIBLE_CONFIG', str(config))
    monkeypatch.delenv('ANSIBLE_INVENTORY', raising=False)
    monkeypatch.delenv('ANSIBLE_VARS_ENABLED', raising=False)
    write(
        project / 'inventory/10_static.yml',
        f'''
all:
  children:
    checkmk_managed_hosts:
      hosts:
        {HOST}:
          ansible_host: {ADDRESS}
        {OTHER}:
          ansible_host: 192.0.2.24
    certificate_backup_hosts:
      hosts:
        {HOST}:
        {OTHER}:
''',
    )
    write(project / 'inventory_config.yml', f'host_overrides:\n  {HOST}: {{}}\n  {OTHER}: {{}}\n')
    write(project / f'host_vars/{HOST}/controller-participation.yml', 'central_script_backup_enabled: false\n')
    (project / 'inventory/host_vars').symlink_to('../host_vars')
    write(project / f'host_vars/{OTHER}.yml', 'retention_owner: other\n')
    write(
        project / 'group_vars/all/settings.yml',
        f'''
features: {{checkmk: false}}
controller_schedules:
  - name: one
    command: updates
    args: [--limit, {HOST}]
    cron: {{minute: 0, hour: 5, weekday: sun}}
  - name: other
    command: updates
    args: [--limit, {OTHER}]
    cron: {{minute: 0, hour: 5, weekday: sun}}
''',
    )
    (project / 'inventory/group_vars').symlink_to('../group_vars')
    write(
        project / '.local/controller-settings.yml',
        f'''
schema: 1
hosts:
  {HOST}: {{host_backup_kinds: [certificates]}}
  {OTHER}: {{host_backup_kinds: [system]}}
''',
    )
    write(project / '.local/docker-networks.json', json.dumps({'schema': 1, 'hosts': {HOST: {}, OTHER: {}}}))
    write(
        project / 'config/script_jobs_controller.json',
        json.dumps(
            {
                'targets': f'{HOST},{OTHER}',
                'labels': {'hosts': {HOST: 'Retire', OTHER: 'Keep'}},
                'source_overrides': {HOST: {'root': '/retire'}, OTHER: {'root': '/keep'}},
            }
        ),
    )
    # Keep the actual channel resolver and sender unavailable in this sandbox;
    # the tests only mock the optional result transport, never inventory.
    monkeypatch.setattr(host_retire, 'notification_settings', lambda *_: ([], None, None))
    return project, home


def command(capsys, *args, expected=0):
    status = host_retire.main(['--host', HOST, *args])
    output = capsys.readouterr()
    assert status == expected, output.out + output.err
    match = re.search(r'^PLAN_SHA256: ([0-9a-f]{64})$', output.out, re.M)
    assert match, output.out + output.err
    return match[1], output.out


def test_preview_apply_and_restore_keep_foreign_changes(controller, capsys):
    project, home = controller
    known = write(home / '.ssh/known_hosts', f'{HOST} ssh-ed25519 AAAA\n{OTHER} ssh-ed25519 BBBB\n')
    initial = files(project)
    key, output = command(capsys)
    assert files(project) == initial
    assert not (project / '.local/host-retire').exists()
    assert 'Zeitplan one' in output and 'Zeitplan other' not in output
    assert '365 Tage' in output
    command(capsys, '--apply', key)
    inventory = host_retire.inventory(project)
    assert set(host_retire.memberships(inventory)) == {OTHER}
    assert known.read_text() == f'{OTHER} ssh-ed25519 BBBB\n'
    assert json.loads((project / '.local/docker-networks.json').read_text())['hosts'] == {OTHER: {}}
    config = json.loads((project / 'config/script_jobs_controller.json').read_text())
    assert config['targets'] == OTHER and config['source_overrides'] == {OTHER: {'root': '/keep'}}
    raw, state = host_retire_state.read_state(project, HOST)
    assert state['phase'] == 'retired'
    assert all(isinstance(item['before'], str) for item in state['patches'])
    assert b'PLAN_SHA256' not in raw
    foreign = project / f'host_vars/{OTHER}.yml'
    foreign.write_text('retention_owner: later-change\n')
    known.write_text(known.read_text() + 'new-foreign ssh-ed25519 CCCC\n')
    key, _ = command(capsys, '--restore')
    command(capsys, '--restore', '--apply', key)
    assert set(host_retire.memberships(host_retire.inventory(project))) == {HOST, OTHER}
    assert foreign.read_text() == 'retention_owner: later-change\n'
    assert set(known.read_text().splitlines()) == {
        f'{HOST} ssh-ed25519 AAAA',
        f'{OTHER} ssh-ed25519 BBBB',
        'new-foreign ssh-ed25519 CCCC',
    }
    assert host_retire_state.blocked_schedule(project, 'one')
    assert not host_retire_state.blocked_schedule(project, 'other')
    inactive, rules = host_retire_state.backup_rules(project, HOST)
    assert not inactive and len(rules) == 1


def test_stale_preview_and_duplicate_host_argument(controller, capsys):
    project, _ = controller
    plan, _ = command(capsys)
    path = project / 'inventory/10_static.yml'
    path.write_text(path.read_text() + '# edited after preview\n')
    _, output = command(capsys, '--apply', plan, expected=1)
    assert 'Vorschau:' in output
    assert not (project / '.local/host-retire').exists()
    with pytest.raises(SystemExit) as error:
        host_retire.main(['--host', HOST, '--host', OTHER])
    assert error.value.code == 2
    with pytest.raises(SystemExit):
        host_retire.main(['--host', 'retired-*'])


def test_known_hosts_hash_shared_and_marker(controller, capsys):
    project, home = controller
    path = write(
        home / '.ssh/known_hosts',
        f'{HOST} ssh-ed25519 AAAA\n{HOST},foreign ssh-ed25519 BBBB\n'
        f'foreign ssh-ed25519 CCCC\n{HOST} ssh-ed25519 CCCC\n'
        f'@cert-authority {HOST} ssh-ed25519 DDDD\n',
    )
    subprocess.run(['ssh-keygen', '-H', '-f', str(path)], check=True, capture_output=True)
    # Preserve the entry carrying foreign aliases even if ssh-keygen split it
    # into hashes sharing the same public key.
    plan, _ = command(capsys)
    command(capsys, '--apply', plan)
    lines = path.read_text().splitlines()
    assert not any(line.endswith('AAAA') for line in lines)
    assert any(line.endswith('BBBB') for line in lines)
    assert sum(line.endswith('CCCC') for line in lines) == 2
    assert any(line.startswith('@cert-authority ') for line in lines)
    assert (project / '.local/host-retire').is_dir()


def test_retries_real_checkmk_adapter_after_initial_outage(controller, capsys, monkeypatch):
    project, _ = controller
    write(
        project / 'group_vars/all/settings.yml',
        '''
features: {checkmk: true}
checkmk_server_url: https://monitor.example.invalid
checkmk_site: fixture
checkmk_api_user: automation
checkmk_api_password: mock-password-only
checkmk_target_folder: /linux
''',
    )
    calls = []
    outage = True
    removed = False
    activated = False
    activation_available = False
    change = {
        'id': '12345678-0000-0000-0000-0123456789ab',
        'action_name': 'delete-host',
        'user_id': 'automation',
        'text': f'Deleted host {HOST}',
    }
    activation_id = '87654321-0000-0000-0000-0123456789ab'

    def request(self, method, path, **_kwargs):
        nonlocal removed, activated
        calls.append((method, path))
        if outage:
            raise retire_checkmk.Stop('error', 'Prüfe den vorübergehend unerreichbaren Checkmk-Server.')
        if method == 'GET' and path.startswith('/objects/host_config/'):
            if removed:
                return None, None
            return {
                'domainType': 'host_config',
                'id': HOST,
                'extensions': {
                    'attributes': {
                        'alias': HOST,
                        'ipaddress': ADDRESS,
                        'meta_data': {
                            'created_at': 7,
                            'created_by': 'automation',
                        },
                    },
                    'effective_attributes': {},
                    'is_cluster': False,
                    'folder': '/linux',
                },
            }, '"revision"'
        if method == 'GET' and path == retire_checkmk.PENDING:
            return {'value': [change] if removed and not activated else []}, '"pending"'
        if method == 'GET' and path == retire_checkmk.HOSTS:
            return {'value': [{'id': HOST, 'extensions': {'is_cluster': False}}]}, None
        if method == 'GET' and path.startswith('/objects/host/'):
            return None, None
        if method == 'DELETE':
            removed = True
            return None, None
        if method == 'POST' and path == retire_checkmk.ACTIVATE:
            if not activation_available:
                raise retire_checkmk.Stop('error', 'Aktivierungsdienst ist vorübergehend nicht verfügbar.')
            activated = True
            return {'domainType': 'activation_run', 'id': activation_id}, None
        if method == 'GET' and path == retire_checkmk.ACTIVATION + activation_id:
            return {
                'domainType': 'activation_run',
                'id': activation_id,
                'extensions': {
                    'changes': [change],
                    'sites': ['fixture'],
                    'force_foreign_changes': False,
                    'is_running': False,
                    'status_per_site': [{'site': 'fixture', 'phase': 'done', 'state': 'success'}],
                },
            }, None
        pytest.fail(f'Unexpected mock Checkmk call: {method} {path}')

    monkeypatch.setattr(retire_checkmk.API, 'request', request)
    key, _ = command(capsys, expected=1)
    assert all(method == 'GET' for method, _ in calls)
    command(capsys, '--apply', key, expected=1)
    assert HOST not in host_retire.memberships(host_retire.inventory(project))
    raw, state = host_retire_state.read_state(project, HOST)
    assert b'mock-password-only' not in raw and 'checkmk_api_password' not in state['host_identity']
    outage = False
    key, _ = command(capsys, '--retry')
    command(capsys, '--retry', '--apply', key, expected=1)
    assert removed and not activated
    _, saved = host_retire_state.read_state(project, HOST)
    assert saved['checkmk']['retry']['change'] == change['id']
    activation_available = True
    key, _ = command(capsys, '--retry')
    command(capsys, '--retry', '--apply', key)
    assert activated and sum(method == 'DELETE' for method, _ in calls) == 1


def test_refuses_foreign_symlink_but_applies_independent_edits(controller, capsys):
    project, _ = controller
    blocked = project / '.local/docker-networks.json'
    blocked.unlink()
    foreign = write(project.parent / 'foreign.json', '{"schema": 1, "hosts": {"retired-guest": {}}}')
    blocked.symlink_to(foreign)
    key, _ = command(capsys, expected=1)
    command(capsys, '--apply', key, expected=1)
    assert HOST not in host_retire.memberships(host_retire.inventory(project))
    assert json.loads(foreign.read_text())['hosts'] == {HOST: {}}
    blocked.unlink()
    key, _ = command(capsys, '--retry')
    command(capsys, '--retry', '--apply', key)


def test_generated_sources_bound_by_id_and_name(controller, capsys):
    project, _ = controller
    proxmox = write(
        project / 'inventory/20_proxmox.yml',
        yaml.safe_dump(
            {
                'all': {
                    'hosts': {
                        HOST: {'proxmox_source': 'cluster', 'proxmox_type': 'qemu', 'proxmox_vmid': 123},
                    }
                }
            }
        ),
    )
    key, _ = command(capsys)
    command(capsys, '--apply', key)
    assert HOST not in proxmox.read_text()
    rows = host_retire_state.active(host_retire_state.registry(project))
    assert host_retire_state.dynamic_block(rows, 'renamed', ['proxmox', 'cluster', 'qemu', 123])
    assert host_retire_state.dynamic_block(rows, HOST.upper(), ['hyperv', 'other', 'random-id'])
    assert not host_retire_state.dynamic_block(rows, OTHER, ['proxmox', 'another-cluster', 'qemu', 123])


def test_health_scope_preserves_snapshot_and_new_service_hosts(controller, capsys):
    from health_checkmk import piggyback_lines

    project, _ = controller
    config = {
        'max_age_seconds': {'update-report': 60, 'certificate-report': 60},
        'hosts': {HOST: {'alias': HOST, 'services': ['reboot']}, OTHER: {'alias': OTHER, 'services': ['certificates']}},
    }
    scope = write(project / '.local/health-checkmk/config.json', json.dumps(config, indent=2) + '\n')
    historical = write(project / '.local/health-checkmk/snapshot.json', '{}\n')
    assert f'<<<<{HOST}>>>>' in list(piggyback_lines(project, 100))
    plan, output = command(capsys)
    assert '.local/health-checkmk/config.json' in output
    command(capsys, '--apply', plan)
    assert f'<<<<{HOST}>>>>' not in list(piggyback_lines(project, 100))
    assert f'<<<<{OTHER}>>>>' in list(piggyback_lines(project, 100))
    assert historical.read_text() == '{}\n'
    later = json.loads(scope.read_text())
    later['max_age_seconds']['certificate-report'] = 120
    later['hosts']['new-foreign'] = {'alias': 'new-foreign', 'services': ['reboot']}
    scope.write_text(json.dumps(later, sort_keys=True))
    plan, _ = command(capsys, '--restore')
    command(capsys, '--restore', '--apply', plan)
    assert json.loads(scope.read_text()) == later | {'hosts': later['hosts'] | {HOST: config['hosts'][HOST]}}
    assert historical.read_text() == '{}\n'


def test_retention_backend_protects_old_archives_during_retirement_and_after_restore(controller, capsys):
    from test_host_backup_archive import archive, run_backend

    project, _ = controller
    directory = project / 'scripts'
    directory.mkdir(mode=0o700)
    shutil.copyfile(ROOT / 'scripts/host_retire_state.py', directory / 'host_retire_state.py')
    mount = project.parent / 'test-mount'
    mount.mkdir()
    stage = project.parent / 'stage'
    stage.mkdir()
    archive(stage / 'backup.tar.gz', 'etc/test')
    archived = datetime.now(UTC) - timedelta(days=80)
    name = archived.strftime('controller-auto-%Y%m%dT%H%M%SZ-0123456789ab')
    old = mount / 'Confbackups' / 'autobackup' / HOST / 'system' / name
    old.mkdir(parents=True)
    archive(old / 'backup.tar.gz', 'etc/test')
    checksum = hashlib.sha256((old / 'backup.tar.gz').read_bytes()).hexdigest()
    write(
        old / 'manifest.json',
        json.dumps(
            {
                'owner': 'controller-autobackup-v1',
                'host': HOST,
                'kind': 'system',
                'id': name,
                'created_at': archived.isoformat(),
                'files': {'backup.tar.gz': checksum},
            }
        ),
    )
    old.chmod(0o700)
    (old / 'backup.tar.gz').chmod(0o600)
    config = {
        'publisher_root': str(project),
        'root': str(mount),
        'host': HOST,
        'kind': 'system',
        'stage': str(stage),
        'retention': {'days': 1, 'weeks': 0, 'months': 0},
        'target_check': [sys.executable, '/dev/null', str(mount)],
    }

    def run(**options):
        return run_backend('commit.yml', config | options, env=dict(os.environ, TMPDIR=str(project.parent)))

    plan, _ = command(capsys)
    command(capsys, '--apply', plan)
    result = run(preview=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['entries'][name]['decision'] == 'stillgelegt'
    assert run().returncode != 0
    plan, _ = command(capsys, '--restore')
    command(capsys, '--restore', '--apply', plan)
    result = run()
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['removed'] == []
    assert old.is_dir()
    _, rules = host_retire_state.backup_rules(project, HOST)
    assert 'separate Freigabe' in host_retire_state.archive_reason(
        archived, rules, datetime.now(UTC) + timedelta(days=400)
    )


def test_jobs_exclude_old_alarms_but_keep_history(controller, capsys, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'artifacts/script-library/lib/python'))
    from job_store import Store

    project, _ = controller
    store = Store(project / 'controller.sqlite3')
    try:
        store.host = HOST
        retired_run = store.begin('backup')
        store.update(retired_run, 'failed', 'OLD-ONLY', exit_code=1)
        store.health(HOST, 'unreachable')
        pending = store.failure_reports(['backup'], channels=('mail',))
        store.host = OTHER
        active_run = store.begin('backup')
        store.update(active_run, 'failed', 'FOREIGN-ONLY', exit_code=1)
        plan, _ = command(capsys)
        command(capsys, '--apply', plan)
        store.hide_retired_jobs(*host_retire_state.job_exclusions(project))
        reports = store.failure_reports(['backup'], channels=('mail',))
        assert len(reports) == 1
        assert reports[0]['id'] != pending[0]['id'] and 'FOREIGN-ONLY' in reports[0]['body']
        assert store.db.execute('SELECT COUNT(*) FROM runs WHERE source=?', (HOST,)).fetchone()[0] == 1
    finally:
        store.db.close()


def test_duplicate_checkmk_name_blocks_monitoring_but_not_inventory(controller, capsys, monkeypatch):
    project, _ = controller
    write(project / 'group_vars/all/settings.yml', 'features: {checkmk: true}\n')
    write(project / f'host_vars/{OTHER}.yml', f'checkmk_hostname: {HOST}\n')
    monkeypatch.setattr(retire_checkmk, 'plan', lambda *_: pytest.fail('must not inspect an ambiguous target'))
    key, output = command(capsys, expected=1)
    assert 'doppelt zugeordneten Checkmk-Namen' in output
    command(capsys, '--apply', key, expected=1)
    assert HOST not in host_retire.memberships(host_retire.inventory(project))


def install_control_fixture(project):
    for relative in (
        'bin/control',
        'bin/control.d/host-retire.json',
        'bin/control.d/host-retire.sh',
        'lib/controller_environment.sh',
        'scripts/control_runtime.py',
        'scripts/controller_i18n.py',
        'scripts/controller_local_settings.py',
        'scripts/retire_checkmk.py',
        'scripts/controller_schedules.py',
        'scripts/job_cron_guard.py',
        'scripts/host_retire.py',
        'scripts/host_retire_files.py',
        'scripts/host_retire_state.py',
    ):
        dest = project / relative
        dest.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
        shutil.copy2(ROOT / relative, dest)
    shutil.copytree(ROOT / 'lib/i18n', project / 'lib/i18n')
    shutil.copytree(
        ROOT / 'lib/ansible_plugins/vars',
        project / 'lib/ansible_plugins/vars',
        ignore=shutil.ignore_patterns('__pycache__'),
    )
    library = project / 'artifacts/script-library'
    library.parent.mkdir(mode=0o700)
    shutil.copytree(ROOT / 'artifacts/script-library', library, ignore=shutil.ignore_patterns('__pycache__'))


def test_real_control_entrypoint_preview_is_read_only(controller):
    project, _ = controller
    install_control_fixture(project)
    before = files(project)
    env = os.environ.copy()
    env.pop('PYTHONDONTWRITEBYTECODE', None)
    result = subprocess.run(
        [str(project / 'bin/control'), 'host-retire', '--host', HOST],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'Vorschau:' in result.stdout and 'PLAN_SHA256:' in result.stdout
    assert files(project) == before


def test_hyperv_collector_does_not_readmit_renamed_retired_vm(controller, monkeypatch):
    import hyperv_inventory

    project, _ = controller
    endpoint = 'hypervisor'
    vm_id = '66778899-aaaa-bbbb-cccc-ddeeff001122'
    normal_id = '11223344-aaaa-bbbb-cccc-ddeeff001122'
    monkeypatch.setattr(
        hyperv_inventory,
        'fetch',
        lambda *_: {
            endpoint: {
                'ini': f'[{vm_id}]\nname=renamed\ndns=renamed.example.invalid\n'
                f'[{normal_id}]\nname={OTHER}\ndns={OTHER}.example.invalid\n',
                'vms': [
                    {'id': vm_id, 'name': 'renamed', 'state': 'Running'},
                    {'id': normal_id, 'name': OTHER, 'state': 'Running'},
                ],
            }
        },
    )
    retired = [{'host': HOST, 'identities': [['hyperv', 'previous-hypervisor', vm_id]]}]
    hosts, groups, skips = hyperv_inventory.collect(
        project,
        {'hyperv_sources': {endpoint: {}}},
        {endpoint: {}},
        retired=retired,
    )
    assert set(hosts) == {OTHER}
    assert set(groups['hyperv_guests']['hosts']) == {OTHER}
    assert skips[0]['vm_id'] == vm_id


def test_preview_shows_effective_assignments_without_private_values(controller, capsys):
    project, _ = controller
    write(
        project / f'host_vars/{HOST}/selection.yml',
        '''
certificate_backup_paths: [/private/cert-object]
central_job_collection_enabled: false
script_jobs:
  - name: nightly-local
    script: hidden-body.sh
script_jobs_sets:
  group-jobs:
    - name: nightly-from-set
      secret: never-print-me
script_jobs_selected_sets: [group-jobs]
script_jobs_systemd_profiles:
  snapshots:
    - {job: snap-status, unit: private-systemd-unit.service}
script_jobs_systemd_selected_profiles: [snapshots]
docker_networks: [{name: blue-edge, gateway: 192.0.2.99}]
''',
    )
    local = project / '.local/docker-networks.json'
    write(local, json.dumps({'schema': 1, 'hosts': {HOST: {'imported-net': {'token': 'private-token'}}}}))
    _, output = command(capsys)
    for label in (
        'certificate_backup_hosts',
        'Zertifikatszuordnungen',
        'wirksam: certificates',
        'zentrale Jobsammlung: aus',
        'Host ausgewählt',
        'nightly-local',
        'nightly-from-set',
        'snap-status',
        'blue-edge',
        'imported-net',
    ):
        assert label in output
    for secret in (
        'private/cert-object',
        'hidden-body.sh',
        'never-print-me',
        '192.0.2.99',
        'private-systemd-unit.service',
        'private-token',
    ):
        assert secret not in output


def test_old_cron_ticket_narrows_safe_job_and_blocks_restart_schedules(controller, capsys):
    from controller_schedules import policy_ticket, schedule_policy

    project, _ = controller
    install_control_fixture(project)
    settings = {'features': {'checkmk': False, 'schedules': True}, 'controller_schedules': []}
    narrow = ['--limit', f'{HOST},{OTHER}']
    group = ['--limit', 'checkmk_managed_hosts']
    for command_name, args in (
        ('ping', narrow),
        ('crl-renew', group),
        ('docker-update', group),
    ):
        settings['controller_schedules'].append(
            {
                'name': command_name,
                'command': command_name,
                'args': args.copy(),
                'cron': {'minute': 0, 'hour': 5, 'weekday': 'sun'},
            }
        )
    for name in ('ping', 'crl-renew', 'docker-update', 'schedules'):
        relative = f'bin/control.d/{name}.sh'
        write(project / relative, 'printf "INVOKED %s\\n" "$*"\n')
        write(
            project / f'bin/control.d/{name}.json',
            json.dumps(
                {
                    'schema': 1,
                    'commands': [
                        {
                            'name': name,
                            'handler': relative,
                            'feature': 'schedules' if name == 'schedules' else None,
                        }
                    ],
                }
            ),
        )
    write(project / 'group_vars/all/settings.yml', yaml.safe_dump(settings))
    plan, output = command(capsys)
    assert f'Zeitplan ping: geprüfter Cron-Aufruf nur noch für {OTHER}' in output
    assert 'Zeitplan crl-renew: checkmk_managed_hosts gesperrt' in output
    assert 'Zeitplan docker-update: checkmk_managed_hosts gesperrt' in output
    command(capsys, '--apply', plan)

    def run(name, args, job=None):
        job = 'controller.' + (job or name)
        ticket = policy_ticket(job, name, args, 'automatic', schedule_policy(None))
        env = dict(os.environ, HM_JOB_NAME=job, HM_JOB_MANAGED='1', CONTROLLER_SCHEDULE_POLICY=ticket)
        return subprocess.run([str(project / 'bin/control'), name, *args], env=env, capture_output=True, text=True)

    active = run('ping', narrow)
    assert active.returncode == 0 and active.stdout == f'INVOKED --limit {OTHER}\n', active.stderr
    for name, old_job in [('crl-renew', None), ('docker-update', None), ('crl-renew', 'stale-cron')]:
        stopped = run(name, group, old_job)
        assert stopped.returncode == 0 and not stopped.stdout and 'gesperrt' in stopped.stderr
    key, _ = command(capsys, '--restore')
    command(capsys, '--restore', '--apply', key)
    assert run('ping', narrow).stdout == f'INVOKED --limit {HOST},{OTHER}\n'
    assert not run('crl-renew', group).stdout


def test_partial_inventory_still_visible_but_excluded_from_new_reports(controller, capsys, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'artifacts/script-library/lib/python'))
    from job_store import Store

    project, _ = controller
    write(project / 'inventory_config.yml', f'hyperv_sources: {{{HOST}: {{}}}}\n')
    plan, _ = command(capsys, expected=1)
    command(capsys, '--apply', plan, expected=1)
    assert HOST in host_retire.memberships(host_retire.inventory(project))
    assert host_retire_state.retired_names(project) == {HOST}
    with closing(Store(project / 'controller.sqlite3', host=HOST)) as store:
        store.update(store.begin('backup'), 'failed', 'OLD-ONLY', exit_code=1)
        store.host = OTHER
        store.update(store.begin('backup'), 'failed', 'FOREIGN-ONLY', exit_code=1)
        store.hide_retired_jobs(*host_retire_state.job_exclusions(project))
        reports = store.failure_reports(['backup'], channels=('mail',))
        assert len(reports) == 1 and 'FOREIGN-ONLY' in reports[0]['body']


def test_apply_sends_german_partial_summary_through_configured_channel(controller, capsys, monkeypatch):
    project, _ = controller
    monkeypatch.syspath_prepend(str(ROOT / 'artifacts/script-library/lib/python'))
    import notify_channels

    sent = []

    class Sender:
        def __init__(self, config, tls):
            assert config['topic'] == 'fixture'

        def send(self, message):
            sent.append(message)
            return SimpleNamespace(ok=True)

    monkeypatch.setitem(notify_channels.SENDERS, 'ntfy', Sender)
    monkeypatch.setattr(host_retire, 'notification_settings', NOTIFICATION_SETTINGS)
    write(
        project / 'group_vars/all/settings.yml',
        '''
features: {checkmk: false}
notification_channels:
  ntfy:
    enabled: true
    server_url: https://ntfy.example.invalid
    topic: fixture
    token: tk_do-not-send-this-token
notification_routes:
  update_notice: [ntfy]
''',
    )
    write(project / 'inventory_config.yml', f'hyperv_sources: {{{HOST}: {{}}}}\n')
    key, _ = command(capsys, expected=1)
    assert not sent
    _, output = command(capsys, '--apply', key, expected=1)
    assert 'ntfy: zugestellt' in output
    assert len(sent) == 1
    assert 'Teilfehler' in sent[0].text and '--retry' in sent[0].text and 'Manuell:' in sent[0].text
    assert 'do-not-send-this-token' not in sent[0].text
