# Send an operations notification

`playbooks/maintenance/notify.yml` queues the controller's update message
using the `update_notice` route. The default channel is mail. Existing
Telegram-only operation notifications keep their prior channel and TLS
settings. Updating a job-based controller can also enable this route on
explicit setup with the new notification settings.

[Notification settings](../configurations/notifications.md)

<details>
<summary>Deutsch</summary>

# Betriebsmeldung versenden

`playbooks/maintenance/notify.yml` nutzt die Route `update_notice` in der
Controller-Warteschlange. Standard ist Mail. Bestehende reine
Telegram-Meldungen übernehmen Kanal und TLS-Einstellungen. Bei eingerichtetem
Jobcontroller kann die Route über die neuen Benachrichtigungseinstellungen
und erneutes Controller-Setup aktiviert werden.

[Benachrichtigungseinstellungen](../configurations/notifications.md)

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "playbook",
  "ref": "playbooks/maintenance/notify.yml",
  "title": "Playbook playbooks/maintenance/notify.yml",
  "documented": false,
  "fields": [],
  "constraints": [],
  "sources": [
    "playbooks/maintenance/notify.yml"
  ],
  "source_hashes": {
    "playbooks/maintenance/notify.yml": "4ae6553c5df35721f282ba1cbafe937747fb817fb427335730f7f96db921be29"
  },
  "i18n": {
    "de": {
      "title": "Playbook playbooks/maintenance/notify.yml",
      "description": "# Betriebsmeldung versenden\n\n`playbooks/maintenance/notify.yml` nutzt die Route `update_notice` in der\nController-Warteschlange. Standard ist Mail. Bestehende reine\nTelegram-Meldungen übernehmen Kanal und TLS-Einstellungen. Bei eingerichtetem\nJobcontroller kann die Route über die neuen Benachrichtigungseinstellungen\nund erneutes Controller-Setup aktiviert werden.\n\n[Benachrichtigungseinstellungen](../configurations/notifications.md)",
      "fields": {}
    },
    "en": {
      "title": "Playbook playbooks/maintenance/notify.yml",
      "description": "# Send an operations notification\n\n`playbooks/maintenance/notify.yml` queues the controller's update message\nusing the `update_notice` route. The default channel is mail. Existing\nTelegram-only operation notifications keep their prior channel and TLS\nsettings. Updating a job-based controller can also enable this route on\nexplicit setup with the new notification settings.\n\n[Notification settings](../configurations/notifications.md)",
      "fields": {}
    }
  }
}
```

</details>
