# Stage or update the ADMX Central Store

Download the Microsoft administrative templates for the Windows releases you
manage. Extract the MSI on a management workstation and prepare a reviewed
`PolicyDefinitions` directory. Add ADMX and ADML for the applications and
languages already in use. Keep the approved directory on the PDC or a private
UNC share readable by the WinRM account. Use a new version for each changed tree.

Set the following in private host variables on the current PDC:

```yaml
windows_admx_enabled: true
windows_admx_writer: INVENTORY_HOST
windows_admx_source: 'C:\ProgramData\Ansible\Artifacts\ADMX\PolicyDefinitions'
windows_admx_version: '2026-09'
windows_admx_activate: false
```

Run `bin/control windows-admx --limit INVENTORY_HOST --check` to validate the
source and show the plan. Run without `--check` to stage a versioned directory.
Review the candidate and verify SYSVOL replication. Set
`windows_admx_activate: true`, preview again, then apply during a maintenance
window. The former store is retained under the reported `PolicyDefinitions-previous-*`
name. To roll back, rename the active store out of the way and rename that
previous directory to `PolicyDefinitions` on the same writer. Check DFSR and
open the policies from GPMC after either switch. GPO content and links are
independent of this operation.

Activation stops when a template or language file in the active store is
missing from the candidate. A new stage verifies XML, the English resources
and the template hashes. The framework never downloads or executes MSI files
on a domain controller.

[Microsoft Central Store](https://learn.microsoft.com/en-us/troubleshoot/windows-client/group-policy/create-and-manage-central-store)

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "windows-admx",
  "title": "ADMX Central Store bereitstellen oder aktualisieren",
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
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/windows-admx.json",
    "bin/control.d/windows-admx.sh",
    "lib/control/helpers.sh",
    "playbooks/windows/admx.yml",
    "roles/windows_admx/defaults/main.yml",
    "roles/windows_admx/tasks/main.yml",
    "roles/windows_admx/files/Publish-AdmxCentralStore.ps1"
  ],
  "source_hashes": {
    "bin/control.d/windows-admx.json": "eea1c373b0d3363febf67ebb8c98911cdd3c59eace5cc49d43b62157b6f283a5",
    "bin/control.d/windows-admx.sh": "6bda8486a6efc0f948c82f02825806fc1b69a47c03800cb7714017aa058dd016",
    "lib/control/helpers.sh": "e60ee7c50f52937f7a00c0b96f37cb693659efc1f1ef80df46a3365c7312c65e",
    "playbooks/windows/admx.yml": "4ca7fcca77abfec96e156061221d56ff4042cbd49990370cefb8ee86b3cc654d",
    "roles/windows_admx/defaults/main.yml": "e3a9d9e07838b9ba48931bfd33a201630f1d6c37c53c5542df7a592a25b0783f",
    "roles/windows_admx/tasks/main.yml": "faae8fa225203130bb407afe74b6b69f0d4b94755e92cc5577f08b4f5d145ca2",
    "roles/windows_admx/files/Publish-AdmxCentralStore.ps1": "60c706f892efb3b2c763377e85c9fe08b064395030c311afea2b3890d19a5953"
  },
  "i18n": {
    "en": {
      "title": "Stage or update the ADMX Central Store",
      "description": "# Stage or update the ADMX Central Store\n\nDownload the Microsoft administrative templates for the Windows releases you\nmanage. Extract the MSI on a management workstation and prepare a reviewed\n`PolicyDefinitions` directory. Add ADMX and ADML for the applications and\nlanguages already in use. Keep the approved directory on the PDC or a private\nUNC share readable by the WinRM account. Use a new version for each changed tree.\n\nSet the following in private host variables on the current PDC:\n\n```yaml\nwindows_admx_enabled: true\nwindows_admx_writer: INVENTORY_HOST\nwindows_admx_source: 'C:\\ProgramData\\Ansible\\Artifacts\\ADMX\\PolicyDefinitions'\nwindows_admx_version: '2026-09'\nwindows_admx_activate: false\n```\n\nRun `bin/control windows-admx --limit INVENTORY_HOST --check` to validate the\nsource and show the plan. Run without `--check` to stage a versioned directory.\nReview the candidate and verify SYSVOL replication. Set\n`windows_admx_activate: true`, preview again, then apply during a maintenance\nwindow. The former store is retained under the reported `PolicyDefinitions-previous-*`\nname. To roll back, rename the active store out of the way and rename that\nprevious directory to `PolicyDefinitions` on the same writer. Check DFSR and\nopen the policies from GPMC after either switch. GPO content and links are\nindependent of this operation.\n\nActivation stops when a template or language file in the active store is\nmissing from the candidate. A new stage verifies XML, the English resources\nand the template hashes. The framework never downloads or executes MSI files\non a domain controller.\n\n[Microsoft Central Store](https://learn.microsoft.com/en-us/troubleshoot/windows-client/group-policy/create-and-manage-central-store)\n",
      "fields": {
        "limit": {
          "label": "Target",
          "description": "Inventory host or group."
        },
        "check": {
          "label": "Check mode",
          "description": "Request Ansible check mode. Coverage depends on the playbook."
        }
      }
    },
    "de": {
      "title": "ADMX Central Store bereitstellen oder aktualisieren",
      "description": "Privaten, entpackten PolicyDefinitions-Quellordner konfigurieren. Vorschau mit `--check`. Die neue Version zuerst neben den aktiven Store stellen und nach Prüfung separat aktivieren.",
      "fields": {
        "limit": {
          "label": "Ziel",
          "description": "Inventory-Host oder -Gruppe."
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
