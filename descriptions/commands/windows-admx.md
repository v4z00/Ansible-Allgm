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

For a first-party ZIP, set `windows_admx_source_ssh` to a known-hostkey SSH
source and `windows_admx_source` to its absolute ZIP path. Include the ADMX
files, language folders and `version.json` with `{"version":"24H2"}` at the
archive root. A0 verifies the ZIP; `windows_admx_source_sha256` can pin it.
`windows_admx_version` can override the metadata version. Without SSH the
source remains the configured PDC directory or UNC share. If
`windows_admx_writer` is omitted, the selection must contain exactly one PDC.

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
    "bin/control.d/windows-admx.sh": "c3384ce78857f133ac6b5baab93c4820803502541d20613878b9d36dbf485a08",
    "lib/control/helpers.sh": "0c677af37e107d991059f976f9991a1b0bfd36f9543c7932a194f13ae8964049",
    "playbooks/windows/admx.yml": "98fd421626413862dae2cfad7db72b6c778cc64f63b2c3a6773ebdecbb68e847",
    "roles/windows_admx/defaults/main.yml": "e4e877c5f09e4173705fa0b6b27198f6459fead3c3a03f5cd0372212a87dfbeb",
    "roles/windows_admx/tasks/main.yml": "ae08fa5979fe0602719d7cc090f66af1d6c58ac0fc1a3066d83cbe36b1127297",
    "roles/windows_admx/files/Publish-AdmxCentralStore.ps1": "c718ea5fb634cd38e841d11793236f047aba0b77cd762c1fc0c6c78d6be7d485"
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
