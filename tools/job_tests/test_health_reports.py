"""Verify report orchestration with synthetic inventory, stores and transports."""

import argparse
from contextlib import closing
from datetime import UTC, datetime, timedelta
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import health_checkmk  # noqa: E402
import health_reports as reports  # noqa: E402
from host_retire_state import locked, save_state  # noqa: E402

state = reports.history
NOW = 1_800_000_000


def row(host='alpha', service='certificates', name='TLS', status='ok', **data):
    return {
        'host': host,
        'service': service,
        'name': name,
        'state': status,
        'message': 'Messung; Quelle prüfen.',
        'data': data,
    }


def options(report, **overrides):
    return argparse.Namespace(
        **({'report': report, 'limit': None, 'notify': False, 'record': False, 'json': True} | overrides)
    )


@pytest.mark.parametrize('report', reports.SERVICES)
def test_retirement_skips_without_collector_contact_or_writes(tmp_path, monkeypatch, capsys, report):
    phases = {
        'pending': 'retiring',
        'retired': 'retired',
        'restoring': 'restoring',
        'back': 'restored',
        'gone': 'retired',
    }
    for host, phase in phases.items():
        save_state(
            tmp_path,
            host,
            None,
            {'schema': 1, 'host': host, 'phase': phase, 'identities': [], 'schedules': [], 'archives': []},
        )
    targets = ['Pending', 'retired', 'restoring', 'back']
    inventory = {
        '_meta': {'hostvars': {'localhost': {'central_job_collection_enabled': False}}},
        'all': {'children': ['all_linux_systems', 'all_windows_systems']},
        'all_linux_systems': {'hosts': targets},
        'all_windows_systems': {'hosts': ['Pending']},
    }
    monkeypatch.setattr(reports, 'inventory_query', lambda *args: inventory)
    monkeypatch.setattr(state, 'database_path', lambda project: project / 'missing.sqlite3')
    contacted = []

    def collect(project, hosts, now, previous):
        contacted.extend(hosts)
        return [row(host, service) for host in hosts for service in reports.SERVICES[report]]

    monkeypatch.setattr(reports, 'import_module', lambda name: SimpleNamespace(collect=collect))

    def tree():
        return {
            p.relative_to(tmp_path): (p.read_bytes(), p.stat().st_mtime_ns) for p in tmp_path.rglob('*') if p.is_file()
        }

    before = tree()
    assert reports.execute(tmp_path, options(report, limit='all')) == 0
    data = json.loads(capsys.readouterr().out)
    assert contacted == ['back']
    retired = [item for item in data['rows'] if item['host'] in {'Pending', 'retired', 'restoring'}]
    assert len(retired) == 3 * len(reports.SERVICES[report])
    assert all(item['state'] == 'skip' and 'Stilllegungsregister' in item['message'] for item in retired)

    assert reports.execute(tmp_path, options(report, limit='gone')) == 0
    data = json.loads(capsys.readouterr().out)
    assert {(item['host'], item['state']) for item in data['rows']} == {('gone', 'skip')}
    assert contacted == ['back'] and tree() == before

    (tmp_path / '.local/host-retire/gone.json').write_text('{}')
    monkeypatch.setattr(reports, 'inventory_query', lambda *args: pytest.fail('must stop before inventory'))
    assert reports.execute(tmp_path, options(report)) == 2
    assert 'keine Hostabfrage' in json.loads(capsys.readouterr().out)['errors'][0]


def test_real_inventory_groups_precedence_and_limit(tmp_path, monkeypatch):
    pytest.importorskip('ansible')
    if not shutil.which('ansible-inventory'):
        pytest.skip('Ansible CLI required')
    inventory = tmp_path / 'fixture.yml'
    inventory.write_text(
        'all:\n  vars:\n    report_fixture: global\n'
        '    notification_routes: {update_notice: [mail, ntfy]}\n'
        '  children:\n    all_linux_systems:\n      children:\n        test_linux:\n'
        '          hosts:\n            alpha: {}\n            omega: {}\n'
        '    all_windows_systems:\n      hosts:\n        win1: {}\n'
        '    unrelated:\n      hosts:\n        other: {}\n'
    )
    (tmp_path / 'group_vars').mkdir()
    (tmp_path / 'group_vars/test_linux.yml').write_text('report_fixture: group\n')
    (tmp_path / 'host_vars').mkdir()
    (tmp_path / 'host_vars/alpha.yml').write_text('report_fixture: host\n')
    monkeypatch.setenv('ANSIBLE_INVENTORY', str(inventory))
    monkeypatch.setenv('ANSIBLE_VARS_ENABLED', 'host_group_vars')
    monkeypatch.delenv('ANSIBLE_CONFIG', raising=False)
    hosts, ambiguous, settings = reports.load_inventory(tmp_path, 'certificate-report', 'all:!omega', False)
    assert set(hosts) == {'alpha', 'win1', 'localhost'}
    assert not ambiguous
    assert [hosts[h]['_report_platform'] for h in ('alpha', 'win1', 'localhost')] == ['linux', 'windows', 'controller']
    assert hosts['alpha']['report_fixture'] == 'host'
    assert hosts['win1']['report_fixture'] == settings['report_fixture'] == 'global'
    assert settings['notification_routes'] == {'update_notice': ['mail', 'ntfy']}
    assert hosts['alpha']['_report_groups'] == ['all_linux_systems', 'test_linux']
    assert hosts['win1']['_report_groups'] == ['all_windows_systems']
    assert hosts['localhost']['_report_groups'] == []
    limited, _, _ = reports.load_inventory(tmp_path, 'update-report', 'all_linux_systems:&o*', False)
    assert list(limited) == ['omega']
    assert limited['omega']['report_fixture'] == 'group'


def test_participation_partial_errors_and_redaction(tmp_path, monkeypatch):
    secret = 'fixture-password-not-for-output'
    hosts = {
        'off': {'central_job_collection_enabled': False},
        'report-off': {'update_report_enabled': False},
        'feature-off': {'features': {'update_report': False}},
        'wrong-switch': {'update_report_enabled': {'invalid': secret}},
        'alpha': {'ansible_ssh_pass': secret},
        'beta': {},
    }

    def collect(project, filtered, now, previous):
        assert project == tmp_path
        assert set(filtered) == {'alpha', 'beta'}
        assert now == NOW
        assert set(previous) == {'alpha', 'beta'}
        print(secret)
        return [
            row(service='updates', updates=2, ignored=secret) | {'message': f'Daten {secret} prüfen.'},
            row(service='reboot', status='odd'),
        ]

    monkeypatch.setattr(reports, 'import_module', lambda _: SimpleNamespace(collect=collect))
    by_host, errors = reports.observe(tmp_path, 'update-report', hosts, set(), NOW, {}, {})
    assert not errors
    assert secret not in json.dumps(by_host)
    assert '[redacted]' in by_host['alpha'][0]['message']
    assert [entry['state'] for entry in by_host['alpha']] == ['ok', 'error']
    assert [entry['state'] for entry in by_host['beta']] == ['error', 'error']
    for host in ('off', 'report-off', 'feature-off', 'wrong-switch'):
        assert {entry['service'] for entry in by_host[host]} == {'updates', 'reboot'}
    assert by_host['feature-off'][0]['state'] == 'skip'
    assert by_host['wrong-switch'][0]['state'] == 'error'


def test_filters_include_exact_boundary_pending_updates_and_errors():
    assert reports.visible(row(expires=NOW + state.DAY), options('certificate-report', expiring=1), NOW)
    assert not reports.visible(row(expires=NOW + state.DAY + 1), options('certificate-report', expiring=1), NOW)
    assert reports.visible(row(expires=NOW), options('certificate-report', expiring=0), NOW)
    assert reports.visible(row(status='unknown'), options('certificate-report', expiring=0), NOW)
    only_pending = options('update-report', pending=True)
    assert reports.visible(row(service='updates', updates=2, pending=False), only_pending, NOW)
    assert not reports.visible(row(service='updates', updates=0, pending=True), only_pending, NOW)


def test_windows_reboot_sources_in_json_history_and_notifications(tmp_path, monkeypatch, capsys):
    database = tmp_path / 'controller.sqlite3'
    monkeypatch.setattr(state, 'database_path', lambda project: database)
    monkeypatch.setattr(
        reports, 'load_inventory', lambda *args: ({'alpha': {'_report_platform': 'windows'}}, set(), {})
    )
    evidence = {'pending': True, 'registry_pending': None, 'wua_pending': True}
    measured = [
        row(service='updates', updates=0),
        row(service='reboot', **evidence) | {'message': 'Neustartbedarf belegt.'},
    ]
    monkeypatch.setattr(
        reports,
        'import_module',
        lambda name: SimpleNamespace(collect=lambda *args: measured, write_snapshot=lambda *args: None),
    )
    assert reports.execute(tmp_path, options('update-report', record=True)) == 0
    result = next(item for item in json.loads(capsys.readouterr().out)['rows'] if item['service'] == 'reboot')
    assert result['data'] == evidence
    assert result['message'].count('Registry: unbekannt. WUA: ja.') == 1
    saved = state.read_previous(database, 'update-report')['alpha']
    assert result == next(item for item in saved if item['service'] == 'reboot')
    assert 'Registry: unbekannt. WUA: ja.' in state.message('update-report', [result], NOW).text
    with pytest.raises(ValueError, match='Invalid reboot evidence'):
        reports.validate_row(row(service='reboot', registry_pending=0), 'update-report', ())


def test_stale_linux_data_never_treats_the_legacy_list_age_as_a_success_stamp():
    legacy = row(service='updates', cache_age_seconds=40, stale=True)
    result = reports.validate_row(legacy, 'update-report', (), 'linux')
    assert 'cache_age_seconds' not in result['data']
    stamped = row(
        service='updates',
        updates=32,
        security=None,
        security_min=26,
        security_unclassified=6,
        apt_index_count=8,
        apt_oldest_index_age_seconds=412 * state.DAY,
        cache_age_seconds=40,
        stale=True,
    )
    result = reports.validate_row(stamped, 'update-report', (), 'linux')
    assert result['data']['cache_age_seconds'] == 40
    assert '32 offene Updates, davon mindestens 26 Sicherheitsupdates; 6 nicht klassifiziert.' in result['message']
    assert 'Dateizeitstempel' in result['message']


def test_no_default_write_and_record_keeps_complete_measurements(tmp_path, monkeypatch, capsys):
    db = tmp_path / 'controller.sqlite3'
    monkeypatch.setenv('SCRIPT_JOBS_CONTROLLER_DB', str(db))
    monkeypatch.delenv('HM_JOB_MANAGED', raising=False)
    monkeypatch.setattr(reports, 'load_inventory', lambda *args: ({'alpha': {}}, set(), {}))
    monkeypatch.setattr(reports.time, 'time', lambda: NOW)
    snapshots = []
    initial = [
        row(service='updates', updates=0),
        row(service='reboot', pending=True, since=NOW - 3, since_source='first_observed', boot_id='boot-evidence'),
    ]
    monkeypatch.setattr(
        reports,
        'import_module',
        lambda _name: SimpleNamespace(
            collect=lambda *args: initial, write_snapshot=lambda *args: snapshots.append(args)
        ),
    )
    assert reports.execute(tmp_path, options('update-report', pending=True)) == 0
    assert not db.exists()
    assert not snapshots
    payload = json.loads(capsys.readouterr().out)
    assert [entry['service'] for entry in payload['rows']] == ['reboot']
    assert payload['summary']['ok'] == 2
    assert 'boot_id' not in payload['rows'][0]['data']
    assert reports.execute(tmp_path, options('update-report', pending=True, record=True)) == 0
    assert [entry['service'] for entry in snapshots[0][2]] == ['updates', 'reboot']
    with closing(state.Store(db)) as store:
        assert store.meta('schema') == '2'
    previous = state.read_previous(db, 'update-report')
    assert previous['alpha'][1]['data']['boot_id'] == 'boot-evidence'
    with state.writer(db, 'update-report') as store:
        failed = [row(service='reboot', status='error', pending=True, stale=True)]
        state.record(store, 'update-report', {'alpha': failed}, previous, NOW + 1, True)
        evidence = state.saved(store.db, 'update-report', 'evidence')
        assert next(entry for entry in evidence['alpha'] if entry['service'] == 'reboot')['data']['since'] == NOW - 3


@pytest.mark.parametrize('report', reports.SERVICES)
def test_report_keeps_shared_lock_through_record_and_notify(tmp_path, monkeypatch, report):
    observed = []

    def check_lock(step):
        # A second reader (including the scheduler) must be compatible.
        fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)
        observed.append(step)

    def inventory(*args):
        check_lock('inventory')
        return {'alpha': {}}, set(), {}

    def collect(*args):
        check_lock('collect')
        return [row(service=service) for service in reports.SERVICES[report]]

    def notify(*args):
        check_lock('notify')
        return []

    record = state.record

    def record_locked(*args):
        check_lock('record')
        return record(*args)

    monkeypatch.setattr(reports, 'load_inventory', inventory)
    monkeypatch.setattr(state, 'database_path', lambda project: project / 'controller.sqlite3')
    monkeypatch.setattr(state, 'record', record_locked)
    monkeypatch.setattr(state, 'notify', notify)
    monkeypatch.setattr(reports.check, 'notification_secret_errors', lambda project: [])
    monkeypatch.setattr(
        reports, 'import_module', lambda name: SimpleNamespace(collect=collect, write_snapshot=lambda *args: None)
    )
    assert reports.execute(tmp_path, options(report, notify=True)) == 0
    assert observed == ['inventory', 'collect', 'record', 'notify']
    with locked(tmp_path):
        pass


def test_delivery_retry_and_certificate_transitions(tmp_path, monkeypatch):
    calls = []
    fail = {'ntfy'}

    def send_via(channel):
        def send(message):
            calls.append((channel, message))
            return SimpleNamespace(ok=channel not in fail)

        return lambda *_args: SimpleNamespace(send=send)

    monkeypatch.setattr(state, 'SENDERS', {channel: send_via(channel) for channel in ('mail', 'ntfy')})
    configuration = {
        'notification_channels': {
            'mail': {'enabled': True, 'to': 'ops@example.test'},
            'ntfy': {
                'enabled': True,
                'server_url': 'https://ntfy.example.test',
                'topic': 'test',
                'allow_anonymous': True,
            },
        },
        'notification_routes': {'job_alert': ['mail', 'ntfy']},
    }
    report = 'certificate-report'
    warning = row(status='warn', expires=NOW + 100)
    critical = row(status='crit', expires=NOW + 100)
    with state.writer(tmp_path / 'jobs.sqlite3', report) as store:
        assert 'ntfy' in state.notify(store, report, [warning], configuration, NOW)[0]
        assert [channel for channel, _ in calls] == ['mail', 'ntfy']
        fail.clear()
        assert not state.notify(store, report, [warning], configuration, NOW + 1)
        assert [channel for channel, _ in calls] == ['mail', 'ntfy', 'ntfy']
        assert not state.notify(store, report, [warning], configuration, NOW + 2)
        assert len(calls) == 3
        assert not state.notify(store, report, [critical], configuration, NOW + 10)
        assert calls[-1][1].severity == 'critical'
        assert len(calls) == 5
        assert not state.notify(store, report, [critical], configuration, NOW + 100)
        assert len(calls) == 7
        assert not state.notify(store, report, [critical], configuration, NOW + 100 + state.DAY - 1)
        assert len(calls) == 7
        assert not state.notify(store, report, [critical], configuration, NOW + 100 + state.DAY)
        assert len(calls) == 9
        assert not state.notify(store, report, [row()], configuration, NOW + 101 + state.DAY)
        assert len(calls) == 11
        assert 'Entwarnung' in calls[-1][1].text
        assert not state.notify(store, report, [row()], configuration, NOW + 102 + state.DAY)
        assert len(calls) == 11


def test_weekly_summary_crosses_dst_and_is_scoped_per_host(monkeypatch):
    one = row(service='updates', updates=0)
    two = row(host='beta', service='reboot', pending=True)
    skipped = row(host='gamma', service='updates', status='skip')
    zone = ZoneInfo('Europe/Berlin')
    monday_delayed = datetime(2026, 3, 23, 8, 15, tzinfo=zone).timestamp()
    next_monday = datetime(2026, 3, 30, 8, tzinfo=zone).timestamp()
    assert next_monday - monday_delayed < 7 * state.DAY
    with monkeypatch.context() as environment:
        environment.setenv('TZ', zone.key)
        time.tzset()
        try:
            sent = {('alpha', '', ''): ('sent', monday_delayed)}
            rows = [one, two, skipped]
            assert state.notice_rows('update-report', rows, sent, monday_delayed + 60) == [two]
            assert state.notice_rows('update-report', rows, sent, next_monday) == [one, two]
        finally:
            environment.undo()
            time.tzset()


def test_failed_weekly_delivery_is_retried_in_the_same_week(tmp_path, monkeypatch):
    results = iter([False, True])
    sender = SimpleNamespace(send=lambda _: SimpleNamespace(ok=next(results)))
    monkeypatch.setitem(state.SENDERS, 'mail', lambda *_: sender)
    cfg = {
        'notification_channels': {'mail': {'enabled': True, 'to': 'ops@example.test'}},
        'notification_routes': {'update_notice': ['mail']},
    }
    with state.writer(tmp_path / 'jobs.sqlite3', 'update-report') as store:
        rows = [row(service='updates', updates=2)]
        assert 'mail' in state.notify(store, 'update-report', rows, cfg, NOW)[0]
        assert not state.notify(store, 'update-report', rows, cfg, NOW + 1)
        assert not state.notify(store, 'update-report', rows, cfg, NOW + 2)


def test_terminal_labels_distinguish_age_and_source(capsys):
    rows = [
        row(service='reboot', since=NOW - 30, since_source='first_observed', uptime_seconds=2 * state.DAY + 10800),
        row(
            host='beta',
            service='reboot',
            since=NOW,
            since_source='marker',
            stale=True,
            measured_at=NOW - 1000,
            status='error',
        ),
        row(expires=NOW + 100, days=0, location='/test/TLS.pem'),
        row(host='beta', status='error', last_known_expires=NOW - state.DAY, location='/test/alt.pem'),
    ]
    reports.output('certificate-report', rows, [], options('certificate-report', json=False), NOW)
    text = capsys.readouterr().out
    assert 'Laufzeit: 2 T. 3 Std.' in text
    assert 'Erstmals beobachtet am' in text and 'Marker vom' in text
    assert 'Alter Messstand vom' in text
    assert 'Resttage: 0' in text and 'Ablauf:' in text and 'Fundort: /test/TLS.pem' in text
    assert 'Alter Messwert, zuletzt bekannter Ablauf:' in text


def test_legacy_db_read_and_limited_record_do_not_touch_other_hosts(tmp_path):
    database = tmp_path / 'controller.sqlite3'
    with closing(state.Store(database)) as store:
        store.update(store.begin('existing'), 'success', exit_code=0)
    original = database.read_bytes()
    assert state.read_previous(database, 'certificate-report') == {}
    assert database.read_bytes() == original
    assert set(tmp_path.iterdir()) == {database}

    report = 'certificate-report'
    old = row(host='alpha', expires=NOW + 100)
    with state.writer(database, report) as store:
        state.record(store, report, {'alpha': [old], 'beta': [row(host='beta')]}, {}, NOW, False)
        previous = state.saved(store.db, report, 'evidence')
        error = row(host='alpha', status='error', expires=None)
        state.record(store, report, {'alpha': [error]}, previous, NOW + 1, True)
        assert state.saved(store.db, report, 'rows')['alpha'] == [error]
        assert state.saved(store.db, report, 'evidence')['alpha'] == [old]
        assert 'beta' in state.saved(store.db, report, 'rows')
        assert store.latest(job='existing')[0]['status'] == 'success'


def test_registry_and_handlers_are_available_and_read_only_help():
    from controller_schedules import normalize

    for report in reports.SERVICES:
        path = ROOT / f'bin/control.d/{report}.json'
        registration = json.loads(path.read_text())['commands'][0]
        assert registration['schedule_policy'] == 'automatic'
        schedule = {
            'name': report,
            'command': report,
            'mode': 'automatic',
            'args': ['--record', '--limit', 'test-group'],
            'cron': {'special_time': 'daily'},
        }
        rendered = normalize(
            schedule,
            '/srv/controller',
            '/var/lib/script-jobs/controller.sqlite3',
            '/usr/bin/python3',
            ({report: registration}, {}, None),
        )
        assert '--record --limit test-group' in rendered['command_line']
        process = subprocess.run(
            ['bash', str(ROOT / registration['handler']), '--help'],
            env=os.environ | {'CONTROL_PROJECT_ROOT': str(ROOT)},
            capture_output=True,
            text=True,
            check=True,
        )
        assert '--notify' in process.stdout and '--record' in process.stdout and '--limit' in process.stdout


def write_fixture_certificate(path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'fixture.example.test')])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=90))
        .sign(key, hashes.SHA256())
    )
    path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))


BOOT = 'db8a161d-59fe-4667-8515-c903154e4054'


def write_fixture_probe(path):
    path.write_text(
        f'#!{sys.executable}\n'
        'import json, os, sys\n'
        'from pathlib import Path\n'
        'assert sys.argv[1] == "playbooks/update_report_collect/read.yml", sys.argv\n'
        'request = json.loads(Path(sys.argv[sys.argv.index("-e") + 1][1:]).read_text())\n'
        'targets = request["_update_report_targets"]\n'
        'assert set(targets) == {"healthy", "broken"}, targets\n'
        'for host, target in targets.items():\n'
        '    result = {"host": host}\n'
        '    if host == "broken" or os.environ.get("FIXTURE_PROBE_FAILURE") == "1":\n'
        '        result["unreachable"] = True\n'
        '    else:\n'
        '        result["payload"] = dict(pending=True, reboot_status="ok", uptime_seconds=176400,\n'
        f'            boot_id="{BOOT}", updates=32, security=None, security_min=26,\n'
        '            security_unclassified=6, updates_status="ok",\n'
        '            uptime_status="ok", last_update=1700000000, history_status="ok",\n'
        '            cache_status="ok", apt_index_count=8, apt_oldest_index_age_seconds=35596800)\n'
        '    work = Path(request["_update_report_directory"])\n'
        '    (work / f"{target[\'id\']}-linux.json").write_text(json.dumps(result))\n'
    )
    path.chmod(0o700)


def test_real_control_and_collectors_keep_read_only_runs_and_isolate_targets(tmp_path, checkmk_workspace):
    pytest.importorskip('ansible')
    pytest.importorskip('cryptography')
    if not shutil.which('ansible-inventory'):
        pytest.skip('Ansible CLI required')
    project = tmp_path / 'controller'
    for relative in (
        'lib',
        'update_check',
        'scripts',
        'artifacts/script-library',
        'playbooks/update_report_collect',
        'playbooks/pki',
        'roles/windows_connection_guard',
    ):
        shutil.copytree(ROOT / relative, project / relative, ignore=shutil.ignore_patterns('__pycache__'))
    (project / 'bin/control.d').mkdir(parents=True)
    shutil.copyfile(ROOT / 'bin/control', project / 'bin/control')
    for command in reports.SERVICES:
        for suffix in ('json', 'sh'):
            relative = f'bin/control.d/{command}.{suffix}'
            shutil.copyfile(ROOT / relative, project / relative)

    probe_bin = tmp_path / 'fixture-bin'
    probe_bin.mkdir()
    write_fixture_probe(probe_bin / 'ansible-playbook')
    public = tmp_path / 'good.pem'
    write_fixture_certificate(public)
    missing = tmp_path / 'missing.pem'
    enabled = {'update_report': True, 'certificate_report': True, 'postfix': False}
    disabled = {'update_report': False, 'certificate_report': False}
    inventory = tmp_path / 'inventory.yml'
    inventory.write_text(
        json.dumps(
            {
                'all': {
                    'hosts': {'localhost': {'features': enabled, 'certificate_report_files': [str(public)]}},
                    'children': {
                        'all_linux_systems': {
                            'hosts': {
                                'healthy': {'features': enabled, 'postfix_relay_host': 'fixture.invalid'},
                                'broken': {'certificate_report_files': [{'path': str(missing), 'controller': True}]},
                                'feature-off': {'features': disabled},
                                'central-off': {'central_job_collection_enabled': False},
                            }
                        },
                        'all_windows_systems': {'hosts': {'win-off': {'features': disabled}}},
                    },
                }
            }
        )
    )
    ansible_cfg = tmp_path / 'ansible.cfg'
    ansible_cfg.write_text('[inventory]\nenable_plugins=yaml\n')
    database = tmp_path / 'jobs.sqlite3'
    env = os.environ | {
        'HOME': str(tmp_path),
        'ANSIBLE_HOME': str(tmp_path / 'ansible'),
        'ANSIBLE_CONFIG': str(ansible_cfg),
        'ANSIBLE_INVENTORY': str(inventory),
        'PATH': os.pathsep.join((str(probe_bin), str(Path(sys.executable).parent), os.environ['PATH'])),
        'SCRIPT_JOBS_CONTROLLER_DB': str(database),
        'HM_JOB_MANAGED': '0',
        'FIXTURE_PROBE_FAILURE': '0',
    }

    def run(command, *args, failure=False, machine=True):
        argv = ['bash', str(project / 'bin/control'), command]
        if machine:
            argv.append('--json')
        process = subprocess.run(
            [*argv, *args],
            env=env | {'FIXTURE_PROBE_FAILURE': str(int(failure))},
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert process.returncode == 1, (process.stdout, process.stderr)
        if not machine:
            assert 'Fehler' in process.stdout and 'Übersprungen' in process.stdout
            return process.stdout
        payload = json.loads(process.stdout)
        assert set(payload) == {'report', 'timestamp', 'rows', 'summary', 'errors'}
        assert not payload['errors']
        return payload['rows']

    def updates(*args, failure=False):
        return {(entry['host'], entry['service']): entry for entry in run('update-report', *args, failure=failure)}

    def certificate_at(rows, host, path):
        return next(entry for entry in rows if entry['host'] == host and entry['data'].get('location') == str(path))

    update = updates('--limit', 'all')
    linux = update['healthy', 'updates']
    assert {
        key: linux['data'][key]
        for key in (
            'updates',
            'security',
            'security_min',
            'security_unclassified',
            'apt_index_count',
            'apt_oldest_index_age_seconds',
        )
    } == {
        'updates': 32,
        'security': None,
        'security_min': 26,
        'security_unclassified': 6,
        'apt_index_count': 8,
        'apt_oldest_index_age_seconds': 35596800,
    }
    assert 'cache_age_seconds' not in linux['data']
    assert 'Letzte erfolgreiche APT-Aktualisierung ohne Erfolgsstempel nicht belegt.' in linux['message']
    evidence = 'Davon mindestens 26 Sicherheitsupdates; 6 nicht klassifiziert.'
    assert linux['message'].count(evidence) == 1
    assert state.message('update-report', [linux], NOW).text.count(evidence) == 1
    assert update['broken', 'updates']['state'] == 'error'
    assert 'features.update_report' in update['feature-off', 'updates']['message']
    assert update['win-off', 'reboot']['state'] == 'skip'
    assert update['central-off', 'reboot']['state'] == 'skip'
    cert = run('certificate-report', '--limit', 'all')
    assert certificate_at(cert, 'localhost', public)['state'] == 'ok'
    assert certificate_at(cert, 'broken', missing)['state'] == 'error'
    assert any(entry['host'] == 'feature-off' and 'features.certificate_report' in entry['message'] for entry in cert)
    assert any(entry['host'] == 'healthy' and 'features.postfix' in entry['message'] for entry in cert)
    table = run('update-report', machine=False)
    assert 'Laufzeit: 2 T. 1 Std.' in table
    assert table.count(evidence) == 1 and 'Sicherheitsupdates: 26' not in table
    assert f'Fundort: {public}' in run('certificate-report', machine=False)
    assert not database.exists()
    assert not (project / '.local').exists()

    scope = health_checkmk.inventory_scope(
        {'healthy': {'features': enabled, 'checkmk_hostname': 'SITE_healthy'}}, ['healthy', 'broken'], {}
    )
    assert health_checkmk.configure(project, checkmk_workspace / 'agent-local', scope, apply=True)
    measured = updates('--record')['healthy', 'reboot']['data']
    certificate = certificate_at(run('certificate-report', '--record'), 'localhost', public)['data']
    piggyback = list(health_checkmk.piggyback_lines(project, time.time()))
    start = piggyback.index('<<<<SITE_healthy>>>>')
    assert any(line.startswith('0 "Zertifikatsablauf"') for line in piggyback[:start])
    local_checks = piggyback[start : piggyback.index('<<<<>>>>', start)]
    assert any('"Ausstehende Updates"' in line and line.count(evidence) == 1 for line in local_checks)
    assert any('"Neustartbedarf"' in line for line in local_checks)
    stored = state.read_previous(database, 'update-report')
    assert next(item for item in stored['healthy'] if item['service'] == 'reboot')['data']['boot_id'] == BOOT
    saved = next(item for item in stored['healthy'] if item['service'] == 'updates')
    public_data = {key: value for key, value in saved['data'].items() if key != 'boot_id'}
    assert public_data | {'measured_at': linux['data']['measured_at']} == linux['data']
    before = database.read_bytes(), database.stat().st_mtime_ns
    stale = updates(failure=True)['healthy', 'reboot']['data']
    assert stale['stale'] and 'boot_id' not in stale
    assert (stale['since'], stale['measured_at']) == (measured['since'], measured['measured_at'])
    public.rename(tmp_path / 'moved.pem')
    old_cert = certificate_at(run('certificate-report'), 'localhost', public)['data']
    assert old_cert['expires'] is None and old_cert['last_known_expires'] == certificate['expires']
    assert (database.read_bytes(), database.stat().st_mtime_ns) == before
