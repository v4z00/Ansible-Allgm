# Central script backup and job collection per host

Open **Ansible → Commands → host-participation**. Select one inventory host and
leave either field blank to keep it unchanged. Preview is the default. Select
**Apply** to save. `an`, `aus` and `erben` mean on, off and inherit.

## Kurzbedienung

In der TUI: **2 → Befehle → host-participation**, Host wählen, beide Schalter
unabhängig setzen. Mit **Ctrl+P** den Aufruf prüfen und bestätigen. Ohne
**Übernehmen** zeigt der Befehl den aktuellen Wert und die geplante Änderung.
Ein leeres Feld bleibt unverändert. `erben` entfernt nur den jeweiligen Eintrag
aus der Pflegedatei. Per CLI z. B.:

```sh
bin/control host-participation --host beispiel-host
bin/control host-participation --host beispiel-host --script-backup aus --job-collection aus
bin/control host-participation --host beispiel-host --script-backup aus --job-collection aus --apply
bin/control host-participation --host beispiel-host --script-backup erben --job-collection erben --apply
```

### Dieselben Einstellungen von Hand pflegen

Private `group_vars/<GRUPPE>/controller-participation.yml`, z. B. als
Gruppenvorgabe:

```yaml
central_script_backup_enabled: true
central_job_collection_enabled: false
```

Private `host_vars/beispiel-host/controller-participation.yml`, um beide
zentralen Vorgänge für diesen Host zu deaktivieren:

```yaml
central_script_backup_enabled: false
central_job_collection_enabled: false
```

Ansible-Hostvariablen gehen Gruppenvariablen vor; ohne Definition gilt `true`.
`true` erlaubt die Teilnahme innerhalb der bisherigen Backup-Gruppen bzw.
Sammel-Zielmuster. Es fügt keinen Host hinzu. Werte nicht doppelt in
verschiedenen Hostdateien setzen. Bei einer bestehenden Einzeldatei wie
`host_vars/HOST.yml` dort von Hand pflegen; der Befehl legt keinen konkurrierenden
Hostordner an. `erben` hebt nur den Eintrag aus der dedizierten Datei auf. Wenn
dessen Vorgabe `false` ist, wähle für eine Hostausnahme ausdrücklich `an`.

Die Änderung gilt beim nächsten Lauf. Es ist kein `jobs-setup` nötig:
Zeitpläne, `script_jobs_targets`, `script_jobs_failure_targets` und
`config/script_jobs_controller.json` bleiben erhalten. Die Standard- und
Fehlerabfrage sowie `jobs collect` werten beim Sammlerlauf den Hostschalter aus.
Neue Sammelberichte zeigen für ausdrücklich ausgeschlossene Hosts keine alten
Abfrage- oder Erwartungsfehler, auch wenn der Lauf nur eine Teilmenge abfragt.
Gespeicherte Fehlerzustände, Laufdaten, tatsächlich fehlgeschlagene Jobs und
bereits erzeugte Berichte bleiben erhalten. Nach Wiederaktivierung gelten die
vorhandenen Fehler bis zur nächsten erfolgreichen Abfrage wieder. Beim
Backup wird ausschließlich die Art `scripts` ausgefiltert. Andere Backup-Arten,
lokale Hostjobs und deren Zeitpläne bleiben erhalten.

### Bestehende Ausschlüsse umstellen

Zuerst die beiden Hostschalter auf `false` setzen. Danach kann ein bisheriger
Backup-Ausschluss in `.local/controller-settings.yml` abgelöst werden: nur die
Art `scripts` der bestehenden `host_backup_kinds`-Liste hinzufügen, alle
anderen Einträge stehen lassen. Bei der Jobsammlung nur die bisherige
hostbezogene Ausnahme (z. B. `!beispiel-host`) in der privaten
`group_vars/all/script_summary.yml` und den dazugehörigen `targets` im
generierten `config/script_jobs_controller.json` abgestimmt ablösen. Eine
separat gesetzte Fehler-Zielmenge bleibt unverändert. Die Zielmengen vorab
mit `ansible all --list-hosts --limit '<MUSTER>'` vergleichen: Nur der
gewollte Host darf jeweils hinzukommen, der Hostschalter filtert ihn weiter
aus. Ist der Host ohnehin nicht im Grundmuster, den Host nicht pauschal
hinzufügen. Der Befehl bearbeitet diese Altquellen nicht. Bis zur Ablösung
bleiben ihre Ausschlüsse auch bei `an` oder `erben` wirksam.

Nach Übernahme oder Handpflege zeigt `bin/control host-participation --host HOST`
die aufgelösten Schalter. `bin/control backup --coverage --limit all` prüft die
Backup-Auswahl zusammengefasst, ohne die Hosts zu kontaktieren. Die bei
Übernahme angezeigte Sicherung unter `.local/host-participation-backups/`
(Dateirechte `0600`) enthält nur die vorherige dedizierte Datei (`{}` wenn sie
vorher fehlte). Die vorherigen Werte lassen sich per CLI oder im YAML
wiederherstellen.

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "host-participation",
  "title": "Zentrales Skriptbackup und Jobsammlung je Host",
  "documented": true,
  "fields": [
    {
      "id": "host",
      "label": "Inventory host",
      "description": "Exactly one existing inventory hostname",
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
      "id": "script_backup",
      "label": "Script backup",
      "description": "Only the scripts backup kind",
      "type": "string",
      "required": false,
      "sensitive": false,
      "choices": [
        "an",
        "aus",
        "erben"
      ],
      "binding": {
        "kind": "option",
        "name": "--script-backup"
      }
    },
    {
      "id": "job_collection",
      "label": "Job collection",
      "description": "Includes the separate failure query",
      "type": "string",
      "required": false,
      "sensitive": false,
      "choices": [
        "an",
        "aus",
        "erben"
      ],
      "binding": {
        "kind": "option",
        "name": "--job-collection"
      }
    },
    {
      "id": "apply",
      "label": "Apply",
      "description": "Saves the private host variables and their previous contents",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--apply"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/host-participation.json",
    "bin/control.d/host-participation.sh",
    "scripts/host_participation.py",
    "playbooks/backup/tasks/host.yml",
    "playbooks/backup/filter_plugins/backup_selection.py",
    "scripts/job_console.py"
  ],
  "source_hashes": {
    "bin/control.d/host-participation.json": "76b0be551cef09dc901a1930dc6d23255b5762a8a8b7c81235114aa92b78df03",
    "bin/control.d/host-participation.sh": "178a775d9932540dc161a586c5fe32d5c82a3b68373dc74a95d6fbb667edeae8",
    "scripts/host_participation.py": "2f2c0ce0acccc8b23674280befd5df4bcb829bced2dcf7cd3b4ac8f7e8a576f8",
    "playbooks/backup/tasks/host.yml": "a15fc07577e9f287edf22d8ccf31085fefaaf34d8b89c1dfa7f1ae99dec2e0b3",
    "playbooks/backup/filter_plugins/backup_selection.py": "f8264c486ad13a101f66e95c5b8612a92db2763b57fa029cae795ac1fa504e8b",
    "scripts/job_console.py": "7be05c58b9aa8bae7dedc9071b44793ca336549b91aa40b1e6f7a9f900375106"
  },
  "i18n": {
    "en": {
      "title": "Central script backup and job collection per host",
      "description": "Choose an exact inventory host. Preview is the default; apply explicitly. Use an (on), aus (off) or erben (inherit).",
      "fields": {
        "host": {
          "label": "Inventory host",
          "description": "Exactly one existing inventory hostname"
        },
        "script_backup": {
          "label": "Central script backup",
          "description": "Only the scripts backup kind"
        },
        "job_collection": {
          "label": "Central job collection",
          "description": "Includes the separate failure query"
        },
        "apply": {
          "label": "Apply",
          "description": "Saves the private host variables and their previous contents"
        }
      }
    },
    "de": {
      "title": "Zentrales Skriptbackup und Jobsammlung je Host",
      "description": "Exakten Inventarhost auswählen. Standardmäßig Vorschau; Übernahme ausdrücklich wählen. Leer heißt unverändert.",
      "fields": {
        "host": {
          "label": "Inventarhost",
          "description": "Genau ein vorhandener Inventarname"
        },
        "script_backup": {
          "label": "Zentrales Skriptbackup",
          "description": "Nur die Backup-Art scripts"
        },
        "job_collection": {
          "label": "Zentrale Jobsammlung",
          "description": "Einschließlich Fehlerabfrage"
        },
        "apply": {
          "label": "Übernehmen",
          "description": "Schreibt die privaten Hostvariablen mit Sicherung"
        }
      }
    }
  }
}
```
