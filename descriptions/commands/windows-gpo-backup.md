# Back up explicitly named domain GPOs

Select the configured writer with `--limit HOST`. The command previews by
default. Supply `--backup` to write native backups to the protected
`windows_gpo_backup_root` directory on the writer. It prints each backup ID
for recovery.

Set `windows_gpo_backup_names` in private host variables to select exact
existing display names. If the list is empty, the enabled GPO workflow uses
the configured profiles with the Ansible prefix and declared settings.
Existence-only references and separately managed policies are outside this
default selection.

```yaml
windows_gpo_backup_names:
  - 'An example existing policy'
```

Backup is a separate workflow and never imports or changes policy settings,
links or ownership.

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "windows-gpo-backup",
  "title": "Ausdrücklich ausgewählte Domänen-GPOs sichern",
  "documented": true,
  "fields": [
    {
      "id": "limit",
      "label": "Target",
      "description": "Inventory host or group.",
      "type": "string",
      "required": true,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--limit"
      },
      "completion": {
        "source": "inventory.targets"
      }
    },
    {
      "id": "check",
      "label": "Nur Vorschau",
      "description": "Ansible-Check-Mode anfordern. Den Umfang bestimmt das Playbook.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--check"
      }
    },
    {
      "id": "backup",
      "label": "Write backups",
      "description": "Write the selected native backups.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--backup"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/windows-gpo-backup.json",
    "bin/control.d/windows-gpo-backup.sh",
    "lib/control/helpers.sh",
    "playbooks/windows/gpo_backup.yml",
    "roles/windows_gpo/tasks/backup.yml",
    "roles/windows_gpo/files/Backup-NamedGpo.ps1"
  ],
  "source_hashes": {
    "bin/control.d/windows-gpo-backup.json": "36e323cd2c9261a8e35f0c95bc115885b69eaec7903cd64d8508763a84fc3180",
    "bin/control.d/windows-gpo-backup.sh": "970a9a3cec2f7c8f81b38f2c60813f2368d21f8001142993956c32e7f3c5eb54",
    "lib/control/helpers.sh": "0e85c228bff745eb7ca81fa523a35588d5e935b83a976a66844f738ee119de6b",
    "playbooks/windows/gpo_backup.yml": "c27dd4392381ab3497aff3517b735192cbc92ee6bbd81ff8f0da9687c0e8eacb",
    "roles/windows_gpo/tasks/backup.yml": "e1c0565c708fe58d49379fafbf8ed8e772e04270625b2e4a3ef39bbb9d360525",
    "roles/windows_gpo/files/Backup-NamedGpo.ps1": "82c32258c9072e4dc4e2169f105f94a1909c5b470ba383bc5f85fa72e2f17cd0"
  },
  "i18n": {
    "en": {
      "title": "Back up explicitly named domain GPOs",
      "description": "Preview by default. Use --backup to write the explicitly configured GPO backups.",
      "fields": {
        "limit": {
          "label": "Target",
          "description": "Inventory host or group."
        },
        "backup": {
          "label": "Write backups",
          "description": "Preview by default. Use --backup to write the explicitly configured GPO backups."
        },
        "check": {
          "label": "Check mode",
          "description": "Request Ansible check mode. Coverage depends on the playbook."
        }
      }
    },
    "de": {
      "title": "Ausdrücklich ausgewählte Domänen-GPOs sichern",
      "description": "Standardmäßig Vorschau. Erst --backup schreibt die konfigurierten nativen GPO-Sicherungen.",
      "fields": {
        "limit": {
          "label": "Ziel",
          "description": "Inventory-Host oder -Gruppe."
        },
        "backup": {
          "label": "Sicherungen schreiben",
          "description": "Standardmäßig Vorschau. Erst --backup schreibt die konfigurierten nativen GPO-Sicherungen."
        },
        "check": {
          "label": "Nur Vorschau",
          "description": "Ansible-Check-Mode anfordern. Den Umfang bestimmt das Playbook."
        }
      }
    }
  }
}
```

</details>
