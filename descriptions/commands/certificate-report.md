# Zertifikatsbericht / Certificate report

## Kurzbedienung

In der TUI: **2 → Befehle → certificate-report**. Optional ein
Inventarmuster und die Anzahl Tage für den Ablauffilter angeben.
Mit **Ctrl+P** den Aufruf prüfen und bestätigen.

```sh
bin/control certificate-report [--limit MUSTER] [--expiring TAGE] [--json] [--notify] [--record]
```

Der Bericht liest öffentliche Zertifikate und Sperrlisten (CRLs). Er greift
nicht auf private Schlüssel zu und ändert keine Zertifikate oder CRLs.
`-l` ist die Kurzform von `--limit`. `--expiring TAGE` filtert die Anzeige
bis einschließlich zum angegebenen Ablaufhorizont (nichtnegative ganze
Tage); Fehler, unbekannte Zustände und Skips bleiben sichtbar. `--json`
liefert JSON. `--record` speichert Verlaufsdaten und den Checkmk-Messstand;
`--notify` zeichnet ebenfalls auf und versendet zusätzlich fällige Meldungen.
Hosts mit `central_job_collection_enabled: false` oder
`certificate_report_enabled: false` werden als erwartet übersprungen.
Aktive Stilllegungsregister-Einträge werden auch bei einer teilweisen
Austragung oder Wiederaufnahme ohne Hostkontakt übersprungen. Ein exaktes
`--limit HOST` zeigt den Skip auch nach Entfernung aus dem Inventory.
Der Bericht erstellt oder ändert das Register nicht.

Bei Windows-WinRM-Listenern bleiben die verschachtelten öffentlichen
Zertifikatsdaten in der Ansible-Antwort erhalten, damit der Bericht die
Zertifikate auswerten kann.

Ein optionaler [Controller-Zeitplan](schedules.md) kann den Bericht täglich
um **08:15 Uhr (Europe/Berlin)** automatisch ausführen. Die Zeit bezieht
sich auf die lokale Cron-Zeitzone des Controllers. Der Zeitplan wird nicht
automatisch eingerichtet oder aktiviert. Das
[Zeitplanbeispiel](../../CONTRACTS.md#optional-controller-schedules) nutzt
`--record`, damit der Checkmk-Messstand regelmäßig erneuert wird.

### Checkmk

Der Check **Zertifikatsablauf** ist separat freizuschalten
(`script_jobs_checkmk_health_enabled`, Standard `false`). Die
[Aktivierung mit Vorschau und Übernahme](../../CONTRACTS.md#checkmk-activation)
erfordert `--limit localhost --tags controller-health` bei beiden Aufrufen.
Der Controller-Agent liefert die Messwerte
für andere Hosts per Piggyback an deren exakte Checkmk-Hostnamen; Messwerte
für `localhost` erscheinen direkt beim Controller-Agenten. Nach Änderungen
an Zuordnung oder Einstellungen erneut abgleichen. `--record` oder `--notify`
erneuert den Messstand; fehlende oder mehr als **2 Tage** alte Messwerte
erscheinen standardmäßig als `UNKNOWN`.

| Einstellung | Standard (Tage) |
|---|---:|
| `certificate_report_warn_days` | 30 |
| `certificate_report_crit_days` | 7 |
| `certificate_report_crl_warn_days` | 7 |
| `certificate_report_crl_crit_days` | 2 |
| `certificate_report_root_warn_days` | 180 |
| `certificate_report_root_crit_days` | 90 |

### Zusätzliche Zertifikatsdateien und Endpunkte

Die folgenden privaten Ansible-Variablen ergänzen die automatisch
abgeleiteten Prüfungen des betreffenden Hosts oder der Gruppe. Ersetze die
Beispielpfade und `.invalid`-Namen durch deine tatsächlichen Quellen.

```yaml
certificate_report_files:
  - /etc/ssl/certs/internal-web.pem
  - name: Interne Root-CA
    path: /etc/ssl/certs/internal-root.pem
    kind: root
    controller: true
  - name: Interne Sperrliste
    path: /var/lib/pki/internal.crl.pem
    kind: crl
    issuer: /etc/ssl/certs/internal-root.pem
    controller: true

certificate_report_https_endpoints:
  - https://portal.example.invalid
  - name: Portal über feste Adresse
    host: 192.0.2.10
    port: 8443
    tls_name: portal.example.invalid
    ca_file: /etc/ssl/certs/internal-root.pem
    controller: true
```

Ein einfacher Dateipfad ist gleichbedeutend mit `path` und `kind: cert`.
Erlaubte Typen sind `cert`, `ca`, `root` und `crl`. Nur absolute Pfade zu
öffentlichen Dateien angeben; für eine CRL kann `issuer` auf das öffentliche
Ausstellerzertifikat am Controller zeigen. Dateien liest der Bericht auf
dem inventarisierten Host, bei `localhost` oder `controller: true` am
Controller. Für Windows-Hostdateien sind absolute Windows-Pfade nötig.
Endpunkte akzeptieren eine HTTPS-URL oder `host` mit optionalem `port`
(Standard `443`) und `tls_name` (Standard: `host`). Der Bericht prüft die
TLS-Gegenstelle, nicht den HTTP-Inhalt. Auf Linux erfolgt der TLS-Test
standardmäßig vom inventarisierten Host, auf Windows und bei
`controller: true` vom Controller. `ca_file` muss am Ort des Tests lesbar sein.

Für den **Checkmk Agent Receiver** kann zusätzlich die öffentliche
Receiver-CA auf dem Controller hinterlegt werden:

```yaml
checkmk_server: receiver.example.invalid:8000
certificate_report_checkmk_receiver_ca_file: /etc/ssl/certs/checkmk-receiver-ca.pem
```

Bei aktiven Checkmk-Prüfungen schaltet diese CA-Datei den Receiver-TLS-Test
vom Controller frei. Ohne Port in `checkmk_server` gilt `8000`; bei
abweichendem Zertifikatsnamen `certificate_report_checkmk_receiver_tls_name`
setzen. Der Web-HTTPS-Test verwendet separat
`certificate_report_checkmk_ca_file`. Die Receiver-Prüfung ist unabhängig
vom Checkmk-Piggyback-Opt-in für die Berichtsausgabe.

## Quick guide

In the TUI, open **Ansible → Commands → certificate-report**. Optionally enter
an inventory pattern and the number of days for the expiry filter. Use
**Ctrl+P** to review and confirm the invocation. The report reads public
certificates and certificate revocation lists (CRLs). It does not access
private keys or modify certificates or CRLs. `-l` is short for `--limit`.
`--expiring DAYS` filters the displayed rows through the given expiry horizon
(a nonnegative integer); errors, unknown results and skips remain visible.
`--json` emits JSON. Use `--record` to save history and the Checkmk snapshot.
`--notify` also records and sends due notifications. Hosts with
`central_job_collection_enabled: false` or `certificate_report_enabled: false`
are expected skips. Active retirement entries are also skipped without
contacting their hosts, including during partial retirement or restoration.
An exact `--limit HOST` still shows the skip after removal from inventory.
Reading the retirement registry does not write to it. The table above lists
the default thresholds.

For Windows WinRM listeners, the Ansible response preserves the nested
public certificate data so the report can evaluate the certificates.

An optional [controller schedule](schedules.md) can run the report every day
at **08:15 Europe/Berlin**, using the controller's local cron time zone.
No schedule is installed or enabled automatically. The
[schedule example](../../CONTRACTS.md#optional-controller-schedules) uses
`--record` to refresh Checkmk measurements.

The separate [Checkmk opt-in](../../CONTRACTS.md#checkmk-activation)
requires `--limit localhost --tags controller-health` for preview and apply.
The controller agent
delivers **Zertifikatsablauf** (certificate expiry) for other hosts via
piggyback to their exact Checkmk hostnames, and reports its own measurements
directly. Reconcile the configuration after changing settings or host mappings.
A run with `--record` or `--notify` refreshes measurements; missing measurements
or ones older than **2 days** show as `UNKNOWN` by default.

The YAML examples above add public files and HTTPS endpoints in private host
or group variables. File entries accept an absolute `path` (a plain string
means `kind: cert`) and `kind: cert`, `ca`, `root` or `crl`. Use `issuer` to
name a public CRL issuer certificate on the controller. Files are read on the
inventory host unless it is `localhost` or the entry sets `controller: true`.
Use an absolute Windows path for a file on a Windows host. Endpoint entries
accept an HTTPS URL or `host` with optional `port` (default `443`) and
`tls_name` (defaults to `host`). The check probes TLS, not HTTP content.
HTTPS checks run from the Linux inventory host by default and from the
controller for Windows or `controller: true`. Any `ca_file` must be
readable where that probe runs.

Set `certificate_report_checkmk_receiver_ca_file` to a public CA file on the
controller to add the receiver TLS check where Checkmk checks are enabled.
It uses `checkmk_server` (default port `8000` if omitted) and optionally
`certificate_report_checkmk_receiver_tls_name`. The web HTTPS check uses
`certificate_report_checkmk_ca_file` separately. The receiver check does not
enable Checkmk piggyback reporting.

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "certificate-report",
  "title": "Zertifikatsbericht",
  "documented": true,
  "fields": [
    {
      "id": "limit",
      "label": "Inventarmuster",
      "description": "Zielmenge begrenzen",
      "type": "string",
      "required": false,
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
      "id": "expiring",
      "label": "Ablaufhorizont",
      "description": "Ablauffilter in nichtnegativen ganzen Tagen",
      "type": "integer",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--expiring"
      }
    },
    {
      "id": "json",
      "label": "JSON-Ausgabe",
      "description": "Maschinenlesbaren Bericht ausgeben",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--json"
      }
    },
    {
      "id": "notify",
      "label": "Aufzeichnen und versenden",
      "description": "Verlauf und Checkmk-Messstand speichern und fällige Meldungen versenden",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--notify"
      }
    },
    {
      "id": "record",
      "label": "Aufzeichnen",
      "description": "Für Verlauf und Checkmk aufzeichnen",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--record"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control",
    "scripts/control_runtime.py",
    "bin/control.d/certificate-report.json",
    "bin/control.d/certificate-report.sh",
    "scripts/health_reports.py",
    "scripts/health_report_state.py",
    "scripts/host_retire_state.py",
    "scripts/health_checkmk.py",
    "playbooks/scripts/checkmk_jobs.yml",
    "roles/script_jobs_checkmk/defaults/main.yml",
    "roles/script_jobs_checkmk/filter_plugins/checks.py",
    "roles/script_jobs_checkmk/tasks/health.yml",
    "scripts/certificate_report.py",
    "scripts/certificate_report_probe.py",
    "playbooks/pki/certificate_report_read.yml",
    "playbooks/pki/certificate_report_read.ps1"
  ],
  "source_hashes": {
    "bin/control": "3aadb8082f643249208ed21a5b32c73290ecc92ef4d85c011bd4d2a49f237f0a",
    "scripts/control_runtime.py": "8f5c8adf9900edb2d0b94dd159a1f56f2939c2e75ac2245df4a330a101996143",
    "bin/control.d/certificate-report.json": "28f490a13376ad9224459debf1e4481065c2a3d42f1471001a98485247fdb58a",
    "bin/control.d/certificate-report.sh": "f2fd49dd76e9787f92e5c8e1932cbd48da199df177600ff0673189622e490010",
    "scripts/health_reports.py": "60c55c11d357599928b89e3c2a694bb3c4ded5636357b69bf80ea71db674757e",
    "scripts/health_report_state.py": "61d6066188e1abbc8c6757068b834cf4e5de83e299e53ecf50df61af1a27d8d2",
    "scripts/host_retire_state.py": "72bbf92972bda8279bc1bd34f6ba0921c0021d84760e4d38d18a5ea1b929e925",
    "scripts/health_checkmk.py": "832e12de4ff26eb99fc652b49408997f834ca09441db7a0d6775a5c73741e8ff",
    "playbooks/scripts/checkmk_jobs.yml": "cb34ed669d9866affa44497a2e158a80cd97b3ca1e9179944bdc6c4d3d84f9b8",
    "roles/script_jobs_checkmk/defaults/main.yml": "3bb0fae1aa0568bbe0debf81c4bb3b58a37e8b9e69f6ec59e90d3e9135771aae",
    "roles/script_jobs_checkmk/filter_plugins/checks.py": "6a5e0edabf5df5bba08d453b09c20c2407f46a26ed850f8420bdba0698ecf061",
    "roles/script_jobs_checkmk/tasks/health.yml": "8334354490d930ee53e1cc04728e2eed6234d8070dbd4f4c9280060d99cbdfb8",
    "scripts/certificate_report.py": "0cb4bc14c1769c0639efe57f6dee3b2f0234b458092e0eb530794adf2d3cf7ba",
    "scripts/certificate_report_probe.py": "fc17a677e1cb6b345ca3cfedbc81ab1f628ee729d208fb5ee7b130e1975ff4c6",
    "playbooks/pki/certificate_report_read.yml": "75a512c1748dcf938c0abefbd326fde2aa7b3ed89c4bd3f5a38e9cb751711c02",
    "playbooks/pki/certificate_report_read.ps1": "a3773b2df5f5892b5a13ffd11f5b354f614b122c62377b8d0eed4596f65ba36f"
  },
  "i18n": {
    "de": {
      "title": "Zertifikatsbericht",
      "description": "Öffentliche Zertifikate und Sperrlisten lesend prüfen.",
      "fields": {
        "limit": {
          "label": "Inventarmuster",
          "description": "Zielmenge begrenzen"
        },
        "expiring": {
          "label": "Ablaufhorizont",
          "description": "Ablauffilter in nichtnegativen ganzen Tagen"
        },
        "json": {
          "label": "JSON-Ausgabe",
          "description": "Maschinenlesbaren Bericht ausgeben"
        },
        "notify": {
          "label": "Aufzeichnen und versenden",
          "description": "Verlauf und Checkmk-Messstand speichern und fällige Meldungen versenden"
        },
        "record": {
          "label": "Aufzeichnen",
          "description": "Für Verlauf und Checkmk aufzeichnen"
        }
      }
    },
    "en": {
      "title": "Certificate report",
      "description": "Read public certificates and certificate revocation lists.",
      "fields": {
        "limit": {
          "label": "Inventory pattern",
          "description": "Limit the target set"
        },
        "expiring": {
          "label": "Expiry horizon",
          "description": "Expiry filter in nonnegative whole days"
        },
        "json": {
          "label": "JSON output",
          "description": "Emit a machine-readable report"
        },
        "notify": {
          "label": "Record and notify",
          "description": "Save history and the Checkmk snapshot and send due notifications"
        },
        "record": {
          "label": "Record",
          "description": "Record for history and Checkmk"
        }
      }
    }
  }
}
```
