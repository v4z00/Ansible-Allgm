# Controller-Wiederherstellung / Restore controller data

Run `bin/control controller-restore DIR` to check a trusted, private backup
and preview changes. Add `--apply` only after review. Use
`--category gpo_receipts` to restore only the GUID receipts, and include the
same category in the preview. Replaced files are saved in the private
`.local/controller-restore/` directory. Restored regular controller files
grant no group or other access. Use the backup owner and the intended controller
and account mapping. This command restores local data; it does not install code,
change domain GPOs, or restart services.

For a backup created with the explicit SMB exception, run as root with
`--smb-group-access` and either `--receipt BELEG` or `--manifest-sha256 HEX`.
The backup writes a private receipt under
`~/.local/state/ansible-allgm/controller-backup/<backup>.json` outside the share.
The receipt supplies only the manifest hash; it does not select restore
destinations. An SMB receipt or a receipt on the backup filesystem is refused.
Use the SHA-256 of `manifest.json` from an independently trusted record if no
local receipt is available. The manifest on the share is not itself a trust
source; the independently verified manifest binds the archive and restore
metadata. Supply the same proof to preview and restore, even after copying
an SMB backup to private local storage.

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
    },
    {
      "id": "smb_group_access",
      "label": "SMB-Gruppenzugriff",
      "description": "Root:root-SMB-Sicherung mit unabhängigem Manifest-Hash prüfen.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--smb-group-access"
      }
    },
    {
      "id": "manifest_sha256",
      "label": "Manifest-Hash",
      "description": "Unabhängig aufbewahrter SHA-256 des Manifests; alternativ einen lokalen Beleg angeben.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--manifest-sha256"
      }
    },
    {
      "id": "receipt",
      "label": "Lokaler Beleg",
      "description": "Geschützter lokaler Beleg außerhalb des Sicherungsdatenträgers.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--receipt"
      }
    }
  ],
  "sources": [
    "bin/control.d/controller-restore.json",
    "bin/control.d/controller-restore.sh",
    "scripts/controller_backup.py"
  ],
  "source_hashes": {
    "bin/control.d/controller-restore.json": "95fe0cbfd3a51f9ef8ddc2f4dae89af0d297a618673b1118b78b2006b1855ded",
    "bin/control.d/controller-restore.sh": "b1d4415bd93491701d5bbf61933ac303d6fdac24218b4f3435d6b1dd76324589",
    "scripts/controller_backup.py": "6d6f710e5a506bb435dd358d7dea36f727a6d52ae976a5cf211ccb068eb3fbc7"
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
        },
        "smb_group_access": {
          "label": "SMB-Gruppenzugriff",
          "description": "Root:root-SMB-Sicherung mit unabhängigem Manifest-Hash prüfen."
        },
        "manifest_sha256": {
          "label": "Manifest-Hash",
          "description": "Unabhängig aufbewahrter SHA-256 des Manifests."
        },
        "receipt": {
          "label": "Lokaler Beleg",
          "description": "Geschützter lokaler Beleg außerhalb des Sicherungsdatenträgers."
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
        },
        "smb_group_access": {
          "label": "SMB group access",
          "description": "Verify a root:root SMB backup against an independent manifest hash."
        },
        "manifest_sha256": {
          "label": "Manifest hash",
          "description": "Independently retained SHA-256 of the backup manifest."
        },
        "receipt": {
          "label": "Local receipt",
          "description": "Private local receipt outside the backup filesystem."
        }
      }
    }
  }
}
```

</details>
