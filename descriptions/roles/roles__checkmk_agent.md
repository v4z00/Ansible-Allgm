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

The normal playbook run enrolls new Checkmk 2.5 agents in **Standard Pull** on
Debian-family Linux and Windows. `--check` does not enroll agents. Existing
direct registrations still must match the expected site ID and exact hostname
and report `Registered`. Existing imported Pull registrations are verified
without enrolling again. Push and automatic host creation are outside this workflow.

Use the [verified SSH site connection](../commands/checkmk-download.md), even
when all artifacts are pinned. Without an explicit SSH alias, a literal
`checkmk_server` IP is used without its Receiver port. The controller must
already know the SSH host key. The SSH account (inside Docker if configured)
needs read access to OMD Receiver configuration, certificates and UUID links,
use of the site's TLS identity, and a private writable lock directory in
`var/agent-receiver`. The host needs `/usr/bin/python3` and `/usr/bin/openssl`.
Set `checkmk_registration_user` and `checkmk_registration_password` for a Checkmk
account allowed to register the existing host. The controller must reach
`checkmk_server` (use an explicit Receiver port if it differs from the OMD
port) and the site must reach the agent's Pull port (default 6556;
`checkmk_linux_agent_port` or `checkmk_windows_agent_port`). Limit agent-port
access to monitoring hosts before installation: the vendor package may briefly
offer legacy Pull before its initial TLS registration completes.

The controller checks the Receiver against the leaf and CA obtained fresh over
SSH. Registration itself uses the site's loopback Receiver and checks the same
certificate on the TLS connection before sending credentials. Import data
travels via protected stdin, and the site verifies the hostname-to-UUID links
and proves possession of the exact UUID's agent certificate via mutual TLS.
An optional `checkmk_receiver_sha256` must match the verified leaf fingerprint.
If API certificate validation is disabled for managed hosts, the enrollment
preflight reads the host configuration through SSH on the site's loopback API.

Ansible enrollments share a lock per site/host. Do not register the same host
manually or via another controller outside this workflow during enrollment:
Checkmk does not protect the read/write interval from external writers. On a
conflict or a failure after site registration, inspect the target and site
before retrying. The role neither replaces nor deletes an assignment to recover.
If the site cannot be reached, enrollment is impossible, or identity checks
fail, A1 reports the skipped Checkmk operation in red with its reason and
stops Checkmk for the affected host. The Checkmk and Windows Base playbooks
record a failed host through the normal result path after independent work.

## Sources and maintenance

- `roles/checkmk_agent/tasks/main.yml`
- `roles/checkmk_agent/tasks/managed.yml`
- `roles/checkmk_agent/defaults/main.yml`
- `roles/checkmk_agent/tasks/verify_artifacts.yml`
- `scripts/checkmk_artifacts.py`
- `roles/checkmk_agent/tasks/enroll.yml`
- `roles/checkmk_agent/tasks/register_pull.yml`
- `roles/checkmk_agent/tasks/pull_status.yml`
- `scripts/checkmk_registration.py`
- `scripts/checkmk_registration_site.py`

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

Der normale Playbook-Lauf registriert neue Checkmk-2.5-Agenten unter
Debian-basiertem Linux und Windows für **Standard-Pull**. `--check` registriert
nichts. Bestehende direkte Verbindungen müssen weiterhin die erwartete Site-ID
und den exakten Hostnamen mit `Registered` melden. Bestehende Pull-Importe
werden ohne erneute Registrierung verifiziert. Push und automatische
Hostanlage durch den Agenten sind nicht Teil dieses Ablaufs.

Die [verifizierte SSH-Site-Verbindung](../commands/checkmk-download.md) auch
bei gepinnten Artefakten einrichten. Ohne explizites SSH-Ziel verwendet der
Controller eine IP aus `checkmk_server` ohne Receiver-Port. Der SSH-Hostkey
muss bereits bekannt sein. Das SSH-Konto (bei Docker im Container)
braucht Leserechte an OMD-Receiver-Konfiguration, Zertifikaten und UUID-Links,
Zugriff auf die TLS-Identität der Site und ein privates beschreibbares
Sperrverzeichnis in `var/agent-receiver`. Auf der Site werden
`/usr/bin/python3` und `/usr/bin/openssl` benötigt. `checkmk_registration_user`
und `checkmk_registration_password` für ein zur Registrierung berechtigtes
Konto hinterlegen. Der Controller muss `checkmk_server` erreichen (mit
explizitem Receiver-Port, wenn er vom OMD-Port abweicht); die Site muss den
Pull-Port des Agenten erreichen (Standard 6556, `checkmk_linux_agent_port`
oder `checkmk_windows_agent_port`). Agent-Port vor der Paketinstallation auf
Monitoring-Quellen begrenzen: Das Herstellerpaket kann bis zur ersten
erfolgreichen TLS-Registrierung kurz Legacy-Pull anbieten.

Der Controller gleicht den Receiver mit dem frisch über SSH bezogenen
Site-Zertifikat samt CA ab. Für die Registrierung selbst prüft der Helfer
am Loopback-Receiver dasselbe Zertifikat auf der TLS-Verbindung, bevor er
Anmeldedaten sendet. Der Import erfolgt über geschütztes stdin. Anschließend
prüft die Site die Zuordnung von Hostname und UUID und weist das
Agentenzertifikat der exakten UUID per gegenseitigem TLS nach.
Ein optionales `checkmk_receiver_sha256` muss zum verifizierten
Receiver-Fingerprint passen.
Bei ausgeschalteter API-Zertifikatsprüfung für verwaltete Hosts liest die
Registrierung die Hostkonfiguration über SSH an der Loopback-API der Site.

Ansible-Registrierungen teilen sich eine Sperre pro Site und Host. Denselben
Host währenddessen nicht manuell oder durch externe Clients registrieren:
Checkmk schützt das Zeitfenster zwischen Lesen und Schreiben nicht vor
Vorgängen außerhalb dieser Sperre. Bei einem Konflikt oder Fehler nach der
Site-Zuordnung Site und Agent prüfen, bevor der Lauf wiederholt wird. Die
Rolle ersetzt oder löscht zur Fehlerbehebung keine Zuordnung.
Bei unerreichbarer Site, nicht möglicher Registrierung oder fehlgeschlagener
Identitätsprüfung meldet A1 das unerwartete Überspringen rot mit Grund und
stoppt Checkmk für den betroffenen Host. Die Checkmk- und Windows-Base-Playbooks
melden den Host nach unabhängigen Aufgaben über den normalen Ergebnisweg als
fehlgeschlagen.

## Quellen und Pflege

- `roles/checkmk_agent/tasks/main.yml`
- `roles/checkmk_agent/tasks/managed.yml`
- `roles/checkmk_agent/defaults/main.yml`
- `roles/checkmk_agent/tasks/verify_artifacts.yml`
- `scripts/checkmk_artifacts.py`
- `roles/checkmk_agent/tasks/enroll.yml`
- `roles/checkmk_agent/tasks/register_pull.yml`
- `roles/checkmk_agent/tasks/pull_status.yml`
- `scripts/checkmk_registration.py`
- `scripts/checkmk_registration_site.py`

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
    "roles/checkmk_agent/tasks/managed.yml",
    "roles/checkmk_agent/defaults/main.yml",
    "roles/checkmk_agent/tasks/verify_artifacts.yml",
    "scripts/checkmk_artifacts.py",
    "roles/checkmk_agent/tasks/enroll.yml",
    "roles/checkmk_agent/tasks/register_pull.yml",
    "roles/checkmk_agent/tasks/pull_status.yml",
    "scripts/checkmk_registration.py",
    "scripts/checkmk_registration_site.py"
  ],
  "source_hashes": {
    "roles/checkmk_agent/defaults/main.yml": "22fd54d18636e7314054518468afd4b128fd37bd6ca7154ad2a78a2cb9e2492b",
    "roles/checkmk_agent/tasks/main.yml": "f51293435db3f6bc35c9abf7df66bcabe28994ca3c994809d5e6f27b7d8ad554",
    "roles/checkmk_agent/tasks/verify_artifacts.yml": "f6d5eeba5f83f9ee41432e03c83df45c05bab5b779f5cd871bd5e8853ef48c96",
    "scripts/checkmk_artifacts.py": "704c6769f0d83b5451a59240488fad9dfe968f2d857d38bc6baae8dbb352a4fb",
    "roles/checkmk_agent/tasks/enroll.yml": "d58f072508a9b7e9c6e466fc03398f86df5f4d73d6906f3fdabe259dbd40249a",
    "roles/checkmk_agent/tasks/register_pull.yml": "8c1575f5eddedc431b7f4c790f61c76797a0343e248bb600dafb268c71fa9793",
    "roles/checkmk_agent/tasks/pull_status.yml": "7d4576fef98e93893428b204b7b7d6f75c871c7d4d1e58163b8608012aea4054",
    "scripts/checkmk_registration.py": "467a3f999b96be414138863b00a121f929e715049a95cac8daa32995adf65e69",
    "scripts/checkmk_registration_site.py": "6aaa0ac28728deea612001d5466952b16c43a8f3a8e756305c872511335d4fff",
    "roles/checkmk_agent/tasks/managed.yml": "4f107d3db613564976f72492ab7ec2a1779db6d078dc0a6109e866de0501e2af"
  },
  "i18n": {
    "de": {
      "title": "Rolle checkmk_agent",
      "description": "# Rolle checkmk_agent\n\nRolle: `roles/checkmk_agent`.\n\nIm Bestand definierte Aufgaben:\n\n- Validate Checkmk settings and credentials\n- Verify the selected Checkmk artifacts against independent SHA-256 pins\n- Set the Checkmk hostname\n- Create or move the host in Checkmk\n- Activate Checkmk changes before registration\n- Copy the Checkmk agent package\n- Install the Checkmk agent\n- Determine the selected Linux plugins\n- Create Checkmk plugin directories\n- Deploy available Checkmk plugins\n- Require TLS enrollment for the intended Checkmk host and site\n- Enable the Checkmk agent socket\n- Remove the private agent installation directory\n\nDie Parameterliste beschreibt vorhandene oeffentliche Defaults. Task-interne Fakten, Registerwerte und Hostsecrets werden nicht in Eingabeparameter umgedeutet.\n\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\nUnter Debian-basiertem Linux und Windows ermittelt und prüft die Rolle Agent\nund ausgewählte Plugins vor der Auslieferung. Einmalig die\n[SSH-Prüfsummenquelle](../commands/checkmk-download.md) einrichten oder explizite\n`checkmk_artifact_sha256`-Pins setzen. `--check` prüft die Vertrauenskonfiguration\nund lokale Pins ohne Downloads oder Änderungen am Cache.\n\n## Neuen Agenten registrieren\n\nDer normale Playbook-Lauf registriert neue Checkmk-2.5-Agenten unter\nDebian-basiertem Linux und Windows für **Standard-Pull**. `--check` registriert\nnichts. Bestehende direkte Verbindungen müssen weiterhin die erwartete Site-ID\nund den exakten Hostnamen mit `Registered` melden. Bestehende Pull-Importe\nwerden ohne erneute Registrierung verifiziert. Push und automatische\nHostanlage durch den Agenten sind nicht Teil dieses Ablaufs.\n\nDie [verifizierte SSH-Site-Verbindung](../commands/checkmk-download.md) auch\nbei gepinnten Artefakten einrichten. Ohne explizites SSH-Ziel verwendet der\nController eine IP aus `checkmk_server` ohne Receiver-Port. Der SSH-Hostkey\nmuss bereits bekannt sein. Das SSH-Konto (bei Docker im Container)\nbraucht Leserechte an OMD-Receiver-Konfiguration, Zertifikaten und UUID-Links,\nZugriff auf die TLS-Identität der Site und ein privates beschreibbares\nSperrverzeichnis in `var/agent-receiver`. Auf der Site werden\n`/usr/bin/python3` und `/usr/bin/openssl` benötigt. `checkmk_registration_user`\nund `checkmk_registration_password` für ein zur Registrierung berechtigtes\nKonto hinterlegen. Der Controller muss `checkmk_server` erreichen (mit\nexplizitem Receiver-Port, wenn er vom OMD-Port abweicht); die Site muss den\nPull-Port des Agenten erreichen (Standard 6556, `checkmk_linux_agent_port`\noder `checkmk_windows_agent_port`). Agent-Port vor der Paketinstallation auf\nMonitoring-Quellen begrenzen: Das Herstellerpaket kann bis zur ersten\nerfolgreichen TLS-Registrierung kurz Legacy-Pull anbieten.\n\nDer Controller gleicht den Receiver mit dem frisch über SSH bezogenen\nSite-Zertifikat samt CA ab. Für die Registrierung selbst prüft der Helfer\nam Loopback-Receiver dasselbe Zertifikat auf der TLS-Verbindung, bevor er\nAnmeldedaten sendet. Der Import erfolgt über geschütztes stdin. Anschließend\nprüft die Site die Zuordnung von Hostname und UUID und weist das\nAgentenzertifikat der exakten UUID per gegenseitigem TLS nach.\nEin optionales `checkmk_receiver_sha256` muss zum verifizierten\nReceiver-Fingerprint passen.\nBei ausgeschalteter API-Zertifikatsprüfung für verwaltete Hosts liest die\nRegistrierung die Hostkonfiguration über SSH an der Loopback-API der Site.\n\nAnsible-Registrierungen teilen sich eine Sperre pro Site und Host. Denselben\nHost währenddessen nicht manuell oder durch externe Clients registrieren:\nCheckmk schützt das Zeitfenster zwischen Lesen und Schreiben nicht vor\nVorgängen außerhalb dieser Sperre. Bei einem Konflikt oder Fehler nach der\nSite-Zuordnung Site und Agent prüfen, bevor der Lauf wiederholt wird. Die\nRolle ersetzt oder löscht zur Fehlerbehebung keine Zuordnung.\nBei unerreichbarer Site, nicht möglicher Registrierung oder fehlgeschlagener\nIdentitätsprüfung meldet A1 das unerwartete Überspringen rot mit Grund und\nstoppt Checkmk für den betroffenen Host. Die Checkmk- und Windows-Base-Playbooks\nmelden den Host nach unabhängigen Aufgaben über den normalen Ergebnisweg als\nfehlgeschlagen.\n\n## Quellen und Pflege\n\n- `roles/checkmk_agent/tasks/main.yml`\n- `roles/checkmk_agent/tasks/managed.yml`\n- `roles/checkmk_agent/defaults/main.yml`\n- `roles/checkmk_agent/tasks/verify_artifacts.yml`\n- `scripts/checkmk_artifacts.py`\n- `roles/checkmk_agent/tasks/enroll.yml`\n- `roles/checkmk_agent/tasks/register_pull.yml`\n- `roles/checkmk_agent/tasks/pull_status.yml`\n- `scripts/checkmk_registration.py`\n- `scripts/checkmk_registration_site.py`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.\n\n\n## TLS-Zertifikatspruefung pro Aufgabe (1.1.0)\n\nOptionale Eintraege unter `tls_validate_certs` in `group_vars/all/settings.yml`.\nFehlende Eintraege erben tls_validate_certs_default (ohne Standortstandard true); explizites false deaktiviert nur die genannte Pruefung.\n- `tls_validate_certs.checkmk_managed_host`: CheckMK-Host zentral anlegen oder verschieben (Standard true).\n- `tls_validate_certs.checkmk_agent_activation`: CheckMK-Aenderungen vor Registrierung aktivieren (Standard true).\n\nStandortstandard: tls_validate_certs_default (ohne Eintrag true). Telegram-Aufgaben\nverwenden unabhaengig davon true als Default, ausser bei explizitem Task-Override.",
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
      "description": "# Role checkmk_agent\n\nRole: `roles/checkmk_agent`.\n\nTask names as written in the role:\n\n- Validate Checkmk settings and credentials\n- Verify the selected Checkmk artifacts against independent SHA-256 pins\n- Set the Checkmk hostname\n- Create or move the host in Checkmk\n- Activate Checkmk changes before registration\n- Copy the Checkmk agent package\n- Install the Checkmk agent\n- Determine the selected Linux plugins\n- Create Checkmk plugin directories\n- Deploy available Checkmk plugins\n- Require TLS enrollment for the intended Checkmk host and site\n- Enable the Checkmk agent socket\n- Remove the private agent installation directory\n\nThe parameters list public role defaults. Internal facts, registered values and private host credentials are not form inputs.\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\nOn Debian-family Linux and Windows the role resolves and verifies the agent\nand selected plugins before deployment. Configure the\n[SSH checksum source](../commands/checkmk-download.md) once, or supply explicit\n`checkmk_artifact_sha256` pins. Check mode checks the trust configuration and\nlocal pins without writing to the cache or downloading packages.\n\n## Enroll a new agent\n\nThe normal playbook run enrolls new Checkmk 2.5 agents in **Standard Pull** on\nDebian-family Linux and Windows. `--check` does not enroll agents. Existing\ndirect registrations still must match the expected site ID and exact hostname\nand report `Registered`. Existing imported Pull registrations are verified\nwithout enrolling again. Push and automatic host creation are outside this workflow.\n\nUse the [verified SSH site connection](../commands/checkmk-download.md), even\nwhen all artifacts are pinned. Without an explicit SSH alias, a literal\n`checkmk_server` IP is used without its Receiver port. The controller must\nalready know the SSH host key. The SSH account (inside Docker if configured)\nneeds read access to OMD Receiver configuration, certificates and UUID links,\nuse of the site's TLS identity, and a private writable lock directory in\n`var/agent-receiver`. The host needs `/usr/bin/python3` and `/usr/bin/openssl`.\nSet `checkmk_registration_user` and `checkmk_registration_password` for a Checkmk\naccount allowed to register the existing host. The controller must reach\n`checkmk_server` (use an explicit Receiver port if it differs from the OMD\nport) and the site must reach the agent's Pull port (default 6556;\n`checkmk_linux_agent_port` or `checkmk_windows_agent_port`). Limit agent-port\naccess to monitoring hosts before installation: the vendor package may briefly\noffer legacy Pull before its initial TLS registration completes.\n\nThe controller checks the Receiver against the leaf and CA obtained fresh over\nSSH. Registration itself uses the site's loopback Receiver and checks the same\ncertificate on the TLS connection before sending credentials. Import data\ntravels via protected stdin, and the site verifies the hostname-to-UUID links\nand proves possession of the exact UUID's agent certificate via mutual TLS.\nAn optional `checkmk_receiver_sha256` must match the verified leaf fingerprint.\nIf API certificate validation is disabled for managed hosts, the enrollment\npreflight reads the host configuration through SSH on the site's loopback API.\n\nAnsible enrollments share a lock per site/host. Do not register the same host\nmanually or via another controller outside this workflow during enrollment:\nCheckmk does not protect the read/write interval from external writers. On a\nconflict or a failure after site registration, inspect the target and site\nbefore retrying. The role neither replaces nor deletes an assignment to recover.\nIf the site cannot be reached, enrollment is impossible, or identity checks\nfail, A1 reports the skipped Checkmk operation in red with its reason and\nstops Checkmk for the affected host. The Checkmk and Windows Base playbooks\nrecord a failed host through the normal result path after independent work.\n\n## Sources and maintenance\n\n- `roles/checkmk_agent/tasks/main.yml`\n- `roles/checkmk_agent/tasks/managed.yml`\n- `roles/checkmk_agent/defaults/main.yml`\n- `roles/checkmk_agent/tasks/verify_artifacts.yml`\n- `scripts/checkmk_artifacts.py`\n- `roles/checkmk_agent/tasks/enroll.yml`\n- `roles/checkmk_agent/tasks/register_pull.yml`\n- `roles/checkmk_agent/tasks/pull_status.yml`\n- `scripts/checkmk_registration.py`\n- `scripts/checkmk_registration_site.py`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.\n\n## Per-task TLS certificate validation (1.1.0)\n\nIn `group_vars/all/settings.yml`, `tls_validate_certs.checkmk_managed_host` covers creating or moving the centrally managed Checkmk host. `tls_validate_certs.checkmk_agent_activation` covers activating changes before registration. Each inherits `tls_validate_certs_default` (default true). An explicit false disables only that check.\n\nThe site default is `tls_validate_certs_default`, normally true. Telegram tasks independently default to true unless their own override is set.",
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
