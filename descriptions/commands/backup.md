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
    "bin/control.d/backup.json",
    "bin/control.d/backup.sh",
    "playbooks/backup/backup_all.yml",
    "playbooks/backup/tasks/host.yml",
    "playbooks/backup/tasks/preflight.yml",
    "playbooks/backup/tasks/commit.yml"
  ],
  "source_hashes": {
    "bin/control.d/backup.json": "b91c42e2bd3a355e2b603ce7dfa4674f5b6a0b18906e3b05d70a5d319f905e82",
    "bin/control.d/backup.sh": "3087920f6c6325d68062787ae82dcc501ed9c559dacba6d7bfa09d9214885950",
    "playbooks/backup/backup_all.yml": "915c5b50d1f2c03e0588bd1e2abb964d1287342d5ba4137751d359ca6455c21b",
    "playbooks/backup/tasks/host.yml": "1e33731f758d5238dd8974e2cfcb42030629a37113756fab2ee4fa39cae59b5a",
    "playbooks/backup/tasks/preflight.yml": "69be978afca3b65684693a5d8eb632ce18580e4faf7ae0a04f534d9e6408ef6b",
    "playbooks/backup/tasks/commit.yml": "f56f5b75c05bdcdb9e6bec17a6cb047c9e1a98801bf3c49371a7de30bd527d6e"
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
