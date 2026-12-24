# Host am Controller austragen / Retire a host from the controller

## Kurzbedienung

In der TUI: **2 → Befehle → host-retire**. Genau einen exakten Inventarnamen
eingeben, keine Gruppe und kein Inventarmuster. Für Wiederholung oder
Wiederherstellung höchstens einen der beiden Schalter wählen.

1. **Geprüfte Vorschau für diesen Host übernehmen** ausgeschaltet lassen
   (Standard). Mit **Ctrl+P** den konkreten Aufruf prüfen und bestätigen,
   um die Vorschau zu starten.
2. Host und geplante Änderungen prüfen. Für dieselbe Aktion am selben Host
   **Geprüfte Vorschau für diesen Host übernehmen** einschalten. Mit
   **Ctrl+P** den konkreten Aufruf mit `--apply` erneut prüfen und bestätigen.
   Wenn der Befehl die aktuelle Vorschau anzeigt, den exakten Hostnamen
   an der Terminalabfrage eingeben. Ohne diese Bestätigung wird nichts übernommen.

```sh
bin/control host-retire --host beispiel-host
bin/control host-retire --host beispiel-host --retry
bin/control host-retire --host beispiel-host --restore
```

Nach Prüfung der Austragungsvorschau: `bin/control host-retire --host beispiel-host --apply`.
Alternativ akzeptiert `--apply PLAN_SHA256` den Prüfwert aus der geprüften
Vorschau für denselben Host und dieselbe Aktion. Hat sich der Plan geändert,
ist eine neue Vorschau nötig. Es gibt kein `--yes`; der Befehl ist nicht
als Controller-Job planbar.

`--retry` setzt einen begonnenen Vorgang anhand des Journals fort.
`--restore` plant die Wiederherstellung anhand des Journals. Ohne `--apply`
sind auch diese Aufrufe Vorschauen. Prüfe bei einem Teilfehler im Journal,
welche Schritte tatsächlich ausgeführt wurden, bevor du den vorgesehenen
Wiederholungs- oder Wiederherstellungsaufruf bestätigst.
Ist für `update_notice` ein Mail- oder ntfy-Kanal eingerichtet, zeigt die
Vorschau die vorgesehenen Kanäle. Der Versand erfolgt erst nach der Übernahme.

Läuft der Auftrag im Hintergrund, mit **5 → Sitzungen → Enter** zu seiner
Ausgabe und zur gegebenenfalls nötigen Terminaleingabe wechseln.

Der Befehl trägt den Host am Controller aus und schließt ihn aus der zentralen
Jobsammlung aus. Harmlose automatische Zeitpläne mit einer eindeutigen Liste
einzelner Hosts laufen bei unverändertem, geprüftem Ticket für die nachweislich
übrigen Hosts weiter. Neustartjobs mit betroffenem oder nicht eindeutigem
Zielumfang bleiben gesperrt. Unklare Zielmengen werden nicht automatisch
erweitert. Die bisherige Laufhistorie bleibt erhalten. Ein Checkmk-Host wird
nur gelöscht, wenn er sicher zugeordnet ist. Bei der Wiederaufnahme bleiben
gesperrte Zeitpläne gesperrt und Checkmk wird nicht automatisch neu angelegt.
Der Befehl löscht keine VM,
ändert keine AD- oder DNS-Einträge und ändert keine Konfiguration auf
entfernten Hosts. Vorhandene Host-Sicherungen sind geschützt:
`host_retire_backup_retention_days` beträgt standardmäßig `365`; `0`
bedeutet unbegrenzt. Der Befehl löscht Sicherungen nicht automatisch.

## Quick guide

In the TUI, open **Ansible → Commands → host-retire**. Enter exactly one
literal inventory hostname; groups and inventory patterns are not accepted.
Select at most one of retry and restore.

1. Leave **Apply the reviewed preview for this host** off (the default).
   Use **Ctrl+P** to review and confirm the exact invocation and run the preview.
2. Review the host and planned changes. For the same action and host, enable
   **Apply the reviewed preview for this host** and use **Ctrl+P** to review
   and confirm the invocation with `--apply`. When the command shows the
   current plan, type the exact hostname at its terminal prompt to proceed.

In the CLI, `--apply PLAN_SHA256` also accepts the proof from the reviewed
preview for the same host and action. A changed plan requires a fresh preview.
There is no `--yes` flag, and controller schedules cannot run this command.

Use `--retry` to continue a started operation from its journal or
`--restore` to plan recovery from the journal. Both preview by default
and require an explicitly confirmed `--apply` to make changes. After a
partial failure, inspect the journal for completed steps before confirming
the next action. When `update_notice` has a mail or ntfy route, the preview
lists the intended channels; delivery follows apply.

For a background job, use **5 → Sessions → Enter** to return to its output
and any required terminal input.

The command removes the host from controller management and excludes it from
central job collection. Safe automatic schedules with an explicit host list
and an unchanged validated ticket still run for the verified remaining hosts.
Restart jobs with affected or ambiguous targets stay blocked. Run history is
preserved. Checkmk removal requires a verified association; restore leaves
blocked schedules blocked and does not recreate Checkmk. The command does not delete
VMs, modify AD or DNS, or change configuration on remote hosts. Existing
host backups are protected: `host_retire_backup_retention_days` defaults to
`365`; `0` means indefinitely. The command never deletes backups automatically.

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "host-retire",
  "title": "Host am Controller austragen",
  "documented": true,
  "fields": [
    {
      "id": "host",
      "label": "Host",
      "description": "Genau ein exakter Hostname",
      "type": "string",
      "required": true,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--host"
      },
      "completion": {
        "source": "inventory.targets"
      }
    },
    {
      "id": "retry",
      "label": "Fortsetzen",
      "description": "Begonnene Austragung anhand des Journals fortsetzen",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--retry"
      }
    },
    {
      "id": "restore",
      "label": "Wiederherstellen",
      "description": "Controller-Konfiguration anhand des Journals wiederherstellen",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--restore"
      }
    },
    {
      "id": "apply",
      "label": "Geprüfte Vorschau für diesen Host übernehmen",
      "description": "Erst Vorschau ausführen, dann denselben Host und dieselbe Aktion mit Ctrl+P prüfen und den exakten Hostnamen am Terminal bestätigen",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "default": false,
      "binding": {
        "kind": "flag",
        "name": "--apply"
      }
    }
  ],
  "constraints": [
    {
      "kind": "at_most_one_of",
      "fields": [
        "retry",
        "restore"
      ]
    }
  ],
  "sources": [
    "bin/control",
    "bin/control.d/host-retire.json",
    "bin/control.d/host-retire.sh",
    "scripts/host_retire.py",
    "scripts/host_retire_files.py",
    "scripts/host_retire_state.py",
    "scripts/retire_checkmk.py",
    "scripts/control_runtime.py"
  ],
  "source_hashes": {
    "bin/control.d/host-retire.json": "66575a7624a944eac18610a0677f9be6f1c2590c83dd2b728f3476c249687ff5",
    "bin/control.d/host-retire.sh": "60a2864941bc1e4e10be19960af7f1741408f25a676e46b1fc595dda9cb25b3f",
    "scripts/host_retire.py": "4f4741e348b1fa9872e2eb262d87b53a2de152a8fc3d32c534d0ed818b923263",
    "scripts/host_retire_files.py": "e013b7983e3338cf27095db24118b6e23da381291e83adf06fe16b8091bab4d2",
    "scripts/host_retire_state.py": "72bbf92972bda8279bc1bd34f6ba0921c0021d84760e4d38d18a5ea1b929e925",
    "scripts/retire_checkmk.py": "56964ace8179d7ef752b0a1cab89ebf8e2d89a2335e2811a8cc5cb97afa20ce1",
    "bin/control": "3aadb8082f643249208ed21a5b32c73290ecc92ef4d85c011bd4d2a49f237f0a",
    "scripts/control_runtime.py": "b76249ed8b2bee052ebefbd8b0034a0e158ee8eb873fcfaef741227141aea90d"
  },
  "i18n": {
    "de": {
      "title": "Host am Controller austragen",
      "description": "Genau einen exakten Inventarnamen eingeben. Erst die Vorschau ausführen. Die Austragung ändert Controller-Zuordnungen und kann den sicher zugeordneten Checkmk-Host löschen.",
      "fields": {
        "host": {
          "label": "Host",
          "description": "Genau ein exakter Hostname"
        },
        "retry": {
          "label": "Fortsetzen",
          "description": "Begonnene Austragung anhand des Journals fortsetzen"
        },
        "restore": {
          "label": "Wiederherstellen",
          "description": "Controller-Konfiguration anhand des Journals wiederherstellen; Zeitpläne bleiben gesperrt, Checkmk wird nicht neu angelegt"
        },
        "apply": {
          "label": "Geprüfte Vorschau für diesen Host übernehmen",
          "description": "Erst Vorschau ausführen, danach denselben Host und dieselbe Aktion mit Ctrl+P prüfen und den exakten Hostnamen am Terminal bestätigen"
        }
      }
    },
    "en": {
      "title": "Retire a host from the controller",
      "description": "Enter exactly one literal inventory hostname. Run the preview first. Retirement changes controller assignments and may delete the safely associated Checkmk host.",
      "fields": {
        "host": {
          "label": "Host",
          "description": "Exactly one literal hostname"
        },
        "retry": {
          "label": "Retry",
          "description": "Resume the journaled retirement"
        },
        "restore": {
          "label": "Restore",
          "description": "Restore controller configuration from the journal; schedules stay disabled and Checkmk is not recreated"
        },
        "apply": {
          "label": "Apply the reviewed preview for this host",
          "description": "Run the preview first, then use Ctrl+P to review the same host and action and type the exact hostname at the terminal prompt"
        }
      }
    }
  }
}
```
