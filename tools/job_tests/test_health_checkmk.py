import importlib.util
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'scripts/health_checkmk.py'
SPEC = importlib.util.spec_from_file_location('health_checkmk', SCRIPT)
HEALTH = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HEALTH)
NOW = 1_800_000_000
HOSTS = {
    'deb01': {'checkmk_hostname': 'SITE_VM_deb01', 'ansible_password': 'secret'},
    'win01': {'certificate_report_enabled': False},
    'no-updates': {'update_report_enabled': False},
    'disabled': {'central_job_collection_enabled': False},
    'localhost': {'central_job_collection_enabled': False},
}


@pytest.fixture
def tmp_path(checkmk_workspace):
    return checkmk_workspace


def scope(hosts=HOSTS, ages=None):
    return HEALTH.inventory_scope(hosts, list(hosts), ages or {})


def configure(project, config, *, apply=True):
    return HEALTH.configure(project, project / 'agent-local', config, apply=apply)


def row(host, service, state='ok', *, name='', message='Gemessen'):
    return {'host': host, 'service': service, 'state': state, 'name': name, 'message': message, 'data': {}}


def blocks(output, controller=()):
    """Split the Checkmk wire framing and assert local section ownership."""
    result = {}
    host = None
    local = False
    for line in ['<<<local:sep(0)>>>', *output, '0 "After health" - Example']:
        if line.startswith('<<<<'):
            if line == '<<<<>>>>':
                assert host is not None
                host = None
            else:
                assert host is None
                host = line[4:-4]
            local = False
        elif line == '<<<local:sep(0)>>>':
            local = True
        else:
            assert local
            result.setdefault(host, []).append(line)
    assert host is None
    assert result.pop(None) == [*controller, '0 "After health" - Example']
    return result


def rendered(project, now=NOW):
    return blocks(HEALTH.piggyback_lines(project, now))


def test_default_does_not_create_any_state(tmp_path):
    HEALTH.write_snapshot(tmp_path, 'update-report', [row('deb01', 'updates')], NOW)
    assert rendered(tmp_path) == {}
    assert not list(tmp_path.iterdir())


def test_checkmk_scope_missing_metrics_and_private_allowlist(tmp_path):
    config = scope()
    assert 'secret' not in json.dumps(config)
    assert configure(tmp_path, config)
    assert not configure(tmp_path, config)
    actual = rendered(tmp_path)
    assert set(actual) == {'SITE_VM_deb01', 'win01', 'no-updates'}
    assert [line.split('"')[1] for line in actual['SITE_VM_deb01']] == list(HEALTH.SERVICES.values())
    assert all(line.startswith('3 ') for lines in actual.values() for line in lines)
    assert len(actual['win01']) == 2
    assert actual['no-updates'][0].startswith('3 "Zertifikatsablauf"')
    storage = tmp_path / '.local/health-checkmk'
    assert storage.stat().st_mode & 0o777 == 0o700
    assert (storage / 'config.json').stat().st_mode & 0o777 == 0o600


def test_report_merges_by_host_and_service_and_preserves_partial_runs(tmp_path):
    configure(tmp_path, scope())
    HEALTH.write_snapshot(
        tmp_path,
        'update-report',
        [
            row('deb01', 'updates', 'warn', message='17 verfügbar'),
            row('deb01', 'reboot', 'ok', message='Kein Neustart nötig'),
            row('win01', 'updates', 'crit'),
        ],
        NOW,
    )
    HEALTH.write_snapshot(
        tmp_path,
        'certificate-report',
        [
            row('deb01', 'certificates', 'ok', name='Root-CA'),
            row('deb01', 'certificates', 'error', name='CRL', message='Nicht lesbar; Pfad prüfen'),
            row('deb01', 'certificates', 'crit', name='HTTPS', message='Abgelaufen; erneuern'),
            row('deb01', 'certificates', 'skip', name='Nicht konfiguriert'),
            row('disabled', 'certificates', 'crit'),
            row('win01', 'certificates', 'crit'),
            row('unknown-host', 'certificates', 'crit'),
        ],
        NOW + 1,
    )
    HEALTH.write_snapshot(tmp_path, 'update-report', [row('win01', 'updates', 'ok')], NOW + 2)
    HEALTH.write_snapshot(tmp_path, 'update-report', [row('win01', 'updates', 'crit')], NOW)
    actual = rendered(tmp_path, NOW + 2)
    assert actual['SITE_VM_deb01'] == [
        '1 "Ausstehende Updates" - 17 verfügbar',
        '0 "Neustartbedarf" - Kein Neustart nötig',
        '2 "Zertifikatsablauf" - HTTPS: Abgelaufen; erneuern | CRL: Nicht lesbar; Pfad prüfen | Root-CA: Gemessen',
    ]
    assert actual['win01'][0] == '0 "Ausstehende Updates" - Gemessen'
    assert len(actual['win01']) == 2
    assert 'disabled' not in actual
    assert 'unknown-host' not in actual


def test_controller_certificate_is_local_and_inventory_features_are_skipped(tmp_path):
    hosts = HOSTS | {
        'localhost': {},
        'deb01': {'features': {'update_report': 'off'}},
        'win01': {'features': {'certificate_report': False}},
    }
    config = HEALTH.inventory_scope(hosts, ['deb01', 'win01'], {})
    assert config['hosts']['deb01']['services'] == ['certificates']
    assert config['hosts']['win01']['services'] == ['updates', 'reboot']
    assert config['hosts']['localhost']['services'] == ['certificates']
    configure(tmp_path, config)
    HEALTH.write_snapshot(
        tmp_path,
        'certificate-report',
        [
            row('localhost', 'certificates', 'crit', message='CA erneuern') | {'data': {'expires': NOW}},
        ],
        NOW,
    )
    output = HEALTH.piggyback_lines(tmp_path, NOW)
    actual = blocks(output, ['2 "Zertifikatsablauf" - CA erneuern (Ablauf: 2027-01-15 08:00 UTC)'])
    assert set(actual) == {'deb01', 'win01'}


def test_parallel_reports_keep_both_updates(tmp_path):
    configure(tmp_path, scope())
    with ThreadPoolExecutor(max_workers=2) as workers:
        jobs = [
            workers.submit(
                HEALTH.write_snapshot,
                tmp_path,
                'certificate-report',
                [
                    row('deb01', 'certificates', 'crit'),
                ],
                NOW,
            ),
            workers.submit(HEALTH.write_snapshot, tmp_path, 'update-report', [row('deb01', 'updates')], NOW),
        ]
        for job in jobs:
            job.result(timeout=5)
    actual = rendered(tmp_path)['SITE_VM_deb01']
    assert actual[0].startswith('0 ')
    assert actual[2].startswith('2 ')


def test_staleness_skip_and_reenable(tmp_path):
    configure(tmp_path, scope(ages={'update-report': 40, 'certificate-report': 10}))
    HEALTH.write_snapshot(
        tmp_path,
        'update-report',
        [
            row('deb01', 'updates', 'warn'),
            row('deb01', 'reboot', 'skip'),
        ],
        NOW,
    )
    HEALTH.write_snapshot(tmp_path, 'certificate-report', [row('deb01', 'certificates')], NOW)
    actual = rendered(tmp_path, NOW + 11)['SITE_VM_deb01']
    assert actual == [
        '1 "Ausstehende Updates" - Gemessen',
        '3 "Zertifikatsablauf" - Messwert veraltet; Bericht mit --record oder --notify erneut ausführen.',
    ]
    assert all(line.startswith('3 ') for line in rendered(tmp_path, NOW + 41)['SITE_VM_deb01'])
    HEALTH.write_snapshot(tmp_path, 'update-report', [row('deb01', 'reboot', 'crit')], NOW + 50)
    assert rendered(tmp_path, NOW + 50)['SITE_VM_deb01'][1] == '2 "Neustartbedarf" - Gemessen'


def test_reconfiguring_alias_invalidates_only_that_hosts_measurements(tmp_path):
    assert configure(tmp_path, scope())
    HEALTH.write_snapshot(
        tmp_path,
        'update-report',
        [
            row('deb01', 'updates'),
            row('win01', 'updates'),
        ],
        NOW,
    )
    hosts = HOSTS | {'deb01': {'checkmk_hostname': 'NEW_deb01'}}
    assert configure(tmp_path, scope(hosts))
    actual = rendered(tmp_path)
    assert 'SITE_VM_deb01' not in actual
    assert actual['NEW_deb01'][0].startswith('3 ')
    assert actual['win01'][0].startswith('0 ')
    assert configure(tmp_path, None)
    assert rendered(tmp_path) == {}
    assert not (tmp_path / '.local/health-checkmk/snapshot.json').exists()


def test_reconfiguring_one_service_preserves_other_measurements(tmp_path):
    configure(tmp_path, scope())
    HEALTH.write_snapshot(tmp_path, 'update-report', [row('deb01', 'updates')], NOW)
    HEALTH.write_snapshot(tmp_path, 'certificate-report', [row('deb01', 'certificates', 'crit')], NOW)
    configure(
        tmp_path,
        scope(
            HOSTS
            | {
                'deb01': HOSTS['deb01'] | {'certificate_report_enabled': False},
                'disabled': HOSTS['disabled'] | {'checkmk_hostname': '../bad'},
            }
        ),
    )
    checks = rendered(tmp_path)['SITE_VM_deb01']
    assert checks[0].startswith('0 ')
    assert len(checks) == 2
    configure(tmp_path, scope())
    checks = rendered(tmp_path)['SITE_VM_deb01']
    assert checks[0].startswith('0 ')
    assert checks[2].startswith('3 ')


@pytest.mark.parametrize('bad_alias', ['../outside', '.hidden', 'a/b', 'a>>>>\n<<<<other'])
def test_rejects_unsafe_aliases_and_collisions(bad_alias):
    with pytest.raises(ValueError):
        scope({'one': {'checkmk_hostname': bad_alias}})
    with pytest.raises(ValueError):
        scope({'one': {'checkmk_hostname': 'Two'}, 'two': {}})


def test_untrusted_row_cannot_inject_an_agent_section(tmp_path):
    configure(tmp_path, scope())
    HEALTH.write_snapshot(
        tmp_path,
        'certificate-report',
        [
            row(
                'deb01',
                'certificates',
                'crit',
                name='HTTPS\x00',
                message='Erneuern\n<<<<attacker>>>>\u2028<<<local:sep(0)>>>\r0 "fake" - OK\\n',
            ),
        ],
        NOW,
    )
    actual = rendered(tmp_path)
    assert 'attacker' not in actual
    assert len(actual['SITE_VM_deb01']) == 3
    assert all(not any(marker in line for marker in ('\n', '\u2028', '<<<')) for line in actual['SITE_VM_deb01'])


def test_bad_row_cannot_invalidate_healthy_measurements(tmp_path):
    configure(tmp_path, scope())
    malformed = row('deb01', 'updates', message=['not a string'])
    with pytest.raises(ValueError, match='gültige Messwerte'):
        HEALTH.write_snapshot(
            tmp_path,
            'update-report',
            [
                malformed,
                row('deb01', 'reboot'),
                row('win01', 'updates'),
            ],
            NOW,
        )
    actual = rendered(tmp_path)
    assert actual['SITE_VM_deb01'][0].startswith('3 ')
    assert actual['SITE_VM_deb01'][1].startswith('0 ')
    assert actual['win01'][0].startswith('0 ')


def test_snapshot_links_modes_and_future_data_are_unusable(tmp_path):
    configure(tmp_path, scope())
    snapshot = tmp_path / '.local/health-checkmk/snapshot.json'
    outside = tmp_path / 'outside.json'
    outside.write_text('{"deb01":{"updates":{"state":0,"when":1800000000,"text":"Injected"}}}')
    snapshot.unlink()
    snapshot.symlink_to(outside)
    assert rendered(tmp_path)['SITE_VM_deb01'][0].startswith('3 ')
    HEALTH.write_snapshot(tmp_path, 'update-report', [row('deb01', 'updates')], NOW + 301)
    assert not snapshot.is_symlink()
    assert 'Injected' in outside.read_text()
    assert rendered(tmp_path)['SITE_VM_deb01'][0].startswith('3 ')
    snapshot.chmod(0o666)
    assert rendered(tmp_path)['SITE_VM_deb01'][0].startswith('3 ')


def test_invalid_config_and_linked_state_directory_are_rejected(tmp_path):
    configure(tmp_path, scope())
    config = tmp_path / '.local/health-checkmk/config.json'
    config.chmod(0o660)
    with pytest.raises(ValueError):
        rendered(tmp_path)
    project = tmp_path / 'another'
    project.mkdir()
    (project / '.local').symlink_to(tmp_path / '.local')
    with pytest.raises(OSError):
        configure(project, scope())


def test_cli_exposes_agent_framing(tmp_path):
    command = [sys.executable, str(SCRIPT), '--project', str(tmp_path)]
    deploy = [*command, '--agent-local-dir', str(tmp_path / 'agent-local'), '--apply']
    subprocess.run([*deploy, 'configure'], input=json.dumps(scope()), text=True, check=True, capture_output=True)
    HEALTH.write_snapshot(tmp_path, 'update-report', [row('deb01', 'updates', 'warn')], time.time())
    result = subprocess.run([*command, 'render'], text=True, check=True, capture_output=True)
    assert blocks(result.stdout.splitlines())['SITE_VM_deb01'][0] == '1 "Ausstehende Updates" - Gemessen'
    subprocess.run([*deploy, 'disable'], check=True, capture_output=True)
    assert subprocess.run([*command, 'render'], text=True, check=True, capture_output=True).stdout == ''


def test_preview_computes_config_diff_without_installing_or_changing_files(tmp_path):
    original = scope()
    assert configure(tmp_path, original, apply=False)
    assert not list(tmp_path.iterdir())
    assert configure(tmp_path, original)
    state = tmp_path / '.local/health-checkmk'
    entry = tmp_path / 'agent-local/controller_health'
    paths = [entry, *state.iterdir()]
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths}
    assert not configure(tmp_path, original, apply=False)
    changed = scope(ages={'update-report': 12345})
    assert configure(tmp_path, changed, apply=False)
    assert configure(tmp_path, None, apply=False)
    assert {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths} == before
    assert configure(tmp_path, changed)
    assert not configure(tmp_path, changed, apply=False)
    assert configure(tmp_path, None)
    assert not entry.exists()
    assert not list(state.iterdir())


def test_foreign_check_survives_default_disable_and_blocks_enable(tmp_path):
    agent = tmp_path / 'agent-local'
    agent.mkdir(mode=0o750)
    agent.chmod(0o750)
    other_check = agent / 'script_jobs'
    other_check.write_text('existing job check')
    entry = agent / 'controller_health'
    entry.write_text('foreign check')
    entry.chmod(0o755)
    assert not configure(tmp_path, None, apply=False)
    assert not configure(tmp_path, None)
    for apply in (False, True):
        with pytest.raises(ValueError, match='nicht eindeutig'):
            configure(tmp_path, scope(), apply=apply)
    assert not (tmp_path / '.local').exists()
    assert entry.read_text() == 'foreign check'
    assert other_check.read_text() == 'existing job check'
    assert agent.stat().st_mode & 0o777 == 0o750


def test_foreign_replacement_is_neither_overwritten_nor_removed(tmp_path):
    configure(tmp_path, scope())
    agent = tmp_path / 'agent-local'
    assert agent.is_dir()
    agent.chmod(0o750)
    entry = agent / 'controller_health'
    original = entry.read_bytes()
    entry.write_text('replaced locally')
    for config in (None, scope()):
        with pytest.raises(ValueError, match='nicht eindeutig'):
            configure(tmp_path, config)
    assert entry.read_text() == 'replaced locally'
    assert agent.stat().st_mode & 0o777 == 0o750
    entry.write_bytes(original)
    assert configure(tmp_path, None)
    assert not entry.exists()
    assert agent.stat().st_mode & 0o777 == 0o750
    entry.write_bytes(original)
    entry.chmod(0o755)
    with pytest.raises(ValueError, match='nicht eindeutig'):
        configure(tmp_path, scope())


def test_symlinks_and_unsafe_directories_are_never_followed_or_changed(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    agent = tmp_path / 'agent-local'
    agent.symlink_to(outside, target_is_directory=True)
    with pytest.raises(OSError):
        configure(tmp_path, scope())
    assert not list(outside.iterdir())
    agent.unlink()
    agent.mkdir()
    agent.chmod(0o770)
    with pytest.raises(ValueError, match='geschützte lokale Ablage'):
        configure(tmp_path, scope())
    assert agent.stat().st_mode & 0o777 == 0o770
    agent.chmod(0o750)
    target = outside / 'foreign'
    target.write_text('do not touch')
    entry = agent / 'controller_health'
    entry.symlink_to(target)
    with pytest.raises(ValueError, match='nicht eindeutig'):
        configure(tmp_path, scope())
    assert entry.is_symlink()
    assert target.read_text() == 'do not touch'


def test_tracked_check_replaced_by_symlink_blocks_disabling(tmp_path):
    configure(tmp_path, scope())
    entry = tmp_path / 'agent-local/controller_health'
    target = tmp_path / 'foreign'
    target.write_bytes(entry.read_bytes())
    entry.unlink()
    entry.symlink_to(target)
    with pytest.raises(ValueError, match='nicht eindeutig'):
        configure(tmp_path, None)
    assert entry.is_symlink()
    assert target.is_file()
    assert (tmp_path / '.local/health-checkmk/config.json').is_file()


def test_ansible_localhost_check_mode_and_job_role_isolation(tmp_path):
    executable = shutil.which('ansible-playbook', path=f'{Path(sys.executable).parent}:{os.environ["PATH"]}')
    if not executable:
        pytest.skip('ansible-playbook not installed')
    (tmp_path / 'roles').mkdir()
    shutil.copytree(ROOT / 'roles/script_jobs_checkmk', tmp_path / 'roles/script_jobs_checkmk')
    (tmp_path / 'scripts').mkdir()
    shutil.copy(SCRIPT, tmp_path / 'scripts')
    shutil.copy(ROOT / 'playbooks/scripts/checkmk_jobs.yml', tmp_path)
    inventory = tmp_path / 'inventory.yml'
    inventory.write_text(
        'all:\n  children:\n    all_linux_systems:\n      hosts:\n'
        '        localhost:\n          ansible_connection: local\n'
        '        fixture01:\n          checkmk_hostname: FIXTURE_VM_fixture01\n'
    )
    agent = tmp_path / 'agent-local'
    agent.mkdir()
    agent.chmod(0o750)
    other_check = agent / 'script_jobs'
    other_check.write_text('existing unrelated executable')
    entry = agent / HEALTH.ENTRY
    config = tmp_path / '.local/health-checkmk/config.json'
    options = [
        executable,
        '-i',
        str(inventory),
        str(tmp_path / 'checkmk_jobs.yml'),
        '--limit',
        'localhost',
        '--tags',
        'controller-health',
    ]
    env = os.environ | {
        'ANSIBLE_HOME': str(tmp_path / 'ansible-home'),
        'ANSIBLE_ROLES_PATH': str(tmp_path / 'roles'),
        'ANSIBLE_NOCOLOR': '1',
    }

    def run(enabled, age, check, changed):
        extra = {
            'ansible_become': False,
            'script_jobs_checkmk_health_enabled': enabled,
            'script_jobs_checkmk_linux_local_dir': str(agent),
            'script_jobs_checkmk_health_max_age_seconds': {'update-report': age},
        }
        command = [*options, '-e', json.dumps(extra)]
        if check:
            command.append('--check')
        result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert f'changed={changed}' in result.stdout, result.stdout
        assert 'Install Linux read-only checks' not in result.stdout, result.stdout
        assert other_check.read_text() == 'existing unrelated executable'
        assert agent.stat().st_mode & 0o777 == 0o750

    entry.write_text('foreign object')
    run(False, 100, False, 0)
    assert entry.read_text() == 'foreign object' and not config.exists()
    entry.unlink()
    run(True, 100, True, 1)
    assert not entry.exists() and not config.exists()
    run(True, 100, False, 1)
    assert entry.is_file() and config.is_file()
    previous = config.read_bytes()
    run(True, 100, True, 0)
    run(True, 101, True, 1)
    assert config.read_bytes() == previous
    run(False, 100, True, 1)
    assert entry.is_file() and config.is_file()
    run(False, 100, False, 1)
    assert not entry.exists() and not config.exists()
