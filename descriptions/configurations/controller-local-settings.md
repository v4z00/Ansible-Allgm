# Private local controller settings / Private lokale Controller-Ergänzung

## English

Use the optional file `.local/controller-settings.yml` in the controller
directory when the inventory files (`group_vars`, `host_vars`, inventory)
must stay unchanged and only missing settings are to be added. The file lies
outside the automatically loaded `group_vars`, is never shipped or replaced by
an update, and is part of `bin/control controller-backup` (category
`settings`). Without the file, every command behaves as before.

### Path contract

| Item | Rule |
|---|---|
| Path | `<controller>/.local/controller-settings.yml`, fixed |
| Directory | `.local` is a real directory (no symlink), owned by the controller account or root, not writable by group or others (installer default `0700`); checked only when the file exists |
| File | regular file, no symlink or hard link, owned by the controller account or root, mode `0600` or `0400`, at most 64 KiB |
| Format | plain YAML with `schema: 1`; no tags (also no `!vault`), aliases, duplicate keys, dates or Jinja expressions |
| Sections | `features`, `settings`, `hosts`, `controller_schedules` |
| Readers | `bin/control` feature gates and scheduled runner, every playbook started through `bin/control` (including installed add-on playbooks), `controller-backup`, `schedules`, `update-check`, `doctor`, `features-check` |

Create it on the controller as the controller account:

```sh
install -d -m 0700 .local
install -m 0600 /dev/null .local/controller-settings.yml
```

### Content

```yaml
schema: 1
features:              # additional feature switches (true/false)
  backup: true
  schedules: true
settings:              # only the keys listed below
  backup_root: /mnt/backup
  backup_target_source: '//nas.example.invalid/backup'
  backup_target_fstype: cifs
  backup_smb_group_access: true
  controller_backup_target: /mnt/controller-backup
  controller_backup_target_source: '//nas.example.invalid/controller'
  controller_backup_target_fstype: cifs
  controller_backup_smb_group_access: true
  controller_backup_retention: {days: 30, weeks: 12, months: 12}
hosts:                 # per inventory host: host_backup_paths and host_backup_kinds only
  bond01:
    host_backup_paths:
      bond-monitor: [/etc/bond-monitor]
controller_schedules:  # additional named schedules
  - name: linux-backup
    command: backup
    args: [--limit, all_linux_systems]
    cron: {minute: '0', hour: '23', weekday: '*'}
  - name: controller-backup
    command: controller-backup
    args: [--rotate]
    cron: {minute: '0', hour: '3', weekday: '*'}
```

Allowed `settings` keys: `backup_root`, `backup_target_source`,
`backup_target_fstype`, `backup_smb_group_access`, `backup_retention`,
`backup_retention_enabled`, `host_backup_paths`, `host_backup_kinds`,
`controller_backup_target`, `controller_backup_target_source`,
`controller_backup_target_fstype`, `controller_backup_smb_group_access`,
`controller_backup_retention`, `controller_backup_retention_enabled`.
Paths are normalized absolute paths, flags are YAML booleans, retention
policies need `days` (at least 1), `weeks` and `months`.

Linux hosts and Bond monitors are backed up by the same scheduled
`backup --limit all_linux_systems`: each host gets its own kinds through
`host_backup_paths`, either from its existing `host_vars` or from the `hosts`
section. No separate Bond command is needed.

### Additive rules

- A feature switch or setting is only added if the inventory does not define
  it at the level of the group `all` (`group_vars/all`, inventory `all:vars`).
- For `backup_retention` and `host_backup_paths`, missing first-level entries
  can be added to an existing inventory mapping; an existing entry is a conflict.
  Lists and all other values are never merged.
- If a more specific level (a `group_vars` or `host_vars` file, a playbook's
  `group_vars`) defines its own `features`, `backup_retention` or
  `host_backup_paths` mapping, that mapping keeps all its entries and receives the
  missing supplemented entries, so no existing group or host value is replaced
  or hidden. The same key in both places is a conflict. Other supplemented
  settings must not be defined at a more specific level, and supplemented
  variables must not appear in inventory-file vars of a group other than `all`.
- `hosts.<name>` adds missing `host_backup_paths` entries for that host on top of
  its own or inherited mapping, and sets `host_backup_kinds` only if no level
  defines it for the host.
- Every overlap stops the affected run with the key name; values, source
  paths and parser excerpts are not printed. `bin/control doctor` and
  `bin/control update-check --check --offline` report the same conflicts
  (`LOKALE_ERGAENZUNG_KONFLIKT`, `LOKALE_ERGAENZUNG_VERDECKT`,
  `LOKALE_ERGAENZUNG_UNGUELTIG`, `LOKALER_ZEITPLAN_DOPPELT`).
- No extra vars are used. Arguments such as `-e` remain blocked for schedules.

Ansible receives the values through the vars plugin
`lib/ansible_plugins/vars/controller_local_settings.py`. `lib/controller_environment.sh`
enables it in place of `host_group_vars`; other enabled vars plugins stay
active. Sourcing the file again, as add-on handlers and nested `bin/control`
calls do, gives the same list with `controller_local_settings` exactly once.
Start playbooks with `bin/control` or `ansible-run`; a bare
`ansible-playbook` call outside this environment does not see the supplement.

### Schedules

`bin/control schedules` plans `controller_schedules` from the inventory and
from the supplement together. A schedule name may exist only once.

`bin/control schedules --local-only [--check]` plans only the named schedules
from the supplement. Inventory entries, including unconverted `job:` lines,
are neither run nor rewritten nor removed; the run lists them as not planned.
Existing cron lines are only replaced with an explicit `legacy_command` on the
supplemented schedule (see [Controller schedules](../commands/schedules.md)).
There is no automatic migration.

### Backups

Host backups read `backup_root`, `backup_target_source`, `backup_target_fstype`,
`backup_smb_group_access`, `backup_retention` and `host_backup_paths` through
Ansible. The mount path, source, type and source paths reach
`backup-target-check --target-stdin` and the archive steps only as JSON on
standard input of `no_log` tasks. They are not in process arguments or in the
environment (Ansible would show environment values in its command line at
`-vvv`). Task results, the operation notice, the Script Jobs database and the
CLI logs contain only host, kind, archive names, counts and neutral reasons;
the archive is reported by name, without the mount path. `controller-backup`
reads the `controller_backup_*` values and reports only the backup name; a
scheduled `controller-backup --rotate` needs no source in its cron line.
`ansible-inventory --list` or `--host` and debug tasks written for diagnosis
still show variable values, as for any inventory variable.

## Deutsch

Die optionale Datei `.local/controller-settings.yml` im Controller-Verzeichnis
ergänzt fehlende Einstellungen, wenn die Inventardateien (`group_vars`,
`host_vars`, Inventar) unverändert bleiben müssen. Die Datei liegt außerhalb
der automatisch geladenen `group_vars`, wird von Updates weder ausgeliefert
noch ersetzt und von `bin/control controller-backup` (Kategorie `settings`)
mitgesichert. Ohne Datei verhalten sich alle Befehle wie bisher.

### Pfadvertrag

| Punkt | Regel |
|---|---|
| Pfad | `<controller>/.local/controller-settings.yml`, fest |
| Verzeichnis | `.local` ist ein echtes Verzeichnis (kein Symlink), gehört dem Controller-Konto oder root, für Gruppe und andere nicht beschreibbar (Installer: `0700`) |
| Datei | reguläre Datei ohne Symlink oder Hardlink, Eigentümer Controller-Konto oder root, Modus `0600` oder `0400`, höchstens 64 KiB |
| Format | einfaches YAML mit `schema: 1`; keine Tags (auch kein `!vault`), Aliasse, doppelten Schlüssel, Datumswerte oder Jinja-Ausdrücke |
| Leser | Feature-Prüfung und Zeitplan-Runner von `bin/control`, alle über `bin/control` gestarteten Playbooks (auch installierte Add-on-Playbooks), `controller-backup`, `schedules`, `update-check`, `doctor`, `features-check` |

Inhalt und zulässige Schlüssel wie im englischen Beispiel oben.

### Ergänzungsregeln

- Ein Feature-Schalter oder eine Einstellung wird nur ergänzt, wenn das
  Inventar sie auf Ebene der Gruppe `all` nicht definiert.
- Für `backup_retention` und `host_backup_paths` dürfen fehlende Einträge der
  ersten Ebene ergänzt werden; ein vorhandener Eintrag ist ein Konflikt.
  Listen und alle anderen Werte werden nie zusammengeführt.
- Definiert eine spezifischere Ebene (`group_vars`-/`host_vars`-Datei,
  Playbook-`group_vars`) eine eigene Zuordnung `features`, `backup_retention`
  oder `host_backup_paths`, behält sie alle Einträge und erhält nur die
  fehlenden ergänzten Einträge; derselbe Schlüssel an beiden Stellen ist ein
  Konflikt. Andere ergänzte Einstellungen dürfen spezifischer nicht definiert
  sein, ergänzte Variablen nicht in Inventar-Variablen anderer Gruppen als `all`.
- `hosts.<name>` ergänzt fehlende `host_backup_paths`-Einträge dieses Hosts und
  setzt `host_backup_kinds` nur, wenn keine Ebene sie für den Host definiert.
- Jede Überschneidung stoppt den betroffenen Lauf mit dem Schlüsselnamen;
  Werte, Quellpfade und Parser-Ausschnitte erscheinen nicht. `doctor` und
  `update-check --check --offline` melden dieselben Konflikte.
- Es werden keine Extra-Vars verwendet; `-e` bleibt für Zeitpläne gesperrt.

Ansible erhält die Werte über das Vars-Plugin `controller_local_settings`, das
`lib/controller_environment.sh` anstelle von `host_group_vars` aktiviert. Erneutes Laden durch
Add-on-Handler oder verschachteltes `bin/control` ergibt dieselbe Liste.
Playbooks über `bin/control` oder `ansible-run` starten.

### Zeitpläne

`bin/control schedules` plant Inventar- und Ergänzungs-Zeitpläne gemeinsam;
jeder Name darf nur einmal vorkommen. `bin/control schedules --local-only
[--check]` plant ausschließlich die benannten Zeitpläne der Ergänzung.
Inventareinträge, auch alte `job:`-Zeilen, werden weder ausgeführt noch
umgeschrieben oder entfernt und im Lauf als nicht geplant gemeldet. Bestehende
Cron-Zeilen werden nur mit explizitem `legacy_command` am ergänzten Zeitplan
abgelöst; es gibt keine automatische Migration.

### Sicherungen

Linux-Hosts und Bond-Monitore laufen im selben `backup --limit all_linux_systems`;
jeder Host erhält seine Arten über `host_backup_paths` aus `host_vars` oder dem
Abschnitt `hosts`. Ein eigener Bond-Befehl ist nicht nötig.

Mountpfad, Quelle, Typ und Quellpfade gelangen nur als JSON über stdin von
`no_log`-Tasks an `backup-target-check --target-stdin` und die Archivschritte,
nicht über Prozessargumente oder Umgebungsvariablen (die Ansible bei `-vvv`
in der Befehlszeile zeigt). Ergebnisse, Hinweisdatei, Script-Jobs-Datenbank und
CLI-Logs enthalten nur Host, Art, Archivnamen, Zähler und neutrale Gründe.
`controller-backup` meldet nur den Sicherungsnamen. `ansible-inventory --list`
oder `--host` und eigene Debug-Tasks zeigen Werte weiterhin wie bei jeder
Inventarvariable.
