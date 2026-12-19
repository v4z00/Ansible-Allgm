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
Automatic retention for this opt-in uses private local receipts under
`~/.local/state/ansible-allgm/backup-rotation`, scoped to the controller, mount,
host and kind. It verifies both the manifest and the payload independently
and keeps at least the newest good backup. Older backups without a receipt,
manual backups and foreign paths are protected; invalid recorded data blocks
deletion. For a test with no deletion or aging of the test backup, set
`backup_retention_enabled: false`. Use the host retention preview before
enabling production schedules. Site policies in `backup_retention` override
the built-in schedules.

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
    "scripts/backup_smb.py",
    "scripts/backup_retention.py"
  ],
  "source_hashes": {
    "bin/control.d/backup.json": "f5123a53d402a079ef97be1ff1a80ea93a4923b116e2cc738d9bdcded6c54d02",
    "bin/control.d/backup.sh": "3087920f6c6325d68062787ae82dcc501ed9c559dacba6d7bfa09d9214885950",
    "playbooks/backup/backup_all.yml": "9ad922683d2fd9ce3f0ca35638d34a8d490fc6738c27c80b87b824611f328cca",
    "playbooks/backup/tasks/host.yml": "1e33731f758d5238dd8974e2cfcb42030629a37113756fab2ee4fa39cae59b5a",
    "playbooks/backup/tasks/preflight.yml": "f01a42383aee164e483f51dc8989b682845662a588964be0e6ae51f6fcfea375",
    "playbooks/backup/tasks/commit.yml": "ed71e438e4420282fe7c7899e72ffea5b8cf9e2f43d18c33dd01e00207e5c852",
    "scripts/backup_smb.py": "c0bd4c0a358bcb5f8fd3d091814af06d32831f944b60ae789cb069350923ed51",
    "scripts/backup_retention.py": "9ca90b0922e95541720b98fd875577ad4e6a05bf9ebe69f5044510771d8d899e"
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
