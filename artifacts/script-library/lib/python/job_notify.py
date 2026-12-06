"""Adapt stored reports and legacy runtime settings to the shared senders."""

import shutil as shutil
import smtplib as smtplib
import subprocess as subprocess
import urllib as urllib

from notify_channels import Message, SENDERS, ascii_mail as ascii_mail, smtp_mail as smtp_mail
from notify_config import legacy_channels, private_values, tls_flags


def deliver(channel, report, cfg, root):
    settings = cfg.get('notification_channels', legacy_channels(cfg))
    sender = SENDERS.get(channel)
    if sender is None or channel not in settings:
        raise ValueError('Unknown notification channel')
    body = report['body']
    message = Message(
        title=report.get('title') or (body.splitlines()[0] if body else 'Job-Zusammenfassung'),
        text=body,
        severity=report.get('severity', 'info'),
        source=report.get('source', ''),
        **({'timestamp': report['timestamp']} if report.get('timestamp') else {}),
        link=report.get('link', ''),
        legacy_body=not report.get('structured', False),
    )
    message = message.cleaned(private_values(settings))
    flags = tls_flags(cfg)
    if report.get('route') == 'backup' and 'backup_telegram_notification' in flags:
        flags['telegram_notification'] = flags['backup_telegram_notification']
    options = {'checkpoint': report['_part_checkpoint']} if '_part_checkpoint' in report else {}
    result = sender(settings[channel], flags, root, **options).send(message)
    if result.code == 'delivery_failed':
        raise OSError(result.code)
    if not result.ok:
        raise ValueError(result.code)
    return result
