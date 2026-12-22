# Linux-Host-Sicherungen / Linux host backups

Enable `features.backup: true` and set `backup_root` to the exact mount point on
the controller. Optionally require `backup_target_source` and
`backup_target_fstype`. The installed Allgm script library supplies the mount
checker; set `backup_controller_library_root` to use another deployed copy.

The backup groups of the inventory decide the default kinds:

| Group | Kind | Sources |
|---|---|---|
| `all_linux_systems` | `cron` | built-in cron files |
| `all_script_hosts` | `fstab`, `scripts` | `/etc/fstab`, `script_path` (default `/scripte`) |
| `checkmk_proxmox_hosts` | `root` | `/root` |
| `bond_monitor_backup_hosts` | `bond-monitor` | `bond_monitor_backup_paths` |
| `certificate_backup_hosts` | `certificates` | `certificate_backup_paths` (archives below `Cert/autobackup`) |

Absent or empty groups select nothing. A host outside `all_linux_systems`
receives only the kinds of its backup groups (no `cron`) when `--limit`
selects it, for example `--limit all`. Missing or invalid group paths, paths
that differ from `host_backup_paths` for the same kind, and a
`host_backup_kinds` that omits the kind of `bond_monitor_backup_hosts` or
`certificate_backup_hosts` stop only that kind and are reported as failures;
the other kinds continue. A host whose own `features` map has no `backup`
switch follows the controller's `features.backup`; an explicit `false` for a
selected host of a backup group is reported.

An existing `playbooks/backup/vars/settings.yml` of the earlier stand-alone
backup playbooks is still read, privately and without output, by the shared
backup defaults (Linux backups, retention preview, `--coverage` and add-on
collectors such as OpenWrt). Only `backup_root`, `backup_retention`,
`backup_retention_enabled`, `bond_monitor_backup_paths`,
`certificate_backup_paths`, `openwrt_backup_user`, `backup_remote_python`,
`backup_controller_python` and `script_path` are used, and only where the
inventory and `.local/controller-settings.yml` leave them unset; identical
resolved values are accepted. `controller_backup_paths` has no effect
(`controller-backup` replaces it). Other keys, unresolvable or invalid values,
differing values and a file that is a link, not regular, group/other-writable
(also its folder) or owned by another account are refused for every kind of the
host. `backup_target_source`, `backup_target_fstype` and
`backup_smb_group_access` for a target taken from this file belong in the
inventory or `.local/controller-settings.yml`; the mount check then verifies
that exact target.

Additional kinds and sources can be set in each host's private inventory:

```yaml
host_backup_kinds: [certificates, bond-monitor]
host_backup_paths:
  certificates: [/etc/ssl/local]
  bond-monitor: [/etc/bond-monitor]
```

`bin/control backup --limit HOST --check` lists the selected hosts.
`bin/control backup --limit TARGETS --coverage` evaluates exactly the hosts,
kinds and sources of the same backup call without contacting a host, checking
or writing the mount, creating archives, log files or job records. It prints
only counts, kind names and fixed reasons, never host names, paths or values:
expected backup targets outside `--limit`, unknown names in `--limit`, kinds
that cannot be planned, explicitly disabled hosts, empty backup groups
(expected skip), how many targets use `playbooks/backup/vars/settings.yml`, and
`legacy_backup_vars_file_not_loaded` when that file is refused. Exit 0 means complete coverage, 1 a gap, 2 an
evaluation or usage error. Only `--limit` and `-i` are accepted. Remove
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
    },
    {
      "id": "coverage",
      "label": "Abdeckung prüfen",
      "description": "Nur Ziel- und Quellenauswahl zählen, ohne Hostkontakt oder Schreiben.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--coverage"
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
    "scripts/backup_retention.py",
    "playbooks/backup/coverage.yml",
    "playbooks/backup/filter_plugins/backup_selection.py"
  ],
  "source_hashes": {
    "bin/control.d/backup.json": "20601fcd4be71929a3ba9e97f15ffcb06c8987035666942985072ef1d9b60417",
    "bin/control.d/backup.sh": "4635ee542fc80cc2360a4fd60190c9180a42939cef09a295b53b638b0d7314e9",
    "playbooks/backup/backup_all.yml": "17766fe3b281af9bd162931b73c0dd9408e56908be0a3d3e41c36fc3eb0cb59f",
    "playbooks/backup/tasks/host.yml": "a15fc07577e9f287edf22d8ccf31085fefaaf34d8b89c1dfa7f1ae99dec2e0b3",
    "playbooks/backup/tasks/preflight.yml": "dee4d7d0d4044a4971218e7decf0df4c9c8b1d3322490e32b93c48064a7c3fa1",
    "playbooks/backup/tasks/commit.yml": "7644c980287b8cdaab6e15407a05f145a99e633a06c9602f0364adc431efe057",
    "scripts/backup_smb.py": "c0bd4c0a358bcb5f8fd3d091814af06d32831f944b60ae789cb069350923ed51",
    "scripts/backup_retention.py": "9ca90b0922e95541720b98fd875577ad4e6a05bf9ebe69f5044510771d8d899e",
    "playbooks/backup/coverage.yml": "1c15ca39c95bd36fe961d9fe4187d001bef9974414b2b1f84b0495ffd78719eb",
    "playbooks/backup/filter_plugins/backup_selection.py": "f8264c486ad13a101f66e95c5b8612a92db2763b57fa029cae795ac1fa504e8b"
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
        },
        "coverage": {
          "label": "Abdeckung prüfen",
          "description": "Ziele, Arten und Quellen wie beim Backup nur zählen; kein Hostkontakt, nichts geschrieben."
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
        },
        "coverage": {
          "label": "Check coverage",
          "description": "Count targets, kinds and sources like the backup; no host contact, nothing written."
        }
      }
    }
  }
}
```

</details>
