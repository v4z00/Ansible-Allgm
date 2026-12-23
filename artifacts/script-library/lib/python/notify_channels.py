"""Purpose-built transports for private notifications, using the standard library."""

import base64
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
import json
from pathlib import Path
import re
import shutil
import smtplib
import ssl
import subprocess
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from notify_config import header, ntfy_url, private_values, smtp_options, validate_channel


SEVERITIES = {'info': 3, 'warning': 4, 'critical': 5}
TRUNCATED = '\n[gekürzt / truncated]'
LIBRARY = Path(__file__).resolve().parents[2]


def safe_text(value, secrets=()):
    text = str(value or '').replace('\r\n', '\n').replace('\r', '\n')
    for secret in sorted(set(secrets), key=len, reverse=True):
        text = text.replace(secret, '[redacted]')
    text = re.sub(r'(?i)(?:https?://)?api\.telegram\.org/bot[^/\s]+', '[telegram]', text)
    text = re.sub(r'\btk_[A-Za-z0-9_-]+\b', '[redacted]', text)
    return ''.join(c for c in text if c in '\n\t' or unicodedata.category(c) not in ('Cc', 'Cf', 'Cs'))


def clipped(text, maximum, encoding='utf-8'):
    data = text.encode(encoding, errors='replace')
    if len(data) <= maximum:
        return text
    suffix = TRUNCATED if encoding == 'utf-8' else '\n[gekuerzt / truncated]'
    return data[: maximum - len(suffix.encode(encoding))].decode(encoding, errors='ignore') + suffix


def ascii_mail(text, root):
    with (root / 'lib/data/mail-translations.json').open(encoding='utf8') as f:
        table = json.load(f)
    text = unicodedata.normalize('NFC', text)
    for source, target in table.items():
        text = text.replace(source, target)
    text = unicodedata.normalize('NFKD', text)
    return ''.join(c for c in text if not unicodedata.combining(c)).encode('ascii', 'replace').decode('ascii')


@dataclass(frozen=True)
class Message:
    title: str
    text: str
    severity: str = 'info'
    source: str = ''
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec='seconds'))
    link: str = ''
    legacy_body: bool = False

    def cleaned(self, secrets):
        if not header(self.title):
            raise ValueError('Invalid notification title')
        if self.severity not in SEVERITIES:
            raise ValueError('Invalid notification severity')
        result = {
            key: safe_text(getattr(self, key), secrets) for key in ('title', 'text', 'source', 'timestamp', 'link')
        }
        return replace(self, **result)

    def body(self):
        if self.legacy_body:
            return self.text
        return '\n'.join(
            part
            for part in (self.title, ' / '.join(filter(None, (self.source, self.timestamp))), self.text, self.link)
            if part
        )


@dataclass(frozen=True)
class Result:
    channel: str
    ok: bool
    code: str


def transient(exc):
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code == 429 or 500 <= exc.code < 600
    if isinstance(exc, smtplib.SMTPResponseException):
        return 400 <= exc.smtp_code < 500
    if isinstance(exc, urllib.error.URLError):
        return isinstance(exc.reason, (TimeoutError, ConnectionError))
    return isinstance(exc, (TimeoutError, ConnectionError, smtplib.SMTPServerDisconnected, subprocess.TimeoutExpired))


def retry_after(exc, fallback):
    if not isinstance(exc, urllib.error.HTTPError) or exc.code != 429 or not exc.headers:
        return fallback
    value = exc.headers.get('Retry-After', '').strip()
    try:
        seconds = (
            int(value)
            if value.isascii() and value.isdecimal()
            else parsedate_to_datetime(value).timestamp() - time.time()
        )
    except (ValueError, TypeError, OverflowError, OSError):
        return fallback
    return max(0, min(seconds, 30))


def retry(operation):
    for delay in (1, 2, None):
        try:
            return operation()
        except Exception as exc:
            if isinstance(exc, urllib.error.HTTPError):
                exc.close()
            if delay is None or not transient(exc):
                raise
            time.sleep(retry_after(exc, delay))


class Channel:
    def __init__(self, config, tls=None, root=LIBRARY, checkpoint=None):
        self.config = config
        self.tls = tls or {}
        self.root = root
        self.checkpoint = checkpoint

    def send(self, message):
        if self.config.get('enabled', True) is False:
            return Result(self.name, False, 'disabled')
        try:
            validate_channel(self.name, self.config)
            clean = message.cleaned(private_values(self.config))
        except (ValueError, KeyError, TypeError):
            return Result(self.name, False, 'invalid_configuration')
        try:
            self.send_clean(clean)
        except Exception:
            return Result(self.name, False, 'delivery_failed')
        return Result(self.name, True, 'sent')


def smtp_connection(cfg, timeout=30):
    """Reuse the existing explicit relay settings and independent auth/TLS modes."""
    cfg = smtp_options(cfg)
    context = ssl.create_default_context(cafile=cfg.get('ca_file') or None)
    if cfg['tls'] == 'tls':
        return smtplib.SMTP_SSL(cfg['host'], cfg['port'], timeout=timeout, context=context), context
    return smtplib.SMTP(cfg['host'], cfg['port'], timeout=timeout), context


def smtp_session(client, context, cfg):
    if cfg.get('tls', 'starttls') == 'starttls':
        client.starttls(context=context)
    if cfg.get('auth', 'none') == 'password':
        client.login(cfg['username'], cfg['password'])


def smtp_mail(subject, body, recipient, cfg):
    if not all(header(value) for value in (subject, recipient, cfg.get('sender'))):
        raise ValueError('Invalid SMTP headers')
    message = EmailMessage()
    message['From'] = cfg['sender']
    message['To'] = recipient
    message['Subject'] = subject
    message.set_content(body, charset='us-ascii')
    client, context = smtp_connection(cfg)
    with client:
        smtp_session(client, context, cfg)
        client.send_message(message)


class MailChannel(Channel):
    name = 'mail'

    def send_clean(self, message):
        recipient = self.config['to']
        subject = ascii_mail(message.title[:240], self.root)
        body = clipped(ascii_mail(message.body(), self.root), 65536, 'ascii')
        cfg = self.config.get('smtp')
        if cfg:
            retry(lambda: smtp_mail(subject, body, recipient, cfg))
            return
        binary = shutil.which('mail') or shutil.which('mailx')
        if not binary:
            raise ValueError('Local mail transport unavailable')
        retry(
            lambda: subprocess.run(  # noqa: S603 - resolved local mail command and checked recipient
                [binary, '-s', subject, recipient],
                input=body.encode('ascii'),
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
            )
        )


def certificate_context(verify):
    ctx = ssl.create_default_context()
    if verify is False:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def ntfy_header(value):
    value = safe_text(value).replace('\n', ' ').replace('\t', ' ')
    if value.isascii() and '=?' not in value:
        return value
    words = []
    data = value.encode('utf-8')
    while data:
        end = min(45, len(data))
        while end < len(data) and data[end] & 0xC0 == 0x80:
            end -= 1
        words.append('=?UTF-8?B?' + base64.b64encode(data[:end]).decode('ascii') + '?=')
        data = data[end:]
    return ' '.join(words)


class NtfyChannel(Channel):
    name = 'ntfy'

    def send_clean(self, message):
        settings = self.config
        context = certificate_context(self.tls.get('ntfy_notification', True))
        opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=context))
        url = ntfy_url(settings) + '/' + urllib.parse.quote(settings['topic'], safe='')
        priority = settings.get('priority_map', {}).get(message.severity, SEVERITIES[message.severity])
        headers = {
            'Title': ntfy_header(message.title[:200]),
            'Priority': str(priority),
            'Tags': message.severity,
            'Content-Type': 'text/plain; charset=utf-8',
        }
        if settings.get('token'):
            headers['Authorization'] = 'Bearer ' + settings['token']
        text = message.text
        if message.legacy_body and text.startswith(message.title + '\n'):
            text = text.partition('\n')[2]
        data = clipped(replace(message, title='', legacy_body=False, text=text).body(), 4096).encode('utf-8')
        request = urllib.request.Request(url, data=data, headers=headers, method='POST')  # noqa: S310 - validated URL

        def publish():
            with opener.open(request, timeout=30) as response:
                if not 200 <= response.status < 300:
                    raise ValueError('Notification rejected')

        retry(publish)


class TelegramChannel(Channel):
    name = 'telegram'

    def send_clean(self, message):
        settings = self.config
        verify = self.tls.get('telegram_notification', True)
        context = certificate_context(verify)
        body = clipped(message.body(), 65536)
        for part, start in enumerate(range(0, len(body), 1800)):
            text = body[start : start + 1800]
            if self.checkpoint and self.checkpoint(part, text):
                continue
            # Keep the existing plain-text wire format and conservative Unicode chunks.
            data = urllib.parse.urlencode({'chat_id': settings['chat_id'], 'text': text}).encode()
            request = urllib.request.Request(
                'https://api.telegram.org/bot' + settings['bot_token'] + '/sendMessage', data=data, method='POST'
            )

            def publish():
                with urllib.request.urlopen(request, timeout=30, context=context) as response:  # noqa: B023,S310 - Retry invokes this closure synchronously.
                    result = json.loads(response.read(65536))
                    if result.get('ok') is not True:
                        raise ValueError('Notification rejected')

            retry(publish)
            if self.checkpoint:
                self.checkpoint(part, text, sent=True)


SENDERS = {channel.name: channel for channel in (MailChannel, NtfyChannel, TelegramChannel)}
