# Immediate security alerts on Linux and Windows

Ordinary job successes/failures stay in the controller summary. Explicit security events
use the local host outbox and send immediately without the controller. Enable
`script_security_enabled: true` and run `playbooks/scripts/security_alerts.yml --limit example-host`.
Windows defaults to Telegram. Linux defaults to mail and Telegram. Set
`script_security_channels` explicitly to override a default. Windows retries only active
channels and retains any held messages for reactivation. The selected channels
alone are rendered into a protected host config; no secrets belong in SYSVOL or drop-ins.
Existing group-wide Telegram/mail variables supply defaults; normal host_vars override them.

The caller supplies a stable event key and structured job/summary/details. Linux accepts
JSON on stdin through `script-jobs security-alert --event-id KEY --config PRIVATE_FILE`
or `hm_security_alert KEY`. Windows uses `Send-SecurityAlert` and a private config.
An atomic transaction persists the event and channel intents before delivery. Retrying
an event key does not create another alert. Delivery ACKs are per channel. Retry schedules
run locally every minute; the Checkmk outbox check flags undelivered notifications.
A crash after remote acceptance but before the ACK can still cause a duplicate: transport
is at-least-once, not exactly-once. Pending notification reports survive retention.

`script_jobs_smtp` supports host, port, sender, tls, auth, username and password. Set
`auth: none` for the intended internal relay. TLS is independent: `starttls` is default;
`none` must be explicit. Windows supports none/starttls; Python additionally supports
implicit tls. Missing STARTTLS fails without plaintext fallback. Without SMTP_HOST,
Linux/controller may retain the existing mail/mailx transport. German mail text uses the
shared fixed transliteration table; Telegram retains Unicode/emoji. Do not send raw logs.
## Windows user logoff

Set `script_security_windows_logoff_enabled: true` on the selected hosts and
reapply the security role with the signed library. The effective **Audit Logoff
(Success)** policy is a prerequisite. The scheduled task uses local event 4634 for
completed console or Remote Desktop logoffs and runs an additional catch-up scan
every minute. Network and machine sessions are ignored. Service, disconnect and
lockout notifications have separate semantics. The feature records a successful
security notice, stores it once in SQLite and can catch up to 24 hours after downtime.
The ordinary summary does not include security notices.

Set `script_security_windows_logoff_channels` in group_vars or host_vars to choose:

| Value | Logoff delivery |
| --- | --- |
| `null` or omitted | Inherit the active host security channels. |
| `[telegram]` | Telegram only. |
| `[mail]` | Mail only if enabled for host security. |
| `[]` | Record the logoff in SQLite only. |

Set `script_security_windows_logoff_enabled: false` to remove the managed logoff task.
The switches apply to logoffs only. A channel disabled for the host is also disabled
for logoffs. Previously queued logoff deliveries resume when their channel is enabled
again. Reapply the playbook with the matching signed Windows library.

Additional detectors can call the same API. Existing Windows mail stays opt-in.

<details>
<summary>Deutsch</summary>

# Sicherheitsalarme unmittelbar auf Linux und Windows

Normale Jobs bleiben im zentralen Bericht. Ausdrückliche Sicherheitsereignisse werden
lokal gespeichert und sofort auch ohne Controller gesendet. `script_security_enabled`
aktivieren und das Sicherheitsplaybook mit `--limit` ausführen. Windows verwendet
standardmäßig Telegram, Linux verwendet Mail und Telegram. `script_security_channels`
kann den Standard überschreiben. Windows wiederholt nur aktive Kanäle und bewahrt
wartende Nachrichten für die erneute Aktivierung auf. Die gewählten Kanalwerte
kommen in eine geschützte Hostdatei.
Bestehende Telegram-/Mailwerte aus All bleiben Standard; Hostvariablen können überschreiben.
Keine Zugangsdaten in SYSVOL oder lesbaren Drop-ins ablegen.

Ein stabiler Ereignisschlüssel verhindert doppelte Erfassung. Linux erhält strukturierte
JSON-Daten über stdin, Windows verwendet `Send-SecurityAlert`. Vor dem Netzwerkzugriff
werden Ereignis und beabsichtigte Kanäle atomar gespeichert. Erfolgreiche Kanäle werden
bestätigt und bei Wiederholungen ausgelassen. Ein lokaler Zeitplan versucht offene
Zustellungen minütlich erneut; Checkmk kann den Rückstau anzeigen. Ein Absturz zwischen
Annahme durch den Empfänger und lokaler Bestätigung kann dennoch eine doppelte Nachricht
erzeugen. Offene Alarmberichte werden bei der Aufbewahrungsbereinigung erhalten.

`script_jobs_smtp` enthält host, port, sender, tls, auth sowie optional username/password.
Für das interne Relay `auth: none` setzen. TLS ist getrennt: Standard starttls, Klartext
nur ausdrücklich mit none. Windows unterstützt none/starttls, Python zusätzlich tls.
Fehlendes STARTTLS führt zum Fehler, nicht zur unverschlüsselten Ersatzsendung. Ohne
SMTP bleibt unter Linux der bisherige mail/mailx-Weg möglich. Deutsche Mailzeichen
verwenden die gemeinsame feste Tabelle, Telegram behält Unicode/Smileys.

Mit `script_security_windows_logoff_enabled: true` meldet der Windows-Host
abgeschlossene interaktive Abmeldungen direkt. Voraussetzung ist die wirksame
Überwachung erfolgreicher Abmeldungen. Ein minütlicher Nachlauf ergänzt den
Ereignistrigger. Die SQLite-Warteschlange speichert je Ereignis eine Hinweismeldung.
`script_security_windows_logoff_channels` kann in group_vars oder host_vars stehen.
`null` oder weglassen übernimmt die aktiven Sicherheitskanäle. `[telegram]` sendet nur
an Telegram, `[mail]` nur per Mail. Der gewählte Kanal muss für Sicherheitsalarme auf
dem Host aktiv sein. `[]` protokolliert Abmeldungen nur in SQLite.

`script_security_windows_logoff_enabled: false` entfernt die verwaltete Abmeldeaufgabe.
Ausstehende Abmeldemeldungen werden erst bei erneuter Freigabe ihres Kanals zugestellt.
Die Schalter gelten nur für Abmeldungen. Das Playbook mit der passenden signierten
Windows-Bibliothek erneut ausführen.

Weitere Sicherheitsdetektoren können dieselbe Schnittstelle verwenden.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "configuration",
  "ref": "playbooks/scripts/security_alerts.yml",
  "title": "Sicherheitsalarme unmittelbar auf Linux und Windows",
  "documented": true,
  "fields": [],
  "constraints": [],
  "sources": [
    "artifacts/script-library/lib/common/hm_security_alert.sh",
    "artifacts/script-library/lib/python/job_notify.py",
    "artifacts/script-library/lib/python/job_security.py",
    "artifacts/script-library/windows/bin/script-jobs.ps1",
    "artifacts/script-library/windows/lib/functions/ConvertTo-JobUserLogoff.ps1",
    "artifacts/script-library/windows/lib/functions/Get-JobUserLogoffEvents.ps1",
    "artifacts/script-library/windows/lib/functions/Get-SecurityAlertChannels.ps1",
    "artifacts/script-library/windows/lib/functions/Save-SecurityAlert.ps1",
    "artifacts/script-library/windows/lib/functions/Send-SecurityAlertQueue.ps1",
    "artifacts/script-library/windows/lib/functions/Update-JobUserLogoffs.ps1",
    "playbooks/scripts/security_alerts.yml",
    "roles/script_security_alerts/defaults/main.yml",
    "roles/script_security_alerts/filter_plugins/security_config.py",
    "roles/script_security_alerts/tasks/linux.yml",
    "roles/script_security_alerts/tasks/main.yml",
    "roles/script_security_alerts/tasks/windows-logoff.yml",
    "roles/script_security_alerts/tasks/windows.yml"
  ],
  "source_hashes": {
    "artifacts/script-library/lib/common/hm_security_alert.sh": "c49632199db5fd4fda2acd123108aa926d024fc525683c538b982bdc33dd8579",
    "artifacts/script-library/lib/python/job_notify.py": "193b7dd2684f9f4bba059032328be8c6dfd2020a72b62807c481b30268558f96",
    "artifacts/script-library/lib/python/job_security.py": "5239564e3d903f8324ad32192dfd60dc1a1c62bea0797aba7a9c400e4f5f13fb",
    "artifacts/script-library/windows/bin/script-jobs.ps1": "d135eccfe9cdd6f77b04dc013fae42a66b57fa74fa43a57490aa6477a92051f4",
    "artifacts/script-library/windows/lib/functions/ConvertTo-JobUserLogoff.ps1": "1bc32ebb7c2a55123c561d757099ac1243f2cd870926dc39de05d59d9900959d",
    "artifacts/script-library/windows/lib/functions/Get-JobUserLogoffEvents.ps1": "eb98b1a48786e97b71f97723601b9ee460575bf6e04615bb8db3830fc67274b9",
    "artifacts/script-library/windows/lib/functions/Get-SecurityAlertChannels.ps1": "9b63a6691d57e4666ef5613e67e54d5bdf498940c63a5dc7a2bc6d8c496a8577",
    "artifacts/script-library/windows/lib/functions/Save-SecurityAlert.ps1": "1ed96f8f5c0263c902f04d0f35a58f8543eb56aaebe2e7791f8d4d5385c2cc2f",
    "artifacts/script-library/windows/lib/functions/Send-SecurityAlertQueue.ps1": "bed2915a60d7ad3539c54643866fd2c56ff9b05d4163db7356da00e9e36f1f9e",
    "artifacts/script-library/windows/lib/functions/Update-JobUserLogoffs.ps1": "861b68eccb2e2341238af11bfc7083a4581123169f97e4291a4d29390e9c1615",
    "playbooks/scripts/security_alerts.yml": "6a4826a77dbb4f8c6b05997f9ae8c44b5da14b65f30afba5a0451b8059f65a08",
    "roles/script_security_alerts/defaults/main.yml": "377a4fd5781e16f159968fe78b0b49552f80be2824ca44e92a0d5f9ac5648478",
    "roles/script_security_alerts/filter_plugins/security_config.py": "8ca1c43825f483356a4bbd868c11efe824de2332c772a4a1bc4586e4bce2aad5",
    "roles/script_security_alerts/tasks/linux.yml": "16befe4c45e6d877e1572bf249f47442a19172df900cb1fe8b662bed0804ee97",
    "roles/script_security_alerts/tasks/main.yml": "b56fb526d30f63272d89ec8cd55dfbac64ea8db55c4263ab13a7790d7942df9a",
    "roles/script_security_alerts/tasks/windows-logoff.yml": "0514009b36f43ba8e680509ae38b50b6c0e6603687d26347fb8cf65ff653f171",
    "roles/script_security_alerts/tasks/windows.yml": "0195ef8cfb765c3f30cc1fa3e1838fcdde01162157e730ab17ce05395c159b66"
  },
  "i18n": {
    "en": {
      "title": "Immediate security alerts on Linux and Windows",
      "description": "# Immediate security alerts on Linux and Windows\n\nOrdinary job successes/failures stay in the controller summary. Explicit security events\nuse the local host outbox and send immediately without the controller. Enable\n`script_security_enabled: true` and run `playbooks/scripts/security_alerts.yml --limit example-host`.\nWindows defaults to Telegram. Linux defaults to mail and Telegram. Set\n`script_security_channels` explicitly to override a default. Windows retries only active\nchannels and retains any held messages for reactivation. The selected channels\nalone are rendered into a protected host config; no secrets belong in SYSVOL or drop-ins.\nExisting group-wide Telegram/mail variables supply defaults; normal host_vars override them.\n\nThe caller supplies a stable event key and structured job/summary/details. Linux accepts\nJSON on stdin through `script-jobs security-alert --event-id KEY --config PRIVATE_FILE`\nor `hm_security_alert KEY`. Windows uses `Send-SecurityAlert` and a private config.\nAn atomic transaction persists the event and channel intents before delivery. Retrying\nan event key does not create another alert. Delivery ACKs are per channel. Retry schedules\nrun locally every minute; the Checkmk outbox check flags undelivered notifications.\nA crash after remote acceptance but before the ACK can still cause a duplicate: transport\nis at-least-once, not exactly-once. Pending notification reports survive retention.\n\n`script_jobs_smtp` supports host, port, sender, tls, auth, username and password. Set\n`auth: none` for the intended internal relay. TLS is independent: `starttls` is default;\n`none` must be explicit. Windows supports none/starttls; Python additionally supports\nimplicit tls. Missing STARTTLS fails without plaintext fallback. Without SMTP_HOST,\nLinux/controller may retain the existing mail/mailx transport. German mail text uses the\nshared fixed transliteration table; Telegram retains Unicode/emoji. Do not send raw logs.\n## Windows user logoff\n\nSet `script_security_windows_logoff_enabled: true` on the selected hosts and\nreapply the security role with the signed library. The effective **Audit Logoff\n(Success)** policy is a prerequisite. The scheduled task uses local event 4634 for\ncompleted console or Remote Desktop logoffs and runs an additional catch-up scan\nevery minute. Network and machine sessions are ignored. Service, disconnect and\nlockout notifications have separate semantics. The feature records a successful\nsecurity notice, stores it once in SQLite and can catch up to 24 hours after downtime.\nThe ordinary summary does not include security notices.\n\nSet `script_security_windows_logoff_channels` in group_vars or host_vars to choose:\n\n| Value | Logoff delivery |\n| --- | --- |\n| `null` or omitted | Inherit the active host security channels. |\n| `[telegram]` | Telegram only. |\n| `[mail]` | Mail only if enabled for host security. |\n| `[]` | Record the logoff in SQLite only. |\n\nSet `script_security_windows_logoff_enabled: false` to remove the managed logoff task.\nThe switches apply to logoffs only. A channel disabled for the host is also disabled\nfor logoffs. Previously queued logoff deliveries resume when their channel is enabled\nagain. Reapply the playbook with the matching signed Windows library.\n\nAdditional detectors can call the same API. Existing Windows mail stays opt-in.",
      "fields": {}
    },
    "de": {
      "title": "Sicherheitsalarme unmittelbar auf Linux und Windows",
      "description": "# Sicherheitsalarme unmittelbar auf Linux und Windows\n\nNormale Jobs bleiben im zentralen Bericht. Ausdrückliche Sicherheitsereignisse werden\nlokal gespeichert und sofort auch ohne Controller gesendet. `script_security_enabled`\naktivieren und das Sicherheitsplaybook mit `--limit` ausführen. Windows verwendet\nstandardmäßig Telegram, Linux verwendet Mail und Telegram. `script_security_channels`\nkann den Standard überschreiben. Windows wiederholt nur aktive Kanäle und bewahrt\nwartende Nachrichten für die erneute Aktivierung auf. Die gewählten Kanalwerte\nkommen in eine geschützte Hostdatei.\nBestehende Telegram-/Mailwerte aus All bleiben Standard; Hostvariablen können überschreiben.\nKeine Zugangsdaten in SYSVOL oder lesbaren Drop-ins ablegen.\n\nEin stabiler Ereignisschlüssel verhindert doppelte Erfassung. Linux erhält strukturierte\nJSON-Daten über stdin, Windows verwendet `Send-SecurityAlert`. Vor dem Netzwerkzugriff\nwerden Ereignis und beabsichtigte Kanäle atomar gespeichert. Erfolgreiche Kanäle werden\nbestätigt und bei Wiederholungen ausgelassen. Ein lokaler Zeitplan versucht offene\nZustellungen minütlich erneut; Checkmk kann den Rückstau anzeigen. Ein Absturz zwischen\nAnnahme durch den Empfänger und lokaler Bestätigung kann dennoch eine doppelte Nachricht\nerzeugen. Offene Alarmberichte werden bei der Aufbewahrungsbereinigung erhalten.\n\n`script_jobs_smtp` enthält host, port, sender, tls, auth sowie optional username/password.\nFür das interne Relay `auth: none` setzen. TLS ist getrennt: Standard starttls, Klartext\nnur ausdrücklich mit none. Windows unterstützt none/starttls, Python zusätzlich tls.\nFehlendes STARTTLS führt zum Fehler, nicht zur unverschlüsselten Ersatzsendung. Ohne\nSMTP bleibt unter Linux der bisherige mail/mailx-Weg möglich. Deutsche Mailzeichen\nverwenden die gemeinsame feste Tabelle, Telegram behält Unicode/Smileys.\n\nMit `script_security_windows_logoff_enabled: true` meldet der Windows-Host\nabgeschlossene interaktive Abmeldungen direkt. Voraussetzung ist die wirksame\nÜberwachung erfolgreicher Abmeldungen. Ein minütlicher Nachlauf ergänzt den\nEreignistrigger. Die SQLite-Warteschlange speichert je Ereignis eine Hinweismeldung.\n`script_security_windows_logoff_channels` kann in group_vars oder host_vars stehen.\n`null` oder weglassen übernimmt die aktiven Sicherheitskanäle. `[telegram]` sendet nur\nan Telegram, `[mail]` nur per Mail. Der gewählte Kanal muss für Sicherheitsalarme auf\ndem Host aktiv sein. `[]` protokolliert Abmeldungen nur in SQLite.\n\n`script_security_windows_logoff_enabled: false` entfernt die verwaltete Abmeldeaufgabe.\nAusstehende Abmeldemeldungen werden erst bei erneuter Freigabe ihres Kanals zugestellt.\nDie Schalter gelten nur für Abmeldungen. Das Playbook mit der passenden signierten\nWindows-Bibliothek erneut ausführen.\n\nWeitere Sicherheitsdetektoren können dieselbe Schnittstelle verwenden.",
      "fields": {}
    }
  }
}
```

</details>
