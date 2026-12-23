"""Private report measurements and delivery status in the controller job database."""

from contextlib import closing, contextmanager
from datetime import UTC, datetime
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import stat

from job_store import Store
from notify_channels import Message, SENDERS
from notify_config import resolve

DAY = 86400
PROBLEMS = {'warn': 1, 'unknown': 2, 'error': 2, 'crit': 3, 'expired': 4}
ROUTES = {'update-report': 'update_notice', 'certificate-report': 'job_alert'}
SCHEMA = """
CREATE TABLE IF NOT EXISTS health_report_hosts (
  report TEXT NOT NULL, host TEXT NOT NULL, measured REAL NOT NULL,
  rows TEXT NOT NULL, evidence TEXT NOT NULL, PRIMARY KEY(report, host)
);
CREATE TABLE IF NOT EXISTS health_report_sent (
  report TEXT NOT NULL, channel TEXT NOT NULL, host TEXT NOT NULL,
  service TEXT NOT NULL, name TEXT NOT NULL, state TEXT NOT NULL, sent REAL NOT NULL,
  PRIMARY KEY(report, channel, host, service, name)
);
"""


def database_path(project):
    if os.environ.get('HM_JOB_MANAGED') == '1' and os.environ.get('HM_JOB_DB'):
        return Path(os.environ['HM_JOB_DB']).absolute()
    config = project / 'config/script_jobs_controller.json'
    settings = json.loads(config.read_text()) if config.is_file() else {}
    default = os.environ.get('SCRIPT_JOBS_CONTROLLER_DB', '/var/lib/script-jobs/controller.sqlite3')
    return Path(settings.get('database', default)).expanduser().absolute()


@contextmanager
def writer(path, report):
    """Serialize report jobs; do not hold a database transaction during remote I/O."""
    with closing(Store(path)) as store:
        lock_path = path.parent / f'.{path.name}.{report}.lock'
        fd = os.open(lock_path, os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid not in (0, os.geteuid()) or info.st_mode & 0o077:
                raise ValueError('Unsafe report lock')
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            store.db.executescript(SCHEMA)
            yield store
        finally:
            os.close(fd)


def saved(db, report, field):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='health_report_hosts'").fetchone():
        return {}
    query = {
        'rows': 'SELECT host,rows FROM health_report_hosts WHERE report=?',
        'evidence': 'SELECT host,evidence FROM health_report_hosts WHERE report=?',
    }[field]
    return {entry[0]: json.loads(entry[1]) for entry in db.execute(query, (report,))}


def read_previous(path, report):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}
    if not stat.S_ISREG(info.st_mode) or info.st_uid not in (0, os.geteuid()) or info.st_mode & 0o077:
        raise ValueError('Unsafe job database')
    # Never create the database. A WAL needs existing sidecars for a strictly read-only open.
    # An idle database without sidecars has no WAL to read; immutable then avoids creating any.
    wal = path.with_name(path.name + '-wal')
    if wal.exists() and not path.with_name(path.name + '-shm').exists():
        raise ValueError('Job database needs WAL recovery')
    immutable = '' if wal.exists() else '&immutable=1'
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro' + immutable, uri=True)) as db:
        return saved(db, report, 'evidence')


def key(row):
    return row['host'], row['service'], row['name']


def record(store, report, by_host, previous, now, limited):
    with store.transaction():
        if not limited:
            obsolete = saved(store.db, report, 'rows').keys() - by_host.keys()
            store.db.executemany(
                'DELETE FROM health_report_hosts WHERE report=? AND host=?', ((report, host) for host in obsolete)
            )
            store.db.executemany(
                'DELETE FROM health_report_sent WHERE report=? AND host=?', ((report, host) for host in obsolete)
            )
        for host, rows in by_host.items():
            old_rows = previous.get(host, [])
            # A failed observation is not proof that pending updates cleared or
            # that a previously observed certificate was renewed.
            if report == 'update-report':
                skipped = {row['service'] for row in rows if row['state'] == 'skip'}
                measured = {
                    row['service']: row
                    for row in rows
                    if row['service'] not in skipped
                    and not row['data'].get('stale')
                    and (
                        type(row['data'].get('pending')) is bool
                        or (row['service'] == 'updates' and type(row['data'].get('updates')) is int)
                    )
                }
                for row in old_rows:
                    if row['service'] not in skipped:
                        measured.setdefault(row['service'], row)
                evidence = list(measured.values())
            elif all(row['state'] in {'error', 'unknown'} and not row['data'] for row in rows):
                evidence = old_rows
            else:
                old = {(row['name'], row['data'].get('location')): row for row in old_rows}
                evidence = [
                    old.get((row['name'], row['data'].get('location')), row)
                    if row['state'] in {'error', 'unknown', 'crit'} and row['data'].get('expires') is None
                    else row
                    for row in rows
                ]
            store.db.execute(
                'INSERT INTO health_report_hosts VALUES(?,?,?,?,?) '
                'ON CONFLICT(report,host) DO UPDATE SET measured=excluded.measured,'
                'rows=excluded.rows,evidence=excluded.evidence WHERE excluded.measured >= measured',
                (report, host, now, json.dumps(rows, ensure_ascii=False), json.dumps(evidence, ensure_ascii=False)),
            )


def certificate_state(row, now):
    expires = row['data'].get('expires')
    if row['state'] == 'crit' and type(expires) in (float, int) and expires <= now:
        return 'expired'
    return row['state']


def due_certificate(row, last, now):
    state = certificate_state(row, now)
    if state == 'ok':
        return last is not None and last[0] in PROBLEMS
    if state not in PROBLEMS:
        return False
    return last is None or last[0] == 'ok' or PROBLEMS[state] > PROBLEMS.get(last[0], 0) or now - last[1] >= DAY


def pending(row):
    data = row['data']
    if row['service'] == 'updates' and type(data.get('updates')) is int:
        return data['updates'] > 0
    return data.get('pending') is True


def local_week(timestamp):
    # Cron uses controller-local time. A calendar week also works when a week
    # spans a DST change or the previous Monday's job started a little late.
    calendar = datetime.fromtimestamp(timestamp).isocalendar()
    return calendar.year, calendar.week


def notice_rows(report, rows, sent, now):
    if report == 'certificate-report':
        due = [row for row in rows if due_certificate(row, sent.get(key(row)), now)]
        # A recovered general query error has no matching certificate row of
        # its own. Only explicit successful measurements establish recovery.
        healthy = {row['host'] for row in rows if row['state'] == 'ok'} - {
            row['host'] for row in rows if row['state'] in {'error', 'unknown'}
        }
        for host in sorted(healthy):
            last = sent.get((host, 'certificates', 'Abfrage'))
            if (
                last
                and last[0] in ('error', 'unknown')
                and not any(row['host'] == host and row['name'] == 'Abfrage' for row in rows)
            ):
                due.append(
                    {
                        'host': host,
                        'service': 'certificates',
                        'name': 'Abfrage',
                        'state': 'ok',
                        'message': 'Zertifikate wieder messbar.',
                        'data': {},
                    }
                )
        return due
    # A weekly summary is scoped to the hosts measured now. Running a limited
    # job does not suppress summaries for other hosts.
    active = [row for row in rows if row['state'] != 'skip']
    week = local_week(now)
    due = {
        row['host']
        for row in active
        if (row['host'], '', '') not in sent or local_week(sent[(row['host'], '', '')][1]) < week
    }
    return [row for row in active if row['host'] in due]


def message(report, rows, now):
    timestamp = datetime.fromtimestamp(now, UTC).isoformat(timespec='seconds')
    severity = 'info'
    if any(row['state'] in {'crit', 'error', 'unknown'} for row in rows):
        severity = 'critical'
    elif any(row['state'] == 'warn' for row in rows):
        severity = 'warning'
    if report == 'update-report':
        title = 'Wöchentliche Updateübersicht'
        states = ('ok', 'warn', 'crit', 'unknown', 'error')
        counts = ', '.join(f'{state}: {sum(row["state"] == state for row in rows)}' for state in states)
        lines = [f'{len({row["host"] for row in rows})} Hosts · {counts}']
        rows = [row for row in rows if row['state'] != 'ok' or pending(row)]
    else:
        title = 'Zertifikatsbericht'
        lines = []
    for row in rows:
        status = 'Entwarnung' if row['state'] == 'ok' and report == 'certificate-report' else row['state']
        lines.append(f'{row["host"]} / {row["name"]} [{status}]: {row["message"]}')
    return Message(title, '\n'.join(lines), severity=severity, timestamp=timestamp)


def notify(store, report, rows, settings, now):
    """Return sanitized delivery errors; only a successful channel advances its state."""
    cfg = resolve(settings, [ROUTES[report]], preview=True)
    channels = [name for name in cfg['notification_routes'][ROUTES[report]] if name in ('mail', 'ntfy')]
    if not channels and notice_rows(report, rows, {}, now):
        return ['Kein aktiver Mail- oder ntfy-Kanal für die Berichtsroute; Benachrichtigung prüfen.']
    errors = []
    for channel in channels:
        sent = {
            (row[0], row[1], row[2]): (row[3], row[4])
            for row in store.db.execute(
                'SELECT host,service,name,state,sent FROM health_report_sent WHERE report=? AND channel=?',
                (report, channel),
            )
        }
        due = notice_rows(report, rows, sent, now)
        if not due:
            continue
        try:
            result = SENDERS[channel](cfg['notification_channels'][channel], cfg['tls_validate_certs']).send(
                message(report, due, now)
            )
        except Exception:
            errors.append(f'Versand via {channel} fehlgeschlagen; Kanal prüfen und Lauf wiederholen.')
            continue
        if not result.ok:
            errors.append(f'Versand via {channel} fehlgeschlagen; Kanal prüfen und Lauf wiederholen.')
            continue
        delivered = {(row['host'], '', ''): 'sent' for row in due}
        if report == 'certificate-report':
            delivered = {key(row): certificate_state(row, now) for row in due}
        with store.transaction():
            store.db.executemany(
                'INSERT OR REPLACE INTO health_report_sent VALUES(?,?,?,?,?,?,?)',
                ((report, channel, *identity, state, now) for identity, state in delivered.items()),
            )
    return errors
