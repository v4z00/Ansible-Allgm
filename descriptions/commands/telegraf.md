# Deploy Telegraf

Deploy Telegraf

Run: `bin/control telegraf [--platform linux|windows] [options]`.

Pass `--platform windows` first and add `--limit` for the Windows service check. Set `windows_telegraf_manage: true` to reconcile the service.

Aliases: `telegraf`.

Feature: telegraf. Control checks availability at runtime.

Registry prerequisites:
- `lib/control/helpers.sh`
- `playbooks/monitoring/deploy_telegraf.yml`
- `playbooks/monitoring/deploy_telegraf_windows.yml`

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `bin/control.d/telegraf.json`
- `bin/control.d/telegraf.sh`
- `lib/control/helpers.sh`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

<details>
<summary>Deutsch</summary>

# Telegraf ausrollen

Telegraf ausrollen

Aufruf: `bin/control telegraf [--platform linux|windows] [Optionen]`.

`--platform windows` an erster Stelle und `--limit` wählen, um den Windows-Dienst zu prüfen. `windows_telegraf_manage: true` aktiviert die Dienstverwaltung.

Vorhandene Kurzformen: `telegraf`.

Feature: telegraf. Die aktuelle Aktivierung prueft weiterhin Control.

Voraussetzungen laut Registry:
- `lib/control/helpers.sh`
- `playbooks/monitoring/deploy_telegraf.yml`
- `playbooks/monitoring/deploy_telegraf_windows.yml`

## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `bin/control.d/telegraf.json`
- `bin/control.d/telegraf.sh`
- `lib/control/helpers.sh`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "telegraf",
  "title": "Telegraf ausrollen",
  "documented": true,
  "fields": [
    {
      "id": "targets",
      "label": "targets",
      "description": "Inventory-Hosts/-Gruppen als Ansible --limit. Fachliche Pruefungen bleiben aktiv.",
      "type": "array",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--limit",
        "separator": ","
      },
      "completion": {
        "source": "inventory.targets"
      }
    },
    {
      "id": "check",
      "label": "check",
      "description": "Ansible-Check-Mode anfordern. Ob Aktionen diesen vollstaendig unterstuetzen, bestimmt das Playbook.",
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
    "bin/control.d/telegraf.json",
    "bin/control.d/telegraf.sh",
    "lib/control/helpers.sh"
  ],
  "source_hashes": {
    "bin/control.d/telegraf.json": "c783e7bd63d9443f495605a26ca46c60362048a2ef7b18df434a5d94b96df6fa",
    "bin/control.d/telegraf.sh": "0dc28ea6d2dab5e918fee3bf1debd1754341890341b47a446f55c224816c53fa",
    "lib/control/helpers.sh": "a91267b660368e4c24dc8e257378876607b0e5333128456323c3c21cbda68a87"
  },
  "i18n": {
    "de": {
      "title": "Telegraf ausrollen",
      "description": "# Telegraf ausrollen\n\nTelegraf ausrollen\n\nAufruf: `bin/control telegraf [--platform linux|windows] [Optionen]`.\n\n`--platform windows` an erster Stelle und `--limit` wählen, um den Windows-Dienst zu prüfen. `windows_telegraf_manage: true` aktiviert die Dienstverwaltung.\n\nVorhandene Kurzformen: `telegraf`.\n\nFeature: telegraf. Die aktuelle Aktivierung prueft weiterhin Control.\n\nVoraussetzungen laut Registry:\n- `lib/control/helpers.sh`\n- `playbooks/monitoring/deploy_telegraf.yml`\n- `playbooks/monitoring/deploy_telegraf_windows.yml`\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `bin/control.d/telegraf.json`\n- `bin/control.d/telegraf.sh`\n- `lib/control/helpers.sh`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
      "fields": {
        "targets": {
          "label": "targets",
          "description": "Inventory-Hosts/-Gruppen als Ansible --limit. Fachliche Pruefungen bleiben aktiv."
        },
        "check": {
          "label": "check",
          "description": "Ansible-Check-Mode anfordern. Ob Aktionen diesen vollstaendig unterstuetzen, bestimmt das Playbook."
        }
      }
    },
    "en": {
      "title": "Deploy Telegraf",
      "description": "# Deploy Telegraf\n\nDeploy Telegraf\n\nRun: `bin/control telegraf [--platform linux|windows] [options]`.\n\nPass `--platform windows` first and add `--limit` for the Windows service check. Set `windows_telegraf_manage: true` to reconcile the service.\n\nAliases: `telegraf`.\n\nFeature: telegraf. Control checks availability at runtime.\n\nRegistry prerequisites:\n- `lib/control/helpers.sh`\n- `playbooks/monitoring/deploy_telegraf.yml`\n- `playbooks/monitoring/deploy_telegraf_windows.yml`\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `bin/control.d/telegraf.json`\n- `bin/control.d/telegraf.sh`\n- `lib/control/helpers.sh`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
      "fields": {
        "targets": {
          "label": "Target hosts or groups",
          "description": "Limit Ansible to the selected inventory hosts or groups. The playbook still applies its own checks."
        },
        "check": {
          "label": "Check mode",
          "description": "Request Ansible check mode. Coverage depends on the playbook."
        }
      }
    }
  }
}
```

</details>
