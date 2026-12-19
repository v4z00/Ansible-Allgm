# Deploy Checkmk

Deploy Checkmk

Run: `bin/control checkmk [options]`.

Run `bin/control checkmk --limit HOST --check` to preview one target and its
controller steps. The command includes the local folder step automatically.

Managed agents need [verified packages and plugins](checkmk-download.md).
The normal apply enrolls new Checkmk 2.5 Standard Pull agents in the same run
when the [site trust prerequisites](../roles/roles__checkmk_agent.md#enroll-a-new-agent)
are in place.

Aliases: `checkmk`.

Feature: checkmk. Control checks availability at runtime.

Registry prerequisites:
- `lib/control/helpers.sh`
- `playbooks/checkmk.yml`

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `bin/control.d/checkmk.json`
- `bin/control.d/checkmk.sh`
- `lib/control/helpers.sh`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

<details>
<summary>Deutsch</summary>

# CheckMK ausrollen

`bin/control checkmk --limit HOST --check` zeigt die Vorschau. Die lokale
Ordnereinrichtung läuft für die Auswahl automatisch mit.

Verwaltete Agents benötigen [geprüfte Pakete und Plugins](checkmk-download.md).
Neue Checkmk-2.5-Agenten im Standard-Pull-Modus registriert der normale Lauf
automatisch, wenn die [Site-Voraussetzungen](../roles/roles__checkmk_agent.md#neuen-agenten-registrieren)
erfüllt sind.

CheckMK ausrollen

Aufruf: `bin/control checkmk [Optionen]`.

Vorhandene Kurzformen: `checkmk`.

Feature: checkmk. Die aktuelle Aktivierung prueft weiterhin Control.

Voraussetzungen laut Registry:
- `lib/control/helpers.sh`
- `playbooks/checkmk.yml`

## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `bin/control.d/checkmk.json`
- `bin/control.d/checkmk.sh`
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
  "ref": "checkmk",
  "title": "CheckMK ausrollen",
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
    "bin/control.d/checkmk.json",
    "bin/control.d/checkmk.sh",
    "lib/control/helpers.sh"
  ],
  "source_hashes": {
    "bin/control.d/checkmk.json": "55085aba9f84348c08eab9aaa38936139e35b7ef58a9fe7771157e844a7a4776",
    "bin/control.d/checkmk.sh": "a6af236d6b91fd5570aa3c750d000126c259c0295fb39b20a69577ec27a8c070",
    "lib/control/helpers.sh": "d5670cb71a6e461a656116aa75b8b332f54cd78389b60ded1f38b7fcb2c86945"
  },
  "i18n": {
    "de": {
      "title": "CheckMK ausrollen",
      "description": "# CheckMK ausrollen\n\n`bin/control checkmk --limit HOST --check` zeigt die Vorschau. Die lokale\nOrdnereinrichtung läuft für die Auswahl automatisch mit.\n\nVerwaltete Agents benötigen [geprüfte Pakete und Plugins](checkmk-download.md).\nNeue Checkmk-2.5-Agenten im Standard-Pull-Modus registriert der normale Lauf\nautomatisch, wenn die [Site-Voraussetzungen](../roles/roles__checkmk_agent.md#neuen-agenten-registrieren)\nerfüllt sind.\n\nCheckMK ausrollen\n\nAufruf: `bin/control checkmk [Optionen]`.\n\nVorhandene Kurzformen: `checkmk`.\n\nFeature: checkmk. Die aktuelle Aktivierung prueft weiterhin Control.\n\nVoraussetzungen laut Registry:\n- `lib/control/helpers.sh`\n- `playbooks/checkmk.yml`\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `bin/control.d/checkmk.json`\n- `bin/control.d/checkmk.sh`\n- `lib/control/helpers.sh`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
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
      "title": "Deploy Checkmk",
      "description": "# Deploy Checkmk\n\nDeploy Checkmk\n\nRun: `bin/control checkmk [options]`.\n\nRun `bin/control checkmk --limit HOST --check` to preview one target and its\ncontroller steps. The command includes the local folder step automatically.\n\nManaged agents need [verified packages and plugins](checkmk-download.md).\nThe normal apply enrolls new Checkmk 2.5 Standard Pull agents in the same run\nwhen the [site trust prerequisites](../roles/roles__checkmk_agent.md#enroll-a-new-agent)\nare in place.\n\nAliases: `checkmk`.\n\nFeature: checkmk. Control checks availability at runtime.\n\nRegistry prerequisites:\n- `lib/control/helpers.sh`\n- `playbooks/checkmk.yml`\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `bin/control.d/checkmk.json`\n- `bin/control.d/checkmk.sh`\n- `lib/control/helpers.sh`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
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
