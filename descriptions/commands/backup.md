# Linux-Host-Sicherungen / Linux host backups

Enable `features.backup: true` and set `backup_root` to the exact mount point on
the controller. Optionally require `backup_target_source` and
`backup_target_fstype`. The installed Allgm script library supplies the mount
checker; set `backup_controller_library_root` to use another deployed copy.

Select the kinds and sources in each host's private inventory:

```yaml
host_backup_kinds: [certificates, bond-monitor]
host_backup_paths:
  certificates: [/etc/ssl/local]
  bond-monitor: [/etc/bond-monitor]
```

`bin/control backup --limit HOST --check` lists the selected hosts. Remove
`--check` to collect archives and send the configured completion report.
`backup-full` is an alias. Failed sources or destinations do not stop
independent backups. Retention uses `backup_retention` (`days`, `weeks`,
`months`, per kind) and `backup_retention_enabled`. It removes only verified
owned archives after confirming the new archive. Run
[backup-retention-preview](backup-retention-preview.md) for the read-only
list of retained, protected and eligible archives.

For an existing CIFS share that presents backups as `root:root` with group
access, explicitly set `backup_smb_group_access: true`, the exact
`backup_target_source`, and `backup_target_fstype: cifs`. The controller must
run as root and the opened mount must be `root:root` with mode `0770`. Backup
files and directories may have root group permissions, but not other or
special permission bits. This applies to Linux and add-ons using the same
publisher. Local staging stays private, and backup contents are written
unencrypted. On SMB, a new directory is reserved without overwriting anything;
`manifest.json` marks completion after the payload is written and verified.
Automatic retention is disabled on CIFS/SMB because a manifest on the share
cannot establish authority to delete an existing backup.

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "backup",
  "title": "Linux-Hosts sichern",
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
    "bin/control.d/backup.json",
    "bin/control.d/backup.sh",
    "playbooks/backup/backup_all.yml",
    "playbooks/backup/tasks/host.yml",
    "playbooks/backup/tasks/preflight.yml",
    "playbooks/backup/tasks/commit.yml",
    "scripts/backup_smb.py"
  ],
  "source_hashes": {
    "bin/control.d/backup.json": "f5123a53d402a079ef97be1ff1a80ea93a4923b116e2cc738d9bdcded6c54d02",
    "bin/control.d/backup.sh": "3087920f6c6325d68062787ae82dcc501ed9c559dacba6d7bfa09d9214885950",
    "playbooks/backup/backup_all.yml": "9ad922683d2fd9ce3f0ca35638d34a8d490fc6738c27c80b87b824611f328cca",
    "playbooks/backup/tasks/host.yml": "1e33731f758d5238dd8974e2cfcb42030629a37113756fab2ee4fa39cae59b5a",
    "playbooks/backup/tasks/preflight.yml": "f01a42383aee164e483f51dc8989b682845662a588964be0e6ae51f6fcfea375",
    "playbooks/backup/tasks/commit.yml": "c63bca899b3f7f632a3df4bdce2c3991c754052d2c55b2f058f9b81662270254",
    "scripts/backup_smb.py": "9d8f4ecd34c8826a15085d1ba513068ad2fad5ec8b2efd8560bdc8b3c5d406c8"
  },
  "i18n": {
    "de": {
      "title": "Linux-Hosts sichern",
      "description": "Ausgewählte Host-Konfigurationen sichern und das Ergebnis melden.",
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
      "title": "Back up Linux hosts",
      "description": "Archive selected Linux host configurations and report the outcome.",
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
