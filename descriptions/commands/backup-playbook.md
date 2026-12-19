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
      "required": false,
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
    "bin/control.d/backup-playbook.json": "fa3a3696a0b9cd7270ff61f985ff542b48a1eb41c93a72399d2499e9852d46ab",
    "bin/control.d/backup-playbook.sh": "84e97659d11b0aa4640022280eaf3a981f85178a24d9d7cc52e9633e4b384c1e",
    "playbooks/backup/backup_all.yml": "915c5b50d1f2c03e0588bd1e2abb964d1287342d5ba4137751d359ca6455c21b"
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
