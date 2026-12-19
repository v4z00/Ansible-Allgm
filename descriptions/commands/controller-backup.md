# Controller-Sicherung / Controller backup

`bin/control controller-backup --target /mnt/controller-backup` backs up local
inventory, settings, vault bytes, access files, add-on registrations/token files,
job state, Docker settings and GPO receipts. Add `--source` and `--fstype` to
check the expected mount identity. The optional settings are
`controller_backup_target`, `controller_backup_target_source` and
`controller_backup_target_fstype`. The helper holds the exact verified mount
open while it writes. Inventory links to `../group_vars` and `../host_vars`
are preserved. The backup directory is private (`0700`), with archive and
manifest at `0600`. The archive contains credentials and is not encrypted by
this command. Store it on protected media. [Restore](controller-restore.md)
shows the plan without writing by default.

For an SMB mount that presents files and directories as `root:root` with
group access and does not honor `chmod`, explicitly set
`controller_backup_smb_group_access: true` or pass `--smb-group-access`.
Supply the exact expected source (for example `--source //nas.example.invalid/controller-backups`)
and `--fstype cifs`, or configure their equivalents. The exception accepts
only UID/GID `0:0` and no permissions for other users. The default privacy
checks still apply everywhere else. The archive is written directly to SMB
without encryption or a mount change; SMB server permissions must protect
it. Keep the reported manifest hash separately from that share for restore.

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "controller-backup",
  "title": "Controller sichern",
  "documented": true,
  "fields": [
    {
      "id": "target",
      "label": "Mountpunkt",
      "description": "Exakter Sicherungsmountpunkt.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--target"
      }
    },
    {
      "id": "source",
      "label": "Mountquelle",
      "description": "Erwartete Quellangabe aus Linux mountinfo.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--source"
      }
    },
    {
      "id": "fstype",
      "label": "Dateisystemtyp",
      "description": "Erwarteter Linux-Dateisystemtyp.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--fstype"
      }
    },
    {
      "id": "smb_group_access",
      "label": "SMB-Gruppenzugriff",
      "description": "Explizite Ausnahme für root:root am exakt gebundenen CIFS-Ziel.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--smb-group-access"
      }
    }
  ],
  "sources": [
    "bin/control.d/controller-backup.json",
    "bin/control.d/controller-backup.sh",
    "scripts/controller_backup.py",
    "artifacts/script-library/lib/python/backup_target.py"
  ],
  "source_hashes": {
    "bin/control.d/controller-backup.json": "34db6746b76386127f9768df068696f6c78ff2e01d5007fc74c35a053a652821",
    "bin/control.d/controller-backup.sh": "1e2d0e7d6f1c29ea0d3425340c469f8513db9ba67a97b5b2b4bd8d5dd09974dc",
    "scripts/controller_backup.py": "d20a72e91e10acdc8b763582b24a974e06c839dd78a4e322fb88165ab78bb74f",
    "artifacts/script-library/lib/python/backup_target.py": "5987f95385fbdff2f49c21c5ea14a7be8d006e9cb26d5b1db7df9f0604bb342f"
  },
  "i18n": {
    "de": {
      "title": "Controller sichern",
      "description": "Private Controller-Daten ausschließlich am geprüften Mount sichern. Das Archiv enthält Zugangsdaten.",
      "fields": {
        "target": {
          "label": "Mountpunkt",
          "description": "Exakter Sicherungsmountpunkt."
        },
        "source": {
          "label": "Mountquelle",
          "description": "Erwartete Quelle gemäß Linux mountinfo."
        },
        "fstype": {
          "label": "Dateisystemtyp",
          "description": "Erwarteter Dateisystemtyp."
        },
        "smb_group_access": {
          "label": "SMB-Gruppenzugriff",
          "description": "Explizite Ausnahme für root:root am exakt gebundenen CIFS-Ziel."
        }
      }
    },
    "en": {
      "title": "Back up the controller",
      "description": "Store private controller data on a verified mount. The archive contains credentials.",
      "fields": {
        "target": {
          "label": "Mount point",
          "description": "Exact backup mount point."
        },
        "source": {
          "label": "Mount source",
          "description": "Expected source as shown by Linux mountinfo."
        },
        "fstype": {
          "label": "Filesystem type",
          "description": "Expected filesystem type."
        },
        "smb_group_access": {
          "label": "SMB group access",
          "description": "Explicit root:root exception for an exactly matched CIFS destination."
        }
      }
    }
  }
}
```

</details>
