"""Local SQLite job/event store. No network access; no raw task output storage."""

from contextlib import suppress
from datetime import datetime
import contextlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
import uuid

from notify_config import CHANNELS, private_values

SCHEMA = 2
EVENT_SCHEMA = 1
LEASE_SECONDS = 300
# Older reports have no stored route. Retained runs or collection states identify a summary; others stay unknown.
REPORT_ROUTE = """COALESCE(
    (SELECT o.route FROM report_routes o WHERE o.report_id=p.id),
    CASE WHEN EXISTS(SELECT 1 FROM report_runs o WHERE o.report_id=p.id)
        OR EXISTS(SELECT 1 FROM report_health o WHERE o.report_id=p.id) THEN 'job_summary' END
)"""
# A report is finished when it was completed explicitly or every assigned channel confirmed it.
REPORT_FINISHED = """(
    EXISTS(SELECT 1 FROM report_completions c WHERE c.report_id=p.id)
    OR EXISTS(SELECT 1 FROM deliveries d WHERE d.report_id=p.id)
    AND NOT EXISTS(SELECT 1 FROM deliveries d WHERE d.report_id=p.id AND d.status!='sent')
)"""
STATUSES = {'running', 'success', 'warning', 'failed', 'skipped'}
TERMINAL = STATUSES - {'running'}
CATEGORIES = {'general', 'vzdump', 'ansible', 'administration', 'security'}


def utc():
    return time.time()


def safe_text(value, limit=1000):
    text = str(value)
    # Known private config values are removed before messages enter the database.
    paths = []
    with suppress(ValueError):
        paths = json.loads(os.environ.get('HM_JOB_CONFIGFILES', '[]'))
    for path in paths:
        try:
            with open(path, encoding='utf8') as handle:
                values = json.load(handle)
            for secret in sorted(set(private_values(values)), key=len, reverse=True):
                text = text.replace(secret, '[redacted]')
        except (OSError, ValueError, AttributeError):
            pass
    text = re.sub(r'(?i)(?:https?://)?api\.telegram\.org/bot[^/\s]+', '[telegram]', text)
    text = re.sub(
        r'(?i)(password|passwd|secret|token|authorization|api[_-]?key)\s*[:=]\s*[^\s,;]+', r'\1=[redacted]', text
    )
    text = re.sub(r'\btk_[A-Za-z0-9_-]+\b', '[redacted]', text)
    text = re.sub(r'([a-z][a-z0-9+.-]*://)[^\s/@]+:[^\s/@]+@', r'\1[redacted]@', text)
    return ''.join(c for c in text if c in '\n\t' or ord(c) >= 32)[:limit]


class Store:
    def __init__(self, path, host=None):
        self.path = Path(path).expanduser().absolute()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with suppress(FileExistsError):
            os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        s = self.path.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid not in (0, os.geteuid()) or stat.S_IMODE(s.st_mode) & 0o077:
            raise ValueError('Database requires private owner permissions')
        self.db = sqlite3.connect(str(self.path), timeout=10, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.hide_retired_jobs({}, set())
        for attempt in range(20):
            try:
                self.db.execute('PRAGMA journal_mode=WAL')
                break
            except sqlite3.OperationalError:
                if attempt == 19:
                    raise
                time.sleep(0.05)
        self.db.execute('PRAGMA foreign_keys=ON')
        schema = Path(__file__).resolve().parents[1] / 'data/job-schema.sql'
        self.db.executescript(schema.read_text(encoding='utf-8'))
        with self.transaction():
            if 'duration_seconds' not in {r[1] for r in self.db.execute('PRAGMA table_info(runs)')}:
                self.db.execute('ALTER TABLE runs ADD COLUMN duration_seconds REAL')
            # Controller-only state stays out of the schema file shared with the signed Windows library.
            self.db.execute(
                'CREATE TABLE IF NOT EXISTS report_completions(report_id TEXT PRIMARY KEY,completed REAL NOT NULL,'
                'FOREIGN KEY(report_id) REFERENCES reports(id) ON DELETE CASCADE)'
            )
            # Two routes can share the general category, so the category alone does not identify the recipients.
            self.db.execute(
                'CREATE TABLE IF NOT EXISTS report_routes(report_id TEXT PRIMARY KEY,route TEXT NOT NULL,'
                'FOREIGN KEY(report_id) REFERENCES reports(id) ON DELETE CASCADE)'
            )
            self.db.execute(
                'CREATE TABLE IF NOT EXISTS run_parents(source TEXT,epoch TEXT,child TEXT,parent TEXT,'
                'PRIMARY KEY(source,epoch,child),'
                'FOREIGN KEY(source,epoch,child) REFERENCES runs(source,epoch,run_id) ON DELETE CASCADE,'
                'FOREIGN KEY(source,epoch,parent) REFERENCES runs(source,epoch,run_id) ON DELETE CASCADE)'
            )
            self.db.execute('INSERT OR IGNORE INTO meta VALUES(?,?)', ('schema', str(SCHEMA)))
            self.db.execute('INSERT OR IGNORE INTO meta VALUES(?,?)', ('epoch', str(uuid.uuid4())))
            self.db.execute('INSERT OR IGNORE INTO meta VALUES(?,?)', ('host', host or os.uname().nodename))
            self.db.execute('INSERT OR IGNORE INTO meta VALUES(?,?)', ('floor', '0'))
            self.db.execute("UPDATE meta SET value=? WHERE key='schema' AND value='1'", (str(SCHEMA),))
        if int(self.meta('schema')) != SCHEMA:
            raise ValueError('Unsupported database schema')
        self.epoch = self.meta('epoch')
        self.host = self.meta('host')

    def hide_retired_jobs(self, hosts, schedules):
        def hidden(source, job, started):
            name = source.partition('/')[0]
            return int(job in schedules or name in hosts and (hosts[name] is None or started <= hosts[name]))

        self.db.create_function('retirement_hidden', 3, hidden, deterministic=True)
        self.retired_hosts = hosts

    @staticmethod
    def _visible_report():
        # Already prepared messages are immutable (including partial delivery).
        # Leave a mixed report pending for operator review instead of editing it.
        return ''' AND NOT EXISTS (
            SELECT 1 FROM report_runs q JOIN runs r USING(source,epoch,run_id)
            WHERE q.report_id=p.id AND retirement_hidden(r.source,r.job,r.started)
        ) AND NOT EXISTS (
            SELECT 1 FROM report_health h
            WHERE h.report_id=p.id AND retirement_hidden(h.source,'',p.created)
        )'''

    def meta(self, key):
        return self.db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()[0]

    @contextlib.contextmanager
    def transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
        except BaseException:
            self.db.execute('ROLLBACK')
            raise
        else:
            self.db.execute('COMMIT')

    def close(self):
        self.db.close()

    def _key(self, run):
        return (self.host, self.epoch, run)

    def _event(self, run, kind):
        key = self._key(run)
        row = self.db.execute('SELECT * FROM runs WHERE source=? AND epoch=? AND run_id=?', key).fetchone()
        items = [
            dict(x)
            for x in self.db.execute(
                'SELECT item_id,status,message,updated FROM items WHERE source=? AND epoch=? AND run_id=?', key
            )
        ]
        payload = {'run': dict(row), 'items': items}
        self.db.execute(
            'INSERT INTO events(source,epoch,run_id,created,kind,payload) VALUES(?,?,?,?,?,?)',
            (*key, utc(), kind, json.dumps(payload)),
        )

    def begin(self, job, category='general', *, parent_run=None):
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', job):
            raise ValueError('Invalid job name')
        if category not in CATEGORIES:
            raise ValueError('Invalid category')
        run = str(uuid.uuid4())
        now = utc()
        with self.transaction():
            self.db.execute(
                'INSERT INTO runs(source,epoch,run_id,job,category,status,started,activity) VALUES(?,?,?,?,?,?,?,?)',
                (*self._key(run), job, category, 'running', now, now),
            )
            if parent_run and category == 'ansible':
                self.db.execute(
                    "INSERT INTO run_parents SELECT source,epoch,?,run_id FROM runs WHERE "
                    "(source,epoch,run_id)=(?,?,?) AND status='running' AND category='general' "
                    "AND job LIKE 'controller.%'",
                    (run, *self._key(parent_run)),
                )
            self._event(run, 'start')
        return run

    def update(self, run, status=None, summary='', item=None, exit_code=None, duration_seconds=None):
        if status is not None and status not in STATUSES:
            raise ValueError('Invalid status')
        if (
            item is None
            and status in TERMINAL
            and (
                exit_code is None
                or (status in ('success', 'warning', 'skipped') and exit_code != 0)
                or (status == 'failed' and exit_code == 0)
            )
        ):
            raise ValueError('Status and exit code disagree')
        with self.transaction():
            key = self._key(run)
            row = self.db.execute('SELECT status FROM runs WHERE source=? AND epoch=? AND run_id=?', key).fetchone()
            if not row or row[0] != 'running':
                raise ValueError('Run is not running')
            now = utc()
            msg = safe_text(summary)
            if item is not None:
                if not str(item) or len(str(item)) > 160:
                    raise ValueError('Invalid item ID')
                self.db.execute(
                    'INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?,?)',
                    (*key, str(item), status or 'running', msg, now),
                )
                self.db.execute('UPDATE runs SET activity=? WHERE source=? AND epoch=? AND run_id=?', (now, *key))
            else:
                terminal = status in TERMINAL
                self.db.execute(
                    'UPDATE runs SET status=?,activity=?,finished=?,exit_code=?,summary=?,'
                    'duration_seconds=COALESCE(?,duration_seconds) WHERE source=? AND epoch=? AND run_id=?',
                    (
                        status or 'running',
                        now,
                        now if terminal else None,
                        exit_code if terminal else None,
                        msg,
                        duration_seconds,
                        *key,
                    ),
                )
            self._event(run, 'item' if item is not None else ('finish' if status in TERMINAL else 'progress'))

    def recover(self, job):
        # Called only after obtaining the exclusive local job lock.
        rows = self.db.execute(
            'SELECT run_id FROM runs WHERE source=? AND epoch=? AND job=? AND status=?',
            (self.host, self.epoch, job, 'running'),
        ).fetchall()
        for row in rows:
            self.update(row[0], 'failed', 'Previous process ended without completion', exit_code=255)

    def runs(self, job=None, status=None, category=None, limit=100, source=None, since=None, until=None, item=None):
        conditions = []
        params = []
        for k, v in [('job', job), ('status', status), ('category', category), ('source', source)]:
            if v:
                conditions.append(k + '=?')
                params.append(v)
        if since is not None:
            conditions.append('started>=?')
            params.append(float(since))
        if until is not None:
            conditions.append('started<=?')
            params.append(float(until))
        if item is not None:
            conditions.append(
                'EXISTS(SELECT 1 FROM items i WHERE i.source=runs.source AND i.epoch=runs.epoch AND '
                'i.run_id=runs.run_id AND i.item_id=?)'
            )
            params.append(str(item))
        sql = (
            'SELECT * FROM runs'  # noqa: S608 - Query clauses are fixed and data values are bound separately.
            + (' WHERE ' + ' AND '.join(conditions) if conditions else '')
            + ' ORDER BY started DESC LIMIT ?'
        )
        return [dict(r) for r in self.db.execute(sql, (*params, min(max(int(limit), 1), 1000)))]

    def details(self, run):
        rows = [dict(r) for r in self.db.execute('SELECT * FROM runs WHERE run_id=?', (run,))]
        for row in rows:
            row['items'] = [
                dict(i)
                for i in self.db.execute(
                    'SELECT item_id,status,message,updated FROM items WHERE source=? AND epoch=? AND run_id=?',
                    (row['source'], row['epoch'], run),
                )
            ]
        return rows

    def latest(self, job=None, category=None, source=None):
        """Latest state per source/job, including a newer running job."""
        where = [
            (
                'NOT EXISTS (SELECT 1 FROM runs n WHERE n.source=r.source AND n.job=r.job AND (n.started>r.started '
                'OR (n.started=r.started AND n.rowid>r.rowid)))'
            )
        ]
        params = []
        for key, value in [('job', job), ('category', category), ('source', source)]:
            if value is not None:
                where.append('r.' + key + '=?')
                params.append(value)
        return [
            dict(row)
            for row in self.db.execute(
                # Query clauses are fixed and data values are bound separately.
                'SELECT r.* FROM runs r WHERE ' + ' AND '.join(where) + ' ORDER BY r.source,r.job',  # noqa: S608
                params,
            )
        ]

    def export(self, after=0, epoch=None, limit=200):
        after = int(after)
        floor = int(self.meta('floor'))
        sequence = self.db.execute("SELECT seq FROM sqlite_sequence WHERE name='events'").fetchone()
        mismatch = (epoch is not None and epoch != self.epoch) or after > (sequence[0] if sequence else 0)
        gap = (after < floor and after != 0) or (after == 0 and floor > 0)
        rows = [
            dict(r)
            for r in self.db.execute(
                'SELECT id,kind,created,payload FROM events WHERE id>? ORDER BY id LIMIT ?',
                (after, min(max(int(limit), 1), 500)),
            )
        ]
        for row in rows:
            row['payload'] = json.loads(row['payload'])
        return {
            'schema': EVENT_SCHEMA,
            'epoch': self.epoch,
            'floor': floor,
            'reset_required': mismatch,
            'gap': gap,
            'events': rows,
            'next': rows[-1]['id'] if rows else after,
            'expectations': json.loads(self.db.execute("SELECT value FROM meta WHERE key='expectations'").fetchone()[0])
            if self.db.execute("SELECT 1 FROM meta WHERE key='expectations'").fetchone()
            else [],
        }

    def cursor(self, source):
        row = self.db.execute('SELECT epoch,last_id FROM cursors WHERE source=?', (source,)).fetchone()
        return dict(row) if row else {'epoch': None, 'last_id': 0}

    def health(self, source, status, message='', category='general'):
        if category not in ('general', 'vzdump'):
            raise ValueError('Invalid health category')
        with self.transaction():
            self.db.execute(
                'INSERT OR REPLACE INTO collection_health VALUES(?,?,?,?)', (source, status, utc(), safe_text(message))
            )
            self.db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', ('health_category:' + source, category))

    def ingest(self, source, batch, accept_gap=False):
        if batch.get('schema') != EVENT_SCHEMA:
            raise ValueError('Unsupported event schema')
        previous = self.cursor(source)
        epoch = batch['epoch']
        if previous['epoch'] and previous['epoch'] != epoch:
            self.health(source, 'generation-changed')
            raise ValueError('Source database generation changed; explicit reset required')
        acknowledged = self.db.execute('SELECT value FROM meta WHERE key=?', ('accept-gap:' + source,)).fetchone()
        accept_gap = accept_gap or bool(acknowledged)
        if (batch.get('gap') or batch.get('reset_required')) and not accept_gap:
            self.health(source, 'gap')
            raise ValueError('Event history gap; explicit reset required')
        events = batch['events']
        expected = previous['last_id']
        if not isinstance(events, list) or len(events) > 500:
            raise ValueError('Invalid batch size')
        with self.transaction():
            current = self.cursor(source)
            if current['epoch'] and current['epoch'] != epoch:
                raise ValueError('Generation changed concurrently')
            expected = current['last_id']
            if batch['next'] < expected:
                return 0
            for event in events:
                if not isinstance(event, dict):
                    raise ValueError('Invalid event record')
                if not isinstance(event['id'], int) or event['id'] <= expected:
                    continue
                payload = event['payload']
                run = payload['run']
                if run['status'] not in STATUSES or run['category'] not in CATEGORIES:
                    raise ValueError('Invalid event status')
                key = (source, epoch, run['run_id'])
                self.db.execute(
                    'INSERT OR REPLACE INTO runs(source,epoch,run_id,job,category,status,started,activity,'
                    'finished,exit_code,summary,duration_seconds) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (
                        *key,
                        safe_text(run['job'], 160),
                        run['category'],
                        run['status'],
                        float(run['started']),
                        float(run['activity']),
                        run['finished'],
                        run['exit_code'],
                        safe_text(run['summary']),
                        run.get('duration_seconds'),
                    ),
                )
                if event.get('kind') == 'systemd-observation':
                    self.db.execute('INSERT OR REPLACE INTO run_observations VALUES(?,?,?,?)', (*key, 'systemd'))
                for item in payload.get('items', []):
                    if item['status'] not in STATUSES:
                        raise ValueError('Invalid item status')
                    self.db.execute(
                        'INSERT OR REPLACE INTO items VALUES(?,?,?,?,?,?,?)',
                        (
                            *key,
                            safe_text(item['item_id'], 160),
                            item['status'],
                            safe_text(item['message']),
                            float(item['updated']),
                        ),
                    )
                expected = event['id']
            if batch['next'] != expected:
                raise ValueError('Cursor did not match imported events')
            self.db.execute('INSERT OR REPLACE INTO cursors VALUES(?,?,?,?)', (source, epoch, expected, utc()))
            self.db.execute('DELETE FROM meta WHERE key=?', ('accept-gap:' + source,))
            self.db.execute('INSERT OR REPLACE INTO collection_health VALUES(?,?,?,?)', (source, 'ok', utc(), ''))
        return len(events)

    def reset_cursor(self, source):
        with self.transaction():
            self.db.execute('DELETE FROM cursors WHERE source=?', (source,))
            self.db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', ('accept-gap:' + source, '1'))

    def prune(self, days=90):
        if int(days) < 1:
            raise ValueError('Retention must be positive')
        cutoff = utc() - int(days) * 86400
        with self.transaction():
            old = [
                tuple(r)
                for r in self.db.execute(
                    'SELECT source,epoch,run_id FROM runs WHERE finished IS NOT NULL AND finished<?', (cutoff,)
                )
            ]
            removed = 0
            for key in old:
                top = self.db.execute(
                    'SELECT MAX(id) FROM events WHERE source=? AND epoch=? AND run_id=?', key
                ).fetchone()[0]
                if top:
                    self.db.execute(
                        'UPDATE meta SET value=? WHERE key=?', (str(max(int(self.meta('floor')), top)), 'floor')
                    )
                self.db.execute('DELETE FROM events WHERE source=? AND epoch=? AND run_id=?', key)
                self.db.execute('DELETE FROM report_runs WHERE source=? AND epoch=? AND run_id=?', key)
                removed += self.db.execute('DELETE FROM runs WHERE source=? AND epoch=? AND run_id=?', key).rowcount
            self.db.execute(
                (
                    "DELETE FROM reports WHERE created<? AND NOT EXISTS(SELECT 1 FROM report_runs WHERE "
                    "report_id=reports.id) AND NOT EXISTS(SELECT 1 FROM deliveries WHERE report_id=reports.id AND "
                    "status!='sent')"
                ),
                (cutoff,),
            )
        for source, epoch, identifier in old:
            if source != self.host or epoch != self.epoch:
                continue
            try:
                uuid.UUID(identifier)
            except ValueError:
                continue
            log = self.path.parent / 'logs' / (identifier + '.log')
            if log.is_file() and not log.is_symlink():
                try:
                    log.unlink()
                except OSError:
                    import sys

                    print('One expired private job log could not be removed.', file=sys.stderr)
        return removed

    @staticmethod
    def _failure_job_names(names):
        if (
            not isinstance(names, (list, tuple))
            or any(not isinstance(name, str) or not name or len(name) > 160 for name in names)
            or len(names) > 100
        ):
            raise ValueError('Invalid list of separately reported jobs')
        return tuple(dict.fromkeys(names))

    def _active_alert_runs(self, rules, limit, reserve):
        if not rules or not limit:
            return []

        placeholders = ','.join('?' for _ in rules)
        latest = self.db.execute(
            f"""
            WITH ranked AS (
                SELECT r.*, ROW_NUMBER() OVER (
                    PARTITION BY source,job ORDER BY finished DESC,started DESC,run_id DESC
                ) AS position
                FROM runs r WHERE category='general' AND finished IS NOT NULL
                    AND status IN ('success','failed','warning') AND job IN ({placeholders})
                    AND NOT retirement_hidden(r.source,r.job,r.started)
            )
            SELECT * FROM ranked WHERE position=1 ORDER BY finished,source,job
            """,  # noqa: S608 - Only parameter placeholders are interpolated.
            tuple(rules),
        )
        alerts = []
        severity = {'success': 0, 'warning': 1, 'failed': 2}
        for last in latest:
            key = 'direct_alert:' + json.dumps([last['source'], last['job']], separators=(',', ':'))
            previous = self.db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
            step, level = json.loads(previous[0]) if previous else (None, 0)
            rows = [last]
            if previous:
                rows = self.db.execute(
                    "SELECT * FROM runs WHERE source=? AND job=? AND category='general' "
                    "AND status IN ('success','failed','warning') AND (finished,started,run_id)>(?,?,?) "
                    'AND NOT retirement_hidden(source,job,started) '
                    'ORDER BY finished,started,run_id',
                    (last['source'], last['job'], *step),
                )
            for row in rows:
                status = row['status']
                if status == 'success':
                    level = 0
                elif status in rules[row['job']] and severity[status] > level:
                    level = severity[status]
                    alerts.append(dict(row))
                step = (row['finished'], row['started'], row['run_id'])
                if len(alerts) == limit:
                    break
            if reserve:
                self.db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (key, json.dumps([step, level])))
            if len(alerts) == limit:
                break
        return alerts

    def failure_reports(self, jobs, *, reserve=True, labels=None, channels=(), alert_jobs=None):
        """Keep each failed run and each delivery independently retryable."""
        from job_report import format_report

        alert_jobs = {} if alert_jobs is None else alert_jobs
        if not isinstance(alert_jobs, dict) or len(alert_jobs) > 100:
            raise ValueError('Invalid direct alert jobs')
        self._failure_job_names(list(alert_jobs))
        for states in alert_jobs.values():
            if (
                not isinstance(states, list)
                or not states
                or any(state not in ('failed', 'warning') for state in states)
            ):
                raise ValueError('Invalid direct alert status')
        jobs = tuple(job for job in self._failure_job_names(jobs) if job not in alert_jobs)
        if not isinstance(channels, (list, tuple)) or any(channel not in CHANNELS for channel in channels):
            raise ValueError('Invalid report channels')
        if reserve and not channels:
            raise ValueError('At least one delivery channel is required')
        if not jobs and not alert_jobs:
            return []
        with self.transaction():
            clause, params = self._open_reports(channels)
            pending = [
                dict(row)
                for row in self.db.execute(
                    # The clause contains fixed SQL and parameter placeholders only.
                    "SELECT p.id, p.body FROM reports p WHERE p.category='job-failure' AND "  # noqa: S608
                    + clause
                    + self._visible_report()
                    + ' ORDER BY p.created, p.id LIMIT 50',
                    params,
                )
            ]
            if reserve:
                for report in pending:
                    self._reserve_channels(report['id'], channels)
            placeholders = ','.join('?' for _ in jobs)
            rows = self.db.execute(
                f"""
                SELECT r.* FROM runs r
                WHERE r.category='general' AND r.status='failed' AND r.job IN ({placeholders})
                AND NOT retirement_hidden(r.source,r.job,r.started)
                AND NOT EXISTS (
                    SELECT 1 FROM report_runs p
                    WHERE p.source=r.source AND p.epoch=r.epoch AND p.run_id=r.run_id
                )
                ORDER BY r.finished, r.source, r.run_id LIMIT ?
            """,  # noqa: S608 - Only parameter placeholders are interpolated.
                (*jobs, 50 - len(pending)),
            ).fetchall()
            active = self._active_alert_runs(alert_jobs, 50 - len(pending) - len(rows), reserve)
            for run, category in [(dict(row), 'job-failure') for row in rows] + [(row, 'job-alert') for row in active]:
                key = (run['source'], run['epoch'], run['run_id'])
                items = {
                    key: [
                        dict(item)
                        for item in self.db.execute(
                            'SELECT item_id,status,message FROM items WHERE source=? AND epoch=? AND run_id=?', key
                        )
                    ]
                }
                identifier = str(uuid.uuid4())
                body = format_report([run], items, [], category, labels)
                if reserve:
                    now = utc()
                    self.db.execute("INSERT INTO reports VALUES(?,'job-failure',?,?)", (identifier, now, body))
                    self.db.execute('INSERT INTO report_runs VALUES(?,?,?,?)', (identifier, *key))
                    self.db.executemany(
                        'INSERT INTO deliveries VALUES(?,?,?,0,0,?)',
                        [(identifier, channel, 'pending', now) for channel in dict.fromkeys(channels)],
                    )
                pending.append({'id': identifier, 'body': body})
            return pending

    @staticmethod
    def _open_reports(channels=None, *, adopt=True, unassigned=False, route=None):
        """Build the open-report condition for the active channels; without a list, every stored channel counts."""
        if route:
            # Unknown reports only retry their stored recipients. They never move to another channel.
            own, own_params = Store._open_reports(channels, adopt=adopt, unassigned=unassigned)
            stored, stored_params = Store._open_reports(channels, adopt=False)
            condition = f'({REPORT_ROUTE}=? AND {own} OR {REPORT_ROUTE} IS NULL AND {stored})'
            return condition, (route, *own_params, *stored_params)
        done = 'NOT EXISTS(SELECT 1 FROM report_completions c WHERE c.report_id=p.id)'
        rows = 'EXISTS(SELECT 1 FROM deliveries d WHERE d.report_id=p.id'
        if not channels:
            condition = rows + " AND d.status!='sent')"
            if unassigned:
                condition = f'({condition} OR NOT {rows}))'
            return f'{done} AND {condition}', ()
        channels = tuple(dict.fromkeys(channels))
        marks = ','.join('?' for _ in channels)
        condition = f"{rows} AND d.status!='sent' AND d.channel IN ({marks}))"
        if not adopt:
            return f'{done} AND {condition}', channels
        # A report nobody has received moves to an active channel, unless an inactive one is still sending it.
        condition = (
            f"({condition} OR (NOT {rows} AND d.status='sent') AND NOT {rows} AND d.channel NOT IN ({marks}) "
            "AND d.status='sending' AND d.lease_until>=?)))"
        )
        return f'{done} AND {condition}', (*channels, *channels, utc())

    def _reserve_channels(self, identifier, channels):
        """Assign active channels to unassigned or undelivered reports; otherwise keep the original recipients."""
        rows = self.db.execute('SELECT channel,status FROM deliveries WHERE report_id=?', (identifier,)).fetchall()
        if not any(row['status'] == 'sent' or row['channel'] in (channels or ()) for row in rows):
            self.add_deliveries(identifier, channels or ())

    def pending_report(self, category, channels=None, route=None):
        clause, params = self._open_reports(channels, unassigned=True, route=route if category == 'general' else None)
        return self.db.execute(
            # The clause contains fixed SQL and parameter placeholders only.
            'SELECT p.id,p.body FROM reports p WHERE p.category=? AND '  # noqa: S608
            + clause
            + self._visible_report()
            + ' ORDER BY p.created LIMIT 1',
            (category, *params),
        ).fetchone()

    def _summary_runs(self, rows, rolling_jobs, separate_failures):
        """Use current completed results for the jobs touched by this collection batch."""
        from job_report import outcome

        selected = []
        groups = {}
        for row in rows:
            if row['service_observation'] or (row['status'] == 'failed' and row['exit_code'] == 143):
                selected.append(row)
            else:
                groups[row['source'], row['job'], row['category']] = row
        for key in groups:
            rolling = key[2] == 'general' and key[1] in rolling_jobs
            history = [
                dict(result)
                for result in self.db.execute(
                    """
                    SELECT r.* FROM runs r WHERE (source,job,category)=(?,?,?)
                        AND finished IS NOT NULL AND status!='running' AND (?=0 OR status!='skipped')
                        AND NOT retirement_hidden(r.source,r.job,r.started)
                        AND (?=0 OR status!='failed')
                        AND NOT EXISTS(SELECT 1 FROM run_observations o WHERE o.source=r.source
                            AND o.epoch=r.epoch AND o.run_id=r.run_id AND o.kind='systemd')
                    ORDER BY finished DESC,started DESC,run_id DESC LIMIT ?
                    """,
                    (*key, rolling, key[2] == 'general' and key[1] in separate_failures, 5 if rolling else 1),
                )
            ]
            if len(history) == 5:
                outcomes = [outcome(run['status'], self._report_items(run)) for run in history]
                if outcomes.count('success') >= 3:
                    selected.append(history[outcomes.index('success')])
                else:
                    status = 'failed' if 'failed' in outcomes else 'warning'
                    selected.append(history[outcomes.index(status)])
            else:
                selected.append(history[0] if history else groups[key])
        return list({(row['source'], row['epoch'], row['run_id']): row for row in selected}.values())

    def _report_items(self, row):
        return [
            dict(item)
            for item in self.db.execute(
                'SELECT item_id,status,message FROM items WHERE source=? AND epoch=? AND run_id=?',
                (row['source'], row['epoch'], row['run_id']),
            )
        ]

    def _report_parents(self, rows):
        names = {(row['source'], row['epoch'], row['run_id']): row['job'] for row in rows}
        result = {}
        for row in rows:
            if row['category'] != 'ansible':
                continue
            key = row['source'], row['epoch'], row['run_id']
            link = self.db.execute('SELECT parent FROM run_parents WHERE (source,epoch,child)=(?,?,?)', key).fetchone()
            if link and (parent := names.get((*key[:2], link['parent']))):
                result[key] = parent
        return result

    def _shutdown_notices(self, rows, items, lifecycle_jobs):
        explicit_events = lifecycle_jobs is not None
        if lifecycle_jobs is None:
            lifecycle_jobs = {'shutdown': 'system-shutdown', 'boot': 'system-startup'}
        if not isinstance(lifecycle_jobs, dict) or set(lifecycle_jobs) != {'shutdown', 'boot'}:
            raise ValueError('Lifecycle jobs require shutdown and boot job names')
        shutdown_job, boot_job = (lifecycle_jobs[key] for key in ('shutdown', 'boot'))
        if (
            not all(
                isinstance(job, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', job)
                for job in (shutdown_job, boot_job)
            )
            or shutdown_job == boot_job
        ):
            raise ValueError('Invalid lifecycle job names')

        notices = {}
        for row in rows:
            key = row['source'], row['epoch'], row['run_id']
            if (
                not row.get('service_observation')
                or row['status'] != 'failed'
                or row['summary'] != Systemd.INACTIVE
                or row['finished'] is None
                or items.get(key)
            ):
                continue
            source_epoch = key[:2]
            latest = self.db.execute(
                'SELECT r.* FROM runs r JOIN run_observations o USING(source,epoch,run_id) '
                "WHERE (r.source,r.epoch,r.job)=(?,?,?) AND o.kind='systemd' AND r.finished IS NOT NULL "
                'ORDER BY r.finished DESC,r.rowid DESC LIMIT 1',
                (*source_epoch, row['job']),
            ).fetchone()
            if (
                not latest
                or latest['status'] != 'success'
                or latest['summary'] != Systemd.ACTIVE
                or latest['finished'] <= row['finished']
                or latest['exit_code'] != 0
                or self._report_items(latest)
            ):
                continue
            # Oneshot snapshots are deliberately not event boundaries: their times are polling times.
            events_only = (
                ' AND NOT EXISTS(SELECT 1 FROM run_observations o WHERE '
                '(o.source,o.epoch,o.run_id)=(runs.source,runs.epoch,runs.run_id))'
            )
            bounds = []
            for earlier in (True, False):
                operator, order = ('<', 'DESC') if earlier else ('>', 'ASC')
                bounds.append(
                    self.db.execute(
                        'SELECT * FROM runs WHERE (source,epoch)=(?,?) AND category=? AND job IN (?,?) '  # noqa: S608
                        f'AND finished {operator} ?'
                        + events_only
                        + f' ORDER BY finished {order},rowid {order} LIMIT 1',
                        (*source_epoch, 'general', shutdown_job, boot_job, row['finished']),
                    ).fetchone()
                )
            shutdown, boot = bounds
            if (
                explicit_events
                and shutdown
                and boot
                and shutdown['job'] == shutdown_job
                and boot['job'] == boot_job
                and latest['finished'] > boot['finished']
                and all(
                    event['status'] == 'success'
                    and event['exit_code'] == 0
                    and not any(item['status'] != 'success' for item in self._report_items(event))
                    for event in (shutdown, boot)
                )
                and not self.db.execute(
                    'SELECT 1 FROM runs WHERE (source,epoch)=(?,?) AND category=? AND job IN (?,?) '  # noqa: S608
                    'AND finished>? AND finished<=?' + events_only + ' LIMIT 1',
                    (*source_epoch, 'general', shutdown_job, boot_job, boot['finished'], latest['finished']),
                ).fetchone()
            ):
                notices[key] = shutdown['finished'], boot['finished'], latest['finished']
            elif (
                self.db.execute(
                    'SELECT COUNT(DISTINCT r.job) FROM runs r JOIN run_observations o USING(source,epoch,run_id) '
                    "WHERE (r.source,r.epoch,r.finished)=(?,?,?) AND o.kind='systemd' AND r.job IN (?,?) "
                    "AND r.status='success' AND r.exit_code=0",
                    (*source_epoch, row['finished'], shutdown_job, boot_job),
                ).fetchone()[0]
                == 2
            ):
                # Both oneshots were visible in this snapshot, not necessarily run during it.
                notices[key] = None, None, latest['finished']
        return notices

    def report(
        self,
        category='general',
        run_id=None,
        reserve=True,
        labels=None,
        channels=None,
        separate_failures=(),
        liveness_jobs=None,
        include_pending=True,
        rolling_jobs=(),
        route=None,
        collection_excluded_hosts=(),
        lifecycle_jobs=None,
    ):
        from job_report import format_report, legacy_health, clean_legacy_body, format_liveness, title

        if channels is not None and (
            not isinstance(channels, (list, tuple)) or any(channel not in CHANNELS for channel in channels)
        ):
            raise ValueError('Invalid report channels')

        def prepare_channels(identifier):
            if reserve:
                self._reserve_channels(identifier, channels)

        def remember_route(identifier):
            if route:
                self.db.execute('INSERT INTO report_routes VALUES(?,?)', (identifier, route))

        cats = ('general', 'ansible') if category == 'general' else (category,)
        with self.transaction():
            pending = self.pending_report(category, channels, route) if include_pending else None
            if pending:
                report = dict(pending)
                if category == 'general' and liveness_jobs and not run_id:
                    prepare_channels(report['id'])
                    return report
                if report['body'].startswith(title(category) + '\n\n'):
                    prepare_channels(report['id'])
                    return report
                # Keep the text stable during and after a partial Telegram delivery.
                if (
                    self.db.execute(
                        "SELECT 1 FROM notification_parts WHERE report_id=? LIMIT 1", (report['id'],)
                    ).fetchone()
                    or self.db.execute(
                        "SELECT 1 FROM deliveries WHERE report_id=? AND channel='telegram' "
                        "AND status='sending' AND lease_until>?",
                        (report['id'], utc()),
                    ).fetchone()
                ):
                    prepare_channels(report['id'])
                    return report
                rows = [
                    dict(r)
                    for r in self.db.execute(
                        (
                            'SELECT r.* FROM runs r JOIN report_runs p ON p.source=r.source AND p.epoch=r.epoch AND '
                            'p.run_id=r.run_id WHERE p.report_id=? ORDER BY r.started'
                        ),
                        (report['id'],),
                    )
                ]
                health = [
                    dict(r)
                    for r in self.db.execute(
                        'SELECT source,status,message FROM report_health WHERE report_id=?', (report['id'],)
                    )
                ]
                if report['body'].startswith('📋') or report['body'].startswith('📦'):
                    health = health or legacy_health(report['body'])
                if rows or health:
                    items = {}
                    for row in rows:
                        key = (row['source'], row['epoch'], row['run_id'])
                        items[key] = [
                            dict(r)
                            for r in self.db.execute(
                                'SELECT item_id,status,message FROM items WHERE source=? AND epoch=? AND run_id=?', key
                            )
                        ]
                    report['body'] = format_report(rows, items, health, category, labels)
                else:
                    report['body'] = clean_legacy_body(report['body'])
                if reserve:
                    self.db.execute('UPDATE reports SET body=? WHERE id=?', (report['body'], report['id']))
                prepare_channels(report['id'])
                return report
            if category == 'general' and liveness_jobs and not run_id:
                if not isinstance(liveness_jobs, dict) or len(liveness_jobs) > 100:
                    raise ValueError('Invalid liveness jobs')
                latest = {}
                for source, jobs in liveness_jobs.items():
                    self._failure_job_names([source])
                    if source in self.retired_hosts and self.retired_hosts[source] is None:
                        continue
                    for job in self._failure_job_names(jobs):
                        latest[source, job] = self.db.execute(
                            "SELECT status,finished FROM runs WHERE source=? AND job=? AND category='general' "
                            "AND finished IS NOT NULL AND status IN ('success','failed','warning') "
                            'AND NOT retirement_hidden(source,job,started) '
                            'ORDER BY finished DESC,started DESC,run_id DESC LIMIT 1',
                            (source, job),
                        ).fetchone()
                if not latest:
                    return None
                now = utc()
                day = datetime.fromtimestamp(now).date().isoformat()
                previous_day = self.db.execute("SELECT value FROM meta WHERE key='last_liveness_report_day'").fetchone()
                if reserve and previous_day and previous_day[0] == day:
                    return None
                identifier = str(uuid.uuid4())
                body = format_liveness(latest, now, labels)
                if reserve:
                    self.db.execute('INSERT INTO reports VALUES(?,?,?,?)', (identifier, category, now, body))
                    remember_route(identifier)
                    self.db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', ('last_liveness_report_day', day))
                    prepare_channels(identifier)
                return {'id': identifier, 'body': body}
            params = list(cats)
            where = 'r.category IN (' + ','.join('?' * len(cats)) + ') AND r.status!=?'
            where += ' AND NOT retirement_hidden(r.source,r.job,r.started)'
            params.append('running')
            separate_failures = self._failure_job_names(separate_failures)
            if category == 'general' and separate_failures:
                placeholders = ','.join('?' for _ in separate_failures)
                where += f" AND NOT (r.category='general' AND r.status='failed' AND r.job IN ({placeholders}))"
                params.extend(separate_failures)
            # Service snapshots remain queryable, but healthy/optional inactive
            # units are not completed jobs. Use their recorded provenance, not
            # unit/job names (profiles may assign arbitrary observation names).
            where += """ AND NOT (
                r.status IN ('success','skipped')
                AND EXISTS(SELECT 1 FROM run_observations o WHERE o.source=r.source
                    AND o.epoch=r.epoch AND o.run_id=r.run_id AND o.kind='systemd')
                AND NOT EXISTS(SELECT 1 FROM items i WHERE i.source=r.source
                    AND i.epoch=r.epoch AND i.run_id=r.run_id AND i.status IN ('failed','warning'))
            )"""
            if run_id:
                where += ' AND r.run_id=?'
                params.append(run_id)
            rows = [
                dict(r)
                for r in self.db.execute(
                    # Query clauses are fixed and data values are bound separately.
                    "SELECT r.*, EXISTS(SELECT 1 FROM run_observations o WHERE o.source=r.source "  # noqa: S608
                    "AND o.epoch=r.epoch AND o.run_id=r.run_id AND o.kind='systemd') AS service_observation "
                    "FROM runs r WHERE "
                    + where
                    + (
                        ' AND NOT EXISTS(SELECT 1 FROM report_runs p WHERE p.source=r.source AND p.epoch=r.epoch AND '
                        'p.run_id=r.run_id) ORDER BY r.started LIMIT 2001'
                    ),
                    params,
                )
            ]
            excluded_hosts = set(collection_excluded_hosts)
            health = [
                dict(r)
                for r in self.db.execute(
                    (
                        "SELECT h.source,h.status FROM collection_health h LEFT JOIN meta m ON "
                        "m.key='health_category:'||h.source WHERE h.status!='ok' AND COALESCE(m.value,'general')=? "
                        "AND NOT retirement_hidden(h.source,'',h.updated) "
                        "ORDER BY h.source"
                    ),
                    (category,),
                )
                if r['source'].startswith('controller:') or r['source'].partition('/')[0] not in excluded_hosts
            ]
            if len(rows) > 2000:
                rows = rows[:2000]
                health.append({'source': 'controller:reports', 'status': 'backlog-remains'})
            fingerprint = json.dumps(health, sort_keys=True)
            health_key = 'health_report:' + category
            prior = self.db.execute('SELECT value FROM meta WHERE key=?', (health_key,)).fetchone()
            if not rows and not health:
                if reserve:
                    self.db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (health_key, fingerprint))
                return None
            if not rows and prior and prior[0] == fingerprint:
                return None
            if reserve:
                self.db.execute('INSERT OR REPLACE INTO meta VALUES(?,?)', (health_key, fingerprint))
            identifier = str(uuid.uuid4())
            display_rows = (
                rows if run_id else self._summary_runs(rows, self._failure_job_names(rolling_jobs), separate_failures)
            )
            items = {(row['source'], row['epoch'], row['run_id']): self._report_items(row) for row in display_rows}
            body = format_report(
                display_rows,
                items,
                health,
                category,
                labels,
                shutdown_notices=self._shutdown_notices(display_rows, items, lifecycle_jobs) if not run_id else {},
                parents=self._report_parents(display_rows) if not run_id else {},
            )
            if not reserve:
                return {'id': identifier, 'body': body}
            self.db.execute('INSERT INTO reports VALUES(?,?,?,?)', (identifier, category, utc(), body))
            remember_route(identifier)
            for row in rows:
                self.db.execute(
                    'INSERT INTO report_runs VALUES(?,?,?,?)', (identifier, row['source'], row['epoch'], row['run_id'])
                )
            for state in health:
                self.db.execute(
                    'INSERT INTO report_health VALUES(?,?,?,?)',
                    (identifier, state['source'], state['status'], state.get('message', '')),
                )
            prepare_channels(identifier)
            return {'id': identifier, 'body': body}

    def add_deliveries(self, identifier, channels):
        self.db.executemany(
            'INSERT OR IGNORE INTO deliveries VALUES(?,?,?,0,0,?)',
            [(identifier, channel, 'pending', utc()) for channel in dict.fromkeys(channels)],
        )

    def queue_notification(self, route, payload, channels, *, identifier=None):
        identifier = 'shell:' + str(uuid.UUID(identifier)) if identifier is not None else str(uuid.uuid4())
        with self.transaction():
            added = self.db.execute(
                'INSERT OR IGNORE INTO reports VALUES(?,?,?,?)', (identifier, route, utc(), payload['body'])
            )
            if not added.rowcount:
                return identifier
            metadata = {k: v for k, v in payload.items() if k != 'body'}
            self.db.execute('INSERT INTO notification_messages VALUES(?,?)', (identifier, json.dumps(metadata)))
            self.add_deliveries(identifier, channels)
        return identifier

    def pending_notifications(self, route, prioritize=None, channels=None, *, adopt=True):
        clause, params = self._open_reports(channels, adopt=adopt)
        with self.transaction():
            rows = self.db.execute(
                # The clause contains fixed SQL and parameter placeholders only.
                'SELECT p.id,p.body,n.payload FROM reports p JOIN notification_messages n '  # noqa: S608
                'ON n.report_id=p.id WHERE p.category=? AND ' + clause + ' ORDER BY (p.id=?) DESC,p.created LIMIT 100',
                (route, *params, prioritize),
            ).fetchall()
            if channels and adopt:
                for row in rows:
                    self._reserve_channels(row['id'], channels)
        return [{'id': row['id'], 'body': row['body'], **json.loads(row['payload'])} for row in rows]

    def pending_channels(self, identifier):
        return [
            row[0]
            for row in self.db.execute(
                "SELECT channel FROM deliveries WHERE report_id=? AND status!='sent' ORDER BY channel", (identifier,)
            )
        ]

    def claim(self, report, channel):
        """Return the number of the reserved attempt, or 0 while the delivery is unavailable."""
        with self.transaction():
            self.db.execute('INSERT OR IGNORE INTO deliveries VALUES(?,?,?,0,0,?)', (report, channel, 'pending', utc()))
            result = self.db.execute(
                (
                    "UPDATE deliveries SET status='sending',attempts=attempts+1,lease_until=?,updated=? WHERE "
                    "report_id=? AND channel=? AND status!='sent' AND lease_until<? AND NOT EXISTS("
                    "SELECT 1 FROM report_completions c WHERE c.report_id=deliveries.report_id)"
                ),
                (utc() + LEASE_SECONDS, utc(), report, channel, utc()),
            )
            if not result.rowcount:
                return 0
            return self.db.execute(
                'SELECT attempts FROM deliveries WHERE report_id=? AND channel=?', (report, channel)
            ).fetchone()[0]

    def renew(self, report, channel, attempt):
        """Extend the lease only while this attempt still owns the delivery."""
        with self.transaction():
            return (
                self.db.execute(
                    'UPDATE deliveries SET lease_until=?,updated=? WHERE report_id=? AND channel=? '
                    "AND status='sending' AND attempts=?",
                    (utc() + LEASE_SECONDS, utc(), report, channel, attempt),
                ).rowcount
                == 1
            )

    def delivered(self, report, channel, ok, attempt=None, accepted=None):
        """Record the outcome and run accepted() atomically, unless a newer attempt owns the delivery."""
        with self.transaction():
            changed = self.db.execute(
                'UPDATE deliveries SET status=?,lease_until=0,updated=? WHERE report_id=? AND channel=? '
                "AND (? IS NULL OR (status='sending' AND attempts=?))",
                ('sent' if ok else 'pending', utc(), report, channel, attempt, attempt),
            ).rowcount
            if changed and accepted:
                accepted()
            return changed

    def complete_reports(self, category, channels, route=None):
        """Close reports confirmed at least once with no active or in-flight delivery; keep delivery states."""
        route = route if category == 'general' else None
        own = f'{REPORT_ROUTE}=?' if route else '? IS NULL'
        channels = tuple(dict.fromkeys(channels))
        if not channels or any(channel not in CHANNELS for channel in channels):
            raise ValueError('Active delivery channels are required')
        now = utc()
        marks = ','.join('?' for _ in channels)
        with self.transaction():
            return self.db.execute(
                f"""
                INSERT OR IGNORE INTO report_completions SELECT p.id,? FROM reports p WHERE p.category=?
                    AND {own} {self._visible_report()}
                    AND EXISTS (SELECT 1 FROM deliveries d WHERE d.report_id=p.id AND d.status='sent')
                    AND NOT EXISTS (
                        SELECT 1 FROM deliveries d WHERE d.report_id=p.id AND d.status!='sent'
                        AND (d.channel IN ({marks}) OR (d.status='sending' AND d.lease_until>=?))
                    )
                """,  # noqa: S608 - Only parameter placeholders are interpolated.
                (now, category, route, *channels, now),
            ).rowcount

    def prune_report_queue(self):
        """Retire finished results while keeping five compact results and the last healthy one per job."""
        cutoff = utc() - 21 * 86400
        with self.transaction():
            rows = self.db.execute(
                f"""
                SELECT r.source,r.epoch,r.run_id,
                    (r.status IN ('success','skipped') AND NOT EXISTS (
                        SELECT 1 FROM items i WHERE (i.source,i.epoch,i.run_id)=(r.source,r.epoch,r.run_id)
                        AND i.status IN ('failed','warning')
                    )) AS healthy,
                    EXISTS (
                        SELECT 1 FROM runs newer WHERE newer.source=r.source AND newer.job=r.job
                        AND newer.category=r.category AND newer.finished IS NOT NULL
                        AND (newer.status='skipped')=(r.status='skipped')
                        AND (newer.finished,newer.started,newer.run_id)>(r.finished,r.started,r.run_id)
                        LIMIT 1 OFFSET 4
                    ) AND EXISTS (
                        SELECT 1 FROM runs newer WHERE newer.source=r.source AND newer.job=r.job
                        AND newer.category=r.category AND newer.finished IS NOT NULL
                        AND newer.status IN ('success','skipped')
                        AND (newer.status='skipped')=(r.status='skipped')
                        AND (newer.finished,newer.started,newer.run_id)>(r.finished,r.started,r.run_id)
                        AND NOT EXISTS (
                            SELECT 1 FROM items i
                            WHERE (i.source,i.epoch,i.run_id)=(newer.source,newer.epoch,newer.run_id)
                            AND i.status IN ('failed','warning')
                        )
                    ) AS superseded,
                    r.finished
                FROM runs r JOIN report_runs p USING (source,epoch,run_id)
                WHERE r.finished IS NOT NULL
                    AND NOT retirement_hidden(r.source,r.job,r.started)
                    AND (
                        EXISTS (SELECT 1 FROM cursors c WHERE c.source=r.source AND c.epoch=r.epoch)
                        OR (r.source=? AND r.epoch=? AND r.category='ansible')
                    )
                    AND p.report_id IN (SELECT p.id FROM reports p WHERE {REPORT_FINISHED})
                """,  # noqa: S608 - Only the fixed completion condition is interpolated.
                (self.host, self.epoch),
            ).fetchall()
            for row in rows:
                key = tuple(row[:3])
                if (row['healthy'] and row['superseded']) or (not row['healthy'] and row['finished'] < cutoff):
                    self.db.execute('DELETE FROM events WHERE (source,epoch,run_id)=(?,?,?)', key)
                    self.db.execute('DELETE FROM report_runs WHERE (source,epoch,run_id)=(?,?,?)', key)
                    self.db.execute('DELETE FROM runs WHERE (source,epoch,run_id)=(?,?,?)', key)
                elif row['healthy']:
                    self.db.execute('DELETE FROM events WHERE (source,epoch,run_id)=(?,?,?)', key)
                    self.db.execute('DELETE FROM items WHERE (source,epoch,run_id)=(?,?,?)', key)
                    self.db.execute("UPDATE runs SET summary='' WHERE (source,epoch,run_id)=(?,?,?)", key)
            self.db.execute(
                f"""
                DELETE FROM reports
                    WHERE category IN (
                        'general','vzdump','job-failure','update_notice','backup','shell-notification','notification-health'
                    )
                    AND id IN (SELECT p.id FROM reports p WHERE {REPORT_FINISHED} {self._visible_report()})
                    AND NOT EXISTS (SELECT 1 FROM report_runs p WHERE p.report_id=reports.id)
                """  # noqa: S608 - Only the fixed completion condition is interpolated.
            )
            self.db.execute(
                f"""
                UPDATE reports SET body=''
                    WHERE category IN ('general','vzdump','job-failure','update_notice','backup') AND body!=''
                    AND id IN (SELECT p.id FROM reports p WHERE {REPORT_FINISHED} {self._visible_report()})
                """  # noqa: S608 - Only the fixed completion condition is interpolated.
            )


class Systemd:
    """Explicit profile-based service observations; no unit/script-file discovery."""

    import subprocess

    ACTIVE = 'Systemd-Dienst zum Abfragezeitpunkt aktiv.'
    INACTIVE = 'Erwarteter dauerhaft aktiver Systemd-Dienst ist inaktiv.'
    UNIT = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.:@\\-]*\.service\Z')
    PROPERTIES = (
        'LoadState',
        'ActiveState',
        'SubState',
        'Type',
        'Result',
        'ExecMainCode',
        'ExecMainStatus',
        'ExecMainStartTimestampMonotonic',
        'ExecMainExitTimestampMonotonic',
    )

    @classmethod
    def normalize(cls, entries):
        if not isinstance(entries, list) or len(entries) > 128:
            raise ValueError('Expected at most 128 explicit systemd bindings')
        result = []
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) - {'unit', 'mode', 'name'}:
                raise ValueError('Invalid systemd binding fields')
            unit = entry.get('unit')
            if not isinstance(unit, str) or not cls.UNIT.fullmatch(unit) or '@.service' in unit:
                raise ValueError('Explicit system service instance required')
            mode = entry.get('mode')
            if mode not in ('active', 'oneshot', 'observe', 'unmonitored'):
                raise ValueError('Explicit systemd observation mode required')
            name = entry.get('name', 'systemd:' + unit[:-8].replace('@', ':').replace('\\', ':'))
            if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,160}', name):
                raise ValueError('Invalid observation job name')
            result.append({'unit': unit, 'mode': mode, 'name': name})
        if len({row['unit'] for row in result}) != len(result) or len({row['name'] for row in result}) != len(result):
            raise ValueError('Duplicate systemd binding')
        return [row for row in result if row['mode'] != 'unmonitored']

    @classmethod
    def resolve_profiles(cls, profiles, selected):
        if not isinstance(profiles, dict) or not isinstance(selected, list):
            raise ValueError('Systemd profiles require an object and explicit selection list')
        if any(not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', name) for name in profiles):
            raise ValueError('Invalid systemd profile name')
        if any(not isinstance(name, str) or name not in profiles for name in selected) or len(set(selected)) != len(
            selected
        ):
            raise ValueError('Unknown or duplicate selected systemd profile')
        entries = []
        for name in selected:
            profile = profiles[name]
            if isinstance(profile, dict):
                services = profile.get('services')
                if not isinstance(services, list):
                    raise ValueError('Explicit profile services required')
                profile = [
                    {key: row[key] for key in ('unit', 'mode', 'name') if key in row}
                    for row in services
                    if isinstance(row, dict)
                ]
                if len(profile) != len(services):
                    raise ValueError('Invalid profile service')
            entries.extend(cls.normalize(profile))
        return cls.normalize(entries)

    @classmethod
    def load(cls, path):
        path = Path(path)
        if path.is_symlink() or path.stat().st_mode & 0o077:
            raise ValueError('Private systemd binding file required')
        return cls.normalize(json.loads(path.read_text(encoding='utf8')))

    @classmethod
    def assess(cls, binding, properties):
        """Interpret only enumerated states and numeric fields; no raw text escapes."""
        mode = binding['mode']
        load_state = properties.get('LoadState')
        active = properties.get('ActiveState')
        result = properties.get('Result')
        if load_state != 'loaded':
            return 'failed', 'Systemd-Dienst fehlt oder konnte nicht geladen werden.'
        if active == 'failed' or result not in ('success', ''):
            reasons = {
                'timeout': 'Zeitlimit erreicht.',
                'start-limit-hit': 'Neustartlimit erreicht.',
                'watchdog': 'Watchdog hat einen Fehler erkannt.',
                'oom-kill': 'Prozess wegen Speichermangel beendet.',
                'exit-code': 'Dienstprozess mit Fehler beendet.',
                'signal': 'Dienstprozess durch Signal beendet.',
                'core-dump': 'Dienstprozess abgestuerzt.',
            }
            message = reasons.get(result, 'Systemd meldet einen Dienstfehler; lokales Dienstprotokoll pruefen.')
            code = properties.get('ExecMainStatus', '')
            if properties.get('ExecMainCode') == '1' and re.fullmatch(r'[0-9]{1,5}', code) and int(code):
                message += ' Prozess-Exitstatus: ' + str(int(code)) + '.'
            return 'failed', message
        if active in ('activating', 'deactivating', 'reloading', 'refreshing'):
            return 'warning', 'Systemd-Dienst befindet sich im Zustandswechsel.'
        if mode == 'oneshot':
            if properties.get('Type') != 'oneshot':
                return 'failed', 'Konfigurierte Oneshot-Zuordnung passt nicht zum Diensttyp.'

            def number(key):
                value = properties.get(key, '')
                return int(value) if re.fullmatch(r'[0-9]{1,20}', value) else None

            start = number('ExecMainStartTimestampMonotonic')
            end = number('ExecMainExitTimestampMonotonic')
            if start == 0 and active == 'inactive':
                return 'skipped', 'In diesem Boot noch kein Oneshot-Lauf beobachtet.'
            if (
                start is not None
                and start > 0
                and end is not None
                and end >= start
                and number('ExecMainCode') == 1
                and number('ExecMainStatus') == 0
                and result == 'success'
                and active in ('active', 'inactive')
            ):
                return 'success', 'Letzter von systemd gespeicherter Oneshot-Abschluss erfolgreich.'
            return 'warning', 'Kein eindeutiger erfolgreicher Oneshot-Abschluss vorhanden.'
        if active == 'active' and result == 'success':
            return 'success', cls.ACTIVE
        if active == 'inactive':
            if mode == 'observe':
                return 'skipped', 'Systemd-Dienst inaktiv; keine Dauerlaufpflicht konfiguriert.'
            return 'failed', cls.INACTIVE
        return 'warning', 'Systemd-Dienstzustand nicht eindeutig auswertbar.'

    @classmethod
    def observe(cls, entries):
        entries = cls.normalize(entries)
        rows = []
        env = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LANG': 'C', 'LC_ALL': 'C', 'SYSTEMD_PAGER': ''}
        for entry in entries:
            try:
                completed = cls.subprocess.run(
                    [
                        '/usr/bin/systemctl',
                        '--no-pager',
                        'show',
                        entry['unit'],
                        '--property=' + ','.join(cls.PROPERTIES),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    env=env,
                )
                if completed.returncode:
                    raise ValueError('Status query failed')
                properties = {
                    key: value
                    for line in completed.stdout.splitlines()
                    for key, sep, value in [line.partition('=')]
                    if sep and key in cls.PROPERTIES
                }
                status, summary = cls.assess(entry, properties)
            except (OSError, ValueError, cls.subprocess.TimeoutExpired):
                status, summary = 'failed', 'Systemd-Status konnte nicht abgefragt werden.'
            rows.append({**entry, 'status': status, 'summary': summary})
        return rows

    @classmethod
    def record(cls, store, entries, sample):
        """One atomic observation per job/sample, including repeated export pages."""
        sample = str(uuid.UUID(sample))
        rows = cls.observe(entries)
        now = utc()
        with store.transaction():
            for row in rows:
                run = str(uuid.uuid5(uuid.UUID(store.epoch), sample + ':' + row['name']))
                key = store._key(run)
                if store.db.execute('SELECT 1 FROM runs WHERE source=? AND epoch=? AND run_id=?', key).fetchone():
                    continue
                store.db.execute(
                    'INSERT INTO runs(source,epoch,run_id,job,category,status,started,activity,finished,'
                    'exit_code,summary,duration_seconds) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (
                        *key,
                        row['name'],
                        'general',
                        row['status'],
                        now,
                        now,
                        now,
                        1 if row['status'] == 'failed' else 0,
                        row['summary'],
                        0,
                    ),
                )
                store.db.execute('INSERT INTO run_observations VALUES(?,?,?,?)', (*key, 'systemd'))
                store._event(run, 'systemd-observation')
        store.prune(90)
        return rows
