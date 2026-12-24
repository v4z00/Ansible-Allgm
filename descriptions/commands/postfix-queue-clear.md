# Retry delivery of queued Postfix messages

`postqueue -f` triggers another delivery attempt for all queued messages.
The command does not delete messages; undeliverable messages may remain in the queue.

Run: `bin/control postfix-queue-clear --limit HOST_OR_GROUP`.

With `--check`, the playbook skips the `postqueue -f` task.

Feature: postfix. Control checks availability at runtime.

Registry prerequisites:
- `lib/control/helpers.sh`
- `playbooks/maintenance/clear_postfix_que.yaml`

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `bin/control.d/postfix-queue-clear.json`
- `bin/control.d/postfix-queue-clear.sh`
- `lib/control/helpers.sh`
- `playbooks/maintenance/clear_postfix_que.yaml`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

<details>
<summary>Deutsch</summary>

# Zustellung wartender Postfix-Nachrichten erneut anstoßen

`postqueue -f` stößt einen erneuten Zustellversuch für alle wartenden Nachrichten an.
Der Befehl löscht keine Nachrichten; unzustellbare Nachrichten können in der Warteschlange bleiben.

Aufruf: `bin/control postfix-queue-clear --limit HOST_ODER_GRUPPE`.

Mit `--check` überspringt das Playbook die Aufgabe mit `postqueue -f`.

Feature: postfix. Die aktuelle Aktivierung prueft weiterhin Control.

Voraussetzungen laut Registry:
- `lib/control/helpers.sh`
- `playbooks/maintenance/clear_postfix_que.yaml`

## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `bin/control.d/postfix-queue-clear.json`
- `bin/control.d/postfix-queue-clear.sh`
- `lib/control/helpers.sh`
- `playbooks/maintenance/clear_postfix_que.yaml`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "postfix-queue-clear",
  "title": "Zustellung wartender Postfix-Nachrichten erneut anstoßen",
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
      "description": "Im Ansible-Prüfmodus wird die Aufgabe mit postqueue -f übersprungen.",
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
    "bin/control.d/postfix-queue-clear.json",
    "bin/control.d/postfix-queue-clear.sh",
    "lib/control/helpers.sh",
    "playbooks/maintenance/clear_postfix_que.yaml"
  ],
  "source_hashes": {
    "bin/control.d/postfix-queue-clear.json": "eae2818751e32b47e8bd91f5e4c58363416419162c8364dd509574d3050df97f",
    "bin/control.d/postfix-queue-clear.sh": "06d8ce52c119bc08af7d7166b95b2f8278006fdc4f677e4d2d12192a29c0ae4b",
    "lib/control/helpers.sh": "0c677af37e107d991059f976f9991a1b0bfd36f9543c7932a194f13ae8964049",
    "playbooks/maintenance/clear_postfix_que.yaml": "0d721425c97cad842cd67b5c2428983553557597a4818095f4d316c3c447d0da"
  },
  "i18n": {
    "de": {
      "title": "Zustellung wartender Postfix-Nachrichten erneut anstoßen",
      "description": "# Zustellung wartender Postfix-Nachrichten erneut anstoßen\n\n`postqueue -f` stößt einen erneuten Zustellversuch für alle wartenden Nachrichten an.\nDer Befehl löscht keine Nachrichten; unzustellbare Nachrichten können in der Warteschlange bleiben.\n\nAufruf: `bin/control postfix-queue-clear --limit HOST_ODER_GRUPPE`.\n\nMit `--check` überspringt das Playbook die Aufgabe mit `postqueue -f`.\n\nFeature: postfix. Die aktuelle Aktivierung prueft weiterhin Control.\n\nVoraussetzungen laut Registry:\n- `lib/control/helpers.sh`\n- `playbooks/maintenance/clear_postfix_que.yaml`\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `bin/control.d/postfix-queue-clear.json`\n- `bin/control.d/postfix-queue-clear.sh`\n- `lib/control/helpers.sh`\n- `playbooks/maintenance/clear_postfix_que.yaml`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
      "fields": {
        "targets": {
          "label": "targets",
          "description": "Inventory-Hosts/-Gruppen als Ansible --limit. Fachliche Pruefungen bleiben aktiv."
        },
        "check": {
          "label": "check",
          "description": "Im Ansible-Prüfmodus wird die Aufgabe mit postqueue -f übersprungen."
        }
      }
    },
    "en": {
      "title": "Retry delivery of queued Postfix messages",
      "description": "# Retry delivery of queued Postfix messages\n\n`postqueue -f` triggers another delivery attempt for all queued messages.\nThe command does not delete messages; undeliverable messages may remain in the queue.\n\nRun: `bin/control postfix-queue-clear --limit HOST_OR_GROUP`.\n\nWith `--check`, the playbook skips the `postqueue -f` task.\n\nFeature: postfix. Control checks availability at runtime.\n\nRegistry prerequisites:\n- `lib/control/helpers.sh`\n- `playbooks/maintenance/clear_postfix_que.yaml`\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `bin/control.d/postfix-queue-clear.json`\n- `bin/control.d/postfix-queue-clear.sh`\n- `lib/control/helpers.sh`\n- `playbooks/maintenance/clear_postfix_que.yaml`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
      "fields": {
        "targets": {
          "label": "Target hosts or groups",
          "description": "Limit Ansible to the selected inventory hosts or groups. The playbook still applies its own checks."
        },
        "check": {
          "label": "Check mode",
          "description": "Ansible check mode skips the postqueue -f task."
        }
      }
    }
  }
}
```

</details>
