"""Do not deploy controller notification credentials to autonomous job hosts."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'artifacts/script-library/lib/python'))
from job_store import Systemd  # noqa: E402 - Load the checkout's shared job library.
from backup_target import normalize_targets  # noqa: E402

CHANNEL_KEYS = (
    'EMAIL',
    'MAIL_TO',
    'MAIL_FROM',
    'BOT_TOKEN',
    'TELEGRAM_BOT_TOKEN',
    'TELEGRAM_TOKEN',
    'CHAT_ID',
    'TELEGRAM_CHAT_ID',
)


def local_job_config(values):
    if not isinstance(values, dict):
        raise ValueError('Job configuration must be an object')
    result = dict(values)
    # Empty compatibility fields keep old shell bodies with `set -u` usable.
    # Explicit flags also protect direct program calls outside the managed runner.
    result.update({key: '' for key in CHANNEL_KEYS})
    for key in (
        'notification_channels',
        'notification_routes',
        'NOTIFICATION_CHANNELS',
        'NOTIFICATION_ROUTES',
        'NTFY_SERVER_URL',
        'NTFY_TOPIC',
        'NTFY_TOKEN',
        'SMTP_PASSWORD',
    ):
        result.pop(key, None)
    result.update(ENABLE_EMAIL_NOTIFICATION=False, ENABLE_TELEGRAM_NOTIFICATION=False, ENABLE_NTFY_NOTIFICATION=False)
    return result


class FilterModule:
    def filters(self):
        return {
            'script_jobs_local_config': local_job_config,
            'script_jobs_systemd_config': systemd_config,
            'script_jobs_backup_targets': backup_targets,
        }


def backup_targets(jobs):
    results = {}
    for job in jobs:
        targets = normalize_targets(job.get('backup_targets', []))
        if targets:
            results[job['name']] = targets
    return results


def systemd_config(profiles, selected):
    return Systemd.resolve_profiles(profiles, selected)
