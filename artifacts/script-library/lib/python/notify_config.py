"""Shared notification registry and normalization for the controller and host runtime."""

from collections.abc import Mapping
from pathlib import Path
import re
from urllib.parse import urlsplit


def registry(path=None):
    path = path or Path(__file__).resolve().parents[1] / 'data/notification-channels.tsv'
    channels, routes = {}, {}
    for line in path.read_text(encoding='ascii').splitlines():
        kind, name, default = line.split('\t')
        if kind == 'channel':
            channels[name] = default == 'true'
        elif kind == 'route':
            routes[name] = [default]
    return channels, routes


CHANNEL_DEFAULTS, ROUTE_DEFAULTS = registry()
CHANNELS = frozenset(CHANNEL_DEFAULTS)
LEGACY_KEYS = (
    'telegram_bot_token',
    'telegram_chat_id',
    'script_jobs_mail_to',
    'script_jobs_smtp',
    'script_security_channels',
)
SMTP_KEYS = {
    'host': 'HOST',
    'port': 'PORT',
    'tls': 'TLS',
    'auth': 'AUTH',
    'sender': 'FROM',
    'username': 'USERNAME',
    'password': 'PASSWORD',
    'ca_file': 'CA_FILE',
}


class ConfigurationError(ValueError):
    """Only field names and known identifiers are accepted in diagnostics."""


def fail(key):
    raise ConfigurationError(key)


def checked_mapping(value, key):
    if not isinstance(value, Mapping):
        fail(key)
    return value


def checked_list(value, key):
    if (
        not isinstance(value, list)
        or not all(isinstance(item, str) and item in CHANNELS for item in value)
        or len(set(value)) != len(value)
    ):
        fail(key)
    return value


def header(value):
    return isinstance(value, str) and bool(value.strip()) and all(char.isprintable() for char in value)


def smtp_options(settings, windows=False):
    cfg = checked_mapping(settings, 'notification_channels.mail.smtp')
    if not header(cfg.get('host')) or not header(cfg.get('sender')):
        fail('notification_channels.mail.smtp.host/sender')
    tls = cfg.get('tls', 'starttls')
    auth = cfg.get('auth', 'none')
    if tls not in ('none', 'starttls', 'tls') or (windows and tls == 'tls'):
        fail('notification_channels.mail.smtp.tls')
    if auth not in ('none', 'password'):
        fail('notification_channels.mail.smtp.auth')
    if auth == 'password' and not all(isinstance(cfg.get(k), str) and cfg[k] for k in ('username', 'password')):
        fail('notification_channels.mail.smtp.username/password')
    try:
        port = int(cfg.get('port', {'none': 25, 'starttls': 587, 'tls': 465}[tls]))
        if isinstance(cfg.get('port'), bool) or not 1 <= port <= 65535:
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        fail('notification_channels.mail.smtp.port')
    return {**cfg, 'tls': tls, 'auth': auth, 'port': port}


def ntfy_url(settings):
    server = settings.get('server_url')
    if not header(server) or any(c.isspace() for c in server):
        fail('notification_channels.ntfy.server_url')
    try:
        url = urlsplit(server)
        url.port  # noqa: B018 - Access raises ValueError for an invalid port.
    except ValueError:
        fail('notification_channels.ntfy.server_url')
    if (
        not url.hostname
        or url.username is not None
        or url.password is not None
        or url.query
        or url.fragment
        or url.scheme not in ('http', 'https')
        or '\\' in server
        or (url.scheme == 'http' and settings.get('allow_http') is not True)
    ):
        fail('notification_channels.ntfy.server_url/allow_http')
    return server.rstrip('/')


def validate_channel(name, settings, windows=False):
    if name == 'mail':
        to = settings.get('to')
        if not header(to) or to.startswith('-'):
            fail('notification_channels.mail.to')
        smtp = settings.get('smtp', {})
        if smtp or windows:
            settings = {**settings, 'smtp': smtp_options(smtp, windows)}
    elif name == 'ntfy':
        for flag in ('allow_anonymous', 'allow_http'):
            if flag in settings and type(settings[flag]) is not bool:
                fail('notification_channels.ntfy.' + flag)
        ntfy_url(settings)
        topic = settings.get('topic')
        if not isinstance(topic, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', topic):
            fail('notification_channels.ntfy.topic')
        token = settings.get('token')
        if (token or settings.get('allow_anonymous') is not True) and (
            not isinstance(token, str) or not re.fullmatch(r'tk_[A-Za-z0-9_-]+', token)
        ):
            fail('notification_channels.ntfy.token/allow_anonymous')
        priority = checked_mapping(settings.get('priority_map', {}), 'notification_channels.ntfy.priority_map')
        if any(
            k not in ('info', 'warning', 'critical') or type(v) is not int or v not in range(1, 6)
            for k, v in priority.items()
        ):
            fail('notification_channels.ntfy.priority_map')
    elif name == 'telegram':
        token = settings.get('bot_token')
        chat = settings.get('chat_id')
        if not isinstance(token, str) or not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+', token):
            fail('notification_channels.telegram.bot_token')
        if not (type(chat) is int or (header(chat) and not any(c.isspace() for c in chat))):
            fail('notification_channels.telegram.chat_id')
    else:
        fail('notification_channels')
    return settings


def legacy_channels(values):
    smtp = {
        key: values['SMTP_' + flat] for key, flat in SMTP_KEYS.items() if values.get('SMTP_' + flat) not in (None, '')
    }
    if not smtp.get('host'):
        smtp = {}
    if values.get('script_jobs_smtp'):
        smtp = {'port': 587, **checked_mapping(values['script_jobs_smtp'], 'notification_channels.mail.smtp')}
    to = values.get('script_jobs_mail_to') or values.get('EMAIL') or values.get('MAIL_TO') or ''
    token = (
        values.get('telegram_bot_token')
        or values.get('BOT_TOKEN')
        or values.get('TELEGRAM_BOT_TOKEN')
        or values.get('TELEGRAM_TOKEN')
        or ''
    )
    chat = values.get('telegram_chat_id') or values.get('CHAT_ID') or values.get('TELEGRAM_CHAT_ID') or ''
    return {
        'mail': {'enabled': bool(to) and values.get('ENABLE_EMAIL_NOTIFICATION') is not False, 'to': to, 'smtp': smtp},
        'telegram': {
            'enabled': bool(token or chat) and values.get('ENABLE_TELEGRAM_NOTIFICATION') is not False,
            'bot_token': token,
            'chat_id': chat,
        },
    }


def tls_flags(values):
    flags = checked_mapping(values.get('tls_validate_certs', {}), 'tls_validate_certs')
    allowed = ('ntfy_notification', 'telegram_notification', 'telegram_update_check', 'backup_telegram_notification')
    result = {key: flags[key] for key in allowed if key in flags}
    if any(type(value) is not bool for value in result.values()):
        fail('tls_validate_certs')
    if 'telegram_notification' not in result and 'TELEGRAM_VALIDATE_CERTS' in values:
        flag = values['TELEGRAM_VALIDATE_CERTS']
        if type(flag) is not bool:
            fail('tls_validate_certs.telegram_notification')
        result['telegram_notification'] = flag
    return result


def resolve(values, routes=(), *, windows=False, host_security=False, preview=False):
    """Resolve and validate only the routes required by this entry point."""
    explicit = checked_mapping(values.get('notification_channels', {}), 'notification_channels')
    route_config = checked_mapping(values.get('notification_routes', {}), 'notification_routes')
    if set(explicit) - CHANNELS:
        fail('notification_channels')
    if set(route_config) - ROUTE_DEFAULTS.keys():
        fail('notification_routes')
    configured = legacy_channels(values)
    effective = {}
    for name, enabled in CHANNEL_DEFAULTS.items():
        base = configured.get(name, {})
        settings = checked_mapping(explicit.get(name, {}), 'notification_channels.' + name)
        effective[name] = {**base, **settings}
        if name == 'mail' and isinstance(settings.get('smtp'), Mapping):
            effective[name]['smtp'] = {**base.get('smtp', {}), **settings['smtp']}
        default = base.get('enabled', enabled)
        if name in explicit:
            default = enabled
        effective[name]['enabled'] = settings.get('enabled', default)
        if type(effective[name]['enabled']) is not bool:
            fail('notification_channels.' + name + '.enabled')
        if effective[name]['enabled'] and name in explicit:
            effective[name] = validate_channel(name, effective[name], windows)

    legacy_order = [name for name, cfg in configured.items() if cfg['enabled'] and name not in explicit]
    legacy_operations = [
        route for route in values.get('notification_legacy_operations', ()) if route in ('update_notice', 'backup')
    ]
    resolved_routes = {}
    for route in routes:
        if route not in ROUTE_DEFAULTS:
            fail('notification_routes')
        selected = ROUTE_DEFAULTS[route]
        legacy_security = values.get('script_security_channels', values.get('SECURITY_CHANNELS'))
        if route == 'security_alert' and legacy_security is not None:
            selected = checked_list(legacy_security, 'notification_routes.security_alert')
        elif legacy_order:
            if route in ('update_notice', 'backup') and 'telegram' in legacy_order:
                selected = ['telegram']
                if route not in route_config and route not in legacy_operations:
                    legacy_operations.append(route)
            elif route == 'security_alert' and host_security and 'telegram' in legacy_order and windows:
                selected = ['telegram']
            else:
                selected = legacy_order
        selected = checked_list(route_config.get(route, selected), 'notification_routes.' + route)
        ready = [name for name in selected if effective[name]['enabled']]
        for name in ready:
            effective[name] = validate_channel(name, effective[name], windows)
        if not ready and not preview:
            fail('notification_routes.' + route)
        resolved_routes[route] = ready

    outage_seconds = values.get('notification_outage_seconds', 900)
    if type(outage_seconds) is not int or not 1 <= outage_seconds <= 86400:
        fail('notification_outage_seconds')
    return {
        'notification_outage_seconds': outage_seconds,
        'notification_channels': effective,
        'notification_routes': resolved_routes,
        'tls_validate_certs': tls_flags(values),
        'notification_legacy_operations': legacy_operations,
    }


def legacy_notice_configured(values):
    return any(values.get(item) for item in LEGACY_KEYS)


def private_values(value):
    """Identify secrets in nested settings and legacy flat JSON."""
    if isinstance(value, Mapping):
        for key, child in value.items():
            if (
                isinstance(child, str)
                and child
                and re.search(r'password|passphrase|secret|token|api_key', str(key), re.I)
            ):
                yield child
            elif isinstance(child, (Mapping, list)):
                yield from private_values(child)
    elif isinstance(value, list):
        for child in value:
            yield from private_values(child)
