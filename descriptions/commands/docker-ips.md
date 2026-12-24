# Inspect Docker networks and static IP addresses

Inspect Docker networks and static IP addresses

Run: `bin/control docker-ips [options]`.

Aliases: `docker-ips`.

Feature: docker. Control checks availability at runtime.

The source audit lists valid dotted-decimal `ipv4_address` values in block
notation, whether unquoted, single-quoted or double-quoted.

Registry prerequisites:
- `playbooks/docker/vars/paths.yml`
- `lib/control/helpers.sh`
- `playbooks/docker/get_docker_ips.yaml`

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `bin/control.d/docker-ips.json`
- `bin/control.d/docker-ips.sh`
- `lib/control/helpers.sh`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

<details>
<summary>Deutsch</summary>

# Docker-Netze und statische IPs auswerten

Docker-Netze und statische IPs auswerten

Aufruf: `bin/control docker-ips [Optionen]`.

Vorhandene Kurzformen: `docker-ips`.

Feature: docker. Die aktuelle Aktivierung prueft weiterhin Control.

Die Quellauswertung erfasst gültige `ipv4_address`-Werte in Blockschreibweise
ohne Anführungszeichen sowie mit einfachen oder doppelten Anführungszeichen.

Voraussetzungen laut Registry:
- `playbooks/docker/vars/paths.yml`
- `lib/control/helpers.sh`
- `playbooks/docker/get_docker_ips.yaml`

## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `bin/control.d/docker-ips.json`
- `bin/control.d/docker-ips.sh`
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
  "ref": "docker-ips",
  "title": "Docker-Netze und statische IPs auswerten",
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
    "bin/control.d/docker-ips.json",
    "bin/control.d/docker-ips.sh",
    "lib/control/helpers.sh"
  ],
  "source_hashes": {
    "bin/control.d/docker-ips.json": "ea874233ac2a15fc43b1feb105593f0e6dc8199061e56c84571d2feee1f966dd",
    "bin/control.d/docker-ips.sh": "350dede679ee4f4fa3ce0d61a7c4d3647b88ed51ecda2bfbdc5dd9f97bdab387",
    "lib/control/helpers.sh": "0c677af37e107d991059f976f9991a1b0bfd36f9543c7932a194f13ae8964049"
  },
  "i18n": {
    "de": {
      "title": "Docker-Netze und statische IPs auswerten",
      "description": "# Docker-Netze und statische IPs auswerten\n\nDocker-Netze und statische IPs auswerten\n\nAufruf: `bin/control docker-ips [Optionen]`.\n\nVorhandene Kurzformen: `docker-ips`.\n\nFeature: docker. Die aktuelle Aktivierung prueft weiterhin Control.\n\nDie Quellauswertung erfasst gültige `ipv4_address`-Werte in Blockschreibweise\nohne Anführungszeichen sowie mit einfachen oder doppelten Anführungszeichen.\n\nVoraussetzungen laut Registry:\n- `playbooks/docker/vars/paths.yml`\n- `lib/control/helpers.sh`\n- `playbooks/docker/get_docker_ips.yaml`\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `bin/control.d/docker-ips.json`\n- `bin/control.d/docker-ips.sh`\n- `lib/control/helpers.sh`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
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
      "title": "Inspect Docker networks and static IP addresses",
      "description": "# Inspect Docker networks and static IP addresses\n\nInspect Docker networks and static IP addresses\n\nRun: `bin/control docker-ips [options]`.\n\nAliases: `docker-ips`.\n\nFeature: docker. Control checks availability at runtime.\n\nThe source audit lists valid dotted-decimal `ipv4_address` values in block\nnotation, whether unquoted, single-quoted or double-quoted.\n\nRegistry prerequisites:\n- `playbooks/docker/vars/paths.yml`\n- `lib/control/helpers.sh`\n- `playbooks/docker/get_docker_ips.yaml`\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `bin/control.d/docker-ips.json`\n- `bin/control.d/docker-ips.sh`\n- `lib/control/helpers.sh`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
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
