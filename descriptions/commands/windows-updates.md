# Search for or install Windows updates

Run `bin/control windows-updates --limit HOST` to search. Add `--install` to install. The existing update source and reboot setting remain in use. `--check` only searches.

<details>
<summary>Deutsch</summary>

# Windows-Updates suchen oder installieren

`bin/control windows-updates --limit HOST` sucht Updates. `--install` installiert. Updatequelle und Neustartvorgabe kommen aus dem Inventory. `--check` sucht nur.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "windows-updates",
  "title": "Windows-Updates suchen oder installieren",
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
    },
    {
      "id": "install",
      "label": "Install updates",
      "description": "Apply Windows updates.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--install"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/windows-updates.json",
    "bin/control.d/windows-updates.sh",
    "lib/control/helpers.sh",
    "playbooks/windows/updates.yml"
  ],
  "source_hashes": {
    "bin/control.d/windows-updates.json": "37a5864dfff12774a3fe6e1eac67c764ba2294399f7019997fd9778f62d0e0e9",
    "bin/control.d/windows-updates.sh": "937d99fd6fced53606f02b08db66808ac0bceacff3d8262d87e8f9773b9bf43b",
    "lib/control/helpers.sh": "0e85c228bff745eb7ca81fa523a35588d5e935b83a976a66844f738ee119de6b",
    "playbooks/windows/updates.yml": "1266e39ab0f8721ecaec07a5ac791f358f5c0b3d064a684b065d3ecb4209aee1"
  },
  "i18n": {
    "en": {
      "title": "Search for or install Windows updates",
      "description": "Run `bin/control windows-updates --limit HOST` to search. Add `--install` to install. The existing update source and reboot setting remain in use. `--check` only searches.",
      "fields": {
        "limit": {
          "label": "Target",
          "description": "Inventory host or group."
        },
        "install": {
          "label": "Install updates",
          "description": "Apply Windows updates."
        },
        "check": {
          "label": "Check mode",
          "description": "Request Ansible check mode. Coverage depends on the playbook."
        }
      }
    },
    "de": {
      "title": "Windows-Updates suchen oder installieren",
      "description": "`bin/control windows-updates --limit HOST` sucht Updates. `--install` installiert. Updatequelle und Neustartvorgabe kommen aus dem Inventory. `--check` sucht nur.",
      "fields": {
        "limit": {
          "label": "Ziel",
          "description": "Inventory-Host oder -Gruppe."
        },
        "install": {
          "label": "Installieren",
          "description": "Windows-Updates ausdrücklich installieren."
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
