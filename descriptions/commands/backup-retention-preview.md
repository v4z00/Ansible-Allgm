# Aufbewahrungsvorschau / Retention preview

`bin/control backup-retention-preview --limit HOST -e backup_preview_kind=certificates`
reads and verifies the current [host backups](backup.md). It shows which archives
would stay, be protected from deletion, or qualify for deletion. It creates no
marker, archive or lockfile and removes nothing.
With the SMB opt-in, only automatic backups that match their private local
receipts for this controller, mount, host and kind can become candidates.
Unregistered backups stay protected and a receipt or integrity error blocks
deletion. For the controller itself run
`bin/control controller-backup --retention-preview`.

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "backup-retention-preview",
  "title": "Backup-Aufbewahrung prüfen",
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
      "id": "extra_vars",
      "label": "Zusätzliche Variablen",
      "description": "Optional backup_preview_kind=KIND angeben.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "-e"
      }
    }
  ],
  "sources": [
    "bin/control.d/backup-retention-preview.json",
    "bin/control.d/backup-retention-preview.sh",
    "playbooks/backup/preview_retention.yml",
    "playbooks/backup/tasks/commit.yml"
  ],
  "source_hashes": {
    "bin/control.d/backup-retention-preview.json": "72ad559b2ea8075e46722e0dfbe62549c89484879a861616124a39e985102c5f",
    "bin/control.d/backup-retention-preview.sh": "8d5ede896972373087610aba2ddb1f5fde058124f014aa7063051ade73e6d279",
    "playbooks/backup/preview_retention.yml": "a004073b8204ff64dcafff4d1df98347d795533734dcd155a6e2a802d8dcde93",
    "playbooks/backup/tasks/commit.yml": "7644c980287b8cdaab6e15407a05f145a99e633a06c9602f0364adc431efe057"
  },
  "i18n": {
    "de": {
      "title": "Backup-Aufbewahrung prüfen",
      "description": "Behaltene, geschützte und löschbare Archive nur anzeigen.",
      "fields": {
        "limit": {
          "label": "Ziel",
          "description": "Inventar-Hosts oder -Gruppen."
        },
        "extra_vars": {
          "label": "Variablen",
          "description": "Optional backup_preview_kind=KIND angeben."
        }
      }
    },
    "en": {
      "title": "Preview backup retention",
      "description": "Report retained, protected and eligible archives without writing.",
      "fields": {
        "limit": {
          "label": "Target",
          "description": "Inventory hosts or groups."
        },
        "extra_vars": {
          "label": "Extra variables",
          "description": "Optionally set backup_preview_kind=KIND."
        }
      }
    }
  }
}
```

</details>
