# Prepare macvlan parent interfaces

Prepare macvlan parent interfaces

Run: `bin/control docker-macvlan-prepare [options]`.

Aliases: `docker-macvlan-prepare`.

Feature: docker. Control checks availability at runtime.

Define the macvlan parent, CIDR network and an address within it as gateway in
`docker_macvlan_config_networks`. `--check` validates the definitions and lists
missing config-only networks without creating them.

Registry prerequisites:
- `lib/control/helpers.sh`
- `playbooks/docker/prepare_macvlan_parents.yml`

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `bin/control.d/docker-macvlan-prepare.json`
- `bin/control.d/docker-macvlan-prepare.sh`
- `lib/control/helpers.sh`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

<details>
<summary>Deutsch</summary>

Parent, CIDR-Netz und eine Adresse aus diesem Netz als Gateway in
`docker_macvlan_config_networks` angeben. `--check` prüft die Angaben und zeigt
fehlende Config-only-Netze, ohne sie anzulegen.

# Macvlan-Parent-Interfaces vorbereiten

Macvlan-Parent-Interfaces vorbereiten

Aufruf: `bin/control docker-macvlan-prepare [Optionen]`.

Vorhandene Kurzformen: `docker-macvlan-prepare`.

Feature: docker. Die aktuelle Aktivierung prueft weiterhin Control.

Voraussetzungen laut Registry:
- `lib/control/helpers.sh`
- `playbooks/docker/prepare_macvlan_parents.yml`

## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `bin/control.d/docker-macvlan-prepare.json`
- `bin/control.d/docker-macvlan-prepare.sh`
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
  "ref": "docker-macvlan-prepare",
  "title": "Macvlan-Parent-Interfaces vorbereiten",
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
    "bin/control.d/docker-macvlan-prepare.json",
    "bin/control.d/docker-macvlan-prepare.sh",
    "lib/control/helpers.sh"
  ],
  "source_hashes": {
    "bin/control.d/docker-macvlan-prepare.json": "6b97bf886dc2fa3694f0859535c7f76679351948afa218a2caec7b1c80904a18",
    "bin/control.d/docker-macvlan-prepare.sh": "c53f7870a201d3ef0d9da4bf5dbfe44d1bb40b6d188b732b0d96b4f0fdb98453",
    "lib/control/helpers.sh": "0c677af37e107d991059f976f9991a1b0bfd36f9543c7932a194f13ae8964049"
  },
  "i18n": {
    "de": {
      "title": "Macvlan-Parent-Interfaces vorbereiten",
      "description": "Parent, CIDR-Netz und eine Adresse aus diesem Netz als Gateway in\n`docker_macvlan_config_networks` angeben. `--check` prüft die Angaben und zeigt\nfehlende Config-only-Netze, ohne sie anzulegen.\n\n# Macvlan-Parent-Interfaces vorbereiten\n\nMacvlan-Parent-Interfaces vorbereiten\n\nAufruf: `bin/control docker-macvlan-prepare [Optionen]`.\n\nVorhandene Kurzformen: `docker-macvlan-prepare`.\n\nFeature: docker. Die aktuelle Aktivierung prueft weiterhin Control.\n\nVoraussetzungen laut Registry:\n- `lib/control/helpers.sh`\n- `playbooks/docker/prepare_macvlan_parents.yml`\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `bin/control.d/docker-macvlan-prepare.json`\n- `bin/control.d/docker-macvlan-prepare.sh`\n- `lib/control/helpers.sh`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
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
      "title": "Prepare macvlan parent interfaces",
      "description": "# Prepare macvlan parent interfaces\n\nPrepare macvlan parent interfaces\n\nRun: `bin/control docker-macvlan-prepare [options]`.\n\nAliases: `docker-macvlan-prepare`.\n\nFeature: docker. Control checks availability at runtime.\n\nDefine the macvlan parent, CIDR network and an address within it as gateway in\n`docker_macvlan_config_networks`. `--check` validates the definitions and lists\nmissing config-only networks without creating them.\n\nRegistry prerequisites:\n- `lib/control/helpers.sh`\n- `playbooks/docker/prepare_macvlan_parents.yml`\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `bin/control.d/docker-macvlan-prepare.json`\n- `bin/control.d/docker-macvlan-prepare.sh`\n- `lib/control/helpers.sh`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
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
