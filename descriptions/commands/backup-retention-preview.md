# Aufbewahrungsvorschau / Retention preview

`bin/control backup-retention-preview --limit HOST -e backup_preview_kind=certificates`
reads and verifies the current [host backups](backup.md). It shows which archives
would stay, be protected from deletion, or qualify for deletion. It creates no
marker, archive or lockfile and removes nothing.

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
      "required": false,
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
    "bin/control.d/backup-retention-preview.json": "d95b0cb27d7d7072a1336f2b2b818363604e22c58d2eee9681e889d256c28798",
    "bin/control.d/backup-retention-preview.sh": "8d5ede896972373087610aba2ddb1f5fde058124f014aa7063051ade73e6d279",
    "playbooks/backup/preview_retention.yml": "3555a750799f83f257d700a86689660fa68afd2518a13e80c32050090e0d9a01",
    "playbooks/backup/tasks/commit.yml": "f56f5b75c05bdcdb9e6bec17a6cb047c9e1a98801bf3c49371a7de30bd527d6e"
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
