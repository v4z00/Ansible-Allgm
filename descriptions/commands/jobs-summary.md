# Send a job summary

`bin/control jobs-summary` collects stored results for the private controller target group. Narrow collection with `--limit example-host`. Collection starts no jobs. The controller uses the channels assigned to each [notification route](../configurations/notifications.md). Hosts need no new bots, topics or delivery credentials.

```text
Job-Zusammenfassung

ServerA Backup ✅
ServerB Backup ❌
  Quelldatei fehlt.
```

Each host/job gets one line and a status symbol. Errors and warnings include a short explanation. SQLite retains undelivered results until at least one channel has confirmed the report and every active assigned channel has finished. The controller then drops delivered success details and keeps up to five compact healthy states per job where applicable. The last healthy run remains until a newer healthy run replaces it. Delivered failures and warnings remain queryable for 21 days from completion. Endpoints keep their own local history and export cursors. The daily report uses the latest completed run per job by default, including backups and updates. Frequent checks explicitly listed in `script_jobs_rolling_status_jobs` use the last five completed, non-skipped runs. Three successes are enough for a green result. Until five results exist, the latest measured result applies. Failed runs remain available in the job history and separate alerts retain their own rules. Telegram uses UTF-8 and email uses the fixed ASCII mapping, including ae/oe/ue/ss.

The controller sends a separate Vzdump summary. Missing or overdue scheduled runs appear in their category. Hosts send no immediate notifications, and no recovery notification follows a failure. Jobs and cron continue locally during controller outages. The next collection picks up stored results within their retention period.

Each channel acknowledges delivery independently. If one channel fails, only that delivery remains pending. Deliveries on disabled or unassigned channels stay in the history as pending and do not hold up later reports. Re-enabling a channel resumes its open reports, not completed ones. A report that no channel has confirmed moves to an active channel. Retries and completion stay within the route that created the report. Older reports without a recognizable route only retry their stored channels. No SQLite transaction stays open during network delivery. Interruption between delivery and acknowledgement can cause duplicates. A new report can cover up to 2,000 runs even when a previous delivery remains pending.

Configure this explicitly with `playbooks/scripts/setup_controller.yml`. It requires a schedule, targets and at least one complete notification channel. Updating Git alone does not enable summary cron. Configured Control commands also record their Ansible results. Homelab backups require the matching Homelab version. The summary replaces older immediate Control notifications.

Set `script_jobs_separate_failure_jobs` to the exact job IDs that should report
each failed run individually. Their successful runs remain in the daily summary.
`script_jobs_failure_targets` limits the optional collection, and
`script_jobs_failure_cron_minute` controls its cadence. Run
`bin/control jobs-summary --failures-only` for an individual-failure collection.
The separate Vzdump report and immediate host security alerts retain their own schedules.

Set `script_jobs_liveness_jobs` to a mapping of exact result source names to
job ID lists to replace the general summary with a daily heartbeat. It shows
only those scripts, red if their latest run failed or no run completed within
24 hours, and green otherwise. Skipped runs do not count as completion.

Set `script_jobs_alert_jobs` to a mapping of exact job IDs to `failed` and/or
`warning` status lists to receive a separate notification for a new incident
or a higher severity. A success ends the incident quietly. The first cycle
checks the latest run, then later cycles process newly collected runs.

Select a private configuration with `--config /ABSOLUTE/controller-test.json`. It contains `database`, `targets` and optional `labels` and `source_overrides`. This can query existing test databases. Host-specific `source_overrides` accepts only absolute `root` and `database` paths, using the existing inventory and SSH/become settings.

Incomplete host collection is a collection error. It does not count as a successful backup, and collection exits nonzero. Internal queries and summaries do not recursively generate reports.

For direct Ansible runs, append the callback to existing lists using `ANSIBLE_CALLBACK_PLUGINS=tools/callbacks`, `ANSIBLE_CALLBACKS_ENABLED=script_job_results`, `SCRIPT_JOBS_CALLBACK=1` and `SCRIPT_JOBS_CONTROLLER_DB=/PATH/controller.sqlite3`.

All configured channels are reserved together before sending. If the Ansible query fails after
some hosts have answered, collection remains incomplete. Its partial spool is not
imported, and the next collection retries from the unchanged cursor positions.


## Service observations

Healthy or intentionally inactive systemd observations stay in SQLite and in jobs-last, but are omitted from new job summaries. Service failures and warnings remain visible, including an unreported failure followed by a healthy observation. This is based on explicit observation provenance, not guessed job names.

<details>
<summary>Deutsch</summary>

# Job-Zusammenfassung senden

`bin/control jobs-summary` sammelt gespeicherte Ergebnisse der privaten
Controllerzielgruppe. `--limit example-host` begrenzt die Abfrage für diesen Lauf.
Die Abfrage startet keine Jobs. Der Controller verwendet die für jeden Bericht eingerichtete
[Benachrichtigungsroute](../configurations/notifications.md).
Neue Bots, Topics oder Versandzugangsdaten auf den Hosts sind nicht erforderlich.

```text
Job-Zusammenfassung

ServerA Backup ✅
ServerB Backup ❌
  Quelldatei fehlt.
```

Pro Host/Job erscheint eine Zeile mit automatisch gewähltem Symbol. Erfolge
benötigen keine Details. Fehler und Warnungen erhalten kurze Erläuterungen.
Offene Ergebnisse bleiben in SQLite, bis mindestens ein Kanal bestätigt hat und
alle aktiven zugeordneten Kanäle fertig sind. Der Controller entfernt dann
zugestellte Erfolgsdetails und behält bis zu fünf kompakte Ergebnisse je Job. Der letzte
gesunde Lauf bleibt, bis ein neuerer gesunder Lauf ihn ersetzt. Zugestellte Fehler und Warnungen
bleiben ab Abschluss 21 Tage abfragbar. Die Hosts behalten ihren eigenen
Verlauf und ihre Export-Cursor. Mehrere ungemeldete Läufe werden zusammengefasst.
Im Tagesbericht gilt der letzte abgeschlossene Lauf je Job, auch bei Backups und Updates. Für häufige Prüfungen in `script_jobs_rolling_status_jobs` zählen die letzten fünf abgeschlossenen, nicht übersprungenen Läufe. Drei Erfolge ergeben Grün. Bis fünf Ergebnisse vorliegen, zählt der letzte gemessene Lauf. Fehlversuche bleiben in der Job-Historie und separat konfigurierte Alarme behalten ihre Regeln.
Telegram bleibt UTF-8. Mail verwendet die feste ASCII-Tabelle einschließlich ae/oe/ue/ss.

Vzdump wird getrennt zusammengefasst und ebenfalls zentral gesendet. Fehlende
oder überfällige geplante Läufe erscheinen in ihrer jeweiligen Kategorie.
Es gibt keine Meldung „wieder erfolgreich“ und keine Sofortmeldungen der Hosts.
Bei einem Controllerausfall laufen Skripte und Cron lokal weiter. Gespeicherte
Ergebnisse werden beim nächsten Sammellauf innerhalb der Aufbewahrung nachgeholt.

Jeder Kanal bestätigt getrennt. Scheitert ein Kanal, bleibt nur
dessen Versand offen. Zustellungen deaktivierter oder nicht zugeordneter Kanäle
bleiben als offen in der Historie und halten spätere Berichte nicht auf. Ein wieder
aktivierter Kanal übernimmt nur noch offene Berichte, keine abgeschlossenen. Ein
Bericht ohne jede Bestätigung geht an einen aktiven Kanal. Wiederholung und Abschluss
bleiben bei der Route, die den Bericht erzeugt hat. Ältere Berichte ohne erkennbare
Route nutzen nur ihre gespeicherten Kanäle. Netzwerkversand hält keine SQLite-Transaktion offen.
Nach einem Abbruch zwischen Versand und Bestätigung ist eine Dublette möglich.
Alle Zielkanäle werden vor dem ersten Versand gemeinsam vorgemerkt. Ein neuer Bericht
kann bis zu 2000 Läufe abbilden, während eine frühere Zustellung noch offen ist.

Die Einrichtung erfolgt ausdrücklich über `playbooks/scripts/setup_controller.yml`.
Zeitplan, Zielgruppe und mindestens ein vollständiger Nachrichtenkanal sind Pflicht.
Git-Aktualisierung allein aktiviert keinen Summary-Cron. Nach der Einrichtung
erfassen die Control-Einstiege auch eigene Ansible-Ergebnisse; Homelab-Backups
benötigen dazu den passenden Homelab-Stand. Alte sofortige Control-Meldungen
werden dann durch die Summary ersetzt.

Für einzeln gemeldete Fehler die betroffenen Job-IDs in
`script_jobs_separate_failure_jobs` eintragen. Ein fehlgeschlagener Lauf
bekommt eine eigene Nachricht und entfällt im Tagesbericht. Erfolgreiche Läufe
bleiben dort sichtbar. `script_jobs_failure_targets` begrenzt die Abfrage,
`script_jobs_failure_cron_minute` setzt den Takt. Der manuelle Einstieg heißt
`bin/control jobs-summary --failures-only`. Sicherheitsalarme und der separate
Vzdump-Bericht behalten ihre eigenen Abläufe.

`script_jobs_liveness_jobs` ordnet Ergebnisquellen ihren exakten Job-IDs zu.
Der Tagesbericht zeigt nur diese Skripte. Ein fehlgeschlagener letzter Lauf
oder mehr als 24 Stunden ohne Abschluss ergibt Rot, sonst erscheint Grün.
Ausgelassene Läufe zählen hierfür nicht.

`script_jobs_alert_jobs` ordnet Job-IDs den Alarmzuständen `failed` und/oder
`warning` zu. Eine neue Störung oder höhere Dringlichkeit löst eine eigene
Meldung aus. Ein erfolgreicher Lauf beendet die Störung ohne Meldung. Beim
ersten Sammellauf zählt der jüngste Stand, später die neu erfassten Läufe.

`--config /ABSOLUT/controller-test.json` wählt eine eigene private Konfiguration
mit `database`, `targets`, optional `labels` und `source_overrides`. Damit können
bestehende Testdatenbanken abgefragt werden. `source_overrides` erlaubt je
Inventory-Host nur absolute `root`- und `database`-Pfade. Das vorhandene Inventory
und seine SSH-/Become-Einstellungen werden verwendet.

Eine unvollständige Hostabfrage erscheint als Abfragefehler, nicht als erfolgreicher
Backupjob; der Sammellauf endet dann ungleich null. Interne Abfrage-/Summary-Läufe
erzeugen keinen rekursiven Berichtsinhalt.

Direkte manuelle Ansible-Aufrufe können den Callback über
`ANSIBLE_CALLBACK_PLUGINS=tools/callbacks`,
`ANSIBLE_CALLBACKS_ENABLED=script_job_results`, `SCRIPT_JOBS_CALLBACK=1` und
`SCRIPT_JOBS_CONTROLLER_DB=/PFAD/controller.sqlite3` verwenden. Bestehende
Callback-Listen ergänzen.

Ein fehlgeschlagener Ansible-Abfragelauf wird auch dann als unvollständig gemeldet,
wenn einzelne Hosts schon geantwortet haben. Seine Teildaten werden nicht übernommen;
die nächste Abfrage setzt an den unveränderten Cursorpositionen erneut an.


## Dienstbeobachtungen

Gesunde oder absichtlich inaktive systemd-Beobachtungen bleiben in SQLite und
`jobs-last` sichtbar, entfallen aber als eigene Zeilen in neuen Berichten.
Echte Dienstfehler, andere Hosts und anhaltende Störungen bleiben sichtbar.
Sind `system-shutdown` und `system-startup` nur erfolgreiche Oneshot-Snapshots,
belegen sie keinen Shutdown- oder Startzeitpunkt. Meldet eine spätere
systemd-Probe denselben Dienst wieder aktiv, wird die Inaktivität aus diesen
Snapshots als historische Störung mit der bestätigten Beobachtungszeit erklärt.
Ohne positive Probe bleibt sie kritisch.

Für tatsächliche Abschaltfenster können in `group_vars/all/script_summary.yml`
die exakten Jobnamen **eigenständiger Ereignis-Recorder** hinterlegt werden:

```yaml
script_jobs_lifecycle_jobs:
  shutdown: shutdown-event
  boot: boot-event
```

Diese Recorder müssen das Ereignis selbst mit korrektem Zeitstempel erfassen;
periodische Abfragen gehören nicht in diese Zuordnung. Nur eine erfolgreiche
Shutdown-/Boot-Folge desselben Hosts und derselben Datenbankgeneration mit
positiver späterer Dienstprobe ergibt einen Hinweis zum Abschaltfenster.
Es gibt keine allgemeine Karenzzeit und keine abgeleitete Stromursache. Für
abweichende Namen der historischen Oneshot-Snapshots kann dieselbe Zuordnung
deren Namen nennen; die gespeicherte Beobachtungsart schließt sie weiterhin als
Zeitbeleg aus. Der Bericht liest die Einstellung direkt, ohne `jobs-setup`.

Exitcode 143 bleibt ein offener Fehler (üblicherweise SIGTERM), mit Abbruchzeit
und Prüfhinweis. Controller-, OpenWrt- und Linux-Host-Backups haben getrennte
Standardnamen; private `script_jobs_report_labels` bleiben vorrangig. Nur
Wrapper- und Ansible-Läufe mit derselben ausdrücklich mitgeführten Laufreferenz
werden im selben Bericht zusammengefasst. Ältere Läufe ohne Verknüpfung bleiben
getrennt. Bereits erstellte Berichte behalten Inhalt und Zustellfortschritt.
ntfy zeigt die Überschrift im Titel; Mail und Telegram behalten ihre Darstellung.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "jobs-summary",
  "title": "Job-Zusammenfassung senden",
  "documented": false,
  "fields": [
    {
      "id": "failures_only",
      "label": "Nur einzelne Jobfehler",
      "description": "Sammelt und sendet die getrennt konfigurierten Fehler.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--failures-only"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/jobs-summary.json",
    "bin/control.d/jobs-summary.sh",
    "scripts/job_summary.py",
    "playbooks/scripts/summary_jobs.yml"
  ],
  "source_hashes": {
    "bin/control.d/jobs-summary.json": "cd3547b41629df5f3397605610bdc437c8ccfd521afcd43539f9dc0def260705",
    "bin/control.d/jobs-summary.sh": "74416561b388b1d008581f335039243daff4241be88a850e9bcb26f2f974e853",
    "scripts/job_summary.py": "af02321356cdc38cccd32ddf517f00bc36591071bd75bc3fcec181547af7d0e1",
    "playbooks/scripts/summary_jobs.yml": "1d7ce0ed4b296fea32a05289fe654ec82dccd611b0816755edda483c54e6460f"
  },
  "i18n": {
    "de": {
      "title": "Job-Zusammenfassung senden",
      "description": "# Job-Zusammenfassung senden\n\n`bin/control jobs-summary` sammelt gespeicherte Ergebnisse der privaten\nControllerzielgruppe. `--limit example-host` begrenzt die Abfrage für diesen Lauf.\nDie Abfrage startet keine Jobs. Der Controller verwendet die für jeden Bericht eingerichtete\n[Benachrichtigungsroute](../configurations/notifications.md).\nNeue Bots, Topics oder Versandzugangsdaten auf den Hosts sind nicht erforderlich.\n\n```text\nJob-Zusammenfassung\n\nServerA Backup ✅\nServerB Backup ❌\n  Quelldatei fehlt.\n```\n\nPro Host/Job erscheint eine Zeile mit automatisch gewähltem Symbol. Erfolge\nbenötigen keine Details. Fehler und Warnungen erhalten kurze Erläuterungen.\nOffene Ergebnisse bleiben in SQLite, bis mindestens ein Kanal bestätigt hat und\nalle aktiven zugeordneten Kanäle fertig sind. Der Controller entfernt dann\nzugestellte Erfolgsdetails und behält bis zu fünf kompakte Ergebnisse je Job. Der letzte\ngesunde Lauf bleibt, bis ein neuerer gesunder Lauf ihn ersetzt. Zugestellte Fehler und Warnungen\nbleiben ab Abschluss 21 Tage abfragbar. Die Hosts behalten ihren eigenen\nVerlauf und ihre Export-Cursor. Mehrere ungemeldete Läufe werden zusammengefasst.\nIm Tagesbericht gilt der letzte abgeschlossene Lauf je Job, auch bei Backups und Updates. Für häufige Prüfungen in `script_jobs_rolling_status_jobs` zählen die letzten fünf abgeschlossenen, nicht übersprungenen Läufe. Drei Erfolge ergeben Grün. Bis fünf Ergebnisse vorliegen, zählt der letzte gemessene Lauf. Fehlversuche bleiben in der Job-Historie und separat konfigurierte Alarme behalten ihre Regeln.\nTelegram bleibt UTF-8. Mail verwendet die feste ASCII-Tabelle einschließlich ae/oe/ue/ss.\n\nVzdump wird getrennt zusammengefasst und ebenfalls zentral gesendet. Fehlende\noder überfällige geplante Läufe erscheinen in ihrer jeweiligen Kategorie.\nEs gibt keine Meldung „wieder erfolgreich“ und keine Sofortmeldungen der Hosts.\nBei einem Controllerausfall laufen Skripte und Cron lokal weiter. Gespeicherte\nErgebnisse werden beim nächsten Sammellauf innerhalb der Aufbewahrung nachgeholt.\n\nJeder Kanal bestätigt getrennt. Scheitert ein Kanal, bleibt nur\ndessen Versand offen. Zustellungen deaktivierter oder nicht zugeordneter Kanäle\nbleiben als offen in der Historie und halten spätere Berichte nicht auf. Ein wieder\naktivierter Kanal übernimmt nur noch offene Berichte, keine abgeschlossenen. Ein\nBericht ohne jede Bestätigung geht an einen aktiven Kanal. Wiederholung und Abschluss\nbleiben bei der Route, die den Bericht erzeugt hat. Ältere Berichte ohne erkennbare\nRoute nutzen nur ihre gespeicherten Kanäle. Netzwerkversand hält keine SQLite-Transaktion offen.\nNach einem Abbruch zwischen Versand und Bestätigung ist eine Dublette möglich.\nAlle Zielkanäle werden vor dem ersten Versand gemeinsam vorgemerkt. Ein neuer Bericht\nkann bis zu 2000 Läufe abbilden, während eine frühere Zustellung noch offen ist.\n\nDie Einrichtung erfolgt ausdrücklich über `playbooks/scripts/setup_controller.yml`.\nZeitplan, Zielgruppe und mindestens ein vollständiger Nachrichtenkanal sind Pflicht.\nGit-Aktualisierung allein aktiviert keinen Summary-Cron. Nach der Einrichtung\nerfassen die Control-Einstiege auch eigene Ansible-Ergebnisse; Homelab-Backups\nbenötigen dazu den passenden Homelab-Stand. Alte sofortige Control-Meldungen\nwerden dann durch die Summary ersetzt.\n\nFür einzeln gemeldete Fehler die betroffenen Job-IDs in\n`script_jobs_separate_failure_jobs` eintragen. Ein fehlgeschlagener Lauf\nbekommt eine eigene Nachricht und entfällt im Tagesbericht. Erfolgreiche Läufe\nbleiben dort sichtbar. `script_jobs_failure_targets` begrenzt die Abfrage,\n`script_jobs_failure_cron_minute` setzt den Takt. Der manuelle Einstieg heißt\n`bin/control jobs-summary --failures-only`. Sicherheitsalarme und der separate\nVzdump-Bericht behalten ihre eigenen Abläufe.\n\n`script_jobs_liveness_jobs` ordnet Ergebnisquellen ihren exakten Job-IDs zu.\nDer Tagesbericht zeigt nur diese Skripte. Ein fehlgeschlagener letzter Lauf\noder mehr als 24 Stunden ohne Abschluss ergibt Rot, sonst erscheint Grün.\nAusgelassene Läufe zählen hierfür nicht.\n\n`script_jobs_alert_jobs` ordnet Job-IDs den Alarmzuständen `failed` und/oder\n`warning` zu. Eine neue Störung oder höhere Dringlichkeit löst eine eigene\nMeldung aus. Ein erfolgreicher Lauf beendet die Störung ohne Meldung. Beim\nersten Sammellauf zählt der jüngste Stand, später die neu erfassten Läufe.\n\n`--config /ABSOLUT/controller-test.json` wählt eine eigene private Konfiguration\nmit `database`, `targets`, optional `labels` und `source_overrides`. Damit können\nbestehende Testdatenbanken abgefragt werden. `source_overrides` erlaubt je\nInventory-Host nur absolute `root`- und `database`-Pfade. Das vorhandene Inventory\nund seine SSH-/Become-Einstellungen werden verwendet.\n\nEine unvollständige Hostabfrage erscheint als Abfragefehler, nicht als erfolgreicher\nBackupjob; der Sammellauf endet dann ungleich null. Interne Abfrage-/Summary-Läufe\nerzeugen keinen rekursiven Berichtsinhalt.\n\nDirekte manuelle Ansible-Aufrufe können den Callback über\n`ANSIBLE_CALLBACK_PLUGINS=tools/callbacks`,\n`ANSIBLE_CALLBACKS_ENABLED=script_job_results`, `SCRIPT_JOBS_CALLBACK=1` und\n`SCRIPT_JOBS_CONTROLLER_DB=/PFAD/controller.sqlite3` verwenden. Bestehende\nCallback-Listen ergänzen.\n\nEin fehlgeschlagener Ansible-Abfragelauf wird auch dann als unvollständig gemeldet,\nwenn einzelne Hosts schon geantwortet haben. Seine Teildaten werden nicht übernommen;\ndie nächste Abfrage setzt an den unveränderten Cursorpositionen erneut an.\n\n\n## Dienstbeobachtungen\n\nGesunde oder absichtlich inaktive systemd-Beobachtungen bleiben in SQLite und\n`jobs-last` sichtbar, entfallen aber als eigene Zeilen in neuen Berichten.\nEchte Dienstfehler, andere Hosts und anhaltende Störungen bleiben sichtbar.\nSind `system-shutdown` und `system-startup` nur erfolgreiche Oneshot-Snapshots,\nbelegen sie keinen Shutdown- oder Startzeitpunkt. Meldet eine spätere\nsystemd-Probe denselben Dienst wieder aktiv, wird die Inaktivität aus diesen\nSnapshots als historische Störung mit der bestätigten Beobachtungszeit erklärt.\nOhne positive Probe bleibt sie kritisch.\n\nFür tatsächliche Abschaltfenster können in `group_vars/all/script_summary.yml`\ndie exakten Jobnamen **eigenständiger Ereignis-Recorder** hinterlegt werden:\n\n```yaml\nscript_jobs_lifecycle_jobs:\n  shutdown: shutdown-event\n  boot: boot-event\n```\n\nDiese Recorder müssen das Ereignis selbst mit korrektem Zeitstempel erfassen;\nperiodische Abfragen gehören nicht in diese Zuordnung. Nur eine erfolgreiche\nShutdown-/Boot-Folge desselben Hosts und derselben Datenbankgeneration mit\npositiver späterer Dienstprobe ergibt einen Hinweis zum Abschaltfenster.\nEs gibt keine allgemeine Karenzzeit und keine abgeleitete Stromursache. Für\nabweichende Namen der historischen Oneshot-Snapshots kann dieselbe Zuordnung\nderen Namen nennen; die gespeicherte Beobachtungsart schließt sie weiterhin als\nZeitbeleg aus. Der Bericht liest die Einstellung direkt, ohne `jobs-setup`.\n\nExitcode 143 bleibt ein offener Fehler (üblicherweise SIGTERM), mit Abbruchzeit\nund Prüfhinweis. Controller-, OpenWrt- und Linux-Host-Backups haben getrennte\nStandardnamen; private `script_jobs_report_labels` bleiben vorrangig. Nur\nWrapper- und Ansible-Läufe mit derselben ausdrücklich mitgeführten Laufreferenz\nwerden im selben Bericht zusammengefasst. Ältere Läufe ohne Verknüpfung bleiben\ngetrennt. Bereits erstellte Berichte behalten Inhalt und Zustellfortschritt.\nntfy zeigt die Überschrift im Titel; Mail und Telegram behalten ihre Darstellung.",
      "fields": {
        "failures_only": {
          "label": "Nur einzelne Jobfehler",
          "description": "Sammelt und sendet die getrennt konfigurierten Fehler."
        }
      }
    },
    "en": {
      "title": "Send a job summary",
      "description": "# Send a job summary\n\n`bin/control jobs-summary` collects stored results for the private controller target group. Narrow collection with `--limit example-host`. Collection starts no jobs. The controller uses the channels assigned to each [notification route](../configurations/notifications.md). Hosts need no new bots, topics or delivery credentials.\n\n```text\nJob-Zusammenfassung\n\nServerA Backup ✅\nServerB Backup ❌\n  Quelldatei fehlt.\n```\n\nEach host/job gets one line and a status symbol. Errors and warnings include a short explanation. SQLite retains undelivered results until at least one channel has confirmed the report and every active assigned channel has finished. The controller then drops delivered success details and keeps up to five compact healthy states per job where applicable. The last healthy run remains until a newer healthy run replaces it. Delivered failures and warnings remain queryable for 21 days from completion. Endpoints keep their own local history and export cursors. The daily report uses the latest completed run per job by default, including backups and updates. Frequent checks explicitly listed in `script_jobs_rolling_status_jobs` use the last five completed, non-skipped runs. Three successes are enough for a green result. Until five results exist, the latest measured result applies. Failed runs remain available in the job history and separate alerts retain their own rules. Telegram uses UTF-8 and email uses the fixed ASCII mapping, including ae/oe/ue/ss.\n\nThe controller sends a separate Vzdump summary. Missing or overdue scheduled runs appear in their category. Hosts send no immediate notifications, and no recovery notification follows a failure. Jobs and cron continue locally during controller outages. The next collection picks up stored results within their retention period.\n\nEach channel acknowledges delivery independently. If one channel fails, only that delivery remains pending. Deliveries on disabled or unassigned channels stay in the history as pending and do not hold up later reports. Re-enabling a channel resumes its open reports, not completed ones. A report that no channel has confirmed moves to an active channel. Retries and completion stay within the route that created the report. Older reports without a recognizable route only retry their stored channels. No SQLite transaction stays open during network delivery. Interruption between delivery and acknowledgement can cause duplicates. A new report can cover up to 2,000 runs even when a previous delivery remains pending.\n\nConfigure this explicitly with `playbooks/scripts/setup_controller.yml`. It requires a schedule, targets and at least one complete notification channel. Updating Git alone does not enable summary cron. Configured Control commands also record their Ansible results. Homelab backups require the matching Homelab version. The summary replaces older immediate Control notifications.\n\nSet `script_jobs_separate_failure_jobs` to the exact job IDs that should report\neach failed run individually. Their successful runs remain in the daily summary.\n`script_jobs_failure_targets` limits the optional collection, and\n`script_jobs_failure_cron_minute` controls its cadence. Run\n`bin/control jobs-summary --failures-only` for an individual-failure collection.\nThe separate Vzdump report and immediate host security alerts retain their own schedules.\n\nSet `script_jobs_liveness_jobs` to a mapping of exact result source names to\njob ID lists to replace the general summary with a daily heartbeat. It shows\nonly those scripts, red if their latest run failed or no run completed within\n24 hours, and green otherwise. Skipped runs do not count as completion.\n\nSet `script_jobs_alert_jobs` to a mapping of exact job IDs to `failed` and/or\n`warning` status lists to receive a separate notification for a new incident\nor a higher severity. A success ends the incident quietly. The first cycle\nchecks the latest run, then later cycles process newly collected runs.\n\nSelect a private configuration with `--config /ABSOLUTE/controller-test.json`. It contains `database`, `targets` and optional `labels` and `source_overrides`. This can query existing test databases. Host-specific `source_overrides` accepts only absolute `root` and `database` paths, using the existing inventory and SSH/become settings.\n\nIncomplete host collection is a collection error. It does not count as a successful backup, and collection exits nonzero. Internal queries and summaries do not recursively generate reports.\n\nFor direct Ansible runs, append the callback to existing lists using `ANSIBLE_CALLBACK_PLUGINS=tools/callbacks`, `ANSIBLE_CALLBACKS_ENABLED=script_job_results`, `SCRIPT_JOBS_CALLBACK=1` and `SCRIPT_JOBS_CONTROLLER_DB=/PATH/controller.sqlite3`.\n\nAll configured channels are reserved together before sending. If the Ansible query fails after\nsome hosts have answered, collection remains incomplete. Its partial spool is not\nimported, and the next collection retries from the unchanged cursor positions.\n\n\n## Service observations\n\nHealthy or intentionally inactive systemd observations stay in SQLite and in jobs-last, but are omitted from new job summaries. Service failures and warnings remain visible, including an unreported failure followed by a healthy observation. This is based on explicit observation provenance, not guessed job names.",
      "fields": {
        "failures_only": {
          "label": "Individual job failures only",
          "description": "Collect and send separately configured job failures."
        }
      }
    }
  }
}
```

</details>
