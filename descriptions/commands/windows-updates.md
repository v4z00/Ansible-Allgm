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
  "title": "Search for or install Windows updates",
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
    "lib/control/helpers.sh": "0def3730236d7127d5bb4ea8419d5b0544f69c01d8b64edd034b6fc895af4aba",
    "playbooks/windows/updates.yml": "edc60c7fff4654ac1cbb6b8fcbf45a1447ce6022032c7bd8c11349f608d471ce"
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
        }
      }
    }
  }
}
```

</details>
