# Download the Checkmk agent and plugins

Download the Checkmk agent and plugins

Run: `bin/control checkmk-download [options]`.

Aliases: `checkmk-download`.

Feature: checkmk. Control checks availability at runtime.

No structured parameter list is available. Use the existing terminal workflow and its help.

Registry prerequisites:
- `lib/control/helpers.sh`
- `scripts/download_checkmk_artifacts.sh`
- `scripts/checkmk_artifacts.py`

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `bin/control.d/checkmk-download.json`
- `bin/control.d/checkmk-download.sh`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

Select `--platform linux|windows|all`; Linux is the default. The command
pre-fetches the generic Debian package, the site MSI and selected plugins for
the requested platforms. The Checkmk role fetches them when needed, including
in Windows Base; there is no separate preparation run.

### One-time site setup

1. In `group_vars/all/settings.yml`, set `checkmk_artifact_ssh` to an OpenSSH
   alias or `USER@HOST` for the **site host**. For Docker use the Docker host;
   set `checkmk_backup_mode: docker` and the existing `checkmk_container_name`.
   Set `checkmk_backup_mode: native` for a native OMD site. Set `checkmk_site`
   to the installed site name.
2. Under the account that runs Ansible, configure non-interactive SSH and
   independently verify the host key before adding it to the trusted
   `known_hosts`. OpenSSH configuration determines the identity and SSH port;
   the Checkmk registration host/port (`checkmk_server`) is separate. The SSH
   account needs read access to `/omd/sites/<site>/share/check_mk/agents`; in
   Docker it must be able to run `docker exec` in the configured container.
   The source needs Bash and `sha256sum`. Treat access to the Docker socket
   as privileged.
3. Use trusted HTTPS for the agents URL. It defaults to
   `<checkmk_server_url>/<checkmk_site>/check_mk/agents`; set
   `checkmk_download_base_url` if downloads use a different URL or DNS name.
   Provide any private CA via the controller trust store or `CURL_CA_BUNDLE`.
   HTTPS is required, including for redirects. `checkmk_agent_download` and
   `checkmk_plugin_download` in `tls_validate_certs` override the inherited
   certificate verification setting without waiving independent SHA-256 checks.

The role uses its effective inventory variables; the command uses the central
settings file. In automatic mode the command includes enabled Linux plugin
groups as well as `checkmk_linux_plugins`; on Windows use `checkmk_windows_plugins`.
The Debian-family role prefers a single `*_arm64.deb` on arm64 targets and
otherwise uses the site's generic `*_all.deb`. The command pre-fetches the
generic package. RPM installation is outside the role's scope.

Leave `checkmk_artifact_sha256` empty for automatic management. The controller
uses the installed site's files over verified SSH for the expected SHA-256
and verifies the HTTPS bytes before making them available. Ambiguous packages,
missing plugins, host-key failures and digest mismatches stop the run.
`checkmk_agent_version` is ignored for an unpinned Debian agent in automatic mode.
The controller rechecks cached files and reuses matching bytes. The explicit
command also maintains the legacy output directory `artifacts/checkmk`.

Optional explicit pins take precedence per artifact; they are lowercase
64-character SHA-256 values keyed by `check-mk-agent.deb`, `check_mk_agent.msi`,
`plugins/<name>` or `windows/plugins/<name>`. Keep an exact
`checkmk_agent_version` if explicitly downloading a pinned Debian release.
Fully pinned local artifacts still work without SSH for the role. Never use
the downloaded bytes themselves as the source of the expected hash.

<details>
<summary>Deutsch</summary>

# CheckMK-Agent/Plugins herunterladen

CheckMK-Agent/Plugins herunterladen

Aufruf: `bin/control checkmk-download [Optionen]`.

Vorhandene Kurzformen: `checkmk-download`.

Feature: checkmk. Die aktuelle Aktivierung prueft weiterhin Control.

Keine vollstaendige strukturierte Parameterbeschreibung im Bestand. Den bestehenden Terminalablauf und dessen Hilfe verwenden; keine Optionen erfinden.

Voraussetzungen laut Registry:
- `lib/control/helpers.sh`
- `scripts/download_checkmk_artifacts.sh`
- `scripts/checkmk_artifacts.py`

## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `bin/control.d/checkmk-download.json`
- `bin/control.d/checkmk-download.sh`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.

Mit `--platform linux|windows|all` wählen; Linux bleibt Standard. Der Befehl
lädt das generische Debian-Paket, die Site-MSI und ausgewählte Plugins für die
angeforderten Plattformen vorab. Die Checkmk-Rolle lädt bei Bedarf selbst,
auch in Windows Base.

### Einmalige Einrichtung pro Site

1. `checkmk_artifact_ssh` in `group_vars/all/settings.yml` auf einen
   OpenSSH-Alias oder `USER@HOST` des Site-Hosts setzen. Für Docker den
   Docker-Host wählen und `checkmk_backup_mode: docker` sowie
   `checkmk_container_name` setzen; bei nativer OMD-Site `checkmk_backup_mode:
   native`. `checkmk_site` bezeichnet die installierte Site.
2. Für das Ansible-Konto die SSH-Anmeldung ohne Eingabe einrichten und den
   unabhängig geprüften Hostkey in die vertrauenswürdige `known_hosts`
   übernehmen. SSH-Identität und SSH-Port kommen aus der OpenSSH-Konfiguration;
   `checkmk_server` ist die separate Adresse für die Agentenregistrierung.
   Das SSH-Konto braucht Leserechte für
   `/omd/sites/<site>/share/check_mk/agents` bzw. `docker exec` für den
   konfigurierten Container. Die Quelle benötigt Bash und `sha256sum`.
   Zugriff auf den Docker-Socket ist privilegiert.
3. Das Download-Ziel ist standardmäßig
   `<checkmk_server_url>/<checkmk_site>/check_mk/agents`. Bei anderer URL oder
   anderem DNS-Namen `checkmk_download_base_url` setzen. Eine private CA in
   den Truststore des Controllers aufnehmen oder `CURL_CA_BUNDLE` setzen.
   HTTPS ist auch bei Weiterleitungen Pflicht. `checkmk_agent_download` und
   `checkmk_plugin_download` in `tls_validate_certs` übersteuern die geerbte
   Zertifikatsprüfung; die unabhängige SHA-256-Prüfung bleibt Pflicht.

Die Rolle verwendet die wirksamen Inventarvariablen, der Befehl die zentralen
Einstellungen. Im Automatikmodus umfasst die Linux-Auswahl auch die
aktivierten Plugin-Gruppen und `checkmk_linux_plugins`; für Windows
`checkmk_windows_plugins` setzen. Die Debian-Rolle bevorzugt auf arm64 ein
eindeutiges `*_arm64.deb` und nutzt sonst das generische `*_all.deb`.
Der Befehl lädt das generische Paket vorab. RPM-Installation ist nicht Teil
der Rolle.

Für Automatik `checkmk_artifact_sha256` leer lassen. Der Controller berechnet
den Sollwert aus den installierten Site-Dateien über hostkey-geprüftes SSH und
prüft dagegen den HTTPS-Download. Mehrdeutige Pakete, fehlende Plugins,
Hostkey-Fehler und Prüfsummenabweichungen brechen den Lauf ab. Für ein nicht
gepinntes Debian-Paket ignoriert die Automatik `checkmk_agent_version`.
Der Controller prüft zwischengespeicherte Dateien und nutzt passende Dateien
erneut. Der explizite Befehl pflegt weiterhin `artifacts/checkmk`.

Explizite Pins behalten je Artefakt Vorrang. Schlüssel sind `check-mk-agent.deb`,
`check_mk_agent.msi`, `plugins/<name>` und `windows/plugins/<name>`. Die Werte
sind unabhängig ermittelte SHA-256-Prüfsummen (64 kleine Hex-Zeichen). Für den
Download eines bewusst gepinnten Debian-Releases die genaue
`checkmk_agent_version` beibehalten. Vollständig gepinnte lokale Dateien kann
die Rolle weiterhin ohne SSH nutzen.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "checkmk-download",
  "title": "CheckMK-Agent/Plugins herunterladen",
  "documented": false,
  "fields": [
    {
      "id": "platform",
      "label": "platform",
      "description": "Download platform: linux (default), windows or all.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--platform"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/checkmk-download.json",
    "bin/control.d/checkmk-download.sh",
    "scripts/download_checkmk_artifacts.sh",
    "scripts/checkmk_artifacts.py"
  ],
  "source_hashes": {
    "bin/control.d/checkmk-download.json": "047b422286308893d90db125fd718f00ffb3f8261bb212cd964b846436a5a7c2",
    "bin/control.d/checkmk-download.sh": "ac3731d5aee2840a0c88b4cc59a58405ddc0101769e0d4a2965574e34b255408",
    "scripts/download_checkmk_artifacts.sh": "032af9c2e041b8316fd372f2c7f42f6457b0268260f55ad2a941c544a755c144",
    "scripts/checkmk_artifacts.py": "704c6769f0d83b5451a59240488fad9dfe968f2d857d38bc6baae8dbb352a4fb"
  },
  "i18n": {
    "de": {
      "title": "CheckMK-Agent/Plugins herunterladen",
      "description": "# CheckMK-Agent/Plugins herunterladen\n\nCheckMK-Agent/Plugins herunterladen\n\nAufruf: `bin/control checkmk-download [Optionen]`.\n\nVorhandene Kurzformen: `checkmk-download`.\n\nFeature: checkmk. Die aktuelle Aktivierung prueft weiterhin Control.\n\nKeine vollstaendige strukturierte Parameterbeschreibung im Bestand. Den bestehenden Terminalablauf und dessen Hilfe verwenden; keine Optionen erfinden.\n\nVoraussetzungen laut Registry:\n- `lib/control/helpers.sh`\n- `scripts/download_checkmk_artifacts.sh`\n- `scripts/checkmk_artifacts.py`\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `bin/control.d/checkmk-download.json`\n- `bin/control.d/checkmk-download.sh`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.\n\nMit `--platform linux|windows|all` wählen; Linux bleibt Standard. Der Befehl\nlädt das generische Debian-Paket, die Site-MSI und ausgewählte Plugins für die\nangeforderten Plattformen vorab. Die Checkmk-Rolle lädt bei Bedarf selbst,\nauch in Windows Base.\n\n### Einmalige Einrichtung pro Site\n\n1. `checkmk_artifact_ssh` in `group_vars/all/settings.yml` auf einen\n   OpenSSH-Alias oder `USER@HOST` des Site-Hosts setzen. Für Docker den\n   Docker-Host wählen und `checkmk_backup_mode: docker` sowie\n   `checkmk_container_name` setzen; bei nativer OMD-Site `checkmk_backup_mode:\n   native`. `checkmk_site` bezeichnet die installierte Site.\n2. Für das Ansible-Konto die SSH-Anmeldung ohne Eingabe einrichten und den\n   unabhängig geprüften Hostkey in die vertrauenswürdige `known_hosts`\n   übernehmen. SSH-Identität und SSH-Port kommen aus der OpenSSH-Konfiguration;\n   `checkmk_server` ist die separate Adresse für die Agentenregistrierung.\n   Das SSH-Konto braucht Leserechte für\n   `/omd/sites/<site>/share/check_mk/agents` bzw. `docker exec` für den\n   konfigurierten Container. Die Quelle benötigt Bash und `sha256sum`.\n   Zugriff auf den Docker-Socket ist privilegiert.\n3. Das Download-Ziel ist standardmäßig\n   `<checkmk_server_url>/<checkmk_site>/check_mk/agents`. Bei anderer URL oder\n   anderem DNS-Namen `checkmk_download_base_url` setzen. Eine private CA in\n   den Truststore des Controllers aufnehmen oder `CURL_CA_BUNDLE` setzen.\n   HTTPS ist auch bei Weiterleitungen Pflicht. `checkmk_agent_download` und\n   `checkmk_plugin_download` in `tls_validate_certs` übersteuern die geerbte\n   Zertifikatsprüfung; die unabhängige SHA-256-Prüfung bleibt Pflicht.\n\nDie Rolle verwendet die wirksamen Inventarvariablen, der Befehl die zentralen\nEinstellungen. Im Automatikmodus umfasst die Linux-Auswahl auch die\naktivierten Plugin-Gruppen und `checkmk_linux_plugins`; für Windows\n`checkmk_windows_plugins` setzen. Die Debian-Rolle bevorzugt auf arm64 ein\neindeutiges `*_arm64.deb` und nutzt sonst das generische `*_all.deb`.\nDer Befehl lädt das generische Paket vorab. RPM-Installation ist nicht Teil\nder Rolle.\n\nFür Automatik `checkmk_artifact_sha256` leer lassen. Der Controller berechnet\nden Sollwert aus den installierten Site-Dateien über hostkey-geprüftes SSH und\nprüft dagegen den HTTPS-Download. Mehrdeutige Pakete, fehlende Plugins,\nHostkey-Fehler und Prüfsummenabweichungen brechen den Lauf ab. Für ein nicht\ngepinntes Debian-Paket ignoriert die Automatik `checkmk_agent_version`.\nDer Controller prüft zwischengespeicherte Dateien und nutzt passende Dateien\nerneut. Der explizite Befehl pflegt weiterhin `artifacts/checkmk`.\n\nExplizite Pins behalten je Artefakt Vorrang. Schlüssel sind `check-mk-agent.deb`,\n`check_mk_agent.msi`, `plugins/<name>` und `windows/plugins/<name>`. Die Werte\nsind unabhängig ermittelte SHA-256-Prüfsummen (64 kleine Hex-Zeichen). Für den\nDownload eines bewusst gepinnten Debian-Releases die genaue\n`checkmk_agent_version` beibehalten. Vollständig gepinnte lokale Dateien kann\ndie Rolle weiterhin ohne SSH nutzen.",
      "fields": {
        "platform": {
          "label": "platform",
          "description": "Download platform: linux (default), windows or all."
        }
      }
    },
    "en": {
      "title": "Download the Checkmk agent and plugins",
      "description": "# Download the Checkmk agent and plugins\n\nDownload the Checkmk agent and plugins\n\nRun: `bin/control checkmk-download [options]`.\n\nAliases: `checkmk-download`.\n\nFeature: checkmk. Control checks availability at runtime.\n\nNo structured parameter list is available. Use the existing terminal workflow and its help.\n\nRegistry prerequisites:\n- `lib/control/helpers.sh`\n- `scripts/download_checkmk_artifacts.sh`\n- `scripts/checkmk_artifacts.py`\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `bin/control.d/checkmk-download.json`\n- `bin/control.d/checkmk-download.sh`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.\n\nSelect `--platform linux|windows|all`; Linux is the default. The command\npre-fetches the generic Debian package, the site MSI and selected plugins for\nthe requested platforms. The Checkmk role fetches them when needed, including\nin Windows Base; there is no separate preparation run.\n\n### One-time site setup\n\n1. In `group_vars/all/settings.yml`, set `checkmk_artifact_ssh` to an OpenSSH\n   alias or `USER@HOST` for the **site host**. For Docker use the Docker host;\n   set `checkmk_backup_mode: docker` and the existing `checkmk_container_name`.\n   Set `checkmk_backup_mode: native` for a native OMD site. Set `checkmk_site`\n   to the installed site name.\n2. Under the account that runs Ansible, configure non-interactive SSH and\n   independently verify the host key before adding it to the trusted\n   `known_hosts`. OpenSSH configuration determines the identity and SSH port;\n   the Checkmk registration host/port (`checkmk_server`) is separate. The SSH\n   account needs read access to `/omd/sites/<site>/share/check_mk/agents`; in\n   Docker it must be able to run `docker exec` in the configured container.\n   The source needs Bash and `sha256sum`. Treat access to the Docker socket\n   as privileged.\n3. Use trusted HTTPS for the agents URL. It defaults to\n   `<checkmk_server_url>/<checkmk_site>/check_mk/agents`; set\n   `checkmk_download_base_url` if downloads use a different URL or DNS name.\n   Provide any private CA via the controller trust store or `CURL_CA_BUNDLE`.\n   HTTPS is required, including for redirects. `checkmk_agent_download` and\n   `checkmk_plugin_download` in `tls_validate_certs` override the inherited\n   certificate verification setting without waiving independent SHA-256 checks.\n\nThe role uses its effective inventory variables; the command uses the central\nsettings file. In automatic mode the command includes enabled Linux plugin\ngroups as well as `checkmk_linux_plugins`; on Windows use `checkmk_windows_plugins`.\nThe Debian-family role prefers a single `*_arm64.deb` on arm64 targets and\notherwise uses the site's generic `*_all.deb`. The command pre-fetches the\ngeneric package. RPM installation is outside the role's scope.\n\nLeave `checkmk_artifact_sha256` empty for automatic management. The controller\nuses the installed site's files over verified SSH for the expected SHA-256\nand verifies the HTTPS bytes before making them available. Ambiguous packages,\nmissing plugins, host-key failures and digest mismatches stop the run.\n`checkmk_agent_version` is ignored for an unpinned Debian agent in automatic mode.\nThe controller rechecks cached files and reuses matching bytes. The explicit\ncommand also maintains the legacy output directory `artifacts/checkmk`.\n\nOptional explicit pins take precedence per artifact; they are lowercase\n64-character SHA-256 values keyed by `check-mk-agent.deb`, `check_mk_agent.msi`,\n`plugins/<name>` or `windows/plugins/<name>`. Keep an exact\n`checkmk_agent_version` if explicitly downloading a pinned Debian release.\nFully pinned local artifacts still work without SSH for the role. Never use\nthe downloaded bytes themselves as the source of the expected hash.",
      "fields": {
        "platform": {
          "label": "platform",
          "description": "Download platform: linux (default), windows or all."
        }
      }
    }
  }
}
```

</details>
