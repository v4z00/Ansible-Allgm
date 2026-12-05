"""Compatibility for explicit security channel settings and logoff routing."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'artifacts/script-library/lib/python'))
from notify_config import CHANNELS  # noqa: E402


def configuration(values, channels, windows=False):
    if (
        not isinstance(values, dict)
        or not isinstance(channels, list)
        or not channels
        or len(channels) != len(set(channels))
    ):
        raise ValueError('Explicit security channels/configuration required')
    if set(channels) - CHANNELS:
        raise ValueError('Unknown security channel')
    result = {'SECURITY_CHANNELS': channels}
    if 'telegram' in channels:
        import re

        if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+', str(values.get('BOT_TOKEN', ''))) or not values.get('CHAT_ID'):
            raise ValueError('Telegram security channel incomplete')
        result.update({key: values[key] for key in ('BOT_TOKEN', 'CHAT_ID')})
    if 'mail' in channels:
        recipient = values.get('MAIL_TO', '')
        if not isinstance(recipient, str) or not recipient or any(c in recipient for c in '\r\n'):
            raise ValueError('Security mail recipient required')
        result['MAIL_TO'] = recipient
        if values.get('SMTP_HOST'):
            for key in ('SMTP_HOST', 'SMTP_FROM'):
                if not isinstance(values.get(key), str) or not values[key] or any(c in values[key] for c in '\r\n'):
                    raise ValueError('SMTP host and sender required')
            tls = values.get('SMTP_TLS', 'starttls')
            auth = values.get('SMTP_AUTH', 'none')
            if tls not in ('none', 'starttls', 'tls') or windows and tls == 'tls' or auth not in ('none', 'password'):
                raise ValueError('Unsupported SMTP security settings')
            result.update({key: values[key] for key in ('SMTP_HOST', 'SMTP_FROM')})
            result.update(
                SMTP_PORT=int(values.get('SMTP_PORT', 465 if tls == 'tls' else 25 if tls == 'none' else 587)),
                SMTP_TLS=tls,
                SMTP_AUTH=auth,
            )
            if not 1 <= result['SMTP_PORT'] <= 65535:
                raise ValueError('Invalid SMTP port')
            if auth == 'password':
                if not values.get('SMTP_USERNAME') or not values.get('SMTP_PASSWORD'):
                    raise ValueError('SMTP credentials incomplete')
                result.update({key: values[key] for key in ('SMTP_USERNAME', 'SMTP_PASSWORD')})
        elif windows:
            raise ValueError('Windows security mail requires an SMTP relay')
    return result


def logoff_channels(active_channels, requested_channels, enabled):
    if requested_channels is None:
        requested_channels = active_channels
    if (
        not isinstance(requested_channels, list)
        or any(channel not in CHANNELS for channel in requested_channels)
        or len(requested_channels) != len(set(requested_channels))
    ):
        raise ValueError('Windows logoff channels must be a list of unique channel values, or null')
    return [channel for channel in active_channels if enabled and channel in requested_channels]


class FilterModule:
    def filters(self):
        return {
            'script_security_config': configuration,
            'script_security_logoff_channels': logoff_channels,
        }
