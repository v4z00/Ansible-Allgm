# Test a notification channel

`bin/control notify-test --channel mail|ntfy|telegram [--route ROUTE]`
sends one test message using the active controller settings. With a route,
the channel must also belong to the route. A failed delivery returns a nonzero
exit status. [Settings and routes](../configurations/notifications.md)

<details>
<summary>Deutsch</summary>

# Benachrichtigungskanal testen

`bin/control notify-test --channel mail|ntfy|telegram [--route ROUTE]`
sendet eine Testnachricht mit den aktiven Controller-Einstellungen. Bei
angegebener Route muss der Kanal ihr zugeordnet sein. Eine fehlgeschlagene
Zustellung liefert einen Exit-Code ungleich null.
[Einstellungen und Routen](../configurations/notifications.md)

</details>

```json
{
  "schema_version": 1,
  "target": false,
  "fields": [
    {
      "id": "channel",
      "label": "Channel",
      "description": "Choose mail, ntfy or telegram.",
      "type": "string",
      "required": true,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--channel"
      }
    },
    {
      "id": "route",
      "label": "Route",
      "description": "Optional message type that must include the channel.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--route"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/notify-test.json",
    "bin/control.d/notify-test.sh",
    "scripts/control_notify.py"
  ],
  "source_hashes": {
    "bin/control.d/notify-test.json": "5d2a13fa53bc230fc180e12d996f134dfdf0e29bc028d2ca6aed30a4a344a67f",
    "bin/control.d/notify-test.sh": "97acac0dfe66db135eef11efb3844d7273050d26e738ae57756dc3ed08b4f9da",
    "scripts/control_notify.py": "8c336e88e99aa036d57233fc8ad538319dfa25b06f92b9e82f2c9dccc4a5caa4"
  },
  "i18n": {
    "en": {
      "title": "Test a notification channel",
      "description": "# Test a notification channel\n\n`bin/control notify-test --channel mail|ntfy|telegram [--route ROUTE]`\nsends one test message using the active controller settings. With a route,\nthe channel must also belong to the route. A failed delivery returns a nonzero\nexit status. [Settings and routes](../configurations/notifications.md)",
      "fields": {
        "channel": {
          "label": "Channel",
          "description": "Choose mail, ntfy or telegram."
        },
        "route": {
          "label": "Route",
          "description": "Optional message type that must include the channel."
        }
      }
    },
    "de": {
      "title": "Benachrichtigungskanal testen",
      "description": "# Benachrichtigungskanal testen\n\n`bin/control notify-test --channel mail|ntfy|telegram [--route ROUTE]`\nsendet eine Testnachricht mit den aktiven Controller-Einstellungen. Bei\nangegebener Route muss der Kanal ihr zugeordnet sein. Eine fehlgeschlagene\nZustellung liefert einen Exit-Code ungleich null.\n[Einstellungen und Routen](../configurations/notifications.md)",
      "fields": {
        "channel": {
          "label": "Kanal",
          "description": "Mail, ntfy oder Telegram wählen."
        },
        "route": {
          "label": "Route",
          "description": "Optionale Nachrichtenart, der der Kanal zugeordnet sein muss."
        }
      }
    }
  }
}
```
