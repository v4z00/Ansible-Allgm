# Notification channels / Benachrichtigungskanäle

[English](#english) · [Deutsch](#deutsch)

## English

Set `notification_channels` and `notification_routes` in the controller's
private variables. Keep each file containing a password or token at mode
`0600`. Windows host deployments use private ACLs. The default route is
`[mail]` for every message type. A channel can be disabled independently.
A deployment requires at least one configured channel for each route it uses.
The following example enables mail and ntfy in parallel for every route.

```yaml
notification_channels:
  mail:
    enabled: true
    to: ops@example.invalid
    smtp:
      host: relay.example.invalid
      sender: controller@example.invalid
      tls: starttls
      auth: none
  ntfy:
    enabled: true
    server_url: https://ntfy.example.invalid
    topic: controller-alerts
    allow_anonymous: false
    token: 'tk_REPLACE_WITH_PRIVATE_TOKEN'
  telegram:
    enabled: false
    bot_token: ''
    chat_id: ''
notification_routes:
  job_summary: [ntfy, mail]
  job_alert: [ntfy, mail]
  job_liveness: [ntfy, mail]
  security_alert: [ntfy, mail]
  update_notice: [ntfy, mail]
  backup: [ntfy, mail]
notification_outage_seconds: 900
```

With the queued distributor, each channel runs independently and keeps its
own deliveries. A channel that stays down for 900 seconds, or the configured
`notification_outage_seconds`, produces an alert on the other channels of that
route. The queue checks health on each attempt and sends a reminder at most
every six hours. A successful retry clears the incident and queues a recovery
message. Health notices do not trigger more health notices. The Linux state
database uses mode `0600`. Windows uses the job store's private ACLs. The
first alert depends on the next scheduled retry. HTTP 429 honors
`Retry-After` up to 30 seconds. Telegram resumes from the first unacknowledged
part. An ambiguous timeout or interruption between provider acceptance and
the local receipt can still repeat the affected part.

Shell scripts can call `send_notifications TITLE TEXT SEVERITY ntfy mail`.
The private queue uses `NOTIFICATION_STATE_DB` or
`$XDG_STATE_HOME/script-jobs/notifications.sqlite3`, with
`$HOME/.local/state` as the fallback. Set `NOTIFICATION_OUTAGE_SECONDS` to
override the threshold for that shell entry point. Set
`NOTIFICATION_MESSAGE_ID` to a stable UUID while retrying the same message
explicitly. A retry or subsequent invocation processes pending deliveries.
The legacy single-channel helpers remain available.

- **Mail.** Set the recipient and relay sender. For relay authentication use
  `auth: password` and provide `username` and `password`. Use `starttls`,
  implicit `tls` or explicit `none` on Linux. Windows uses `starttls` or
  `none`. On Linux, an omitted relay uses the existing local `mail` or
  `mailx` command.
- **ntfy.** For a self-hosted server, create a notification user, restrict
  anonymous access and grant the user write-only access to the intended topic.
  For example, run `ntfy user add controller`, then
  `ntfy access controller controller-alerts wo` and
  `ntfy token add controller` on the ntfy server. Use the resulting
  `tk_…` token in the private settings. On ntfy.sh configure access and a
  token on your account, then use `https://ntfy.sh`. Topic names can be
  guessed. Limit access through the service ACL rather than relying on the
  topic name. After enabling the channel, add it where needed, for example
  `security_alert: [mail, ntfy]`. Default priorities are info 3, warning 4
  and critical 5. Override them with `priority_map`.
- **Telegram.** Create a bot with BotFather, start a private bot conversation
  or add the bot to the intended group, and configure its ID as `chat_id`.
  Store the bot token privately. Enable Telegram and add it to each
  appropriate route, for example `backup: [telegram]`.

Explicit `allow_anonymous: true`, `allow_http: true` and
`tls_validate_certs.ntfy_notification: false` each produce an update-check
warning. HTTPS with certificate validation is the default.
Telegram retains `tls_validate_certs.telegram_notification` and
`telegram_update_check`. Homelab also honors its existing
`backup_telegram_notification` override.

Telegram and ntfy.sh are external services. Use a channel approved for the
customer's data and message content. ntfy can be hosted on infrastructure you
control.

`bin/control notify-test --channel ntfy --route security_alert` sends one
test notification. Omit `--route` to test an enabled channel by itself.
`bin/control update-check --check` checks configured channels without
sending a notification. ntfy's health endpoint checks reachability. It takes
an explicit test notification to verify write access to the topic.

Existing `telegram_bot_token`, `telegram_chat_id`, `script_jobs_mail_to`,
`script_jobs_smtp` and `script_security_channels` are read as migration
inputs. Explicit new settings override the corresponding old settings.
Configured legacy Telegram routes and the existing queue are retained.
The SQLite schema updates when a writer opens the database. A channel
acknowledges its own delivery, and failed deliveries are retried independently.

## Deutsch

`notification_channels` und `notification_routes` in den privaten
Controller-Variablen setzen. Dateien mit Passwort oder Token brauchen
Modus `0600`. Ausgerollte Windows-Dateien verwenden private ACLs. Für jede
Nachrichtenart ist `[mail]` Standard. Jeder Kanal ist einzeln abschaltbar.
Für jede beim Rollout benötigte Route muss mindestens ein Kanal fertig
eingerichtet sein. Das YAML-Beispiel steht im englischen Abschnitt.

Der Verteiler verarbeitet jeden Kanal unabhängig und merkt sich die
Zustellung je Kanal. Bleibt ein Kanal 900 Sekunden gestört, meldet der
Verteiler den Ausfall über die anderen Kanäle der Route. Die Schwelle lässt
sich mit `notification_outage_seconds` ändern. Der Status wird bei jedem
Versuch geprüft. Eine Erinnerung folgt frühestens nach sechs Stunden. Nach
der ersten erfolgreichen Zustellung endet die Störung und der Verteiler
reiht die Entwarnung ein. Statusmeldungen lösen keine weiteren
Statusmeldungen aus. Die Linux-Datenbank hat Modus `0600`. Windows nutzt
die privaten ACLs der Job-Datenbank. Die erste Meldung hängt vom nächsten
geplanten Versuch ab. Bei HTTP 429 wird `Retry-After` bis zu 30 Sekunden
berücksichtigt. Telegram setzt beim ersten unbestätigten Teil fort. Bei
einem Timeout mit unklarem Ausgang oder einem Abbruch zwischen Annahme
und lokaler Bestätigung kann sich der betroffene Teil wiederholen.

Shell-Skripte verwenden `send_notifications TITEL TEXT SCHWEREGRAD ntfy mail`.
Die private Warteschlange liegt in `NOTIFICATION_STATE_DB` oder unter
`$XDG_STATE_HOME/script-jobs/notifications.sqlite3`. Ohne `XDG_STATE_HOME`
gilt `$HOME/.local/state`. Für diesen Shell-Einstieg steuert
`NOTIFICATION_OUTAGE_SECONDS` die Schwelle. Beim gezielten Wiederholen
derselben Nachricht kann `NOTIFICATION_MESSAGE_ID` eine feste UUID
enthalten. Erneute Aufrufe arbeiten noch offene Zustellungen ab. Die
bisherigen Einzelkanal-Helfer sind weiter verwendbar.

- **Mail.** Empfänger und beim SMTP-Relay auch Absender eintragen.
  `auth: password` benötigt `username` und `password`. Linux unterstützt
  `starttls`, implizites `tls` und ausdrücklich gesetztes `none`.
  Windows unterstützt `starttls` und `none`. Ohne Relay verwendet Linux das
  vorhandene lokale `mail` oder `mailx`.
- **ntfy.** Auf dem eigenen Server einen Versandbenutzer anlegen, den
  anonymen Zugriff beschränken und für den vorgesehenen Topic nur Schreibrechte
  vergeben. Beispiel auf dem ntfy-Server mit
  `ntfy user add controller`, `ntfy access controller controller-alerts wo`
  und `ntfy token add controller`. Den erzeugten `tk_…`-Token privat
  hinterlegen. Bei ntfy.sh Zugriff und Token im Konto einrichten und
  `https://ntfy.sh` verwenden. Topic-Namen sind ratbar. Die Zugriffsrechte
  über die ACL absichern. Den aktivierten Kanal einer Route zuordnen, etwa
  `security_alert: [mail, ntfy]`. Die Prioritäten 3 für info, 4 für warning
  und 5 für critical lassen sich mit `priority_map` überschreiben.
- **Telegram.** Einen Bot über BotFather anlegen und den privaten Chat
  starten oder den Bot zur Zielgruppe hinzufügen. Bot-Token privat
  hinterlegen, die Chat-ID setzen und den Kanal aktivieren. Beispielroute
  `backup: [telegram]`.

`allow_anonymous: true`, `allow_http: true` und
`tls_validate_certs.ntfy_notification: false` melden im Update-Check jeweils
eine Warnung. HTTPS mit Zertifikatsprüfung ist Standard. Die bisherigen
Telegram-TLS-Schalter `telegram_notification` und `telegram_update_check`
gelten weiter. Homelab übernimmt auch `backup_telegram_notification`.

Telegram und ntfy.sh sind externe Dienste. Für Kunden den freigegebenen
Kanal passend zu Daten und Nachrichteninhalt wählen. ntfy lässt sich selbst
hosten.

`bin/control notify-test --channel ntfy --route security_alert` sendet
eine Testnachricht. Ohne `--route` prüft der Versandtest den ausgewählten
aktiven Kanal einzeln. `bin/control update-check --check` prüft die
konfigurierten Kanäle ohne Versand. Der ntfy-Health-Check belegt die
Erreichbarkeit. Ein ausdrücklicher Versandtest prüft das Schreibrecht auf
dem Topic.

Die alten Schlüssel `telegram_bot_token`, `telegram_chat_id`,
`script_jobs_mail_to`, `script_jobs_smtp` und `script_security_channels`
werden als Migrationseingaben übernommen. Explizite neue Einstellungen
haben Vorrang. Eingerichtete Telegram-Routen und die bestehende
Warteschlange bleiben erhalten. SQLite migriert beim ersten Öffnen durch
einen schreibenden Prozess. Kanäle bestätigen ihre Zustellung unabhängig
und wiederholen nur noch offene Zustellungen.
