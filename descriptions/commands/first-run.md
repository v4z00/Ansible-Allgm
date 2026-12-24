# Guided controller first run

Run `bin/control first-run` on a fresh signed Allgm controller. The dialog
writes only the new first-run inventory and private variables and runs
`doctor`. Run `bin/control first-run --accept` for the separately confirmed
functional checks. See [the Debian installation guide](../../INSTALL.md#guided-first-run).

## Geführter Controller-Erstlauf

`bin/control first-run` auf einem frischen signierten Allgm-Controller
ausführen. Der Dialog schreibt nur das neue Inventory und die privaten
Variablen für den Erstlauf und führt `doctor` aus. `bin/control first-run
--accept` prüft die gewählten Funktionen nach separater Bestätigung.
Siehe [Debian-Installationsanleitung](../../INSTALL.de.md#geführter-erstlauf).

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "first-run",
  "title": "Geführter Controller-Erstlauf",
  "documented": true,
  "fields": [
    {
      "id": "accept",
      "label": "Functional checks",
      "description": "Verify the selected functions after separate confirmations in the terminal.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--accept"
      }
    }
  ],
  "sources": [
    "bin/control.d/first-run.json",
    "bin/control.d/first-run.sh",
    "scripts/first_run.py"
  ],
  "source_hashes": {
    "bin/control.d/first-run.json": "fa3b1689bd9f8b8b2821e03b2b7660547cd485c26876cfbddef3f687b8d17117",
    "bin/control.d/first-run.sh": "3393660fd18ebc5c6fea16acd13414fbf24e4d7a060c6d38a2206975a543a2c2",
    "scripts/first_run.py": "f12cac338ad05e8a95a0e3b4c7ee96759b2650d883eef8f48fa3400e82083d4b"
  },
  "i18n": {
    "en": {
      "title": "Guided controller first run",
      "description": "Configure a fresh signed Allgm controller interactively, or verify its selected functions.",
      "fields": {
        "accept": {
          "label": "Functional checks",
          "description": "Verify the selected functions after separate confirmations in the terminal."
        }
      }
    },
    "de": {
      "title": "Geführter Controller-Erstlauf",
      "description": "Frischen signierten Allgm-Controller interaktiv einrichten oder gewählte Funktionen abnehmen.",
      "fields": {
        "accept": {
          "label": "Funktionsabnahme",
          "description": "Gewählte Funktionen nach getrennten Bestätigungen im Terminal prüfen."
        }
      }
    }
  }
}
```
