#!/usr/bin/env python3
"""Send one explicit, localized test notification using the controller's local settings."""

import argparse
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'update_check'))
sys.path.insert(0, str(ROOT / 'artifacts/script-library/lib/python'))
import check  # noqa: E402
from controller_i18n import configure, tr  # noqa: E402
from notify_channels import Message, SENDERS  # noqa: E402
from notify_config import CHANNELS, ConfigurationError, ROUTE_DEFAULTS, resolve  # noqa: E402


def main():
    configure(ROOT)
    parser = argparse.ArgumentParser(description=tr('notification.test_help'))
    parser.add_argument('--channel', required=True, choices=sorted(CHANNELS))
    parser.add_argument('--route', choices=sorted(ROUTE_DEFAULTS))
    args = parser.parse_args()
    values, errors = check.global_settings(ROOT)
    if errors or list(check.notification_secret_errors(ROOT)):
        print(tr('notification.configuration', field='group_vars/all'), file=sys.stderr)
        return 2
    try:
        resolved = resolve(values, [args.route] if args.route else [])
        settings = resolved['notification_channels'][args.channel]
        if not settings.get('enabled') or (
            args.route and args.channel not in resolved['notification_routes'][args.route]
        ):
            raise ConfigurationError('notification_channels.' + args.channel + '.enabled')
    except ConfigurationError as error:
        print(tr('notification.configuration', field=str(error)), file=sys.stderr)
        return 2
    tls = resolved['tls_validate_certs']
    if args.route == 'backup' and 'backup_telegram_notification' in tls:
        tls['telegram_notification'] = tls['backup_telegram_notification']
    message = Message(tr('notification.test_title'), tr('notification.test_body'), source=socket.gethostname())
    result = SENDERS[args.channel](settings, tls).send(message)
    if result.ok:
        print(tr('notification.test_sent', channel=args.channel))
        return 0
    print(tr('notification.test_failed', channel=args.channel), file=sys.stderr)
    return 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, check.AuditError):
        print(tr('notification.test_error'), file=sys.stderr)
        raise SystemExit(2) from None
