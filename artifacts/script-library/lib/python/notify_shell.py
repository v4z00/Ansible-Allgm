"""Decode the shell notification fields from stdin without exporting credentials."""

from notify_config import ConfigurationError, private_values, resolve
from notify_channels import safe_text


def shell_message(stream):
    fields = (
        'title',
        'text',
        'severity',
        'source',
        'timestamp',
        'link',
        'mail',
        'to',
        'host',
        'sender',
        'port',
        'tls',
        'auth',
        'user',
        'password',
        'ca',
        'telegram',
        'bot',
        'chat',
        'verify_telegram',
        'ntfy',
        'url',
        'topic',
        'token',
        'allow_http',
        'allow_anonymous',
        'verify_ntfy',
        'priority_info',
        'priority_warning',
        'priority_critical',
        'threshold',
    )
    raw = stream.read(131073)
    parts = raw.split('\0')
    if len(raw) > 131072 or len(parts) != len(fields) + 1 or parts[-1]:
        raise ConfigurationError('notification input')
    value = dict(zip(fields, parts[:-1], strict=True))
    channels = {
        'mail': {
            'enabled': value['mail'] == 'true',
            'to': value['to'],
            'smtp': {
                key: item
                for key, item in {
                    'host': value['host'],
                    'sender': value['sender'],
                    'port': int(value['port']) if value['port'] else None,
                    'tls': value['tls'],
                    'auth': value['auth'],
                    'username': value['user'],
                    'password': value['password'],
                    'ca_file': value['ca'],
                }.items()
                if item
            }
            if value['host']
            else {},
        },
        'telegram': {'enabled': value['telegram'] == 'true', 'bot_token': value['bot'], 'chat_id': value['chat']},
        'ntfy': {
            'enabled': value['ntfy'] == 'true',
            'server_url': value['url'],
            'topic': value['topic'],
            'token': value['token'],
            'allow_http': value['allow_http'] == 'true',
            'allow_anonymous': value['allow_anonymous'] == 'true',
            'priority_map': {
                severity: int(value['priority_' + severity])
                for severity in ('info', 'warning', 'critical')
                if value['priority_' + severity]
            },
        },
    }
    selected = [name for name, cfg in channels.items() if cfg['enabled']]
    if value['severity'] not in ('info', 'warning', 'critical'):
        raise ConfigurationError('notification input')
    cfg = resolve(
        {
            'notification_channels': channels,
            'notification_routes': {'job_alert': selected},
            'notification_outage_seconds': int(value['threshold']),
            'tls_validate_certs': {
                'telegram_notification': value['verify_telegram'] != 'false',
                'ntfy_notification': value['verify_ntfy'] != 'false',
            },
        },
        ['job_alert'],
        preview=not selected,
    )
    secrets = private_values(channels)
    message = {key: safe_text(value[key], secrets) for key in ('title', 'severity', 'source', 'timestamp', 'link')}
    message.update(body=safe_text(value['text'], secrets), route='job_alert', structured=True)
    return cfg, selected, message
