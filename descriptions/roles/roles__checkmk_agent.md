# Role checkmk_agent

Role: `roles/checkmk_agent`.

Task names as written in the role:

- Validate Checkmk settings and credentials
- Verify the selected Checkmk artifacts against independent SHA-256 pins
- Set the Checkmk hostname
- Create or move the host in Checkmk
- Activate Checkmk changes before registration
- Copy the Checkmk agent package
- Install the Checkmk agent
- Determine the selected Linux plugins
- Create Checkmk plugin directories
- Deploy available Checkmk plugins
- Require TLS enrollment for the intended Checkmk host and site
- Enable the Checkmk agent socket
- Remove the private agent installation directory

The parameters list public role defaults. Internal facts, registered values and private host credentials are not form inputs.

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

On Debian-family Linux and Windows the role resolves and verifies the agent
and selected plugins before deployment. Configure the
[SSH checksum source](../commands/checkmk-download.md) once, or supply explicit
`checkmk_artifact_sha256` pins. Check mode checks the trust configuration and
local pins without writing to the cache or downloading packages.

## Enroll a new agent

The role creates the host, installs the agent and starts its socket or service.
If there is no matching registration, the role stops at the enrollment check.
From a privileged terminal on the target, run:

```sh
cmk-agent-ctl register --hostname HOST --server SERVER --site SITE --user USER
```

In Windows PowerShell, invoke `& 'C:\Program Files (x86)\checkmk\service\cmk-agent-ctl.exe'`
with the same arguments. Use the role's `checkmk_hostname` (or inventory
hostname), `checkmk_server`, `checkmk_site` and `checkmk_registration_user`.
Check the presented Agent Receiver certificate against a copy or fingerprint
obtained directly from the trusted site administrator. The receiver certificate
can differ from the site's web certificate. Accept it only if it matches, and
provide the registration password at the interactive prompt. Then rerun the role.
Existing registrations must match the intended site ID and hostname; review a
conflict before making changes. Set `checkmk_linux_registration_site_id` or
`checkmk_windows_registration_site_id` when the trusted site advertises a different
canonical site ID.

## Sources and maintenance

- `roles/checkmk_agent/tasks/main.yml`
- `roles/checkmk_agent/defaults/main.yml`
- `roles/checkmk_agent/tasks/verify_artifacts.yml`
- `scripts/checkmk_artifacts.py`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

## Per-task TLS certificate validation (1.1.0)

In `group_vars/all/settings.yml`, `tls_validate_certs.checkmk_managed_host` covers creating or moving the centrally managed Checkmk host. `tls_validate_certs.checkmk_agent_activation` covers activating changes before registration. Each inherits `tls_validate_certs_default` (default true). An explicit false disables only that check.

The site default is `tls_validate_certs_default`, normally true. Telegram tasks independently default to true unless their own override is set.

<details>
<summary>Deutsch</summary>

# Rolle checkmk_agent

Rolle: `roles/checkmk_agent`.

Im Bestand definierte Aufgaben:

- Validate Checkmk settings and credentials
- Verify the selected Checkmk artifacts against independent SHA-256 pins
- Set the Checkmk hostname
- Create or move the host in Checkmk
- Activate Checkmk changes before registration
- Copy the Checkmk agent package
- Install the Checkmk agent
- Determine the selected Linux plugins
- Create Checkmk plugin directories
- Deploy available Checkmk plugins
- Require TLS enrollment for the intended Checkmk host and site
- Enable the Checkmk agent socket
- Remove the private agent installation directory

Die Parameterliste beschreibt vorhandene oeffentliche Defaults. Task-interne Fakten, Registerwerte und Hostsecrets werden nicht in Eingabeparameter umgedeutet.


## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

Unter Debian-basiertem Linux und Windows ermittelt und prüft die Rolle Agent
und ausgewählte Plugins vor der Auslieferung. Einmalig die
[SSH-Prüfsummenquelle](../commands/checkmk-download.md) einrichten oder explizite
`checkmk_artifact_sha256`-Pins setzen. `--check` prüft die Vertrauenskonfiguration
und lokale Pins ohne Downloads oder Änderungen am Cache.

## Neuen Agenten registrieren

Die Rolle legt den Host an, installiert den Agenten und startet Socket oder
Dienst. Fehlt die passende Registrierung, hält die Rolle bei der Prüfung an.
Auf dem Zielhost in einem Terminal mit Administratorrechten
`cmk-agent-ctl register --hostname HOST --server SERVER --site SITE --user USER`
ausführen. Unter Windows dieselben Argumente mit
`& 'C:\Program Files (x86)\checkmk\service\cmk-agent-ctl.exe'` verwenden.
Das angezeigte Zertifikat des Agent Receivers mit dem vertrauenswürdig
bezogenen Zertifikat oder Fingerabdruck des Site-Administrators abgleichen.
Es kann vom Web-Zertifikat der Site abweichen. Nur bei Übereinstimmung
bestätigen und das Passwort über die Eingabeaufforderung eingeben.
Anschließend die Rolle erneut ausführen. Bestehende Verbindungen bei
Abweichungen zuerst prüfen. Mit `checkmk_linux_registration_site_id` oder
`checkmk_windows_registration_site_id` kann die kanonische Site-ID angegeben werden.

## Quellen und Pflege

- `roles/checkmk_agent/tasks/main.yml`
- `roles/checkmk_agent/defaults/main.yml`
- `roles/checkmk_agent/tasks/verify_artifacts.yml`
- `scripts/checkmk_artifacts.py`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.


## TLS-Zertifikatspruefung pro Aufgabe (1.1.0)

Optionale Eintraege unter `tls_validate_certs` in `group_vars/all/settings.yml`.
Fehlende Eintraege erben tls_validate_certs_default (ohne Standortstandard true); explizites false deaktiviert nur die genannte Pruefung.
- `tls_validate_certs.checkmk_managed_host`: CheckMK-Host zentral anlegen oder verschieben (Standard true).
- `tls_validate_certs.checkmk_agent_activation`: CheckMK-Aenderungen vor Registrierung aktivieren (Standard true).

Standortstandard: tls_validate_certs_default (ohne Eintrag true). Telegram-Aufgaben
verwenden unabhaengig davon true als Default, ausser bei explizitem Task-Override.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "role",
  "ref": "roles/checkmk_agent",
  "title": "Rolle checkmk_agent",
  "documented": false,
  "fields": [
    {
      "id": "checkmk_agent_package_tmp",
      "label": "checkmk_agent_package_tmp",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "default": "/tmp/check-mk-agent.deb"
    },
    {
      "id": "checkmk_plugin_base_dir",
      "label": "checkmk_plugin_base_dir",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "default": "/usr/lib/check_mk_agent/plugins"
    },
    {
      "id": "checkmk_local_base_dir",
      "label": "checkmk_local_base_dir",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "default": "/usr/lib/check_mk_agent/local"
    },
    {
      "id": "checkmk_linux_base_plugins",
      "label": "checkmk_linux_base_plugins",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "resolution": "dynamisch oder strukturierter Default; Quelle konsultieren"
    },
    {
      "id": "checkmk_docker_plugins",
      "label": "checkmk_docker_plugins",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "resolution": "dynamisch oder strukturierter Default; Quelle konsultieren"
    },
    {
      "id": "checkmk_smart_plugins",
      "label": "checkmk_smart_plugins",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "resolution": "dynamisch oder strukturierter Default; Quelle konsultieren"
    },
    {
      "id": "checkmk_cups_plugins",
      "label": "checkmk_cups_plugins",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "resolution": "dynamisch oder strukturierter Default; Quelle konsultieren"
    },
    {
      "id": "checkmk_webserver_plugins",
      "label": "checkmk_webserver_plugins",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "resolution": "dynamisch oder strukturierter Default; Quelle konsultieren"
    },
    {
      "id": "checkmk_database_plugins",
      "label": "checkmk_database_plugins",
      "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "resolution": "dynamisch oder strukturierter Default; Quelle konsultieren"
    }
  ],
  "constraints": [],
  "sources": [
    "roles/checkmk_agent/tasks/main.yml",
    "roles/checkmk_agent/defaults/main.yml",
    "roles/checkmk_agent/tasks/verify_artifacts.yml",
    "scripts/checkmk_artifacts.py"
  ],
  "source_hashes": {
    "roles/checkmk_agent/defaults/main.yml": "33f4a7291b6f6df8672281c6659ed58ea8e6efa807b497bf4fc00197d609e572",
    "roles/checkmk_agent/tasks/main.yml": "dc7524c06bcae95d51155d4b12b2e8ae05bedccbd6aaaffb0d42ed1b82cf2893",
    "roles/checkmk_agent/tasks/verify_artifacts.yml": "4f3bcee6de97d832ddb5f383b6a153993798171af6146e687e27fa39c1549fab",
    "scripts/checkmk_artifacts.py": "d60c49e0664dbce97f6fca3234a1c2d4d31e093f8a4952f8538365d2038525d1"
  },
  "i18n": {
    "de": {
      "title": "Rolle checkmk_agent",
      "description": "# Rolle checkmk_agent\n\nRolle: `roles/checkmk_agent`.\n\nIm Bestand definierte Aufgaben:\n\n- Validate Checkmk settings and credentials\n- Verify the selected Checkmk artifacts against independent SHA-256 pins\n- Set the Checkmk hostname\n- Create or move the host in Checkmk\n- Activate Checkmk changes before registration\n- Copy the Checkmk agent package\n- Install the Checkmk agent\n- Determine the selected Linux plugins\n- Create Checkmk plugin directories\n- Deploy available Checkmk plugins\n- Require TLS enrollment for the intended Checkmk host and site\n- Enable the Checkmk agent socket\n- Remove the private agent installation directory\n\nDie Parameterliste beschreibt vorhandene oeffentliche Defaults. Task-interne Fakten, Registerwerte und Hostsecrets werden nicht in Eingabeparameter umgedeutet.\n\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\nUnter Debian-basiertem Linux und Windows ermittelt und prüft die Rolle Agent\nund ausgewählte Plugins vor der Auslieferung. Einmalig die\n[SSH-Prüfsummenquelle](../commands/checkmk-download.md) einrichten oder explizite\n`checkmk_artifact_sha256`-Pins setzen. `--check` prüft die Vertrauenskonfiguration\nund lokale Pins ohne Downloads oder Änderungen am Cache.\n\n## Neuen Agenten registrieren\n\nDie Rolle legt den Host an, installiert den Agenten und startet Socket oder\nDienst. Fehlt die passende Registrierung, hält die Rolle bei der Prüfung an.\nAuf dem Zielhost in einem Terminal mit Administratorrechten\n`cmk-agent-ctl register --hostname HOST --server SERVER --site SITE --user USER`\nausführen. Unter Windows dieselben Argumente mit\n`& 'C:\\Program Files (x86)\\checkmk\\service\\cmk-agent-ctl.exe'` verwenden.\nDas angezeigte Zertifikat des Agent Receivers mit dem vertrauenswürdig\nbezogenen Zertifikat oder Fingerabdruck des Site-Administrators abgleichen.\nEs kann vom Web-Zertifikat der Site abweichen. Nur bei Übereinstimmung\nbestätigen und das Passwort über die Eingabeaufforderung eingeben.\nAnschließend die Rolle erneut ausführen. Bestehende Verbindungen bei\nAbweichungen zuerst prüfen. Mit `checkmk_linux_registration_site_id` oder\n`checkmk_windows_registration_site_id` kann die kanonische Site-ID angegeben werden.\n\n## Quellen und Pflege\n\n- `roles/checkmk_agent/tasks/main.yml`\n- `roles/checkmk_agent/defaults/main.yml`\n- `roles/checkmk_agent/tasks/verify_artifacts.yml`\n- `scripts/checkmk_artifacts.py`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.\n\n\n## TLS-Zertifikatspruefung pro Aufgabe (1.1.0)\n\nOptionale Eintraege unter `tls_validate_certs` in `group_vars/all/settings.yml`.\nFehlende Eintraege erben tls_validate_certs_default (ohne Standortstandard true); explizites false deaktiviert nur die genannte Pruefung.\n- `tls_validate_certs.checkmk_managed_host`: CheckMK-Host zentral anlegen oder verschieben (Standard true).\n- `tls_validate_certs.checkmk_agent_activation`: CheckMK-Aenderungen vor Registrierung aktivieren (Standard true).\n\nStandortstandard: tls_validate_certs_default (ohne Eintrag true). Telegram-Aufgaben\nverwenden unabhaengig davon true als Default, ausser bei explizitem Task-Override.",
      "fields": {
        "checkmk_agent_package_tmp": {
          "label": "checkmk_agent_package_tmp",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "checkmk_plugin_base_dir": {
          "label": "checkmk_plugin_base_dir",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "checkmk_local_base_dir": {
          "label": "checkmk_local_base_dir",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "checkmk_linux_base_plugins": {
          "label": "checkmk_linux_base_plugins",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "checkmk_docker_plugins": {
          "label": "checkmk_docker_plugins",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "checkmk_smart_plugins": {
          "label": "checkmk_smart_plugins",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "checkmk_cups_plugins": {
          "label": "checkmk_cups_plugins",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "checkmk_webserver_plugins": {
          "label": "checkmk_webserver_plugins",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        },
        "checkmk_database_plugins": {
          "label": "checkmk_database_plugins",
          "description": "Rollen-Default; Bedeutung ueber die aufgefuehrten Tasks pruefen. Keine eigene Feldbeschreibung im Bestand."
        }
      }
    },
    "en": {
      "title": "Role checkmk_agent",
      "description": "# Role checkmk_agent\n\nRole: `roles/checkmk_agent`.\n\nTask names as written in the role:\n\n- Validate Checkmk settings and credentials\n- Verify the selected Checkmk artifacts against independent SHA-256 pins\n- Set the Checkmk hostname\n- Create or move the host in Checkmk\n- Activate Checkmk changes before registration\n- Copy the Checkmk agent package\n- Install the Checkmk agent\n- Determine the selected Linux plugins\n- Create Checkmk plugin directories\n- Deploy available Checkmk plugins\n- Require TLS enrollment for the intended Checkmk host and site\n- Enable the Checkmk agent socket\n- Remove the private agent installation directory\n\nThe parameters list public role defaults. Internal facts, registered values and private host credentials are not form inputs.\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\nOn Debian-family Linux and Windows the role resolves and verifies the agent\nand selected plugins before deployment. Configure the\n[SSH checksum source](../commands/checkmk-download.md) once, or supply explicit\n`checkmk_artifact_sha256` pins. Check mode checks the trust configuration and\nlocal pins without writing to the cache or downloading packages.\n\n## Enroll a new agent\n\nThe role creates the host, installs the agent and starts its socket or service.\nIf there is no matching registration, the role stops at the enrollment check.\nFrom a privileged terminal on the target, run:\n\n```sh\ncmk-agent-ctl register --hostname HOST --server SERVER --site SITE --user USER\n```\n\nIn Windows PowerShell, invoke `& 'C:\\Program Files (x86)\\checkmk\\service\\cmk-agent-ctl.exe'`\nwith the same arguments. Use the role's `checkmk_hostname` (or inventory\nhostname), `checkmk_server`, `checkmk_site` and `checkmk_registration_user`.\nCheck the presented Agent Receiver certificate against a copy or fingerprint\nobtained directly from the trusted site administrator. The receiver certificate\ncan differ from the site's web certificate. Accept it only if it matches, and\nprovide the registration password at the interactive prompt. Then rerun the role.\nExisting registrations must match the intended site ID and hostname; review a\nconflict before making changes. Set `checkmk_linux_registration_site_id` or\n`checkmk_windows_registration_site_id` when the trusted site advertises a different\ncanonical site ID.\n\n## Sources and maintenance\n\n- `roles/checkmk_agent/tasks/main.yml`\n- `roles/checkmk_agent/defaults/main.yml`\n- `roles/checkmk_agent/tasks/verify_artifacts.yml`\n- `scripts/checkmk_artifacts.py`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.\n\n## Per-task TLS certificate validation (1.1.0)\n\nIn `group_vars/all/settings.yml`, `tls_validate_certs.checkmk_managed_host` covers creating or moving the centrally managed Checkmk host. `tls_validate_certs.checkmk_agent_activation` covers activating changes before registration. Each inherits `tls_validate_certs_default` (default true). An explicit false disables only that check.\n\nThe site default is `tls_validate_certs_default`, normally true. Telegram tasks independently default to true unless their own override is set.",
      "fields": {
        "checkmk_agent_package_tmp": {
          "label": "checkmk_agent_package_tmp",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "checkmk_plugin_base_dir": {
          "label": "checkmk_plugin_base_dir",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "checkmk_local_base_dir": {
          "label": "checkmk_local_base_dir",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "checkmk_linux_base_plugins": {
          "label": "checkmk_linux_base_plugins",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "checkmk_docker_plugins": {
          "label": "checkmk_docker_plugins",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "checkmk_smart_plugins": {
          "label": "checkmk_smart_plugins",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "checkmk_cups_plugins": {
          "label": "checkmk_cups_plugins",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "checkmk_webserver_plugins": {
          "label": "checkmk_webserver_plugins",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        },
        "checkmk_database_plugins": {
          "label": "checkmk_database_plugins",
          "description": "Role default. Consult the listed tasks for its purpose. The original role has no separate field description."
        }
      }
    }
  }
}
```

</details>
