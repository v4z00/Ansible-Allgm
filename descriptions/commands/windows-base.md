# Set up the Windows baseline

Run `bin/control windows-base --limit example-windows-host`. Add
`--list-hosts` to preview the inventory selection or `--check` for Ansible check
mode. Use `--all` to explicitly select every Windows inventory host.

Prepare access with [windows-setup](windows-setup.md), then verify the connection
with [windows-check](windows-check.md). Base uses the existing WinRM HTTPS
connection and honors required Kerberos. It prepares the code and private state
directories, maintains the WinRM service, and writes a run log on the controller.

Optional components use local group or host settings. Configure their endpoints
and artifacts before enabling them:

- Fluent Bit (the Windows counterpart to rsyslog): `windows_fluent_bit_enabled`
  and `windows_fluent_bit_start`. [Event Log forwarding](../playbooks/playbooks__windows__fluent_bit.md)
- Checkmk: `features.checkmk` and membership in `checkmk_managed_hosts`. Set up
  the target folders and agent package first. [Checkmk](checkmk.md)
- Telegraf: `features.telegraf` and `windows_telegraf_manage`. [Telegraf](telegraf.md)
- PowerShell library and local SQLite: `windows_base_script_library`. Prepare
  the verified SQLite runtime and, where required, configure
  [code signing](../configurations/windows-code-signing.md).

DC Group Policy hardening is a separate [windows-gpo](windows-gpo.md) action.
Windows Update, LAPS delegation, SYSVOL, and private jobs have their own playbooks.

<details>
<summary>Deutsch</summary>

# Windows-Basis einrichten

Mit `bin/control windows-base --limit beispiel-windows-host` starten.
`--list-hosts` zeigt die Zielauswahl und `--check` nutzt den Ansible-Prüfmodus.
`--all` wählt ausdrücklich alle Windows-Hosts aus dem Inventory.

Zuerst den Zugang mit [windows-setup](windows-setup.md) vorbereiten und über
[windows-check](windows-check.md) testen. Base nutzt vorhandenes WinRM-HTTPS
einschließlich vorgeschriebenem Kerberos. Es richtet Skript- und geschützte
Statusverzeichnisse ein, hält den WinRM-Dienst bereit und protokolliert den Lauf
auf dem Controller.

Optionale Bausteine werden über Gruppen- oder Hostvariablen eingeschaltet.
Ziele und Artefakte zuerst konfigurieren.

- Fluent Bit für Windows-Ereignisse als Gegenstück zu rsyslog mit
  `windows_fluent_bit_enabled` und `windows_fluent_bit_start`.
  [Ereignisweiterleitung](../playbooks/playbooks__windows__fluent_bit.md)
- Checkmk mit `features.checkmk` für Mitglieder von `checkmk_managed_hosts`.
  Zielordner und Agentpaket zuerst bereitstellen. [Checkmk](checkmk.md)
- Telegraf mit `features.telegraf` und `windows_telegraf_manage`. [Telegraf](telegraf.md)
- PowerShell-Bibliothek und lokales SQLite mit `windows_base_script_library`.
  Geprüfte SQLite-Laufzeit bereitstellen und bei Bedarf
  [Codesignatur](../configurations/windows-code-signing.md) einrichten.

DC-GPO-Hardening läuft separat über [windows-gpo](windows-gpo.md).
Windows Update, LAPS-Delegation, SYSVOL und private Jobs haben eigene Playbooks.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "windows-base",
  "title": "Windows-Basis einrichten",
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
    "bin/control.d/windows-base.json",
    "bin/control.d/windows-base.sh",
    "lib/control/helpers.sh",
    "playbooks/windows/base.yml"
  ],
  "source_hashes": {
    "bin/control.d/windows-base.json": "4dd4eb06fbc48f63349203920b48792343ae362b4ede4677412525358fde4895",
    "bin/control.d/windows-base.sh": "2ff507b39535b1dad005713b7d67f0b9e5bbbda882ccbf55bc3d4443ce7b14c8",
    "lib/control/helpers.sh": "084ff9317ee9ee8252752208a69f7fb4f706bc2ed16b1718288e3973da5ab6f5",
    "playbooks/windows/base.yml": "57f0db0058aebad27372288f96512c4c42126123725ad8822d049ea2878c561f"
  },
  "i18n": {
    "en": {
      "title": "Set up the Windows baseline",
      "description": "# Set up the Windows baseline\n\nRun `bin/control windows-base --limit example-windows-host`. Add\n`--list-hosts` to preview the inventory selection or `--check` for Ansible check\nmode. Use `--all` to explicitly select every Windows inventory host.\n\nPrepare access with [windows-setup](windows-setup.md), then verify the connection\nwith [windows-check](windows-check.md). Base uses the existing WinRM HTTPS\nconnection and honors required Kerberos. It prepares the code and private state\ndirectories, maintains the WinRM service, and writes a run log on the controller.\n\nOptional components use local group or host settings. Configure their endpoints\nand artifacts before enabling them:\n\n- Fluent Bit (the Windows counterpart to rsyslog): `windows_fluent_bit_enabled`\n  and `windows_fluent_bit_start`. [Event Log forwarding](../playbooks/playbooks__windows__fluent_bit.md)\n- Checkmk: `features.checkmk` and membership in `checkmk_managed_hosts`. Set up\n  the target folders and agent package first. [Checkmk](checkmk.md)\n- Telegraf: `features.telegraf` and `windows_telegraf_manage`. [Telegraf](telegraf.md)\n- PowerShell library and local SQLite: `windows_base_script_library`. Prepare\n  the verified SQLite runtime and, where required, configure\n  [code signing](../configurations/windows-code-signing.md).\n\nDC Group Policy hardening is a separate [windows-gpo](windows-gpo.md) action.\nWindows Update, LAPS delegation, SYSVOL, and private jobs have their own playbooks.",
      "fields": {
        "limit": {
          "label": "limit",
          "description": "Inventory host or group selection."
        },
        "all": {
          "label": "all",
          "description": "Explicitly select the entire supported inventory scope."
        }
      }
    },
    "de": {
      "title": "Windows-Basis einrichten",
      "description": "# Windows-Basis einrichten\n\nMit `bin/control windows-base --limit beispiel-windows-host` starten.\n`--list-hosts` zeigt die Zielauswahl und `--check` nutzt den Ansible-Prüfmodus.\n`--all` wählt ausdrücklich alle Windows-Hosts aus dem Inventory.\n\nZuerst den Zugang mit [windows-setup](windows-setup.md) vorbereiten und über\n[windows-check](windows-check.md) testen. Base nutzt vorhandenes WinRM-HTTPS\neinschließlich vorgeschriebenem Kerberos. Es richtet Skript- und geschützte\nStatusverzeichnisse ein, hält den WinRM-Dienst bereit und protokolliert den Lauf\nauf dem Controller.\n\nOptionale Bausteine werden über Gruppen- oder Hostvariablen eingeschaltet.\nZiele und Artefakte zuerst konfigurieren.\n\n- Fluent Bit für Windows-Ereignisse als Gegenstück zu rsyslog mit\n  `windows_fluent_bit_enabled` und `windows_fluent_bit_start`.\n  [Ereignisweiterleitung](../playbooks/playbooks__windows__fluent_bit.md)\n- Checkmk mit `features.checkmk` für Mitglieder von `checkmk_managed_hosts`.\n  Zielordner und Agentpaket zuerst bereitstellen. [Checkmk](checkmk.md)\n- Telegraf mit `features.telegraf` und `windows_telegraf_manage`. [Telegraf](telegraf.md)\n- PowerShell-Bibliothek und lokales SQLite mit `windows_base_script_library`.\n  Geprüfte SQLite-Laufzeit bereitstellen und bei Bedarf\n  [Codesignatur](../configurations/windows-code-signing.md) einrichten.\n\nDC-GPO-Hardening läuft separat über [windows-gpo](windows-gpo.md).\nWindows Update, LAPS-Delegation, SYSVOL und private Jobs haben eigene Playbooks.",
      "fields": {
        "limit": {
          "label": "Ziele",
          "description": "Auswahl von Inventory-Hosts oder -Gruppen."
        },
        "all": {
          "label": "Alle",
          "description": "Gesamten unterstützten Inventory-Bereich ausdrücklich auswählen."
        }
      }
    }
  }
}
```

</details>
