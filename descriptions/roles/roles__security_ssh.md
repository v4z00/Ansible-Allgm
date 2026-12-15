# Role security_ssh

Role: `roles/security_ssh`.

The systemd rollback timer protects SSH configuration changes for `ssh_rollback_timeout_seconds` (default 300, minimum 120). A separate OpenSSH login must succeed before cancellation. Verify local listener addresses and keep console access during the pilot. Without a usable address the role may leave SSH listening on all interfaces.

Workflow:

- Validate additional SSH listen addresses
- Check that additional SSH listen addresses are assigned locally
- Validate the SSH authentication mode
- Validate the break-glass password
- Create the break-glass user
- Create the restricted break-glass bin directory
- Provide only su for break-glass access
- Install the restricted break-glass profile
- Create the SSH drop-in directory
- Ensure sshd includes the drop-in directory
- Disable direct root login overrides in sshd_config
- Deploy the hardened SSH configuration
- Validate the complete SSH configuration
- Reload SSH after syntax and effective configuration checks
- Confirm a fresh connection or restore the previous configuration

The parameters list public role defaults. Internal facts, registered values and private host credentials are not form inputs.

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `roles/security_ssh/tasks/main.yml`
- `roles/security_ssh/defaults/main.yml`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

<details>
<summary>Deutsch</summary>

# Rolle security_ssh

Rolle: `roles/security_ssh`.

Der systemd-Timer schützt SSH-Konfigurationsänderungen für `ssh_rollback_timeout_seconds` (Standard 300, mindestens 120). Erst eine neue OpenSSH-Anmeldung hebt die Rückfallsicherung auf. Beim Pilotversuch Konsolenzugriff bereithalten und lokale Adressen prüfen. Ohne geeignete Adresse kann SSH auf allen Schnittstellen lauschen.

Ablauf:

- Validate additional SSH listen addresses
- Check that additional SSH listen addresses are assigned locally
- Validate the SSH authentication mode
- Validate the break-glass password
- Create the break-glass user
- Create the restricted break-glass bin directory
- Provide only su for break-glass access
- Install the restricted break-glass profile
- Create the SSH drop-in directory
- Ensure sshd includes the drop-in directory
- Disable direct root login overrides in sshd_config
- Deploy the hardened SSH configuration
- Validate the complete SSH configuration
- SSH nach Syntax- und Konfigurationsprüfung neu laden
- Neue Anmeldung bestätigen oder die alte Konfiguration wiederherstellen

Die Parameterliste beschreibt vorhandene oeffentliche Defaults. Task-interne Fakten, Registerwerte und Hostsecrets werden nicht in Eingabeparameter umgedeutet.


## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `roles/security_ssh/tasks/main.yml`
- `roles/security_ssh/defaults/main.yml`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "role",
  "ref": "roles/security_ssh",
  "title": "Rolle security_ssh",
  "documented": false,
  "fields": [
    {
      "id": "ssh_breakglass_enabled",
      "label": "ssh_breakglass_enabled",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "default": false
    },
    {
      "id": "ssh_breakglass_user",
      "label": "ssh_breakglass_user",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "default": "ansible-rescue"
    },
    {
      "id": "ssh_breakglass_uid",
      "label": "ssh_breakglass_uid",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "integer",
      "required": false,
      "sensitive": false,
      "default": 3030
    },
    {
      "id": "ssh_breakglass_home",
      "label": "ssh_breakglass_home",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "default": "/home/ansible-rescue"
    },
    {
      "id": "ssh_breakglass_password",
      "label": "ssh_breakglass_password",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": true
    },
    {
      "id": "ssh_breakglass_password_salt",
      "label": "ssh_breakglass_password_salt",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": true
    }
  ],
  "constraints": [],
  "sources": [
    "roles/security_ssh/tasks/main.yml",
    "roles/security_ssh/defaults/main.yml"
  ],
  "source_hashes": {
    "roles/security_ssh/defaults/main.yml": "7b3b94fb25d2ccad3fb74ae67ee08ad6b194cdcc26160595b7d6ced2eed76882",
    "roles/security_ssh/tasks/main.yml": "0c61a65ce628270cb1f63fceec78c48a8c9867c7b9c5816532a036ab714ab8ac"
  },
  "i18n": {
    "de": {
      "title": "Rolle security_ssh",
      "description": "# Rolle security_ssh\n\nRolle: `roles/security_ssh`.\n\nDer systemd-Timer schützt SSH-Konfigurationsänderungen für `ssh_rollback_timeout_seconds` (Standard 300, mindestens 120). Erst eine neue OpenSSH-Anmeldung hebt die Rückfallsicherung auf. Beim Pilotversuch Konsolenzugriff bereithalten und lokale Adressen prüfen. Ohne geeignete Adresse kann SSH auf allen Schnittstellen lauschen.\n\nAblauf:\n\n- Validate additional SSH listen addresses\n- Check that additional SSH listen addresses are assigned locally\n- Validate the SSH authentication mode\n- Validate the break-glass password\n- Create the break-glass user\n- Create the restricted break-glass bin directory\n- Provide only su for break-glass access\n- Install the restricted break-glass profile\n- Create the SSH drop-in directory\n- Ensure sshd includes the drop-in directory\n- Disable direct root login overrides in sshd_config\n- Deploy the hardened SSH configuration\n- Validate the complete SSH configuration\n- SSH nach Syntax- und Konfigurationsprüfung neu laden\n- Neue Anmeldung bestätigen oder die alte Konfiguration wiederherstellen\n\nDie Parameterliste beschreibt vorhandene oeffentliche Defaults. Task-interne Fakten, Registerwerte und Hostsecrets werden nicht in Eingabeparameter umgedeutet.\n\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `roles/security_ssh/tasks/main.yml`\n- `roles/security_ssh/defaults/main.yml`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
      "fields": {
        "ssh_breakglass_enabled": {
          "label": "ssh_breakglass_enabled",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "ssh_breakglass_user": {
          "label": "ssh_breakglass_user",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "ssh_breakglass_uid": {
          "label": "ssh_breakglass_uid",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "ssh_breakglass_home": {
          "label": "ssh_breakglass_home",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "ssh_breakglass_password": {
          "label": "ssh_breakglass_password",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "ssh_breakglass_password_salt": {
          "label": "ssh_breakglass_password_salt",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        }
      }
    },
    "en": {
      "title": "Role security_ssh",
      "description": "# Role security_ssh\n\nRole: `roles/security_ssh`.\n\nThe systemd rollback timer protects SSH configuration changes for `ssh_rollback_timeout_seconds` (default 300, minimum 120). A separate OpenSSH login must succeed before cancellation. Verify local listener addresses and keep console access during the pilot. Without a usable address the role may leave SSH listening on all interfaces.\n\nWorkflow:\n\n- Validate additional SSH listen addresses\n- Check that additional SSH listen addresses are assigned locally\n- Validate the SSH authentication mode\n- Validate the break-glass password\n- Create the break-glass user\n- Create the restricted break-glass bin directory\n- Provide only su for break-glass access\n- Install the restricted break-glass profile\n- Create the SSH drop-in directory\n- Ensure sshd includes the drop-in directory\n- Disable direct root login overrides in sshd_config\n- Deploy the hardened SSH configuration\n- Validate the complete SSH configuration\n- Reload SSH after syntax and effective configuration checks\n- Confirm a fresh connection or restore the previous configuration\n\nThe parameters list public role defaults. Internal facts, registered values and private host credentials are not form inputs.\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `roles/security_ssh/tasks/main.yml`\n- `roles/security_ssh/defaults/main.yml`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
      "fields": {
        "ssh_breakglass_enabled": {
          "label": "ssh_breakglass_enabled",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "ssh_breakglass_user": {
          "label": "ssh_breakglass_user",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "ssh_breakglass_uid": {
          "label": "ssh_breakglass_uid",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "ssh_breakglass_home": {
          "label": "ssh_breakglass_home",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "ssh_breakglass_password": {
          "label": "ssh_breakglass_password",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "ssh_breakglass_password_salt": {
          "label": "ssh_breakglass_password_salt",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        }
      }
    }
  }
}
```

</details>
