"""Ansible validation adapter with a public diagnostic and private runtime data."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'artifacts/script-library/lib/python'))
sys.path.insert(0, str(ROOT / 'scripts'))
from controller_i18n import configure, tr  # noqa: E402
from notify_config import ConfigurationError, CHANNEL_DEFAULTS, resolve  # noqa: E402


def validation(values, routes, windows=False, host=False, lang=None):
    configure(ROOT, lang)
    try:
        runtime = resolve(values, routes, windows=windows, host_security=host)
    except ConfigurationError as error:
        return {'error': tr('notification.configuration', field=str(error)), 'config': {}}
    if host:
        opted = set(runtime['notification_routes']['security_alert'])
        runtime['notification_channels'] = {
            channel: runtime['notification_channels'][channel] if channel in opted else {'enabled': False}
            for channel in CHANNEL_DEFAULTS
        }
        mail = runtime['notification_channels'].get('mail', {}).get('smtp', {})
        if mail.get('auth') != 'password':
            mail.pop('username', None)
            mail.pop('password', None)
    return {'error': '', 'config': runtime}


def problem(lang, route):
    configure(ROOT, lang)
    return tr('notification.pending', route=route)


class FilterModule:
    def filters(self):
        return {'notification_validation': validation, 'notification_problem': problem}
