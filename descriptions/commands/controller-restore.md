# Controller-Wiederherstellung / Restore controller data

Run `bin/control controller-restore DIR` to check a trusted, private backup
and preview changes. Add `--apply` only after review. Use
`--category gpo_receipts` to restore only the GUID receipts, and include the
same category in the preview. Replaced files are saved in the private
`.local/controller-restore/` directory. Restored regular controller files
grant no group or other access. Use the backup owner and the intended controller
and account mapping. This command restores local data; it does not install code,
change domain GPOs, or restart services.

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "controller-restore",
  "title": "Controller-Daten wiederherstellen",
  "documented": true,
  "fields": [
    {
      "id": "directory",
      "label": "Sicherung",
      "description": "Verzeichnis der geprüften Sicherung.",
      "type": "string",
      "required": true,
      "sensitive": false,
      "binding": {
        "kind": "positional",
        "name": "directory"
      }
    },
    {
      "id": "apply",
      "label": "Schreiben",
      "description": "Geprüfte Vorschau übernehmen.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--apply"
      }
    },
    {
      "id": "category",
      "label": "Kategorie",
      "description": "Optional beispielsweise nur gpo_receipts wiederherstellen.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--category"
      }
    }
  ],
  "sources": [
    "bin/control.d/controller-restore.json",
    "bin/control.d/controller-restore.sh",
    "scripts/controller_backup.py"
  ],
  "source_hashes": {
    "bin/control.d/controller-restore.json": "1f9ac242b428b50aa0e6098613266679268221ee7c274e262b99c56682fa5569",
    "bin/control.d/controller-restore.sh": "b1d4415bd93491701d5bbf61933ac303d6fdac24218b4f3435d6b1dd76324589",
    "scripts/controller_backup.py": "b1bbc61b17c6d65666e8bcfcd0f5526d32c12401a0e79ac31f03bb85f0068408"
  },
  "i18n": {
    "de": {
      "title": "Controller-Daten wiederherstellen",
      "description": "Sicherung prüfen und Änderungen zuerst als Vorschau anzeigen.",
      "fields": {
        "directory": {
          "label": "Sicherung",
          "description": "Verzeichnis der Sicherung."
        },
        "apply": {
          "label": "Schreiben",
          "description": "Geprüfte Vorschau übernehmen."
        },
        "category": {
          "label": "Kategorie",
          "description": "Optional auf eine Kategorie wie gpo_receipts beschränken."
        }
      }
    },
    "en": {
      "title": "Restore controller data",
      "description": "Verify the backup and preview changes before applying them.",
      "fields": {
        "directory": {
          "label": "Backup",
          "description": "Backup directory."
        },
        "apply": {
          "label": "Apply",
          "description": "Write the reviewed changes."
        },
        "category": {
          "label": "Category",
          "description": "Optionally restore only a category such as gpo_receipts."
        }
      }
    }
  }
}
```

</details>
