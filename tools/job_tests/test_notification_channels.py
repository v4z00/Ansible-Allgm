"""Exercise notification formats, rollout validation and retry without external services."""

import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import urllib.parse
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[2]
LIBRARY = ROOT / 'artifacts/script-library'
sys.path.insert(0, str(LIBRARY / 'lib/python'))
from job_store import Store  # noqa: E402
from notify_channels import MailChannel, Message, NtfyChannel, TelegramChannel  # noqa: E402
from notify_config import ConfigurationError, ROUTE_DEFAULTS, resolve  # noqa: E402


MAIL = {'enabled': True, 'to': 'ops@example.invalid'}
SMTP = {'host': 'relay.example.invalid', 'sender': 'reports@example.invalid', 'tls': 'none'}
NTFY = {'enabled': True, 'server_url': 'https://ntfy.example.invalid', 'topic': 'test', 'token': 'tk_fixture'}
TELEGRAM = {'enabled': True, 'bot_token': '123:synthetic', 'chat_id': '-123'}
MESSAGE = Message('Prüfung', 'Ergebnis <b> & _', 'warning', 'test-host', '2026-12-05T13:00:00Z')


@pytest.mark.parametrize('windows', [False, True])
def test_mail_default_and_incomplete_routes(windows):
    cfg = {'notification_channels': {'mail': {**MAIL, 'smtp': SMTP}}}
    assert resolve(cfg, ROUTE_DEFAULTS, windows=windows)['notification_routes'] == ROUTE_DEFAULTS
    with pytest.raises(ConfigurationError, match='notification_routes.security_alert'):
        resolve({'notification_channels': {'mail': {'enabled': False}}}, ['security_alert'], windows=windows)


@pytest.mark.parametrize(
    'change, field',
    [
        ({'topic': ''}, 'topic'),
        ({'token': ''}, 'token/allow_anonymous'),
        ({'server_url': 'http://ntfy.example.invalid'}, 'server_url/allow_http'),
        ({'server_url': 'https://bad:secret@ntfy.example.invalid'}, 'server_url/allow_http'),
    ],
)
def test_incomplete_enabled_ntfy(change, field):
    with pytest.raises(ConfigurationError, match=field) as error:
        resolve({'notification_channels': {'ntfy': {**NTFY, **change}}})
    assert 'secret' not in str(error.value)
    assert resolve({'notification_channels': {'ntfy': {**NTFY, **change, 'enabled': False}}})


def test_legacy_channels_keep_platform_and_operation_behavior():
    cfg = {
        'script_jobs_mail_to': MAIL['to'],
        'script_jobs_smtp': SMTP,
        'telegram_bot_token': TELEGRAM['bot_token'],
        'telegram_chat_id': TELEGRAM['chat_id'],
    }
    for windows, expected in ((False, ['mail', 'telegram']), (True, ['telegram'])):
        result = resolve(
            cfg, ['job_summary', 'security_alert', 'update_notice', 'backup'], windows=windows, host_security=True
        )
        assert result['notification_routes'] == {
            'job_summary': ['mail', 'telegram'],
            'security_alert': expected,
            'update_notice': ['telegram'],
            'backup': ['telegram'],
        }
        normalized = resolve(result, ['update_notice', 'backup'])
        assert normalized['notification_legacy_operations'] == ['update_notice', 'backup']
    assert resolve({**cfg, 'script_security_channels': ['mail']}, ['security_alert'], windows=True)[
        'notification_routes'
    ]['security_alert'] == ['mail']


def test_mail_header_checks_and_legacy_ascii():
    sender = MailChannel({**MAIL, 'smtp': SMTP})
    with patch('notify_channels.smtplib.SMTP') as mock:
        assert sender.send(MESSAGE).ok
        email = mock.return_value.send_message.call_args.args[0]
        assert email['To'] == MAIL['to']
        assert email['From'] == SMTP['sender']
        assert email['Subject'] == 'Pruefung'
        assert 'Ergebnis <b> & _' in email.get_content()
        for header in ('Prüfung\r\nBcc: other@example.invalid', 'A\x01B'):
            assert not sender.send(Message(header, 'Body')).ok
        assert not MailChannel({**MAIL, 'to': 'ops@example.invalid\nBcc: x'}).send(MESSAGE).ok
        assert not MailChannel({**MAIL, 'smtp': {**SMTP, 'sender': 'A\rB'}}).send(MESSAGE).ok
        assert mock.return_value.send_message.call_count == 1


def test_ntfy_encoding_priority_tags_and_length():
    sender = NtfyChannel({**NTFY, 'priority_map': {'warning': 5}})
    response = MagicMock()
    response.__enter__.return_value.status = 200
    with patch('notify_channels.urllib.request.build_opener') as opener:
        opener.return_value.open.return_value = response
        assert sender.send(MESSAGE).ok
        request = opener.return_value.open.call_args.args[0]
        assert request.full_url == 'https://ntfy.example.invalid/test'
        assert request.get_method() == 'POST'
        assert request.get_header('Title').startswith('=?UTF-8?B?')
        assert request.get_header('Priority') == '5'
        assert request.get_header('Tags') == 'warning'
        assert request.get_header('Authorization') == 'Bearer tk_fixture'
        assert 'test-host' in request.data.decode()
        assert 'Ergebnis <b> & _' in request.data.decode()
        assert sender.send(Message('title', '👋' * 4096 + NTFY['token'])).ok
        request = opener.return_value.open.call_args.args[0]
        assert len(request.data) <= 4096
        assert 'gekürzt' in request.data.decode()
        assert b'tk_fixture' not in request.data


def test_telegram_stays_plain_and_sanitizes_errors():
    sender = TelegramChannel(TELEGRAM)
    response = MagicMock()
    response.__enter__.return_value.read.return_value = b'{"ok":true}'
    with patch('notify_channels.urllib.request.urlopen', return_value=response) as send:
        assert sender.send(Message('Title', '<b> _ % \x1b', legacy_body=True)).ok
        request = send.call_args.args[0]
        assert urllib.parse.parse_qs(request.data.decode()) == {'chat_id': ['-123'], 'text': ['<b> _ % ']}
        send.side_effect = ValueError('123:synthetic')
        result = sender.send(MESSAGE)
        assert not result.ok and 'synthetic' not in repr(result)


def test_schema_one_migration_keeps_pending_and_acknowledged_deliveries(tmp_path):
    path = tmp_path / 'jobs.sqlite3'
    store = Store(path)
    identifier = store.queue_notification('backup', {'body': 'report'}, ['mail', 'telegram'])
    store.delivered(identifier, 'mail', True)
    store.db.execute("UPDATE meta SET value='1' WHERE key='schema'")
    store.db.execute('DROP TABLE notification_messages')
    store.close()
    with Store(path).db as conn:
        assert conn.execute("SELECT value FROM meta WHERE key='schema'").fetchone()[0] == '2'
        assert tuple(conn.execute('SELECT channel,status FROM deliveries ORDER BY channel').fetchall()[1]) == (
            'telegram',
            'pending',
        )
        assert conn.execute('SELECT COUNT(*) FROM notification_messages').fetchone()[0] == 0
    with sqlite3.connect(path) as database:
        assert database.execute('SELECT COUNT(*) FROM deliveries').fetchone()[0] == 2


def test_retry_dispatch_retries_only_the_failed_channel(tmp_path):
    from importlib.machinery import SourceFileLoader

    cli_path = LIBRARY / 'bin/script-jobs'
    spec = importlib.util.spec_from_loader(
        'notification_script_jobs_test', SourceFileLoader('notification_script_jobs_test', str(cli_path))
    )
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    store = Store(tmp_path / 'jobs.sqlite3')
    settings = {
        'notification_channels': {'mail': MAIL, 'ntfy': NTFY, 'telegram': TELEGRAM},
        'notification_routes': {'backup': ['mail', 'ntfy', 'telegram']},
    }
    try:
        private = tmp_path / 'private.json'
        private.write_text(json.dumps(settings))
        private.chmod(0o600)
        cfg = resolve(cli.config([private]), ['backup'])
        identifier = store.queue_notification('backup', {'body': 'report'}, ['mail', 'ntfy', 'telegram'])
        with patch('job_notify.deliver', side_effect=[None, OSError('synthetic'), None]) as deliver:
            assert cli.dispatch(store, store.pending_notifications('backup'), cfg) == 1
            assert [call.args[0] for call in deliver.call_args_list] == ['mail', 'ntfy', 'telegram']
        assert store.pending_channels(identifier) == ['ntfy']
        with patch('job_notify.deliver') as deliver:
            assert cli.dispatch(store, store.pending_notifications('backup'), cfg) == 0
            assert [call.args[0] for call in deliver.call_args_list] == ['ntfy']
        assert store.pending_notifications('backup') == []
    finally:
        store.close()


@pytest.mark.parametrize('bad_topic', ['', 'bad/topic'])
def test_ntfy_probe_validation_never_publishes(bad_topic, tmp_path):
    spec = importlib.util.spec_from_file_location('notification_probe_fixture', ROOT / 'update_check/probes.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    api = MagicMock()
    api.global_settings.return_value = ({'notification_channels': {'ntfy': {**NTFY, 'topic': bad_topic}}}, [])
    api.guarded.side_effect = lambda root, rel: root / rel
    getter = MagicMock()
    rows = module.run(tmp_path, api, getter=getter)['configuration_and_api_checks']
    assert {
        'id': 'notification_configuration',
        'status': 'NOTIFICATION_CONFIGURATION_INCOMPLETE',
        'field': 'notification_channels.ntfy.topic',
        'message_sent': False,
    } in rows
    getter.assert_not_called()


def test_ntfy_probe_health_and_explicit_insecure_modes(tmp_path):
    spec = importlib.util.spec_from_file_location('notification_probe_fixture', ROOT / 'update_check/probes.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    api = MagicMock()
    api.global_settings.return_value = (
        {
            'notification_channels': {
                'ntfy': {
                    **NTFY,
                    'server_url': 'http://ntfy.example.invalid',
                    'token': '',
                    'allow_anonymous': True,
                    'allow_http': True,
                }
            },
            'tls_validate_certs': {'ntfy_notification': False},
        },
        [],
    )
    api.guarded.side_effect = lambda root, rel: root / rel
    getter = MagicMock(return_value={'healthy': True})
    result = module.run(tmp_path, api, getter=getter)
    getter.assert_called_once_with('http://ntfy.example.invalid/v1/health', {}, False, 8)
    row = next(item for item in result['configuration_and_api_checks'] if item['id'] == 'notification_ntfy')
    assert not result['messages_sent']
    assert {issue['status'] for issue in row['issues']} == {
        'NOTIFICATION_NTFY_ANONYMOUS',
        'NOTIFICATION_NTFY_HTTP',
        'NOTIFICATION_NTFY_TLS_DISABLED',
    }


def test_old_pending_summary_does_not_block_delivery_of_new_runs(tmp_path):
    from importlib.machinery import SourceFileLoader

    cli_path = LIBRARY / 'bin/script-jobs'
    name = 'notification_script_jobs_backlog'
    spec = importlib.util.spec_from_loader(name, SourceFileLoader(name, str(cli_path)))
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    store = Store(tmp_path / 'jobs.sqlite3')
    settings = tmp_path / 'notifications.json'
    settings.write_text(
        json.dumps(
            {
                'notification_channels': {'mail': MAIL, 'ntfy': NTFY},
                'notification_routes': {'job_summary': ['mail', 'ntfy']},
            }
        )
    )
    settings.chmod(0o600)

    def send(channel, report, config, root):
        if channel == 'ntfy':
            raise OSError('synthetic outage')

    try:
        for name in ('older', 'newer'):
            run = store.begin(name)
            store.update(run, 'success', exit_code=0)
            with patch('job_notify.deliver', side_effect=send) as delivery:
                assert cli.notify(store, 'general', [settings]) == 1
                mail = [call.args[1] for call in delivery.call_args_list if call.args[0] == 'mail']
                assert len(mail) == 1
                assert name.title() in mail[0]['body']
        assert (
            store.db.execute("SELECT COUNT(*) FROM deliveries WHERE channel='ntfy' AND status='pending'").fetchone()[0]
            == 2
        )
    finally:
        store.close()
