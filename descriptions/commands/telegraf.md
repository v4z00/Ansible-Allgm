# Deploy Telegraf

Deploy Telegraf

`bin/control telegraf --limit HOST --check` selects Linux or Windows
from the inventory. `--platform` can narrow the selection if needed.

Run: `bin/control telegraf [--platform linux|windows] [options]`.

Use a Windows target for the Windows service check. Set `windows_telegraf_manage: true` to reconcile the service.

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

`bin/control telegraf --limit HOST --check` wählt Linux oder Windows aus dem
Inventory. Bei Bedarf schränkt `--platform` die Auswahl ein.

Telegraf ausrollen

Aufruf: `bin/control telegraf [--platform linux|windows] [Optionen]`.

Ein Windows-Ziel mit `--limit` auswählen, um den Windows-Dienst zu prüfen. `windows_telegraf_manage: true` aktiviert die Dienstverwaltung.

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
    "bin/control.d/telegraf.json": "b1c2b77c83bccc94e72e80ee17b0d7556c90faa32b1f4c87b1882a4f0aae3032",
    "bin/control.d/telegraf.sh": "f7a44c0006fcd0cd893e48d576aeb318f0ba914b8a1caca64c1f0555cb2b2203",
    "lib/control/helpers.sh": "0def3730236d7127d5bb4ea8419d5b0544f69c01d8b64edd034b6fc895af4aba"
  },
  "i18n": {
    "de": {
      "title": "Telegraf ausrollen",
      "description": "# Telegraf ausrollen\n\n`bin/control telegraf --limit HOST --check` wählt Linux oder Windows aus dem\nInventory. Bei Bedarf schränkt `--platform` die Auswahl ein.\n\nTelegraf ausrollen\n\nAufruf: `bin/control telegraf [--platform linux|windows] [Optionen]`.\n\nEin Windows-Ziel mit `--limit` auswählen, um den Windows-Dienst zu prüfen. `windows_telegraf_manage: true` aktiviert die Dienstverwaltung.\n\nVorhandene Kurzformen: `telegraf`.\n\nFeature: telegraf. Die aktuelle Aktivierung prueft weiterhin Control.\n\nVoraussetzungen laut Registry:\n- `lib/control/helpers.sh`\n- `playbooks/monitoring/deploy_telegraf.yml`\n- `playbooks/monitoring/deploy_telegraf_windows.yml`\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `bin/control.d/telegraf.json`\n- `bin/control.d/telegraf.sh`\n- `lib/control/helpers.sh`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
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
      "description": "# Deploy Telegraf\n\nDeploy Telegraf\n\n`bin/control telegraf --limit HOST --check` selects Linux or Windows\nfrom the inventory. `--platform` can narrow the selection if needed.\n\nRun: `bin/control telegraf [--platform linux|windows] [options]`.\n\nUse a Windows target for the Windows service check. Set `windows_telegraf_manage: true` to reconcile the service.\n\nAliases: `telegraf`.\n\nFeature: telegraf. Control checks availability at runtime.\n\nRegistry prerequisites:\n- `lib/control/helpers.sh`\n- `playbooks/monitoring/deploy_telegraf.yml`\n- `playbooks/monitoring/deploy_telegraf_windows.yml`\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `bin/control.d/telegraf.json`\n- `bin/control.d/telegraf.sh`\n- `lib/control/helpers.sh`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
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
