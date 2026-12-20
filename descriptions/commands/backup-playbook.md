# Host-Sicherungen ohne getrennte Meldung / Backup playbook

`bin/control backup-playbook --limit HOST [--check]` uses the same host
selection, mount checks and retention as [backup](backup.md), without a
separate operation notification. `--check` lists the selected hosts.

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "backup-playbook",
  "title": "Host-Sicherungsplaybook",
  "documented": true,
  "fields": [
    {
      "id": "limit",
      "label": "Ziel",
      "description": "Inventar-Hosts oder -Gruppen.",
      "type": "string",
      "required": true,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--limit"
      }
    },
    {
      "id": "check",
      "label": "Vorschau",
      "description": "Nur ausgewählte Hosts anzeigen.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--check"
      }
    }
  ],
  "sources": [
    "bin/control.d/backup-playbook.json",
    "bin/control.d/backup-playbook.sh",
    "playbooks/backup/backup_all.yml"
  ],
  "source_hashes": {
    "bin/control.d/backup-playbook.json": "bf32ae104c71d80a06bf052d190726b928c087e4dd688595985721a220b40cf5",
    "bin/control.d/backup-playbook.sh": "84e97659d11b0aa4640022280eaf3a981f85178a24d9d7cc52e9633e4b384c1e",
    "playbooks/backup/backup_all.yml": "17766fe3b281af9bd162931b73c0dd9408e56908be0a3d3e41c36fc3eb0cb59f"
  },
  "i18n": {
    "de": {
      "title": "Host-Sicherungsplaybook",
      "description": "Linux-Hosts ohne getrennte Abschlussmeldung sichern.",
      "fields": {
        "limit": {
          "label": "Ziel",
          "description": "Inventar-Hosts oder -Gruppen."
        },
        "check": {
          "label": "Vorschau",
          "description": "Nur ausgewählte Hosts anzeigen."
        }
      }
    },
    "en": {
      "title": "Host backup playbook",
      "description": "Back up Linux hosts without a separate completion notification.",
      "fields": {
        "limit": {
          "label": "Target",
          "description": "Inventory hosts or groups."
        },
        "check": {
          "label": "Preview",
          "description": "Only list selected hosts."
        }
      }
    }
  }
}
```

</details>
