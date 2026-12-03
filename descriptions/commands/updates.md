# Update operating system packages

Update operating system packages

Use `bin/control updates --limit HOST` for Linux. For Windows use
`bin/control windows-updates --limit HOST`. An empty target selection fails.

Run: `bin/control updates [options]`.

Aliases: `update-system`, `updates`.

Available without a separate feature switch. Control checks availability at runtime.

Registry prerequisites:
- `lib/control/helpers.sh`
- `playbooks/maintenance/update_hosts.yaml`

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `bin/control.d/updates.json`
- `bin/control.d/updates.sh`
- `lib/control/helpers.sh`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

<details>
<summary>Deutsch</summary>

# Betriebssystempakete aktualisieren

`bin/control updates --limit HOST` aktualisiert Linux. Für Windows gibt es
`bin/control windows-updates --limit HOST`. Leere Zielauswahlen melden einen Fehler.

Betriebssystempakete aktualisieren

Aufruf: `bin/control updates [Optionen]`.

Vorhandene Kurzformen: `update-system`, `updates`.

Feature: kein zusaetzlicher Feature-Schalter. Die aktuelle Aktivierung prueft weiterhin Control.

Voraussetzungen laut Registry:
- `lib/control/helpers.sh`
- `playbooks/maintenance/update_hosts.yaml`

## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `bin/control.d/updates.json`
- `bin/control.d/updates.sh`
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
  "ref": "updates",
  "title": "Betriebssystempakete aktualisieren",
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
    "bin/control.d/updates.json",
    "bin/control.d/updates.sh",
    "lib/control/helpers.sh"
  ],
  "source_hashes": {
    "bin/control.d/updates.json": "2794cee1ab21423d38913dd96adfa33ba45e0d90d84477a22c6b0c74bf6c2192",
    "bin/control.d/updates.sh": "f7387493650420c891f158e3b8a81b53c664d911249080dc1f3cb21b3f22c594",
    "lib/control/helpers.sh": "0def3730236d7127d5bb4ea8419d5b0544f69c01d8b64edd034b6fc895af4aba"
  },
  "i18n": {
    "de": {
      "title": "Betriebssystempakete aktualisieren",
      "description": "# Betriebssystempakete aktualisieren\n\n`bin/control updates --limit HOST` aktualisiert Linux. Für Windows gibt es\n`bin/control windows-updates --limit HOST`. Leere Zielauswahlen melden einen Fehler.\n\nBetriebssystempakete aktualisieren\n\nAufruf: `bin/control updates [Optionen]`.\n\nVorhandene Kurzformen: `update-system`, `updates`.\n\nFeature: kein zusaetzlicher Feature-Schalter. Die aktuelle Aktivierung prueft weiterhin Control.\n\nVoraussetzungen laut Registry:\n- `lib/control/helpers.sh`\n- `playbooks/maintenance/update_hosts.yaml`\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `bin/control.d/updates.json`\n- `bin/control.d/updates.sh`\n- `lib/control/helpers.sh`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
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
      "title": "Update operating system packages",
      "description": "# Update operating system packages\n\nUpdate operating system packages\n\nUse `bin/control updates --limit HOST` for Linux. For Windows use\n`bin/control windows-updates --limit HOST`. An empty target selection fails.\n\nRun: `bin/control updates [options]`.\n\nAliases: `update-system`, `updates`.\n\nAvailable without a separate feature switch. Control checks availability at runtime.\n\nRegistry prerequisites:\n- `lib/control/helpers.sh`\n- `playbooks/maintenance/update_hosts.yaml`\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `bin/control.d/updates.json`\n- `bin/control.d/updates.sh`\n- `lib/control/helpers.sh`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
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
