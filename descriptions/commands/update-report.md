# Update-Bericht / Update report

## Kurzbedienung

In der TUI: **2 → Befehle → update-report**. Optional ein Inventarmuster
angeben. Mit **Ctrl+P** den Aufruf prüfen und bestätigen.

```sh
bin/control update-report [--limit MUSTER] [--pending] [--json] [--notify] [--record]
```

Der Bericht liest verfügbare Updates und den Neustartbedarf. Er installiert
keine Updates und löst keinen Neustart aus. `-l` ist die Kurzform von
`--limit`. `--pending` zeigt ausstehende Updates, Neustartbedarf und
Prüfprobleme; `--json` liefert JSON. Der Filter ändert nur die angezeigten
Messzeilen. `--record` speichert Verlaufsdaten und den Checkmk-Messstand;
`--notify` zeichnet ebenfalls auf und versendet zusätzlich fällige Meldungen.
Hosts mit `central_job_collection_enabled: false` oder
`update_report_enabled: false` werden als erwartet übersprungen.
Aktive Einträge im Stilllegungsregister werden bereits während einer
teilweisen Austragung oder Wiederaufnahme ohne Hostkontakt übersprungen.
Ein exaktes `--limit HOST` zeigt dies auch, wenn der Host bereits aus dem
Inventory entfernt wurde. Der Bericht erstellt oder ändert das Register nicht.

Die Update-Zahlen stammen aus den vorhandenen lokalen APT-Listen bzw. einer
lokalen WUA-Suche (Windows Update Agent) ohne Online-Suche. Der Bericht
aktualisiert diese Metadaten nicht. Leere, fehlende oder veraltete Listen
sind kein Nachweis, dass alle Updates installiert sind.

Bei teilweise klassifizierten APT-Updates nennt der Bericht die Gesamtzahl,
die belegte Mindestzahl der Sicherheitsupdates und die Zahl der
unklassifizierten Updates. Im JSON stehen dafür `updates`, `security_min`
und `security_unclassified`; die exakte Zahl `security` bleibt `null`.
`apt_index_count` zählt die lokalen Paketlisten.
`apt_oldest_index_age_seconds` beschreibt das Alter der ältesten Liste
anhand ihres lokalen Dateizeitstempels. Unter APT enthält `cache_age_seconds`
nur das Alter eines vorhandenen Erfolgsstempels. Ohne Stempel ist der letzte
erfolgreiche Abruf nicht belegt.

Unter Windows werden der Neustartindikator der Registry (`registry_pending`)
und das separat erhobene WUA-Flag (`wua_pending`) als `true`, `false` oder
`null` ausgegeben. Ein positives Signal belegt den Neustartbedarf auch bei
unbekannter zweiter Quelle; eine Entwarnung erfordert zwei negative Signale.

Für das Alter des Neustartbedarfs nutzt der Bericht einen plausiblen
Marker-Zeitpunkt aus dem aktuellen Systemstart, etwa von
`/run/reboot-required` unter Linux. Fehlt ein solcher Zeitpunkt, zählt
„erstmals beobachtet“. Ein mit `--record` oder `--notify` gespeicherter
früherer Befund kann für denselben Systemstart weiterverwendet werden.
„Erstmals beobachtet“ bezeichnet den Messzeitpunkt, nicht den Beginn des
Neustartbedarfs. Fehlt ein verlässlicher Indikator, bleibt der Status
unbekannt.

Ein optionaler [Controller-Zeitplan](schedules.md) kann den Bericht montags
um **08:00 Uhr (Europe/Berlin)** automatisch ausführen. Die Zeit bezieht
sich auf die lokale Cron-Zeitzone des Controllers. Der Zeitplan wird nicht
automatisch eingerichtet oder aktiviert. Das
[Zeitplanbeispiel](../../CONTRACTS.md#optional-controller-schedules) nutzt
`--record`, damit der Checkmk-Messstand regelmäßig erneuert wird.

### Checkmk

Die Checks **Ausstehende Updates** und **Neustartbedarf** sind separat
freizuschalten (`script_jobs_checkmk_health_enabled`, Standard `false`).
Die [Aktivierung mit Vorschau und Übernahme](../../CONTRACTS.md#checkmk-activation)
erfordert `--limit localhost --tags controller-health` bei beiden Aufrufen.
Der Controller-Agent liefert die Messwerte
per Piggyback an den exakten Checkmk-Hostnamen. Nach Änderungen an Zuordnung
oder Einstellungen erneut abgleichen. `--record` oder `--notify` erneuert
den Messstand; fehlende oder mehr als **8 Tage** alte Messwerte erscheinen
standardmäßig als `UNKNOWN`.

| Einstellung | Standard |
|---|---:|
| `update_report_reboot_warn_days` | 7 |
| `update_report_reboot_crit_days` | 14 |
| `update_report_security_warn` | 1 |
| `update_report_security_crit` | 10 |
| `update_report_updates_warn` | 25 |
| `update_report_updates_crit` | 100 |
| `update_report_cache_warn_hours` | 48 |

## Quick guide

In the TUI, open **Ansible → Commands → update-report**, optionally enter an
inventory pattern, then use **Ctrl+P** to review and confirm the invocation.
The report reads available updates and whether a reboot is needed. It neither
installs updates nor reboots hosts. `-l` is short for `--limit`. `--pending`
shows pending updates, reboot requirements and check problems; `--json` emits
JSON. The filter only changes the rows shown. Use `--record` to save history
and the Checkmk snapshot. `--notify` also records and sends due notifications. Hosts with
`central_job_collection_enabled: false` or `update_report_enabled: false`
are expected skips. Active retirement entries are also skipped without
contacting their hosts, including during partial retirement or restoration.
An exact `--limit HOST` still shows the skip after removal from inventory.
Reading the retirement registry does not write to it. The table above lists
the default thresholds.

Counts reflect existing local APT lists or a local Windows Update Agent
(WUA) search with online search disabled. The report does not refresh these
metadata. Missing, empty or stale lists do not establish that the host is
fully updated. With partial APT classification, `updates` is the overall
count, `security_min` the confirmed minimum, and `security_unclassified`
the number left unclassified. The exact `security` count is `null`.
`apt_index_count` counts local package lists; `apt_oldest_index_age_seconds`
is the age of the oldest list from its local file timestamp. For APT,
`cache_age_seconds` is the age of an existing success stamp. Without that
stamp the last successful refresh is unverified.

On Windows, the registry reboot indicator (`registry_pending`) and the
separately collected WUA flag (`wua_pending`) are `true`, `false`, or `null`.
One positive signal establishes a reboot requirement even when the other
is unknown; two negative signals are required to clear it.

Reboot age uses a plausible marker timestamp from the current
boot (for example, `/run/reboot-required` on Linux). Without one it uses
the first observation, reusing an earlier measurement recorded with
`--record` or `--notify` for the same boot when available. First observed
is a measurement time; it does not establish when the reboot became necessary.
Without a reliable indicator the result is unknown.

An optional [controller schedule](schedules.md) can run the report every
Monday at **08:00 Europe/Berlin**, using the controller's local cron time
zone. No schedule is installed or enabled automatically. The
[schedule example](../../CONTRACTS.md#optional-controller-schedules) uses
`--record` to refresh Checkmk measurements.

The separate [Checkmk opt-in](../../CONTRACTS.md#checkmk-activation)
requires `--limit localhost --tags controller-health` for preview and apply.
The controller agent
delivers **Ausstehende Updates** (pending updates) and **Neustartbedarf**
(reboot required) via piggyback to the exact Checkmk hostname. Reconcile
the configuration after changing settings or host mappings. A run with
`--record` or `--notify` refreshes measurements; missing measurements or
ones older than **8 days** show as `UNKNOWN` by default.

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "update-report",
  "title": "Update-Bericht",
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
      "id": "pending",
      "label": "Nur ausstehend",
      "description": "Ausstehende Updates, Neustartbedarf und Prüfprobleme anzeigen",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--pending"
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
    "bin/control.d/update-report.json",
    "bin/control.d/update-report.sh",
    "scripts/health_reports.py",
    "scripts/health_report_state.py",
    "scripts/host_retire_state.py",
    "scripts/health_checkmk.py",
    "playbooks/scripts/checkmk_jobs.yml",
    "roles/script_jobs_checkmk/defaults/main.yml",
    "roles/script_jobs_checkmk/filter_plugins/checks.py",
    "roles/script_jobs_checkmk/tasks/health.yml",
    "scripts/update_report.py",
    "playbooks/update_report_collect/read.yml",
    "playbooks/update_report_collect/save.yml",
    "playbooks/update_report_collect/files/update_report_linux.py",
    "playbooks/update_report_collect/files/update_report_windows.ps1",
    "roles/windows_connection_guard/tasks/main.yml"
  ],
  "source_hashes": {
    "bin/control": "3aadb8082f643249208ed21a5b32c73290ecc92ef4d85c011bd4d2a49f237f0a",
    "scripts/control_runtime.py": "35d694c91e4ba0903ebe309b7236d7b7f851aaa7f3bc329bb80f357e58e0d641",
    "bin/control.d/update-report.json": "50cec505d938bbce83f176080cdaa0fb5948e1c06ef4a8e1a280af2bb0eed8a5",
    "bin/control.d/update-report.sh": "6ac539925d2098f8f462c966ea7536894c4ec4f08986994a441e240ee2346b4d",
    "scripts/health_reports.py": "60c55c11d357599928b89e3c2a694bb3c4ded5636357b69bf80ea71db674757e",
    "scripts/health_report_state.py": "61d6066188e1abbc8c6757068b834cf4e5de83e299e53ecf50df61af1a27d8d2",
    "scripts/host_retire_state.py": "72bbf92972bda8279bc1bd34f6ba0921c0021d84760e4d38d18a5ea1b929e925",
    "scripts/health_checkmk.py": "832e12de4ff26eb99fc652b49408997f834ca09441db7a0d6775a5c73741e8ff",
    "playbooks/scripts/checkmk_jobs.yml": "cb34ed669d9866affa44497a2e158a80cd97b3ca1e9179944bdc6c4d3d84f9b8",
    "roles/script_jobs_checkmk/defaults/main.yml": "3bb0fae1aa0568bbe0debf81c4bb3b58a37e8b9e69f6ec59e90d3e9135771aae",
    "roles/script_jobs_checkmk/filter_plugins/checks.py": "6a5e0edabf5df5bba08d453b09c20c2407f46a26ed850f8420bdba0698ecf061",
    "roles/script_jobs_checkmk/tasks/health.yml": "8334354490d930ee53e1cc04728e2eed6234d8070dbd4f4c9280060d99cbdfb8",
    "scripts/update_report.py": "b70ef4f02d25033e1a768161586e374df3dd14d155fb4219113f70d9e809cca8",
    "playbooks/update_report_collect/read.yml": "f89d0ab8a241d56b4c26f433ff75eee04dfad2829276aee9ef97b1f648a8a669",
    "playbooks/update_report_collect/save.yml": "54060f4acace1f40e8a78bc546f380fbcd047d5a627bcf11042aa7afd74cc161",
    "playbooks/update_report_collect/files/update_report_linux.py": "4819f8518cb73c7917c0a2b5ad869c6d40d111b8cd62e1c18a014e3c442c98b6",
    "playbooks/update_report_collect/files/update_report_windows.ps1": "bce512614f24708eb340e85529331360ef37ad15e96c970224364fd97db7f33c",
    "roles/windows_connection_guard/tasks/main.yml": "4b154aa17c16a329f6a44186a241a3e45b1e98c1035eabf34475e88e050798b0"
  },
  "i18n": {
    "de": {
      "title": "Update-Bericht",
      "description": "Updates und Neustartbedarf lesend prüfen.",
      "fields": {
        "limit": {
          "label": "Inventarmuster",
          "description": "Zielmenge begrenzen"
        },
        "pending": {
          "label": "Nur ausstehend",
          "description": "Ausstehende Updates, Neustartbedarf und Prüfprobleme anzeigen"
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
      "title": "Update report",
      "description": "Read available updates and reboot requirements.",
      "fields": {
        "limit": {
          "label": "Inventory pattern",
          "description": "Limit the target set"
        },
        "pending": {
          "label": "Pending only",
          "description": "Show pending updates, reboot requirements and check problems"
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
