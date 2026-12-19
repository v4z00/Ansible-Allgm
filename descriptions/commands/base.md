# Apply the baseline to the hosts in --limit or explicitly choose --all

Apply the baseline to the hosts in --limit or explicitly choose --all

Run: `bin/control base [options]`.

Aliases: `base`.

Available without a separate feature switch. Control checks availability at runtime.

Registry prerequisites:
- `lib/control/helpers.sh`
- `playbooks/base.yml`

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `bin/control.d/base.json`
- `bin/control.d/base.sh`
- `lib/control/helpers.sh`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

<details>
<summary>Deutsch</summary>

# Baseline; erfordert --limit ZIEL oder ausdruecklich --all

Baseline; erfordert --limit ZIEL oder ausdruecklich --all

Aufruf: `bin/control base [Optionen]`.

Vorhandene Kurzformen: `base`.

Feature: kein zusaetzlicher Feature-Schalter. Die aktuelle Aktivierung prueft weiterhin Control.

Voraussetzungen laut Registry:
- `lib/control/helpers.sh`
- `playbooks/base.yml`

## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `bin/control.d/base.json`
- `bin/control.d/base.sh`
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
  "ref": "base",
  "title": "Baseline; erfordert --limit ZIEL oder ausdruecklich --all",
  "documented": true,
  "fields": [
    {
      "id": "targets",
      "label": "targets",
      "description": "Explizite Inventory-Hosts oder -Gruppen; als bestehendes --limit uebergeben.",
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
      "id": "all",
      "label": "all",
      "description": "Bewusst alle Ziele statt --limit auswaehlen.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--all"
      }
    }
  ],
  "constraints": [
    {
      "kind": "exactly_one_of",
      "fields": [
        "targets",
        "all"
      ]
    }
  ],
  "sources": [
    "bin/control.d/base.json",
    "bin/control.d/base.sh",
    "lib/control/helpers.sh"
  ],
  "source_hashes": {
    "bin/control.d/base.json": "907ddd6669ab072df32665f2f38af582eab52083aff944325619ad1749a53671",
    "bin/control.d/base.sh": "afde49ba7a8773ef89746e2314be4d95c262b4589dd0bef1bcaec5dda0a2580f",
    "lib/control/helpers.sh": "5e76aa6b8a3dc69fe5a64e79f5f6638cfc7515a42e2e79ec70aee6def75f8c9c"
  },
  "i18n": {
    "de": {
      "title": "Baseline; erfordert --limit ZIEL oder ausdruecklich --all",
      "description": "# Baseline; erfordert --limit ZIEL oder ausdruecklich --all\n\nBaseline; erfordert --limit ZIEL oder ausdruecklich --all\n\nAufruf: `bin/control base [Optionen]`.\n\nVorhandene Kurzformen: `base`.\n\nFeature: kein zusaetzlicher Feature-Schalter. Die aktuelle Aktivierung prueft weiterhin Control.\n\nVoraussetzungen laut Registry:\n- `lib/control/helpers.sh`\n- `playbooks/base.yml`\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `bin/control.d/base.json`\n- `bin/control.d/base.sh`\n- `lib/control/helpers.sh`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
      "fields": {
        "targets": {
          "label": "targets",
          "description": "Explizite Inventory-Hosts oder -Gruppen; als bestehendes --limit uebergeben."
        },
        "all": {
          "label": "all",
          "description": "Bewusst alle Ziele statt --limit auswaehlen."
        },
        "check": {
          "label": "Nur Vorschau",
          "description": "Ansible-Check-Mode anfordern. Den Umfang bestimmt das Playbook."
        }
      }
    },
    "en": {
      "title": "Apply the baseline to the hosts in --limit or explicitly choose --all",
      "description": "# Apply the baseline to the hosts in --limit or explicitly choose --all\n\nApply the baseline to the hosts in --limit or explicitly choose --all\n\nRun: `bin/control base [options]`.\n\nAliases: `base`.\n\nAvailable without a separate feature switch. Control checks availability at runtime.\n\nRegistry prerequisites:\n- `lib/control/helpers.sh`\n- `playbooks/base.yml`\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `bin/control.d/base.json`\n- `bin/control.d/base.sh`\n- `lib/control/helpers.sh`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
      "fields": {
        "targets": {
          "label": "Target hosts or groups",
          "description": "Pass the selected inventory hosts or groups as --limit."
        },
        "all": {
          "label": "All targets",
          "description": "Explicitly select all targets in place of --limit."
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
