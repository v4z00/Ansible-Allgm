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

Windows Base manages the WinRM HTTPS GPO when enabled on its designated writer.
Set these values in that host's private `host_vars` and confirm that it has
the ActiveDirectory, GroupPolicy and NetSecurity modules. The Windows account
needs local administrator rights and the required AD and SYSVOL permissions.

```yaml
winrm_gpo_enabled: true
winrm_gpo_management_host: windows-gpo-writer
winrm_gpo_domain: corp.example
winrm_gpo_name: WinRM HTTPS
winrm_gpo_certificate_template: WinRMHTTPS
winrm_gpo_remote_addresses: ['192.0.2.10']
winrm_gpo_manage_certificate_template: true
winrm_gpo_ca_host: windows-ca
```

Base can create the dedicated AD CS machine template and publish it on the
configured enterprise CA. Domain Computers and Domain Controllers can enroll
and autoenroll. Certificates use the DNS subject and SAN from AD, Server
Authentication and a non-exportable RSA key. Leave template management disabled
to use an existing compatible and published template.

Configure the [Windows code signer](../configurations/windows-code-signing.md)
and the publisher trust on target machines. Base places the signed script at
`\\<domain>\SYSVOL\<domain>\scripts\<script name>\<file.ps1>`. Preview with
`bin/control windows-base --limit windows-gpo-writer --tags winrm_https_gpo --check`.
Run the same selection without `--check` to stage the GPO. Review its settings
and link it explicitly in GPMC, starting with a test OU. The GPO uses the
default Authenticated Users filter. Base verifies the linked policy and reports
drift so changes can first be staged in an unlinked GPO. For an existing
listener with a different certificate or hostname, save its settings first and
run the distributed script locally with `-AdoptExistingThumbprint` and the
observed thumbprint. Verify the scheduled task and TLS from the controller
before disabling the previous WinRM policy or task.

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

Windows Base verwaltet die WinRM-HTTPS-GPO nach Aktivierung auf dem dafür
bestimmten Verwaltungshost. Die Variablen aus dem Beispiel kommen in dessen
private `host_vars`. Der Host benötigt ActiveDirectory, GroupPolicy und
NetSecurity. Das Windows-Konto braucht die erforderlichen Rechte lokal, in AD
und auf SYSVOL. Mit `winrm_gpo_manage_certificate_template: true` legt Base die
Computervorlage an und veröffentlicht sie auf `winrm_gpo_ca_host`.
Domänencomputer und Domänencontroller erhalten Enrollment und Autoenrollment.
Base legt das signierte Skript unter `\\<Domäne>\SYSVOL\<Domäne>\scripts\<Skriptname>\<Datei.ps1>` ab.
Signierer und Publisher-Vertrauen auf den Zielcomputern vorab einrichten.

Mit `bin/control windows-base --limit windows-gpo-writer --tags winrm_https_gpo --check`
die unverlinkte GPO prüfen. Ohne `--check` wird sie vorbereitet. Die Verknüpfung
in GPMC zuerst an einer Test-OU setzen. Der Standardfilter „Authentifizierte
Benutzer“ bleibt erhalten. Base prüft die verlinkte Richtlinie und
meldet Abweichungen zur Vorbereitung in einer unverlinkten GPO. Bei einer
abweichenden Altbindung die Listener-Einstellungen sichern und das verteilte
Skript lokal mit `-AdoptExistingThumbprint` und dem erfassten Fingerabdruck
ausführen. Vor dem Abschalten der Altversorgung den Task und HTTPS vom
Controller aus prüfen.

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
    "bin/control.d/windows-base.json",
    "bin/control.d/windows-base.sh",
    "lib/control/helpers.sh",
    "playbooks/windows/base.yml",
    "roles/winrm_https_gpo/tasks/main.yml",
    "roles/winrm_https_gpo/tasks/certificate.yml"
  ],
  "source_hashes": {
    "bin/control.d/windows-base.json": "69380b432916ce0570263b73fc14b86f4e071fb6d477deadae15191b729758c8",
    "bin/control.d/windows-base.sh": "2ff507b39535b1dad005713b7d67f0b9e5bbbda882ccbf55bc3d4443ce7b14c8",
    "lib/control/helpers.sh": "0e85c228bff745eb7ca81fa523a35588d5e935b83a976a66844f738ee119de6b",
    "playbooks/windows/base.yml": "df8f2af31799c8f231dd35c772d5b13832c84264cd5f33ad20d64a598ed8d082",
    "roles/winrm_https_gpo/tasks/main.yml": "43bbabf5c749effc849b12a8a524975734437d4601a259b5afac0e2c1231a79c",
    "roles/winrm_https_gpo/tasks/certificate.yml": "44cf1c45e1e767028a630ff2c731f2bf2c26e86b298e02dbc2c2b26c22f59895"
  },
  "i18n": {
    "en": {
      "title": "Set up the Windows baseline",
      "description": "# Set up the Windows baseline\n\nRun `bin/control windows-base --limit example-windows-host`. Add\n`--list-hosts` to preview the inventory selection or `--check` for Ansible check\nmode. Use `--all` to explicitly select every Windows inventory host.\n\nPrepare access with [windows-setup](windows-setup.md), then verify the connection\nwith [windows-check](windows-check.md). Base uses the existing WinRM HTTPS\nconnection and honors required Kerberos. It prepares the code and private state\ndirectories, maintains the WinRM service, and writes a run log on the controller.\n\nOptional components use local group or host settings. Configure their endpoints\nand artifacts before enabling them:\n\n- Fluent Bit (the Windows counterpart to rsyslog): `windows_fluent_bit_enabled`\n  and `windows_fluent_bit_start`. [Event Log forwarding](../playbooks/playbooks__windows__fluent_bit.md)\n- Checkmk: `features.checkmk` and membership in `checkmk_managed_hosts`. Set up\n  the target folders and agent package first. [Checkmk](checkmk.md)\n- Telegraf: `features.telegraf` and `windows_telegraf_manage`. [Telegraf](telegraf.md)\n- PowerShell library and local SQLite: `windows_base_script_library`. Prepare\n  the verified SQLite runtime and, where required, configure\n  [code signing](../configurations/windows-code-signing.md).\n\nWindows Base manages the WinRM HTTPS GPO when enabled on its designated writer.\nSet these values in that host's private `host_vars` and confirm that it has\nthe ActiveDirectory, GroupPolicy and NetSecurity modules. The Windows account\nneeds local administrator rights and the required AD and SYSVOL permissions.\n\n```yaml\nwinrm_gpo_enabled: true\nwinrm_gpo_management_host: windows-gpo-writer\nwinrm_gpo_domain: corp.example\nwinrm_gpo_name: WinRM HTTPS\nwinrm_gpo_certificate_template: WinRMHTTPS\nwinrm_gpo_remote_addresses: ['192.0.2.10']\nwinrm_gpo_manage_certificate_template: true\nwinrm_gpo_ca_host: windows-ca\n```\n\nBase can create the dedicated AD CS machine template and publish it on the\nconfigured enterprise CA. Domain Computers and Domain Controllers can enroll\nand autoenroll. Certificates use the DNS subject and SAN from AD, Server\nAuthentication and a non-exportable RSA key. Leave template management disabled\nto use an existing compatible and published template.\n\nConfigure the [Windows code signer](../configurations/windows-code-signing.md)\nand the publisher trust on target machines. Base places the signed script at\n`\\\\<domain>\\SYSVOL\\<domain>\\scripts\\<script name>\\<file.ps1>`. Preview with\n`bin/control windows-base --limit windows-gpo-writer --tags winrm_https_gpo --check`.\nRun the same selection without `--check` to stage the GPO. Review its settings\nand link it explicitly in GPMC, starting with a test OU. The GPO uses the\ndefault Authenticated Users filter. Base verifies the linked policy and reports\ndrift so changes can first be staged in an unlinked GPO. For an existing\nlistener with a different certificate or hostname, save its settings first and\nrun the distributed script locally with `-AdoptExistingThumbprint` and the\nobserved thumbprint. Verify the scheduled task and TLS from the controller\nbefore disabling the previous WinRM policy or task.\n\nDC Group Policy hardening is a separate [windows-gpo](windows-gpo.md) action.\nWindows Update, LAPS delegation, SYSVOL, and private jobs have their own playbooks.",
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
      "title": "Windows-Basis einrichten",
      "description": "# Windows-Basis einrichten\n\nMit `bin/control windows-base --limit beispiel-windows-host` starten.\n`--list-hosts` zeigt die Zielauswahl und `--check` nutzt den Ansible-Prüfmodus.\n`--all` wählt ausdrücklich alle Windows-Hosts aus dem Inventory.\n\nZuerst den Zugang mit [windows-setup](windows-setup.md) vorbereiten und über\n[windows-check](windows-check.md) testen. Base nutzt vorhandenes WinRM-HTTPS\neinschließlich vorgeschriebenem Kerberos. Es richtet Skript- und geschützte\nStatusverzeichnisse ein, hält den WinRM-Dienst bereit und protokolliert den Lauf\nauf dem Controller.\n\nOptionale Bausteine werden über Gruppen- oder Hostvariablen eingeschaltet.\nZiele und Artefakte zuerst konfigurieren.\n\n- Fluent Bit für Windows-Ereignisse als Gegenstück zu rsyslog mit\n  `windows_fluent_bit_enabled` und `windows_fluent_bit_start`.\n  [Ereignisweiterleitung](../playbooks/playbooks__windows__fluent_bit.md)\n- Checkmk mit `features.checkmk` für Mitglieder von `checkmk_managed_hosts`.\n  Zielordner und Agentpaket zuerst bereitstellen. [Checkmk](checkmk.md)\n- Telegraf mit `features.telegraf` und `windows_telegraf_manage`. [Telegraf](telegraf.md)\n- PowerShell-Bibliothek und lokales SQLite mit `windows_base_script_library`.\n  Geprüfte SQLite-Laufzeit bereitstellen und bei Bedarf\n  [Codesignatur](../configurations/windows-code-signing.md) einrichten.\n\nWindows Base verwaltet die WinRM-HTTPS-GPO nach Aktivierung auf dem dafür\nbestimmten Verwaltungshost. Die Variablen aus dem Beispiel kommen in dessen\nprivate `host_vars`. Der Host benötigt ActiveDirectory, GroupPolicy und\nNetSecurity. Das Windows-Konto braucht die erforderlichen Rechte lokal, in AD\nund auf SYSVOL. Mit `winrm_gpo_manage_certificate_template: true` legt Base die\nComputervorlage an und veröffentlicht sie auf `winrm_gpo_ca_host`.\nDomänencomputer und Domänencontroller erhalten Enrollment und Autoenrollment.\nBase legt das signierte Skript unter `\\\\<Domäne>\\SYSVOL\\<Domäne>\\scripts\\<Skriptname>\\<Datei.ps1>` ab.\nSignierer und Publisher-Vertrauen auf den Zielcomputern vorab einrichten.\n\nMit `bin/control windows-base --limit windows-gpo-writer --tags winrm_https_gpo --check`\ndie unverlinkte GPO prüfen. Ohne `--check` wird sie vorbereitet. Die Verknüpfung\nin GPMC zuerst an einer Test-OU setzen. Der Standardfilter „Authentifizierte\nBenutzer“ bleibt erhalten. Base prüft die verlinkte Richtlinie und\nmeldet Abweichungen zur Vorbereitung in einer unverlinkten GPO. Bei einer\nabweichenden Altbindung die Listener-Einstellungen sichern und das verteilte\nSkript lokal mit `-AdoptExistingThumbprint` und dem erfassten Fingerabdruck\nausführen. Vor dem Abschalten der Altversorgung den Task und HTTPS vom\nController aus prüfen.\n\nDC-GPO-Hardening läuft separat über [windows-gpo](windows-gpo.md).\nWindows Update, LAPS-Delegation, SYSVOL und private Jobs haben eigene Playbooks.",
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
