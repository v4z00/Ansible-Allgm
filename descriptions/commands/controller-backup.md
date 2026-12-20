# Controller-Sicherung / Controller backup

`bin/control controller-backup --target /mnt/controller-backup` backs up local
inventory, settings, vault bytes, access files, add-on registrations/token files,
job state, Docker settings and GPO receipts. Add `--source` and `--fstype` to
check the expected mount identity. The optional settings are
`controller_backup_target`, `controller_backup_target_source` and
`controller_backup_target_fstype`. If they are missing from `group_vars/all/settings.yml`,
they and `controller_backup_smb_group_access` and the retention settings can come
from the private supplement `.local/controller-settings.yml`
([details](../configurations/controller-local-settings.md)); an overlap stops the
command without printing values. The backup includes that file (category
`settings`, mode `0600`), and a restore writes it back privately. The command
reports the new backup by name only, without the mount path. The helper holds the exact verified mount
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

For the regular scheduled command, add `--rotate`. A successful run records
the automatic backup in a private local ledger, verifies the eligible backups
against that ledger, and keeps at least the newest good backup. Run the same
command with `--retention-preview` instead of `--rotate` to see the policy,
protected backups, candidates and errors without collecting or deleting data.
Manual backups, backups of another controller or mount, and old backups without
the appropriate local receipt are never enrolled automatically. A verification
error blocks deletion.

Set `controller_backup_retention: {days: 30, weeks: 12, months: 12}` to override
the policy. Otherwise `backup_retention.controller`, `backup_retention.scripts`
(legacy), and `backup_retention.default` take precedence over the built-in
30-day, 12-week, 12-month policy in that order. The weekly and monthly buckets
include their current periods. `controller_backup_retention_enabled: false`
disables rotation even with `--rotate`; if unset, the shared
`backup_retention_enabled` switch applies.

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
    },
    {
      "id": "rotate",
      "label": "Automatische Aufbewahrung",
      "description": "Erfolgreiche automatische Sicherung belegen und belegte ältere Stände bereinigen.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--rotate"
      }
    },
    {
      "id": "retention_preview",
      "label": "Aufbewahrungsvorschau",
      "description": "Aufbewahrung ohne Sicherung oder Löschung anzeigen; alternativ zu --rotate.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--retention-preview"
      }
    }
  ],
  "sources": [
    "bin/control.d/controller-backup.json",
    "bin/control.d/controller-backup.sh",
    "scripts/controller_backup.py",
    "scripts/controller_local_settings.py",
    "scripts/backup_retention.py",
    "artifacts/script-library/lib/python/backup_target.py"
  ],
  "source_hashes": {
    "bin/control.d/controller-backup.json": "b11f2c0b14518b36f3267e0c82787b828389d83eb98057f52eba91a3d634cfbe",
    "bin/control.d/controller-backup.sh": "1e2d0e7d6f1c29ea0d3425340c469f8513db9ba67a97b5b2b4bd8d5dd09974dc",
    "scripts/controller_backup.py": "b5c4a16a5d8650161d9f1a3eb3a8c50b87162b6e10c86e56d088722daaf57c3b",
    "artifacts/script-library/lib/python/backup_target.py": "b7a005e5e800289359d61fa7bd3fb964840087f4f038449822a4c18e904d122e",
    "scripts/backup_retention.py": "9ca90b0922e95541720b98fd875577ad4e6a05bf9ebe69f5044510771d8d899e",
    "scripts/controller_local_settings.py": "61239d1e3e8512ff2625d64804b46a2bbe75cd82f64644a9df1844204f4dc2db"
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
        },
        "rotate": {
          "label": "Automatische Aufbewahrung",
          "description": "Erfolgreichen Planlauf belegen und bereinigen."
        },
        "retention_preview": {
          "label": "Aufbewahrungsvorschau",
          "description": "Belegte Stände nur prüfen und anzeigen."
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
        },
        "rotate": {
          "label": "Automatic retention",
          "description": "Record a successful scheduled backup and apply verified retention."
        },
        "retention_preview": {
          "label": "Retention preview",
          "description": "Check and list backups without writing."
        }
      }
    }
  }
}
```

</details>
