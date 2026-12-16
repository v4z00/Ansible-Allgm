# Download the Checkmk agent and plugins

Download the Checkmk agent and plugins

Run: `bin/control checkmk-download [options]`.

Aliases: `checkmk-download`.

Feature: checkmk. Control checks availability at runtime.

No structured parameter list is available. Use the existing terminal workflow and its help.

Registry prerequisites:
- `lib/control/helpers.sh`
- `scripts/download_checkmk_artifacts.sh`

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `bin/control.d/checkmk-download.json`
- `bin/control.d/checkmk-download.sh`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

Select `--platform linux|windows|all`; Linux is the unchanged default. Windows downloads the site MSI and explicitly selected Windows plugins.

Set `checkmk_download_base_url` to the site's HTTPS agents URL. Certificate
verification is required for every request and redirect. For a private CA,
install its public certificate in the controller's trust store used by curl
(or set `CURL_CA_BUNDLE` to a trusted PEM bundle). The downloader rejects
`CHECKMK_DOWNLOAD_INSECURE=1` and effective `false` values for
`tls_validate_certs.checkmk_agent_download` or `tls_validate_certs.checkmk_plugin_download`.

In `group_vars/all/settings.yml`, set `checkmk_artifact_sha256` to the lowercase
64-character SHA-256 of every requested file, keyed by its path relative to
`artifacts/checkmk`: `check-mk-agent.deb`, `check_mk_agent.msi`,
`plugins/<name>` or `windows/plugins/<name>`. Obtain these hashes from an
authenticated trusted source, such as a verified release or a trusted
administrator who can hash the files on the Checkmk server independently.
Update the pins when changing the version or rebuilding packages/plugins.
Do not calculate expected hashes from the download being verified. The command
checks all requested files before replacing any existing artifacts.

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

## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `bin/control.d/checkmk-download.json`
- `bin/control.d/checkmk-download.sh`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.

Mit `--platform linux|windows|all` wählen. Linux bleibt Standard. Windows lädt die Site-MSI und ausdrücklich ausgewählte Windows-Plugins.

`checkmk_download_base_url` muss eine HTTPS-URL sein. Die Zertifikatsprüfung
ist bei allen Anfragen und Weiterleitungen verpflichtend. Bei einer privaten
CA das öffentliche CA-Zertifikat im Trust Store des Controllers hinterlegen
oder `CURL_CA_BUNDLE` auf ein vertrauenswürdiges PEM-Bundle setzen.
`CHECKMK_DOWNLOAD_INSECURE=1` sowie effektiv deaktivierte Download-Prüfungen
unter `tls_validate_certs` werden abgelehnt.

Unter `checkmk_artifact_sha256` in `group_vars/all/settings.yml` für jede angeforderte
Datei die vertrauenswürdig und unabhängig ermittelte SHA-256-Prüfsumme angeben
(64 kleine Hex-Zeichen). Schlüssel sind `check-mk-agent.deb`, `check_mk_agent.msi`,
`plugins/<name>` und `windows/plugins/<name>`. Prüfsummen etwa aus einem
verifizierten Release oder von der Administration des Checkmk-Servers beziehen.
Bei Versions- oder Buildwechseln aktualisieren. Erst nach erfolgreicher Prüfung
aller angeforderten Dateien werden vorhandene Artefakte ersetzt.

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
    "scripts/download_checkmk_artifacts.sh"
  ],
  "source_hashes": {
    "bin/control.d/checkmk-download.json": "18b4d9532adf8ab35ea80178f4ab27a766f8bc30a653e79d5d11868312e29177",
    "bin/control.d/checkmk-download.sh": "ac3731d5aee2840a0c88b4cc59a58405ddc0101769e0d4a2965574e34b255408",
    "scripts/download_checkmk_artifacts.sh": "cfc5be257ec7110ca30c0849b8a8529a73303211b356dbfa350c3f15707011ac"
  },
  "i18n": {
    "de": {
      "title": "CheckMK-Agent/Plugins herunterladen",
      "description": "Mit `--platform linux|windows|all` wählen. Linux bleibt Standard. Windows lädt die Site-MSI und ausdrücklich ausgewählte Windows-Plugins.\n\n`checkmk_download_base_url` muss eine HTTPS-URL sein. Die Zertifikatsprüfung\nist bei allen Anfragen und Weiterleitungen verpflichtend. Bei einer privaten\nCA das öffentliche CA-Zertifikat im Trust Store des Controllers hinterlegen\noder `CURL_CA_BUNDLE` auf ein vertrauenswürdiges PEM-Bundle setzen.\n`CHECKMK_DOWNLOAD_INSECURE=1` sowie effektiv deaktivierte Download-Prüfungen\nunter `tls_validate_certs` werden abgelehnt.\n\nUnter `checkmk_artifact_sha256` in `group_vars/all/settings.yml` für jede angeforderte\nDatei die vertrauenswürdig und unabhängig ermittelte SHA-256-Prüfsumme angeben\n(64 kleine Hex-Zeichen). Schlüssel sind `check-mk-agent.deb`, `check_mk_agent.msi`,\n`plugins/<name>` und `windows/plugins/<name>`. Prüfsummen etwa aus einem\nverifizierten Release oder von der Administration des Checkmk-Servers beziehen.\nBei Versions- oder Buildwechseln aktualisieren. Erst nach erfolgreicher Prüfung\naller angeforderten Dateien werden vorhandene Artefakte ersetzt.",
      "fields": {
        "platform": {
          "label": "platform",
          "description": "Download platform: linux (default), windows or all."
        }
      }
    },
    "en": {
      "title": "Download the Checkmk agent and plugins",
      "description": "Select `--platform linux|windows|all`; Linux is the unchanged default. Windows downloads the site MSI and explicitly selected Windows plugins.\n\nSet `checkmk_download_base_url` to the site's HTTPS agents URL. Certificate\nverification is required for every request and redirect. For a private CA,\ninstall its public certificate in the controller's trust store used by curl\n(or set `CURL_CA_BUNDLE` to a trusted PEM bundle). The downloader rejects\n`CHECKMK_DOWNLOAD_INSECURE=1` and effective `false` values for\n`tls_validate_certs.checkmk_agent_download` or `tls_validate_certs.checkmk_plugin_download`.\n\nIn `group_vars/all/settings.yml`, set `checkmk_artifact_sha256` to the lowercase\n64-character SHA-256 of every requested file, keyed by its path relative to\n`artifacts/checkmk`: `check-mk-agent.deb`, `check_mk_agent.msi`,\n`plugins/<name>` or `windows/plugins/<name>`. Obtain these hashes from an\nauthenticated trusted source, such as a verified release or a trusted\nadministrator who can hash the files on the Checkmk server independently.\nUpdate the pins when changing the version or rebuilding packages/plugins.\nDo not calculate expected hashes from the download being verified. The command\nchecks all requested files before replacing any existing artifacts.",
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
