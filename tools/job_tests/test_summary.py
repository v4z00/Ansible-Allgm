"""Summary presentation, autonomous execution and latest-state regressions."""

import importlib.util
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock
import urllib.parse

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / 'artifacts/script-library'
sys.path.insert(0, str(LIB / 'lib/python'))
from job_store import Store, Systemd  # noqa: E402 - Resolve checkout-local imports after setting up the module search path.
import job_notify  # noqa: E402


class Summary(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Store(self.root / 'jobs.db', 'docker01.example.invalid')
        self.addCleanup(self.store.close)

    def finish(self, job='dockerbackup', status='success', category='general', summary='Completed'):
        run = self.store.begin(job, category)
        self.store.update(run, status, summary, exit_code=1 if status == 'failed' else 0)
        return run

    def test_short_success_without_ids_counters_or_details(self):
        run = self.finish()
        report = self.store.report(reserve=False)
        self.assertEqual(report['body'], 'Job-Zusammenfassung\n\nDocker01 Backup ✅')
        self.assertNotIn(report['id'], report['body'])
        self.assertNotIn(run, report['body'])
        self.assertNotRegex(report['body'], r'✅\s+\d|Bericht:|success')

    def test_latest_backup_state_is_green_after_recovery(self):
        run = self.store.begin('dockerbackup')
        self.store.update(run, 'failed', 'Shell operation failed at line 20 (exit 124)', item='shell')
        self.store.update(run, 'failed', exit_code=124)
        self.finish()
        body = self.store.report(reserve=False)['body']
        self.assertEqual(body.count('Docker01 Backup'), 1)
        self.assertIn('Docker01 Backup ✅', body)
        self.assertNotIn('Zeitlimit', body)
        self.assertEqual(self.store.details(run)[0]['status'], 'failed')

    def test_latest_update_failure_is_not_smoothed(self):
        for _ in range(4):
            self.finish('ansible:update.yml', category='ansible')
        self.finish('ansible:update.yml', 'failed', 'ansible', 'Update fehlgeschlagen')
        report = self.store.report(reserve=False, rolling_jobs=['ansible:update.yml'])
        self.assertIn('Docker01 Ansible Update ❌\n  Update fehlgeschlagen', report['body'])

    def test_frequent_job_uses_majority_including_consecutive_failures(self):
        for status in ('success', 'success', 'success', 'failed', 'failed', 'skipped'):
            self.finish('audit', status)
        rolling = {'rolling_jobs': ['audit'], 'include_pending': False}
        first = self.store.report(channels=['mail', 'ntfy'], **rolling)
        self.assertIn('Docker01 Audit ✅', first['body'])
        self.store.delivered(first['id'], 'mail', True)
        self.finish('audit', 'failed', summary='Audit failed')
        self.assertEqual(self.store.report(rolling_jobs=['audit']), first)
        second = self.store.report(reserve=False, **rolling)
        self.assertIn('Docker01 Audit ❌\n  Audit failed', second['body'])

    def test_newest_backup_state_wins_even_outside_queue_batch(self):
        self.finish('backup', 'failed')
        for _ in range(2000):
            self.finish('other-check')
        self.finish('backup')
        report = self.store.report(reserve=False)
        self.assertIn('Docker01 Backup ✅', report['body'])
        self.assertIn('Weitere gespeicherte Ergebnisse', report['body'])

    def test_selected_failures_are_independent_of_daily_success_and_each_other(self):
        names = ['ptr-dns-sync']
        runs = [
            self.finish('ptr-dns-sync', 'failed', summary=detail)
            for detail in ('Anfrage fehlgeschlagen', 'Zone nicht lesbar')
        ]
        self.finish('ptr-dns-sync')
        self.finish('other-backup', 'failed', summary='Unchanged report policy')
        preview = self.store.failure_reports(names, reserve=False)
        self.assertEqual(len(preview), 2)
        self.assertTrue(all('Job fehlgeschlagen\n\nDocker01 Ptr dns sync ❌' in row['body'] for row in preview))
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM reports').fetchone()[0], 0)
        daily = self.store.report(reserve=False, separate_failures=names)['body']
        self.assertIn('Docker01 Ptr dns sync ✅', daily)
        self.assertIn('Unchanged report policy', daily)
        self.assertNotIn('Zone nicht lesbar', daily)
        reports = self.store.failure_reports(names, channels=['mail', 'telegram'])
        self.assertEqual(len(reports), 2)
        self.assertEqual({row[0] for row in self.store.db.execute('SELECT run_id FROM report_runs')}, set(runs))
        for report in reports:
            self.assertTrue(self.store.claim(report['id'], 'telegram'))
            self.store.delivered(report['id'], 'telegram', True)
        second = self.store.failure_reports(names, channels=['mail', 'telegram'])
        self.assertEqual({r['id'] for r in second}, {r['id'] for r in reports})
        for report in second:
            self.assertFalse(self.store.claim(report['id'], 'telegram'))
            self.assertTrue(self.store.claim(report['id'], 'mail'))
            self.store.delivered(report['id'], 'mail', True)
        self.assertEqual(self.store.failure_reports(names, channels=['mail', 'telegram']), [])

    def test_liveness_report_uses_only_latest_completed_status(self):
        source = self.store.host
        older = self.finish('ad-audit', 'failed', summary='Must stay in the detail view')
        self.finish('ad-audit')
        self.finish('ptr-sync')
        self.finish('ptr-sync', 'skipped')
        self.finish('current-failure', 'failed', summary='Details only in alert')
        self.finish('another-job')
        now = 1760000000
        for job, time in [('ad-audit', now - 86400), ('ptr-sync', now - 86401), ('current-failure', now - 30)]:
            self.store.db.execute('UPDATE runs SET finished=? WHERE job=? AND status!=?', (time, job, 'skipped'))
        self.store.db.execute('UPDATE runs SET finished=? WHERE run_id=?', (now - 86460, older))
        jobs = {source: ['ad-audit', 'ptr-sync', 'missing', 'current-failure']}
        with patch('job_store.utc', return_value=now):
            report = self.store.report(liveness_jobs=jobs, channels=['mail'])
            self.assertIn('Docker01 Ad audit ✅ Skript läuft', report['body'])
            self.assertIn('Docker01 Ptr sync ❌ Seit über 24 Stunden kein Lauf', report['body'])
            self.assertIn('Docker01 Missing ❌ Seit über 24 Stunden kein Lauf', report['body'])
            self.assertIn('Docker01 Current failure ❌ Letzter Lauf fehlgeschlagen', report['body'])
            self.assertNotIn('Must stay', report['body'])
            self.assertNotIn('Details only', report['body'])
            self.assertNotIn('Another job', report['body'])
            self.assertEqual(self.store.report(liveness_jobs=jobs, channels=['mail']), report)
            self.store.delivered(report['id'], 'mail', True)
            self.assertIsNone(self.store.report(liveness_jobs=jobs, channels=['mail']))
        with patch('job_store.utc', return_value=now + 86400):
            self.assertIsNotNone(self.store.report(liveness_jobs=jobs, channels=['mail']))

    def test_direct_alerts_send_once_per_episode_and_keep_transient_failures(self):
        rules = {'ptr-dns-sync': ['failed'], 'bond-health-alert': ['warning', 'failed']}
        self.finish('ptr-dns-sync', 'failed')
        self.finish('ptr-dns-sync')
        self.finish('bond-health-alert')
        options = {'alert_jobs': rules, 'channels': ['telegram']}
        self.assertEqual(self.store.failure_reports([], **options), [])
        self.finish('ptr-dns-sync', 'failed')
        self.finish('ptr-dns-sync', 'failed')
        self.finish('ptr-dns-sync')
        self.finish('ptr-dns-sync', 'failed')
        self.finish('bond-health-alert', 'warning')
        self.finish('bond-health-alert', 'warning')
        self.finish('bond-health-alert', 'failed')
        preview = self.store.failure_reports([], reserve=False, **options)
        self.assertEqual(len(preview), 4)
        self.assertTrue(all(report['body'].startswith('Job-Alarm') for report in preview))
        reserved = self.store.failure_reports([], **options)
        self.assertEqual([r['body'] for r in reserved], [r['body'] for r in preview])
        for report in reserved:
            self.store.delivered(report['id'], 'telegram', True)
        self.finish('ptr-dns-sync', 'failed')
        self.finish('bond-health-alert', 'warning')
        self.assertEqual(self.store.failure_reports([], **options), [])

    def test_healthy_service_snapshots_do_not_create_reports_or_fill_the_backlog(self):
        rows = [
            (
                self.store.host,
                self.store.epoch,
                'observation-' + str(i),
                'custom-daemon',
                'general',
                'skipped' if i % 2 else 'success',
                i,
                i,
                i,
                0,
                'Observed',
            )
            for i in range(2001)
        ]
        self.store.db.executemany(
            'INSERT INTO runs(source,epoch,run_id,job,category,status,started,activity,finished,exit_code,'
            'summary) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            rows,
        )
        self.store.db.executemany(
            'INSERT INTO run_observations VALUES(?,?,?,?)', [(r[0], r[1], r[2], 'systemd') for r in rows]
        )
        self.assertIsNone(self.store.report())
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM runs').fetchone()[0], 2001)
        self.finish()
        body = self.store.report(reserve=False)['body']
        self.assertEqual(body, 'Job-Zusammenfassung\n\nDocker01 Backup ✅')

    def test_service_failures_and_warnings_survive_a_later_healthy_snapshot(self):
        for status in ('failed', 'warning', 'success'):
            run = self.finish('custom-daemon', status, summary='Dienst pruefen')
            with self.store.transaction():
                self.store.db.execute(
                    'INSERT INTO run_observations VALUES(?,?,?,?)', (*self.store._key(run), 'systemd')
                )
        body = self.store.report(reserve=False)['body']
        self.assertIn('Docker01 Custom daemon ❌', body)
        self.assertIn('Dienst pruefen', body)
        self.assertEqual(body.count('Docker01 Custom daemon'), 1)

    def test_service_looking_names_are_not_filtered_without_observation_provenance(self):
        self.finish('systemd:real-backup')
        self.assertIn('Docker01 Dienst real backup ✅', self.store.report(reserve=False)['body'])

    def test_failed_objects_below_status_success_objects_stay_in_database(self):
        run = self.store.begin('weekly', 'vzdump')
        self.store.update(run, 'success', 'complete', item='101')
        self.store.update(run, 'failed', 'Quelldatei fehlt', item='102')
        self.store.update(run, 'failed', exit_code=1)
        body = self.store.report('vzdump', reserve=False)['body']
        self.assertIn('Docker01 Vzdump ❌\n  ID 102: Quelldatei fehlt', body)
        self.assertNotIn('101', body)
        self.assertIsNone(self.store.report('general'))
        self.assertEqual(len(self.store.details(run)[0]['items']), 2)

    def test_health_is_not_a_fake_failed_backup_and_snapshot_survives_retry(self):
        self.store.health('docker02', 'unreachable')
        report = self.store.report()
        self.assertIn('Docker02 Abfrage ❌', report['body'])
        self.store.health('docker02', 'ok')
        retry = self.store.report(collection_excluded_hosts=['docker02'])
        self.assertEqual(retry, report)
        self.assertIn('Host nicht erreichbar', retry['body'])

    def test_collection_exclusion_preserves_health_and_actual_failed_runs(self):
        host = self.store.host
        self.store.health(host, 'unreachable')
        self.store.health(f'{host}/weekly', 'missing-expected-run', category='vzdump')
        self.store.health('docker01-sibling', 'unreachable')
        self.store.health('controller:collection', 'query-failed')
        health_before = [tuple(row) for row in self.store.db.execute('SELECT * FROM collection_health ORDER BY source')]
        run = self.finish(job='actual-backup', status='failed')

        options = {'reserve': False, 'collection_excluded_hosts': [host]}
        body = self.store.report(**options)['body']
        self.assertNotIn('Docker01 Abfrage', body)
        self.assertIn('Docker01-sibling Abfrage ❌', body)
        self.assertIn('Ergebnisabfrage ❌', body)
        self.assertIn('Docker01 Backup ❌', body)
        self.assertIsNone(self.store.report('vzdump', **options))
        self.assertIn('Docker01 Vzdump ❌', self.store.report('vzdump', reserve=False)['body'])
        self.assertIn('Docker01 Abfrage ❌', self.store.report(reserve=False)['body'])
        failures = self.store.failure_reports(['actual-backup'], reserve=False)
        self.assertIn('Docker01 Backup ❌', failures[0]['body'])
        self.assertEqual(self.store.details(run)[0]['status'], 'failed')
        self.assertEqual(
            [tuple(row) for row in self.store.db.execute('SELECT * FROM collection_health ORDER BY source')],
            health_before,
        )

    def test_shutdown_notice_requires_same_host_boot_and_positive_systemd_observation(self):
        source = self.store.host
        jobs = {'shutdown': 'site-shutdown', 'boot': 'site-boot'}
        options = {'reserve': False, 'lifecycle_jobs': jobs}
        origin = 1766476800

        def mark(offset, job):
            with patch('job_store.utc', return_value=origin + offset):
                self.finish(job)

        def observe(store, offset, service, status, summary):
            row = {'name': f'systemd:{service}', 'status': status, 'summary': summary}
            with (
                patch('job_store.utc', return_value=origin + offset),
                patch.object(Systemd, 'observe', return_value=[row]),
            ):
                Systemd.record(store, [], '00000000-0000-4000-8000-' + f'{offset:012d}')

        observe(self.store, 5, 'early', 'failed', Systemd.INACTIVE)
        mark(10, jobs['shutdown'])
        observe(self.store, 34, 'bond-monitor', 'failed', Systemd.INACTIVE)
        observe(self.store, 213, 'bond-monitor', 'failed', Systemd.INACTIVE)
        observe(self.store, 240, 'broken', 'failed', 'Watchdog hat einen Fehler erkannt.')
        observe(self.store, 241, 'never-back', 'failed', Systemd.INACTIVE)
        other = Store(self.root / 'other.sqlite3', 'other-host')
        try:
            observe(other, 242, 'bond-monitor', 'failed', Systemd.INACTIVE)
            self.store.ingest('other-host', other.export())
        finally:
            other.close()
        mark(1692, jobs['boot'])
        before = self.store.report(**options)['body']
        self.assertIn('Docker01 Dienst bond monitor ❌', before)
        observe(self.store, 1695, 'bond-monitor', 'success', Systemd.ACTIVE)
        observe(self.store, 1696, 'early', 'success', Systemd.ACTIVE)
        observe(self.store, 1697, 'broken', 'success', Systemd.ACTIVE)
        observe(self.store, 1698, 'later', 'failed', Systemd.INACTIVE)
        after = self.store.report(**options)['body']
        self.assertIn('Docker01 Dienst bond monitor ℹ️', after)
        self.assertEqual(after.count('Nach Systemstart'), 1)
        for line in (
            'Other-host Dienst bond monitor ❌',
            'Docker01 Dienst early ❌',
            'Docker01 Dienst broken ❌',
            'Docker01 Dienst never back ❌',
            'Docker01 Dienst later ❌',
        ):
            self.assertIn(line, after)
        self.assertIn('Watchdog hat einen Fehler erkannt.', after)
        self.assertNotIn('Notstrom', after)
        failed = [run for run in self.store.runs() if run['source'] == source and run['status'] == 'failed']
        self.assertEqual(len(failed), 6)
        observe(self.store, 1730, 'bond-monitor', 'failed', Systemd.INACTIVE)
        self.assertIn('Docker01 Dienst bond monitor ❌', self.store.report(**options)['body'])

    def test_backup_labels_interruption_and_explicit_parent_link(self):
        parent = self.store.begin('controller.linux-backup')
        child = self.store.begin('ansible:backup_all.yml', 'ansible', parent_run=parent)
        self.store.update(child, 'failed', 'Sicherungsziel nicht erreichbar.', 'test-host')
        self.store.update(child, 'failed', exit_code=1)
        self.store.update(parent, 'failed', exit_code=143)
        self.finish('controller.linux-backup')
        self.finish('controller.controller-backup')
        self.finish('controller.openwrt-backup')
        unlinked = self.store.begin('ansible:other-backup.yml', 'ansible', parent_run=parent)
        self.store.update(unlinked, 'failed', exit_code=1)
        body = self.store.report(reserve=False)['body']
        self.assertIn('Docker01 Controller-Backup ✅', body)
        self.assertIn('Docker01 OpenWrt-Backup ✅', body)
        self.assertIn('Docker01 Linux-Host-Backup ❌', body)
        self.assertIn('test-host: Sicherungsziel nicht erreichbar.', body)
        self.assertIn('Docker01 Ansible Other backup ❌', body)
        self.assertNotIn('Ansible Backup all', body)
        self.assertRegex(body, r'Unterbrochen am \d{4}-\d\d-\d\d \d\d:\d\d:\d\d [+-]\d{4}: Exitcode 143')
        self.assertIn('SIGTERM', body)
        self.assertIn('Sicherung und Ursache noch prüfen.', body)
        self.assertNotIn('Strom', body)
        labels = {'jobs': {'docker01.example.invalid/controller.linux-backup': 'Privater Name'}}
        self.assertIn('Docker01 Privater Name ❌', self.store.report(reserve=False, labels=labels)['body'])
        self.assertEqual(self.store.details(child)[0]['status'], 'failed')

    def test_simultaneous_oneshot_snapshots_do_not_establish_shutdown_or_boot_times(self):
        def capture(hour, minute, second, rows):
            now = datetime(2026, 12, 23, hour, minute, second).timestamp()
            observations = [{'name': name, 'status': status, 'summary': summary} for name, status, summary in rows]
            with patch('job_store.utc', return_value=now), patch.object(Systemd, 'observe', return_value=observations):
                Systemd.record(self.store, [], f'00000000-0000-4000-8000-{int(now):012d}')

        snapshots = [
            ('system-shutdown', 'success', 'Letzter von systemd gespeicherter Oneshot-Abschluss erfolgreich.'),
            ('system-startup', 'success', 'Letzter von systemd gespeicherter Oneshot-Abschluss erfolgreich.'),
            ('systemd:bond-monitor', 'failed', Systemd.INACTIVE),
        ]
        capture(7, 17, 5, snapshots)
        capture(7, 20, 4, snapshots)
        before = self.store.report(reserve=False)['body']
        self.assertIn('Docker01 Dienst bond monitor ❌', before)
        capture(7, 57, 6, [('systemd:bond-monitor', 'success', Systemd.ACTIVE)])
        after = self.store.report(reserve=False)['body']
        self.assertIn('Docker01 Dienst bond monitor ⚠️', after)
        self.assertIn('Historische Inaktivität', after)
        self.assertIn('07:57:06', after)
        self.assertIn('Abschaltzeit und Ursache nicht belegt.', after)
        for unsupported in ('07:17:05', '07:20:04', '07:44:43', 'Nach Systemstart', 'Notstrom'):
            self.assertNotIn(unsupported, after)
        states = [run['status'] for run in self.store.runs(job='systemd:bond-monitor')]
        self.assertEqual(states, ['success', 'failed', 'failed'])

    def test_old_queued_report_is_reformatted_without_losing_acknowledgements(self):
        self.finish()
        report = self.store.report()
        self.assertTrue(self.store.claim(report['id'], 'mail'))
        self.store.delivered(report['id'], 'mail', True)
        self.assertTrue(self.store.claim(report['id'], 'telegram'))
        self.store.delivered(report['id'], 'telegram', False)
        legacy = (
            '📋 Job-Zusammenfassung\nBericht: '
            + report['id']
            + '\n✅ 1 | ❌ 0 | ⚠️ 0 | ⏭️ 0\n✅ docker01.example.invalid / dockerbackup: success'
        )
        self.store.db.execute('UPDATE reports SET body=? WHERE id=?', (legacy, report['id']))
        retry = self.store.report()
        self.assertEqual(retry['id'], report['id'])
        self.assertEqual(retry['body'], 'Job-Zusammenfassung\n\nDocker01 Backup ✅')
        self.assertFalse(self.store.claim(report['id'], 'mail'))
        self.assertTrue(self.store.claim(report['id'], 'telegram'))

    def test_labels_and_own_ansible_errors(self):
        run = self.store.begin('ansible:maintenance.yml', 'ansible')
        self.store.update(run, 'failed', 'Unreachable', item='example-node')
        self.store.update(run, 'failed', exit_code=1)
        body = self.store.report(
            reserve=False,
            labels={
                'hosts': {'docker01.example.invalid': 'Controller'},
                'jobs': {'ansible:maintenance.yml': 'Wartung'},
            },
        )['body']
        self.assertIn('Controller Wartung ❌\n  example-node: Host nicht erreichbar.', body)

    def test_channels_keep_the_same_clean_body_mail_ascii_telegram_utf8(self):
        run = self.store.begin('backup')
        self.store.update(run, 'warning', 'Prüfung: Größe geändert', item='object')
        self.store.update(run, 'warning', exit_code=0)
        report = self.store.report(reserve=False)
        with (
            patch.object(job_notify.shutil, 'which', return_value='/fixture/mail'),
            patch.object(job_notify.subprocess, 'run') as send,
        ):
            job_notify.deliver('mail', report, {'EMAIL': 'admin@example.invalid'}, LIB)
            arguments = send.call_args.args[0]
            self.assertNotIn(report['id'], ' '.join(arguments))
            self.assertTrue(send.call_args.kwargs['input'].isascii())
            self.assertIn(b'Pruefung: Groesse geaendert', send.call_args.kwargs['input'])
        response = MagicMock()
        response.__enter__.return_value.read.return_value = b'{"ok":true}'
        with patch.object(job_notify.urllib.request, 'urlopen', return_value=response) as send:
            job_notify.deliver('telegram', report, {'BOT_TOKEN': '123:fixture', 'CHAT_ID': '-42'}, LIB)
            message = urllib.parse.parse_qs(send.call_args.args[0].data.decode())['text'][0]
            self.assertIn('⚠️', message)
            self.assertIn('Größe geändert', message)
            self.assertNotIn(report['id'], message)

    def test_missing_weekly_run_stays_in_its_separate_central_summary(self):
        self.store.health('pve.example.invalid/weekly', 'missing-expected-run', category='vzdump')
        self.assertIsNone(self.store.report('general', reserve=False))
        report = self.store.report('vzdump')
        self.assertIn('Pve Vzdump ❌\n  Der erwartete Lauf fehlt.', report['body'])
        self.store.claim(report['id'], 'telegram')
        self.store.delivered(report['id'], 'telegram', True)
        self.assertIsNone(self.store.report('vzdump'))
        self.store.health('pve.example.invalid/weekly', 'ok', category='vzdump')
        self.assertIsNone(self.store.report('vzdump'))
        self.store.health('pve.example.invalid/weekly', 'missing-expected-run', category='vzdump')
        self.assertIsNotNone(self.store.report('vzdump'))

    def test_jobs_run_with_no_controller_and_no_notification_channel(self):
        program = self.root / 'offline.sh'
        program.write_text(
            '. "$FIXTURE_LIBRARY/lib/load.sh"\nhm_send_mail fixture fixture nobody\nhm_send_telegram fixture\nexit 0\n'
        )
        fake = self.root / 'bin'
        fake.mkdir()
        marker = self.root / 'network-called'
        for name in ('mail', 'mailx', 'curl'):
            binary = fake / name
            binary.write_text('#!/bin/sh\ntouch "$FIXTURE_MARKER"\nexit 88\n')
            binary.chmod(0o700)
        cfg = self.root / 'config.json'
        cfg.write_text('{"BOT_TOKEN":"deliberately invalid","CHAT_ID":""}')
        cfg.chmod(0o600)
        env = dict(
            os.environ,
            PATH=str(fake) + os.pathsep + os.environ['PATH'],
            FIXTURE_LIBRARY=str(LIB),
            FIXTURE_MARKER=str(marker),
        )
        for category in ('general', 'vzdump'):
            result = subprocess.run(
                [
                    sys.executable,
                    str(LIB / 'bin/script-jobs'),
                    '--db',
                    str(self.store.path),
                    'run',
                    '--job',
                    'offline-' + category,
                    '--category',
                    category,
                    '--program',
                    str(program),
                    '--config',
                    str(cfg),
                ],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(self.store.runs(job='offline-' + category)[0]['status'], 'success')
        self.assertFalse(marker.exists())
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM reports').fetchone()[0], 0)

    def test_latest_shows_running_instead_of_old_success_and_executes_nothing(self):
        self.finish()
        current = self.store.begin('dockerbackup')
        self.finish('second-backup')
        rows = self.store.latest()
        self.assertEqual(len(rows), 2)
        self.assertEqual(next(row for row in rows if row['job'] == 'dockerbackup')['run_id'], current)
        self.assertEqual(self.store.latest('dockerbackup')[0]['status'], 'running')
        result = subprocess.run(
            ['bash', str(LIB / 'bin/job-status'), '--db', str(self.store.path)], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Docker01 Backup ⏳', result.stdout)
        self.assertNotIn(current, result.stdout)
        self.assertEqual(len(self.store.runs()), 3)
        missing = self.root / 'not-attached.db'
        result = subprocess.run(
            ['bash', str(LIB / 'bin/job-status'), '--db', str(missing), '--json'], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 3)
        self.assertFalse(missing.exists())

    def test_host_filter_removes_only_notification_values(self):
        spec = importlib.util.spec_from_file_location(
            'local_config', ROOT / 'roles/script_jobs/filter_plugins/local_config.py'
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        data = {
            'BOT_TOKEN': 'fixture',
            'CHAT_ID': '-1',
            'MAIL_TO': 'admin@example.invalid',
            'PBS_SECRET': 'backup-secret',
            'PATHS_TO_BACKUP': ['/fixture'],
        }
        filtered = module.local_job_config(data)
        self.assertEqual(filtered['BOT_TOKEN'], '')
        self.assertEqual(filtered['MAIL_TO'], '')
        self.assertFalse(filtered['ENABLE_EMAIL_NOTIFICATION'])
        self.assertEqual(filtered['PBS_SECRET'], 'backup-secret')
        self.assertEqual(data['BOT_TOKEN'], 'fixture')

    def test_outage_backlog_sends_only_one_summary_per_cycle(self):
        import runpy

        rows = [
            (
                'docker01.example.invalid',
                self.store.epoch,
                'queued-' + str(index),
                'backup',
                'general',
                'success',
                index,
                index,
                index,
                0,
                'Completed',
            )
            for index in range(2001)
        ]
        self.store.db.executemany(
            'INSERT INTO runs(source,epoch,run_id,job,category,status,started,activity,finished,exit_code,'
            'summary) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
            rows,
        )
        cfg = self.root / 'notify.json'
        cfg.write_text('{"EMAIL":"admin@example.invalid"}')
        cfg.chmod(0o600)
        notify = runpy.run_path(str(LIB / 'bin/script-jobs'))['notify']
        sent = []
        with patch.object(
            job_notify, 'deliver', side_effect=lambda channel, report, config, root: sent.append(report['body'])
        ):
            self.assertEqual(notify(self.store, 'general', [str(cfg)]), 0)
            self.assertEqual(len(sent), 1)
            self.assertEqual(self.store.db.execute('SELECT count(*) FROM report_runs').fetchone()[0], 2000)
            self.assertIn('Ergebniszusammenfassung ⚠️', sent[0])
            self.assertEqual(sent[0].count('Docker01 Backup ✅'), 1)
            self.assertEqual(notify(self.store, 'general', [str(cfg)]), 0)
            self.assertEqual(len(sent), 2)
            self.assertEqual(self.store.db.execute('SELECT count(*) FROM report_runs').fetchone()[0], 2001)


if __name__ == '__main__':
    unittest.main(verbosity=2)
