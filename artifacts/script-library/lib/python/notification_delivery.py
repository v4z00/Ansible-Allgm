"""Run independent delivery workers and store notification health in the private job database."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
import hashlib
import uuid

from job_store import Store, utc


OUTAGE_SECONDS = 900
REMINDER_SECONDS = 6 * 3600
HEALTH_CATEGORY = 'notification-health'


def checkpoint(store, report_id, channel):
    def record(part, text, *, sent=False):
        digest = hashlib.sha256(text.encode()).hexdigest()
        if not sent:
            return (
                store.db.execute(
                    'SELECT 1 FROM notification_parts WHERE report_id=? AND channel=? AND part=? AND digest=?',
                    (report_id, channel, part, digest),
                ).fetchone()
                is not None
            )
        with store.transaction():
            store.db.execute(
                'INSERT OR REPLACE INTO notification_parts VALUES (?,?,?,?)',
                (report_id, channel, part, digest),
            )
            store.db.execute(
                "UPDATE deliveries SET lease_until=?,updated=? WHERE report_id=? AND channel=? AND status='sending'",
                (utc() + 300, utc(), report_id, channel),
            )
        return True

    return record


def observe(store, channel, ok, recipients, threshold, now):
    recipients = tuple(name for name in recipients if name != channel)
    with store.transaction():
        status = store.db.execute('SELECT * FROM notification_health WHERE channel=?', (channel,)).fetchone()
        if status and status['checked_at'] > now:
            return
        since = status['failed_since'] if status else now
        last = status['last_notice'] if status else None
        title = None
        if ok:
            store.db.execute('DELETE FROM notification_health WHERE channel=?', (channel,))
            if last is not None and recipients:
                title = f'{channel} wieder verfügbar / restored'
        else:
            prefix = f'{channel} gestört seit / unavailable since'
            if recipients and now - since >= threshold and (last is None or now - last >= REMINDER_SECONDS):
                queued = store.db.execute(
                    "SELECT 1 FROM reports WHERE category=? AND substr(body,1,?)=?",
                    (HEALTH_CATEGORY, len(prefix), prefix),
                ).fetchone()
                if not queued:
                    title = prefix
                    last = now
            store.db.execute('INSERT OR REPLACE INTO notification_health VALUES (?,?,?,?)', (channel, since, last, now))
        if title:
            identifier = str(uuid.uuid4())
            body = title + ' ' + datetime.fromtimestamp(since, UTC).isoformat(timespec='seconds')
            store.db.execute('INSERT INTO reports VALUES (?,?,?,?)', (identifier, HEALTH_CATEGORY, now, body))
            store.add_deliveries(identifier, recipients)


def _worker(path, channel, reports, cfg, root, sender, routes, *, observe_health=True):
    attempted, claimed, failed = False, False, False
    with closing(Store(path)) as store:
        for report in reports:
            attempted = True
            if not store.claim(report['id'], channel):
                continue
            claimed = True
            if channel == 'telegram':
                report = {**report, '_part_checkpoint': checkpoint(store, report['id'], channel)}
            ok = True
            try:
                sender(channel, report, cfg, root)
            except Exception:
                ok = False
                failed = True
            completed = utc()
            store.delivered(report['id'], channel, ok)
            if observe_health:
                recipients = routes.get(report.get('route'), ())
                observe(
                    store, channel, ok, recipients, cfg.get('notification_outage_seconds', OUTAGE_SECONDS), completed
                )
    return attempted, claimed, failed


def dispatch(store, deliveries, cfg, root, sender):
    """Serialize a channel's own messages only. Save each result as soon as its worker finishes."""
    routes = cfg.get('notification_routes', {})
    targets = {channel for selected in routes.values() for channel in selected}

    def run(items, *, health):
        by_channel = defaultdict(list)
        for channel, report in items:
            by_channel[channel].append(report)
        if not by_channel:
            return []
        with ThreadPoolExecutor(max_workers=len(by_channel)) as pool:
            futures = [
                pool.submit(_worker, store.path, channel, reports, cfg, root, sender, routes, observe_health=health)
                for channel, reports in by_channel.items()
            ]
            return [future.result() for future in futures]

    results = run(deliveries, health=True)
    alerts = store.db.execute(
        'SELECT p.id,p.body,d.channel FROM reports p JOIN deliveries d ON d.report_id=p.id '
        "WHERE p.category=? AND d.status!='sent' ORDER BY p.created,p.id,d.channel",
        (HEALTH_CATEGORY,),
    ).fetchall()
    results.extend(
        run(
            [(row['channel'], {'id': row['id'], 'body': row['body']}) for row in alerts if row['channel'] in targets],
            health=False,
        )
    )
    with store.transaction():
        store.db.execute(
            "DELETE FROM reports WHERE category=? AND NOT EXISTS "
            "(SELECT 1 FROM deliveries WHERE report_id=reports.id AND status!='sent')",
            (HEALTH_CATEGORY,),
        )
    if any(failed for _, _, failed in results):
        return 1
    return 0 if any(claimed for _, claimed, _ in results) or not any(a for a, _, _ in results) else 75
