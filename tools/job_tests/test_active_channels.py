"""Queue regressions with synthetic SQLite stores and fake transports."""

from contextlib import closing
import concurrent.futures
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT / 'artifacts/script-library'
sys.path.insert(0, str(LIBRARY / 'lib/python'))
import job_notify  # noqa: E402
import job_security  # noqa: E402
import job_store  # noqa: E402
import notification_delivery  # noqa: E402
from job_store import Store  # noqa: E402

loader = importlib.machinery.SourceFileLoader('active_channels_cli', str(LIBRARY / 'bin/script-jobs'))
spec = importlib.util.spec_from_loader(loader.name, loader)
cli = importlib.util.module_from_spec(spec)
loader.exec_module(cli)


@pytest.fixture
def store(tmp_path):
    with closing(Store(tmp_path / 'jobs.db', 'controller')) as value:
        yield value


@pytest.fixture
def sent(monkeypatch):
    calls = []
    monkeypatch.setattr(job_notify, 'deliver', lambda channel, report, *_: calls.append((channel, report['id'])))
    return calls


def finish(store, job='backup', status='success', *, item=None, category='ansible'):
    run = store.begin(job, category)
    if item:
        store.update(run, item, 'detail', item='host')
    store.update(run, status, 'detail', exit_code=int(status == 'failed'))
    return run


def settings(tmp_path, *enabled, **extra):
    path = tmp_path / 'channels.json'
    channels = {
        'mail': {'enabled': 'mail' in enabled, 'to': 'ops@example.invalid'},
        'telegram': {'enabled': 'telegram' in enabled, 'bot_token': '1:fixture', 'chat_id': '1'},
    }
    routes = dict.fromkeys(('job_summary', 'job_alert', 'backup'), ['mail', 'telegram'])
    path.write_text(json.dumps({'notification_channels': channels, 'notification_routes': routes, **extra}))
    path.chmod(0o600)
    return [str(path)]


def states(store, report):
    return {
        row['channel']: (row['status'], row['attempts'])
        for row in store.db.execute('SELECT * FROM deliveries WHERE report_id=?', (report,))
    }


def count(store, table):
    return store.db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]  # noqa: S608 - Fixed test table names.


def snapshot(store):
    return list(store.db.iterdump())


def test_disabled_channel_does_not_block_the_next_summary(store, sent, tmp_path):
    finish(store)
    first = store.report(channels=['mail', 'telegram'])['id']
    store.delivered(first, 'mail', True)
    finish(store, 'next')
    assert store.pending_report('general')['id'] == first
    assert store.pending_report('general', ['mail']) is None

    assert cli.notify(store, 'general', settings(tmp_path, 'mail')) == 0
    assert len(sent) == 1 and sent[0][0] == 'mail' and sent[0][1] != first
    # The inactive delivery stays in the history and is never presented as sent.
    assert states(store, first) == {'mail': ('sent', 0), 'telegram': ('pending', 0)}
    assert count(store, 'report_completions') == 2

    # Completed reports stay completed when the channel returns.
    assert cli.notify(store, 'general', settings(tmp_path, 'mail', 'telegram')) == 0
    assert len(sent) == 1


def test_reenabled_channel_retries_an_open_report_once(store, sent, tmp_path):
    finish(store)
    report = store.report(channels=['mail', 'telegram'])['id']
    store.delivered(report, 'mail', True)
    paths = settings(tmp_path, 'mail', 'telegram')
    assert cli.notify(store, 'general', paths) == 0
    assert cli.notify(store, 'general', paths) == 0
    assert sent == [('telegram', report)]


def test_old_inactive_failures_do_not_use_the_open_report_limit(store):
    for _ in range(55):
        finish(store, 'check', 'failed', category='general')
    while reports := store.failure_reports(['check'], channels=['mail', 'telegram']):
        for report in reports:
            store.delivered(report['id'], 'mail', True)
        if count(store, 'reports') == 55:
            break
        store.db.execute("UPDATE deliveries SET status='sent' WHERE channel='telegram'")
    store.db.execute("UPDATE deliveries SET status='pending' WHERE channel='telegram'")
    newest = finish(store, 'check', 'failed', category='general')
    assert len(store.failure_reports(['check'], channels=['mail', 'telegram'])) == 50
    (report,) = store.failure_reports(['check'], channels=['mail'])
    linked = store.db.execute('SELECT run_id FROM report_runs WHERE report_id=?', (report['id'],)).fetchone()
    assert linked[0] == newest


@pytest.mark.parametrize('previous', [(), ('telegram',)])
def test_undelivered_report_moves_to_an_active_channel(store, sent, tmp_path, previous):
    finish(store)
    report = store.report(channels=previous)['id']
    assert cli.notify(store, 'general', settings(tmp_path, 'mail')) == 0
    assert sent == [('mail', report)]
    assert states(store, report)['mail'] == ('sent', 1)
    assert states(store, report).get('telegram') in (None, ('pending', 0))


def test_operation_route_uses_only_its_active_channels(store, sent, tmp_path):
    payload = {'title': 'Backup', 'body': 'fixture', 'route': 'backup', 'severity': 'info', 'source': 'x'}
    blocked = store.queue_notification('backup', payload, ['mail', 'telegram'])
    store.delivered(blocked, 'mail', True)
    current = store.queue_notification('backup', payload, ['mail'])
    args = cli.argparse.Namespace(config=settings(tmp_path, 'mail'), route='backup', message=None, prune_queue=True)
    assert cli.operation_notification(store, args) == 0
    assert sent == [('mail', current)]
    assert count(store, 'reports') == 0


def test_shell_callers_do_not_take_over_other_recipients(store):
    payload = {'title': 'Shell', 'body': 'fixture'}
    telegram = store.queue_notification('shell-notification', payload, ['telegram'])
    mail = store.queue_notification('shell-notification', payload, ['mail'])
    rows = store.pending_notifications('shell-notification', channels=['mail'], adopt=False)
    assert [row['id'] for row in rows] == [mail]
    assert states(store, telegram) == {'telegram': ('pending', 0)}


def test_security_limit_counts_active_channels_only(store, monkeypatch):
    for number in range(3):
        job_security.record(store, f'old-{number}', 'login', 'fixture', '', ['telegram'])
    current = job_security.record(store, 'new', 'login', 'fixture', '', ['mail'])
    calls = []
    monkeypatch.setattr(job_security, 'deliver', lambda channel, report, *_: calls.append((channel, report['id'])))
    cfg = {'notification_channels': {'mail': {'enabled': True, 'to': 'ops@example.invalid'}}}
    assert job_security.retry(store, cfg, LIBRARY, limit=1) == {'pending': 0, 'failed': False}
    assert calls == [('mail', current)]


def test_preview_invalid_configuration_and_unconfirmed_reports_delete_nothing(store, monkeypatch, tmp_path):
    finish(store)
    report = store.report(channels=['telegram'])['id']
    before = snapshot(store)
    assert cli.notify(store, 'general', settings(tmp_path, 'mail'), preview=True, prune_queue=True) == 0
    with pytest.raises(cli.ConfigurationError):
        cli.notify(store, 'general', settings(tmp_path), prune_queue=True)
    with pytest.raises(ValueError, match='Active delivery channels'):
        store.complete_reports('general', [])
    assert snapshot(store) == before

    def reject(*_):
        raise OSError('synthetic')

    monkeypatch.setattr(job_notify, 'deliver', reject)
    assert cli.notify(store, 'general', settings(tmp_path, 'mail'), prune_queue=True) == 1
    assert states(store, report)['mail'] == ('pending', 1)
    assert len(store.runs()) == 1
    assert count(store, 'report_completions') == 0


def test_completion_only_applies_to_its_category(store):
    finish(store)
    finish(store, 'dump', category='vzdump')
    for category in ('general', 'vzdump'):
        report = store.report(category, channels=['mail', 'telegram'])
        store.delivered(report['id'], 'mail', True)
    assert store.complete_reports('general', ['mail']) == 1
    assert store.pending_report('general') is None
    assert store.pending_report('vzdump') is not None


def test_inactive_lease_prevents_pruning_but_not_the_next_report(store):
    healthy = [finish(store) for _ in range(7)]
    report = store.report(channels=['mail', 'telegram'])['id']
    assert store.claim(report, 'telegram')
    store.delivered(report, 'mail', True)
    finish(store, 'next')
    assert store.report(channels=['mail'])['id'] != report
    assert store.complete_reports('general', ['mail']) == 0
    store.prune_report_queue()
    assert len(store.runs(job='backup')) == len(healthy)

    store.db.execute("UPDATE deliveries SET lease_until=1 WHERE channel='telegram'")
    assert store.complete_reports('general', ['mail']) == 1
    assert not store.claim(report, 'telegram')
    store.prune_report_queue()
    assert len(store.runs(job='backup')) == 5


def test_undelivered_report_waits_for_an_inactive_sender(store):
    finish(store)
    report = store.report(channels=['telegram'])['id']
    assert store.claim(report, 'telegram')
    assert store.pending_report('general', ['mail']) is None
    store.db.execute('UPDATE deliveries SET lease_until=1')
    assert store.pending_report('general', ['mail'])['id'] == report


def test_parallel_claims_have_one_owner_and_late_results_are_ignored(store):
    finish(store)
    report = store.report(channels=['mail'])['id']

    def claim(_):
        with closing(Store(store.path)) as own:
            return own.claim(report, 'mail')

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        attempts = list(pool.map(claim, range(2)))
    assert sorted(attempts) == [0, 1]
    store.db.execute('UPDATE deliveries SET lease_until=1')
    assert store.claim(report, 'mail') == 2
    for ok in (True, False):
        assert store.delivered(report, 'mail', ok, 1) == 0
    assert not store.renew(report, 'mail', 1)
    assert states(store, report) == {'mail': ('sending', 2)}
    assert store.delivered(report, 'mail', True, 2) == 1


def test_slow_transport_keeps_its_lease(store, monkeypatch):
    finish(store)
    report = store.report(channels=['mail'])
    monkeypatch.setattr(job_store, 'LEASE_SECONDS', 0.6)
    keep = notification_delivery.keep_lease
    monkeypatch.setattr(notification_delivery, 'keep_lease', lambda *args: keep(*args, interval=0.05))
    competing = []

    def sender(*_):
        time.sleep(1.2)
        with closing(Store(store.path)) as own:
            competing.append(own.claim(report['id'], 'mail'))

    cfg = {'notification_routes': {}}
    assert notification_delivery.dispatch(store, [('mail', report)], cfg, LIBRARY, sender) == 0
    assert competing == [0]
    assert states(store, report['id']) == {'mail': ('sent', 1)}


def test_lost_lease_stops_a_multipart_delivery(store):
    finish(store)
    report = store.report(channels=['telegram'])['id']
    record = notification_delivery.checkpoint(store, report, 'telegram', store.claim(report, 'telegram'))
    assert record(0, 'first', sent=True)
    store.db.execute('UPDATE deliveries SET lease_until=1')
    assert store.claim(report, 'telegram') == 2
    with pytest.raises(RuntimeError, match='lease lost'):
        record(1, 'second', sent=True)
    # The part was sent, so the newer attempt must not repeat it.
    assert record(1, 'second')


def test_last_healthy_run_survives_newer_unhealthy_runs(store):
    healthy = finish(store)
    foreign = finish(store, category='general')
    for number in range(6):
        status, item = (('failed', None), ('warning', None), ('success', 'warning'))[number % 3]
        finish(store, status=status, item=item)
    running = store.begin('backup', 'ansible')
    report = store.report(channels=['mail'])['id']
    store.delivered(report, 'mail', True)
    for _ in range(2):
        store.prune_report_queue()
        remaining = {row['run_id'] for row in store.runs()}
        assert {healthy, foreign, running} <= remaining
        assert len(remaining) == 9

    newer = finish(store)
    report = store.report(channels=['mail'])['id']
    store.delivered(report, 'mail', True)
    store.prune_report_queue()
    remaining = {row['run_id'] for row in store.runs()}
    assert healthy not in remaining
    assert {newer, foreign, running} <= remaining
