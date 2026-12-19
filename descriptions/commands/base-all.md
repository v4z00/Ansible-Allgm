# Apply Linux and Windows baselines

Run `bin/control base-all --limit example-linux,example-windows` for a mixed
selection, or use `--all` to select both inventory groups. Start with
`--list-hosts` to review both plays or `--check` for Ansible check mode.
Linux hosts come from `all_linux_systems` with the existing OPNsense exclusion.
Windows hosts come from `all_windows_systems`. Inventory membership determines
which baseline applies before Ansible connects. Keep the two groups disjoint.
Use [base](base.md) for Linux only or [windows-base](windows-base.md) for Windows
only. DC Group Policy hardening runs through [windows-gpo](windows-gpo.md).

<details>
<summary>Deutsch</summary>

# Linux- und Windows-Basis einrichten

`bin/control base-all --limit beispiel-linux,beispiel-windows` wählt Linux und
Windows gemeinsam aus. Mit `--all` werden beide Inventory-Gruppen berücksichtigt.
`--list-hosts` zeigt die Ziele je Play und `--check` nutzt den Ansible-Prüfmodus.
Linux kommt aus `all_linux_systems` mit dem bisherigen OPNsense-Ausschluss.
Windows kommt aus `all_windows_systems`. Die Gruppenzuordnung entscheidet schon
vor dem Verbindungsaufbau. Jeder Host gehört in höchstens eine der beiden Gruppen.
[base](base.md) bleibt der Linux-Einstieg und [windows-base](windows-base.md)
der Windows-Einstieg. DC-GPO-Hardening läuft über [windows-gpo](windows-gpo.md).

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "base-all",
  "title": "Linux- und Windows-Basis einrichten",
  "documented": true,
  "fields": [
    {
      "id": "limit",
      "label": "limit",
      "description": "Inventory host or group selection.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--limit"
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
      "description": "Explicitly select the entire supported inventory scope.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--all"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/base-all.json",
    "bin/control.d/base-all.sh",
    "lib/control/helpers.sh",
    "playbooks/base_all.yml"
  ],
  "source_hashes": {
    "bin/control.d/base-all.json": "424d224b41496176907a196e852f5402e712186862cc16c1a04ea78f74ab5a0a",
    "bin/control.d/base-all.sh": "e00865c5f9e63b5d410ba98470664e935cd3c535c9db0bc5e88164de8bf681af",
    "lib/control/helpers.sh": "0c677af37e107d991059f976f9991a1b0bfd36f9543c7932a194f13ae8964049",
    "playbooks/base_all.yml": "3bcb54eef73c3772d0c3a2744cca8bb1a11474d69b25466c9829b95c1494e6a6"
  },
  "i18n": {
    "en": {
      "title": "Apply Linux and Windows baselines",
      "description": "# Apply Linux and Windows baselines\n\nRun `bin/control base-all --limit example-linux,example-windows` for a mixed\nselection, or use `--all` to select both inventory groups. Start with\n`--list-hosts` to review both plays or `--check` for Ansible check mode.\nLinux hosts come from `all_linux_systems` with the existing OPNsense exclusion.\nWindows hosts come from `all_windows_systems`. Inventory membership determines\nwhich baseline applies before Ansible connects. Keep the two groups disjoint.\nUse [base](base.md) for Linux only or [windows-base](windows-base.md) for Windows\nonly. DC Group Policy hardening runs through [windows-gpo](windows-gpo.md).",
      "fields": {
        "limit": {
          "label": "limit",
          "description": "Inventory host or group selection."
        },
        "all": {
          "label": "all",
          "description": "Explicitly select the entire supported inventory scope."
        },
        "check": {
          "label": "Check mode",
          "description": "Request Ansible check mode. Coverage depends on the playbook."
        }
      }
    },
    "de": {
      "title": "Linux- und Windows-Basis einrichten",
      "description": "# Linux- und Windows-Basis einrichten\n\n`bin/control base-all --limit beispiel-linux,beispiel-windows` wählt Linux und\nWindows gemeinsam aus. Mit `--all` werden beide Inventory-Gruppen berücksichtigt.\n`--list-hosts` zeigt die Ziele je Play und `--check` nutzt den Ansible-Prüfmodus.\nLinux kommt aus `all_linux_systems` mit dem bisherigen OPNsense-Ausschluss.\nWindows kommt aus `all_windows_systems`. Die Gruppenzuordnung entscheidet schon\nvor dem Verbindungsaufbau. Jeder Host gehört in höchstens eine der beiden Gruppen.\n[base](base.md) bleibt der Linux-Einstieg und [windows-base](windows-base.md)\nder Windows-Einstieg. DC-GPO-Hardening läuft über [windows-gpo](windows-gpo.md).",
      "fields": {
        "limit": {
          "label": "Ziele",
          "description": "Auswahl von Inventory-Hosts oder -Gruppen."
        },
        "all": {
          "label": "Alle",
          "description": "Gesamten unterstützten Inventory-Bereich ausdrücklich auswählen."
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
