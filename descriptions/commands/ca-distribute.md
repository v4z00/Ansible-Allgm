# Distribute the Ansible root CA

Distribute the Ansible root CA

Run: `bin/control ca-distribute --limit HOST` (or `--all`). The controller
installs the public root from `pki_root_ca_source` into its system trust store
as well as on the selected Linux hosts. `--limit localhost` updates only the controller.

Aliases: `ca-distribute`.

Available without a separate feature switch. Control checks availability at runtime.

Registry prerequisites:
- `lib/control/helpers.sh`
- `playbooks/pki/distribute_root_ca.yml`

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `bin/control.d/ca-distribute.json`
- `bin/control.d/ca-distribute.sh`
- `lib/control/helpers.sh`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

<details>
<summary>Deutsch</summary>

# Ansible-Root-CA verteilen

Ansible-Root-CA verteilen

Aufruf: `bin/control ca-distribute --limit HOST` (oder `--all`). Der Controller
installiert die öffentliche Stamm-CA aus `pki_root_ca_source` sowohl im eigenen
System-Truststore als auch auf den gewählten Linux-Hosts. `--limit localhost`
aktualisiert nur den Controller.

Vorhandene Kurzformen: `ca-distribute`.

Feature: kein zusaetzlicher Feature-Schalter. Die aktuelle Aktivierung prueft weiterhin Control.

Voraussetzungen laut Registry:
- `lib/control/helpers.sh`
- `playbooks/pki/distribute_root_ca.yml`

## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `bin/control.d/ca-distribute.json`
- `bin/control.d/ca-distribute.sh`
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
  "ref": "ca-distribute",
  "title": "Ansible-Root-CA verteilen",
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
    "bin/control.d/ca-distribute.json",
    "bin/control.d/ca-distribute.sh",
    "lib/control/helpers.sh"
  ],
  "source_hashes": {
    "bin/control.d/ca-distribute.json": "30590223bfe14861568491386e7349a1ced438f89745cc63c9c98fc5ab8465b0",
    "bin/control.d/ca-distribute.sh": "db83d9d619cbf97bf31cafc3458581887a32ccee1f54f26692d94fb4fb972abf",
    "lib/control/helpers.sh": "0c677af37e107d991059f976f9991a1b0bfd36f9543c7932a194f13ae8964049"
  },
  "i18n": {
    "de": {
      "title": "Ansible-Root-CA verteilen",
      "description": "# Ansible-Root-CA verteilen\n\nAnsible-Root-CA verteilen\n\nAufruf: `bin/control ca-distribute --limit HOST` (oder `--all`). Der Controller\ninstalliert die öffentliche Stamm-CA aus `pki_root_ca_source` sowohl im eigenen\nSystem-Truststore als auch auf den gewählten Linux-Hosts. `--limit localhost`\naktualisiert nur den Controller.\n\nVorhandene Kurzformen: `ca-distribute`.\n\nFeature: kein zusaetzlicher Feature-Schalter. Die aktuelle Aktivierung prueft weiterhin Control.\n\nVoraussetzungen laut Registry:\n- `lib/control/helpers.sh`\n- `playbooks/pki/distribute_root_ca.yml`\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `bin/control.d/ca-distribute.json`\n- `bin/control.d/ca-distribute.sh`\n- `lib/control/helpers.sh`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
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
      "title": "Distribute the Ansible root CA",
      "description": "# Distribute the Ansible root CA\n\nDistribute the Ansible root CA\n\nRun: `bin/control ca-distribute --limit HOST` (or `--all`). The controller\ninstalls the public root from `pki_root_ca_source` into its system trust store\nas well as on the selected Linux hosts. `--limit localhost` updates only the controller.\n\nAliases: `ca-distribute`.\n\nAvailable without a separate feature switch. Control checks availability at runtime.\n\nRegistry prerequisites:\n- `lib/control/helpers.sh`\n- `playbooks/pki/distribute_root_ca.yml`\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `bin/control.d/ca-distribute.json`\n- `bin/control.d/ca-distribute.sh`\n- `lib/control/helpers.sh`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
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
