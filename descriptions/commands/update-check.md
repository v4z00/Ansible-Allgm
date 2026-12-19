> **Controller 1.0.x and earlier need a manual migration.** Their updater fetches unsigned code from `main`. Disable the scheduled `bin/control update-check --auto` invocation before it runs again. Provision the independent trust policy and bootstrap, then run `release_bootstrap.py --update`. Review the plan and repeat with `--update --apply PLAN_SHA256`. Re-enable the schedule after confirming the signed migration.

Check controller profiles, file hashes and optional cleanup. `--remote` previews signed stable releases, and `--apply` installs them. Available updates appear in red at interactive login with both commands. `--auto` is available for an explicitly configured cron job. `versions.txt` stores each module version, HTTPS origin and optional external token file with mode 0600.

## Switch between the Stable and Staging release channels

| Channel | Preview | Apply |
| --- | --- | --- |
| Stable (`vX.Y.Z`) | `bin/control update-check --remote` | `bin/control update-check --apply` |
| Staging (`staging/vX.Y.Z-test.N`) | `bin/control update-check --staging` | `bin/control update-check --apply --staging` |

The selection applies to this invocation and all installed controller modules. The checker verifies each selected tag against the independently provisioned policy for that module and channel, then fetches the exact commit. `--auto` uses Stable only, so the next scheduled update can return a test controller to Stable if the release and local checks pass. Pause scheduled updates if the controller should stay on Staging. When a release is explicitly pinned with `--tag` or `--version`, the Debian launcher `install-debian.sh` separately checks that the tag's commit is reachable from the selected branch. The source repository's `INSTALL.md`, under “One command”, documents these options.

`ansible --version` shows the Ansible CLI version. `module-versions`, or directly `bin/control module-versions`, lists installed module versions and the current user’s installed TUI. The alias is available in a new controller shell. Local `versions.txt` uses `s1.2.3` for Staging and `1.2.3` for Stable, both derived from the numeric `VERSION.txt`. Preview shows target versions. Apply changes installed versions.

A switch to or from Staging can back up and remove managed files exclusive to the previous release. Local edits to those files block the change. Restore the saved state with `--rollback BACKUP_ID`.

### Test an older controller

For an older checker, provision the independent trust files and use the [signed installer for an existing controller](../configurations/signed-releases.md#install-and-preview).

## Check local SHA-256 hashes

### Migrate SSS from an older controller

Back up the local `versions.txt` before switching. If SSS is in use, add the registration below. Modifications in the old SSS directory are reported as conflicts. Migrate personal settings privately as described in the [SSS guide](https://github.com/v4z00/Ansible-SSS/blob/main/README.md) and review each hash conflict before updating.

Provision the public keys and bootstrap following the [signed-release instructions](../configurations/signed-releases.md). Include the SSS repository in the local trust policy. Use the existing controller profile and the SSS registration below. Run the trusted bootstrap with `--update`, review the file plan and pass its hash to `--update --apply PLAN_SHA256`. The bootstrap verifies each module before downloading its files.

If a schema-1 local register blocks the migration, obtain the register migrator from the same verified release through your provisioning channel. First run its preview with `--check`, then apply and record the private register backup. Run a fresh code preview before applying the controller update.

For rollback to the older checker, restore the register backup first if it was migrated. Then run `bin/control update-check --rollback BACKUP_ID` with the printed controller backup ID. Code rollback also restores the previous receipt and `versions.txt`.

### Git add-ons

A controller can have one site profile and multiple Git add-ons. Keep all four fields in each module row. A separate comment registers each add-on. Example for the local `versions.txt`:

```text
# addon=SSS
SSS|0.0.0|https://github.com/v4z00/Ansible-SSS.git|
```

Use `0.0.0` for initial registration. Preview shows the offered version, and apply records the installed version. Rows without registration remain passive. For a private add-on the fourth field holds the token-file path. All registered modules must offer a release that verifies in the selected channel.

Preview the plan with `bin/control update-check --remote` before `bin/control update-check --apply`. If the stored preview no longer matches, apply installs nothing and names the changed parts: update plan, release metadata, trust policy generation or unknown. Review the preview again with `--remote` on the same channel, then run `--apply`. For staging, add `--staging` to both commands. To revert, pass the printed backup ID to `bin/control update-check --rollback BACKUP_ID`. Keep both row and registration for installed add-ons. Missing sources, changed managed add-on files or occupied destinations stop the checker before replacement.

`--only local` shows the separate file report. Cron reports this status before fetching from Git with `--auto`. Unknown, missing or modified local files and damaged archives block apply. Supplements are reported by package name. Conflicts with a base playbook or role are reported as `BASIS_KONFLIKT`.

## Create a local extension package

| Path | Purpose |
|---|---|
| `bin/control` | Controller commands and update checks |
| `playbooks/`, `roles/` | Shared workflows managed through Git |
| `tools/local_extension.py` | Approve, install, run and archive local files |
| `/root/ansible-local/code/` | Separately installed roles, playbooks, scripts and local variables |
| `/root/ansible-local/register.json` | Approved paths and SHA-256 values |
| `/root/ansible-local/runs/`, `archiv/` | Local run and archive receipts |

After [installing the base](../configurations/installation-allgm.md), create a local extension package outside any Git checkout. Example as root on a Debian controller:

```bash
mkdir -p /root/mein-paket/code/scripts
cat > /root/mein-paket/code/scripts/beispiel.sh <<'SH'
#!/bin/bash
# manuell-integriert: ja
# bereinigung: nach-erfolg-archivieren
echo 'Lokale Beispielaufgabe abgeschlossen.'
SH
cd /root/ansible
datei=scripts/beispiel.sh
sha=$(sha256sum "/root/mein-paket/code/$datei" | cut -d ' ' -f 1)
python3 tools/local_extension.py approve /root/mein-paket "$datei" "$sha"
python3 tools/local_extension.py install /root/mein-paket
bin/control update-check --only local
python3 tools/local_extension.py run "$datei"
python3 tools/local_extension.py archive "$datei"
```

The last command previews the operation. Check callers, then archive this specific revision with `python3 tools/local_extension.py archive "$datei" --confirm-sha "$sha"`. The reported archive contains the file, `BELEG.json` with approved and measured hashes and the run receipt, and `SHA256SUMS`. Run `sha256sum -c SHA256SUMS` there to verify the archived bytes.

For permanent files, use `# bereinigung: behalten`. Place both marker comments directly under `---` in YAML or after the shebang in scripts. Put playbooks under `code/playbooks/` and run them with `python3 tools/local_extension.py run playbooks/beispiel.yml --limit TARGET_GROUP`. Verify each change in the private source, approve its new hash and reinstall the package. An unchanged archived revision stays archived.

`bin/control update-check` reports extensions in a separate section. JSON reports use `local_extensions`. Cron with `--auto` verifies local SHA-256 before fetching from Git. Missing, extra or modified files block the switch. Controllers without local extensions continue to work as before. Cron does not run or archive local tasks.

## Extend an existing site package

Shared playbooks and roles under `/root/ansible` receive updates from Git. Give site-specific playbooks unique names. They may call shared base roles. Give a supplement the same site ID as its parent package and a unique package name. Maintain them independently.

In the private workspace, pass the existing site package first, followed by a new directory. On Debian:

```bash
werkzeug=/root/ansible/tools/local_extension.py
python3 "$werkzeug" new-supplement ./standort ./zusatz dienstpruefung
mkdir -p ./zusatz/code/playbooks
cp ./local_dienst_pruefen.yml ./zusatz/code/playbooks/
datei=playbooks/local_dienst_pruefen.yml
sha=$(sha256sum "./zusatz/code/$datei" | cut -d ' ' -f 1)
python3 "$werkzeug" approve ./zusatz "$datei" "$sha"
```

Use the same marker comments for the supplement. The target must already have the site package registered. Copy the `zusatz` directory to the controller. Register and check it as root:

```bash
cd /root/ansible
python3 tools/local_extension.py install /root/eingang/zusatz
bin/control update-check --only local
```

The checker reports the supplement by name and verifies its files during cron. A later site package that omits a registered file leaves that revision in place. Only a deliberate update from the same local package can replace it. Paths owned by another package or matching a controller role block installation. Run the operation separately with an explicit target, for example `python3 tools/local_extension.py run playbooks/local_dienst_pruefen.yml --limit TARGET_HOST`.

## Migrate a local register

If the checker reports `MIGRATION_REQUIRED`, review the existing approvals. Run these commands from the controller directory:

```sh
python3 tools/migrate_local_extensions.py --check
python3 tools/migrate_local_extensions.py --apply
bin/control update-check --only local
```

The second command prints the path to the private schema-1 backup (mode `0600`). Migration changes only `register.json`. Scripts, playbooks and run receipts keep their original bytes and checksums. The archive names `archiv/<id>/datei`, `BELEG.json` and `SHA256SUMS` are stable so older receipts remain verifiable.

German headers remain valid. For English headers, put `# manually-integrated: yes` and either `# cleanup: keep` or `# cleanup: archive-after-success` directly after the shebang or YAML document start. Before rolling the controller back to an older checker, restore the register with `python3 tools/migrate_local_extensions.py --rollback "$BACKUP"`. Set `BACKUP` to the path printed during migration. The restore refuses to overwrite later register edits.

For a first migration from an older checker, use the signed bootstrap and register migration instructions above.

## Keep the local extension register in controller state

The checker supports both the existing sibling `<controller>-local` and
`<controller>/.local/extensions`. Keep the register, private code, run receipts and
archives together; the site pin remains `.local/local-extension-id`. The internal
layout is selected only when its folder already exists. Existing installations
and new installations retain the sibling default. Two simultaneous locations
fail explicitly instead of choosing one silently.

For a deliberate move, back up the register and site pin privately, then check
and apply any schema migration with `tools/migrate_local_extensions.py`. With no
concurrent update/register writer, move the complete folder into `.local/extensions`
and run `bin/control update-check --only local`. Before rolling back to an older
checker, move it back to its sibling position and restore the schema-1 backup with
the current migrator if required. Moving does not change private code or approved
hashes. Schema migration and rollback work in either location.

An update or rollback target without declared internal-layout support is blocked, including automatic Stable updates. Move the complete register to the sibling location before switching.

<details>
<summary>Deutsch</summary>

> **Controller bis einschließlich 1.0.x manuell migrieren.** Ihr Update-Checker bezieht unsignierten Code aus `main`. Den geplanten Aufruf `bin/control update-check --auto` vor dem nächsten Cronlauf deaktivieren. Die unabhängige Vertrauensrichtlinie und den Bootstrap bereitstellen, dann `release_bootstrap.py --update` aufrufen. Den Plan prüfen und mit `--update --apply PLAN_SHA256` übernehmen. Den Zeitplan erst nach bestätigter signierter Migration wieder aktivieren.

Controllerprüfung für Profile, Datei-SHA und optionale Bereinigung. `--remote` zeigt signierte stabile Releases an, `--apply` übernimmt sie. Beim interaktiven Login erscheinen verfügbare Updates kurz in Rot mit beiden Befehlen. `--auto` steht für einen separat eingerichteten Cronjob zur Verfügung. In `versions.txt` stehen Modulversion, HTTPS-Quelle und gegebenenfalls eine externe Token-Datei mit Modus 0600.

## Zwischen den Release-Kanälen Stable und Staging wechseln

| Kanal | Vorschau | Übernehmen |
| --- | --- | --- |
| Stable (`vX.Y.Z`) | `bin/control update-check --remote` | `bin/control update-check --apply` |
| Staging (`staging/vX.Y.Z-test.N`) | `bin/control update-check --staging` | `bin/control update-check --apply --staging` |

Die Auswahl gilt für diesen Aufruf und alle installierten Controller-Module. Der Checker prüft jeden gewählten Tag gegen die unabhängig bereitgestellte Vertrauensrichtlinie für Modul und Kanal und lädt dann den exakten Commit. `--auto` verwendet ausschließlich Stable. Ein Testcontroller kann dadurch beim nächsten geplanten Update zu Stable zurückkehren, wenn Release und lokale Prüfungen den Wechsel zulassen. Soll der Controller auf Staging bleiben, pausiere geplante Updates. Bei fester Release-Auswahl mit `--tag` oder `--version` prüft der Debian-Launcher `install-debian.sh` zusätzlich, ob der Commit des Tags vom gewählten Branch aus erreichbar ist. Die Optionen sind in `INSTALL.de.md` im Quellrepository unter „Optionen“ beschrieben.

Die Ansible-CLI meldet ihre Version mit `ansible --version`. Mit `module-versions` siehst du die installierte Version jedes Moduls. Ist Ansible TUI für das aktuelle Konto installiert, wird auch ihre Version angezeigt. In einer neuen Controller-Shell steht der Alias bereit. Direkt geht es mit `bin/control module-versions`. In der lokalen `versions.txt` steht zum Beispiel `s1.2.3` für Staging und `1.2.3` für Stable. Beide leiten sich aus derselben numerischen Basis in `VERSION.txt` ab. Die Vorschau zeigt die Zielversionen. Erst das Übernehmen ändert die installierten Versionen.

Beim Wechsel zu oder von Staging können verwaltete Dateien, die nur zum bisherigen Release gehören, gesichert und entfernt werden. Eigene Änderungen an solchen Dateien blockieren den Wechsel. Über `--rollback SICHERUNGSKENNUNG` lässt sich der gesicherte Stand wiederherstellen.

### Einen älteren Controller testen

Bei einem älteren Prüfprogramm zuerst die Vertrauensdateien unabhängig bereitstellen und den [signierten Installer für Bestandscontroller](../configurations/signed-releases.md#deutsch) verwenden.

## Lokale SHA-Prüfung

### SSS aus einem älteren Controller übernehmen

Vor dem ersten Wechsel die eigene `versions.txt` sichern. Wer SSS bereits
nutzt, ergänzt den unten gezeigten Eintrag. Veränderte Dateien aus dem alten
SSS-Verzeichnis werden als Konflikt gemeldet. Eigene Konfiguration zuerst nach
der [SSS-Anleitung](https://github.com/v4z00/Ansible-SSS/blob/main/README.de.md)
privat übernehmen. Den SHA-Konflikt vor dem Update einzeln prüfen.

Stelle die öffentlichen Schlüssel und den Bootstrap nach der [Anleitung für signierte Releases](../configurations/signed-releases.md#deutsch) bereit. Nimm das SSS-Repository in die lokale Vertrauensrichtlinie auf. Verwende das vorhandene Controllerprofil und die unten gezeigte SSS-Registrierung. Starte den bereitgestellten Bootstrap mit `--update`, prüfe den Dateiplan und übernimm ihn mit `--update --apply PLAN_SHA256`. Der Bootstrap prüft jedes Modul vor dem Download seiner Dateien.

Wenn ein lokales Schema-1-Register den Übergang blockiert, beziehe das Registerwerkzeug aus demselben verifizierten Release über deinen Bereitstellungsweg. Prüfe zuerst die Vorschau mit `--check`, übernimm danach die Registermigration und notiere den privaten Sicherungspfad. Starte die Codevorschau erneut, bevor du den Controller aktualisierst.

Für die Rückkehr zum älteren Checker zuerst die Registersicherung einspielen, falls das Register migriert wurde. Verwende danach `bin/control update-check --rollback SICHERUNGSKENNUNG` mit der ausgegebenen Controller-Sicherung. Der Code-Rollback stellt auch die vorherige Quittung und `versions.txt` wieder her.

### Git-Add-ons

Ein Controller kann ein Standortprofil und mehrere Git-Add-ons verwenden. Die
vier Felder jeder Zeile bleiben erhalten. Ein eigener Kommentar registriert
das jeweilige Add-on. Beispiel für die lokale `versions.txt`:

```text
# addon=SSS
SSS|0.0.0|https://github.com/v4z00/Ansible-SSS.git|
```

Bei der ersten Registrierung dient `0.0.0` als Startwert. Die Vorschau zeigt
die angebotene Version. Die Übernahme schreibt die installierte Version in
die Datei. Andere Modulzeilen ohne Registrierung bleiben passive Einträge.
Ein privates Git-Add-on verwendet das vierte Feld für den Pfad seiner
Token-Datei. Für die Vorschau müssen alle registrierten Module ein Release
anbieten, das sich im gewählten Kanal verifizieren lässt.

Mit `bin/control update-check --remote` zuerst den Plan prüfen, danach
`bin/control update-check --apply` ausführen. Passt die gespeicherte Vorschau nicht mehr,
installiert `--apply` nichts und nennt die geänderten Teile: Updateplan, Release-Metadaten,
Generation der Vertrauensrichtlinie oder unbekannt. Dann die Vorschau mit `--remote` im selben
Kanal erneut prüfen und erst danach `--apply` ausführen. Für Staging beide Befehle mit
`--staging` aufrufen. Für die Rücknahme
die ausgegebene Sicherungskennung mit `bin/control update-check --rollback KENNUNG`
angeben. Zu einem bereits installierten Add-on müssen Eintrag und Registrierung
vorhanden bleiben. Der Checker bricht bei fehlenden Modulquellen, geänderten
verwalteten Add-on-Dateien oder belegten Zielpfaden vor dem Austausch ab.

`--only local` zeigt den getrennten Dateibericht. Der Cronlauf mit `--auto` meldet den Status vor dem Git-Abruf. Unbekannte, fehlende oder geänderte lokale Dateien sowie beschädigte Archive blockieren die Übernahme. Der Bericht nennt bei einzeln gelieferten Zusätzen den Paketnamen. Ein Namenskonflikt mit einem Basisplaybook oder einer Basisrolle wird als `BASIS_KONFLIKT` gemeldet.

## Lokales Erweiterungspaket anlegen

| Pfad | Zweck |
|---|---|
| `bin/control` | Einstieg für Betrieb und Update-Check |
| `playbooks/`, `roles/` | Gemeinsame, über Git aktualisierte Abläufe |
| `tools/local_extension.py` | Lokale Dateien freigeben, installieren, ausführen und archivieren |
| `/root/ansible-local/code/` | Separat installierte Rollen, Playbooks, Skripte und lokale Variablendateien |
| `/root/ansible-local/register.json` | Freigegebene Pfade und SHA-256 |
| `/root/ansible-local/runs/`, `archiv/` | Lokale Ausführungs- und Archivbelege |

Nach der [Basisinstallation](../configurations/installation-allgm.md) kann ein eigenes Erweiterungspaket hinzukommen. Lege es außerhalb eines Git-Checkouts an. Für ein erstes Beispiel auf einem Debian-Controller als root:

```bash
mkdir -p /root/mein-paket/code/scripts
cat > /root/mein-paket/code/scripts/beispiel.sh <<'SH'
#!/bin/bash
# manuell-integriert: ja
# bereinigung: nach-erfolg-archivieren
echo 'Lokale Beispielaufgabe abgeschlossen.'
SH
cd /root/ansible
datei=scripts/beispiel.sh
sha=$(sha256sum "/root/mein-paket/code/$datei" | cut -d ' ' -f 1)
python3 tools/local_extension.py approve /root/mein-paket "$datei" "$sha"
python3 tools/local_extension.py install /root/mein-paket
bin/control update-check --only local
python3 tools/local_extension.py run "$datei"
python3 tools/local_extension.py archive "$datei"
```

Der letzte Befehl zeigt die Vorschau. Nach Prüfung der Aufrufer archiviert `python3 tools/local_extension.py archive "$datei" --confirm-sha "$sha"` diese Dateiversion. Im ausgegebenen Archivordner liegen die Datei, `BELEG.json` mit freigegebenem SHA-256, gemessenem Archiv-SHA und Laufnachweis sowie `SHA256SUMS`. Dort prüft `sha256sum -c SHA256SUMS` die archivierten Bytes.

Für dauerhafte Dateien verwende `# bereinigung: behalten`. In YAML stehen beide Kommentarzeilen direkt unter `---`, in ausführbaren Skripten unter der Shebang. Lokale Playbooks liegen unter `code/playbooks/` und laufen mit `python3 tools/local_extension.py run playbooks/beispiel.yml --limit ZIELGRUPPE`. Jede Änderung zuerst in der privaten Pflegequelle prüfen, mit ihrer neuen SHA freigeben und das Paket erneut installieren. Eine unveränderte archivierte Revision bleibt archiviert.

`bin/control update-check` meldet lokale Erweiterungen in einem eigenen Abschnitt. `--json` enthält dafür `local_extensions`. Der bestehende Cron-Aufruf mit `--auto` prüft die lokalen SHA-256 vor dem Git-Abruf. Fehlende, zusätzliche oder veränderte Dateien blockieren den Wechsel. Ein Controller ohne eingerichtete Erweiterungen arbeitet wie bisher. Cron führt lokale Aufgaben und Archivierungen niemals selbst aus.

## Vorhandenes Standortpaket ergänzen

Die gemeinsamen Playbooks und Rollen unter `/root/ansible` beziehen ihre Updates aus Git. Für eine standortspezifische Aufgabe ein eigenes Playbook mit eindeutigem Namen schreiben. Es darf die regulären Basisrollen aufrufen. Ein lokales Zusatzpaket trägt dieselbe Standortkennung wie das vorhandene Standortpaket und einen eigenen Namen. Beide können getrennt gepflegt werden.

Im privaten Arbeitsverzeichnis das vorhandene Standortpaket als ersten Parameter angeben. Der zweite Parameter ist ein neuer Ordner. Beispiel für Debian:

```bash
werkzeug=/root/ansible/tools/local_extension.py
python3 "$werkzeug" new-supplement ./standort ./zusatz dienstpruefung
mkdir -p ./zusatz/code/playbooks
cp ./local_dienst_pruefen.yml ./zusatz/code/playbooks/
datei=playbooks/local_dienst_pruefen.yml
sha=$(sha256sum "./zusatz/code/$datei" | cut -d ' ' -f 1)
python3 "$werkzeug" approve ./zusatz "$datei" "$sha"
```

Das oben beschriebene Kommentarformat gilt auch für den Zusatz. Das Standortpaket muss auf dem Ziel bereits registriert sein. Den Ordner `zusatz` auf diesen Controller kopieren. Dort als root registrieren und überprüfen:

```bash
cd /root/ansible
python3 tools/local_extension.py install /root/eingang/zusatz
bin/control update-check --only local
```

Der Checker meldet den Zusatznamen und prüft die Dateien auch beim Cronlauf. Fehlt eine lokale Datei in einer späteren Standortlieferung, bleibt die registrierte Revision erhalten. Nur eine bewusste Lieferung desselben lokalen Pakets kann dessen Datei aktualisieren. Ein fremder Paketpfad oder eine gleichnamige Controllerrolle blockiert die Übernahme. Den fachlichen Lauf separat und mit konkreter Zielauswahl starten, etwa mit `python3 tools/local_extension.py run playbooks/local_dienst_pruefen.yml --limit ZIELHOST`.

## Lokales Register migrieren

Bei `MIGRATION_REQUIRED` zuerst die bestehende Freigabe prüfen. Im Controller-Verzeichnis:

```sh
python3 tools/migrate_local_extensions.py --check
python3 tools/migrate_local_extensions.py --apply
bin/control update-check --only local
```

Der zweite Befehl meldet den Pfad der privaten Schema-1-Sicherung (Modus `0600`). Die Migration ändert ausschließlich `register.json`. Skripte, YAML-Dateien und Laufbelege behalten ihre Bytes und Prüfsummen. Auch `archiv/<id>/datei`, `BELEG.json` und `SHA256SUMS` behalten ihre Namen, damit alte Belege weiter prüfbar sind.

Deutsche Dateiköpfe bleiben gültig. Auf Englisch stehen direkt unter dem Shebang oder YAML-Dokumentanfang `# manually-integrated: yes` und `# cleanup: keep` oder `# cleanup: archive-after-success`. Vor dem Controller-Rollback auf einen älteren Prüfer zuerst das Register mit `python3 tools/migrate_local_extensions.py --rollback "$BACKUP"` zurücksetzen. Für `BACKUP` den vom Migrationsbefehl ausgegebenen Sicherungspfad einsetzen. Spätere Registeränderungen sperren diese Rücknahme.

Verwende für die Erstmigration mit einem älteren Checker den signierten Bootstrap und die oben beschriebene Registermigration.

## Lokales Zusatzregister im Controllerzustand

Neben dem bisherigen Nachbarordner `<controller>-local` unterstützt der Prüfer
auch `<controller>/.local/extensions`. Das vorhandene Register, der private Code,
Laufbelege und Archive bleiben dabei zusammen; die Standortkennung bleibt in
`.local/local-extension-id`. Das neue Layout wird nur verwendet, wenn sein Ordner
bereits vorhanden ist. Neue Installationen und bestehende Nachbarordner bleiben
beim bisherigen Verhalten. Zwei gleichzeitige Ablagen werden als Konflikt gemeldet.

Für eine bewusste Umstellung zuerst das Register und die Kennung privat sichern,
den Schemawechsel mit `tools/migrate_local_extensions.py` prüfen und übernehmen.
Während kein Update- oder Registerschreibprozess läuft, den vollständigen Ordner
in `.local/extensions` verschieben. Danach `bin/control update-check --only local`
prüfen. Für einen Rückwechsel auf einen älteren Prüfer den Ordner vorher an die
bisherige Nachbarposition zurückschieben und gegebenenfalls das Schema-1-Backup
mit dem noch aktuellen Migrator wiederherstellen. Die Dateiinhalte und freigegebenen
SHA-Werte ändern sich durch den Pfadwechsel nicht. Schema-Migration und deren
Rücknahme funktionieren mit beiden Ablagen.

Ein Ziel ohne deklarierte Unterstützung der internen Ablage wird bei Update und Rollback blockiert. Das gilt auch für automatische Stable-Updates; zuerst die komplette Ablage an den Nachbarpfad zurücklegen.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "update-check",
  "title": "Versionen, Settings und Initialkonfiguration",
  "documented": true,
  "fields": [
    {
      "id": "check",
      "label": "check",
      "description": "Erweiterte lokale Konfigurations-/GET-API-Pruefung, keine Schreib-API.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--check"
      }
    },
    {
      "id": "offline",
      "label": "offline",
      "description": "Mit --check keine Netzwerkaufrufe.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--offline"
      }
    },
    {
      "id": "configure",
      "label": "configure",
      "description": "Interaktive Einrichtung mit Vorschau/YES; Terminal erforderlich, nicht mit --json.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--configure"
      }
    },
    {
      "id": "sort_settings",
      "label": "sort-settings",
      "description": "Nur Settings ordnen mit Vorschau/YES; Terminal erforderlich.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--sort-settings"
      }
    },
    {
      "id": "details",
      "label": "details",
      "description": "Auch passende/optionale Feldbefunde anzeigen.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--details"
      }
    },
    {
      "id": "json",
      "label": "json",
      "description": "Strukturierter Nur-Lese-Bericht ohne Credentialwerte.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--json"
      }
    },
    {
      "id": "only",
      "label": "only",
      "description": "Eine Komponente, settings, registry oder eine installierte Erweiterung prüfen.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--only"
      }
    },
    {
      "id": "field",
      "label": "field",
      "description": "Mit --configure gezielt bekannten Schluessel abfragen; im Terminal wiederholbar.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--field"
      }
    },
    {
      "id": "find_usage",
      "label": "find-usage",
      "description": "Statische Fundstellen einer Variable, keine automatische Loeschung.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--find-usage"
      }
    },
    {
      "id": "timeout",
      "label": "timeout",
      "description": "API-Timeout 1 bis 30 Sekunden, Standard 8.",
      "type": "integer",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--timeout"
      }
    },
    {
      "id": "color",
      "label": "Farbausgabe",
      "description": "auto: nur Terminal; always: erzwingen; never: ausschalten. JSON immer farbfrei.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--color"
      }
    },
    {
      "id": "cleanup",
      "label": "cleanup",
      "description": "Freigegebene Altdateien nach Projekt-/Cron-/Systemd-Pruefung, Vorschau und YES archivieren; keine aktiven Dateien loeschen.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--cleanup"
      }
    },
    {
      "id": "no-prompt",
      "label": "no-prompt",
      "description": "Keine optionale Bereinigungsfrage im normalen Terminalprueflauf.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--no-prompt"
      }
    },
    {
      "id": "remote",
      "label": "remote",
      "description": "Signierte Releases im Stable-Kanal anzeigen; mit --staging im Staging-Kanal.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--remote"
      }
    },
    {
      "id": "staging",
      "label": "staging",
      "description": "Den Staging-Kanal für diesen manuellen Aufruf wählen. Ohne --apply nur Vorschau.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--staging"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/update-check.json",
    "bin/control.d/update-check.sh",
    "update_check/check.py",
    "update_check/configure.py",
    "update_check/probes.py",
    "update_check/cleanup.py",
    "update_check/rollout.py",
    "tools/github_https.py",
    "tools/install_controller.py",
    "tools/migrate_local_extensions.py",
    "tools/local_extension.py",
    "update_check/local_extensions.py",
    "tools/release_trust.py",
    "update_check/login_update.py",
    "update_check/check.sh"
  ],
  "source_hashes": {
    "bin/control.d/update-check.json": "da31bf9cf6af0ec89f21635369cdb0f10057790a13c15fc9cdfc174699a59eb6",
    "bin/control.d/update-check.sh": "7cc1fc9287cff92e352ad038519366d7dfd04d4efe99d1c70d980de0c62ac807",
    "update_check/check.py": "01ef03f400997df7ea87465fe926bcbbdd4213f78bcdcb0f023c445f5bce4780",
    "update_check/configure.py": "46d01bf2675351b16b944db989178679ecf1cdac6ac83890570f69c6c6d4c7d9",
    "update_check/probes.py": "685b6f537921bc7b6e309a92805ce7f1ec1851652cfb8d8aa2fea22d9e043d2e",
    "update_check/cleanup.py": "fde920c1ff03c45d4c98ca1a79489fb6a7d53e7a0bddc7a155c8402c36ce6cdd",
    "update_check/rollout.py": "0dca338a1921a45c6d720912a260a5a0ea771d1427fa6338c95fcf80206ef055",
    "tools/github_https.py": "d94b51309f1c85e4e6fc6f1b2b28da77b5672ad8e50e084601458ea52ad9a085",
    "tools/install_controller.py": "ac916b291d7c6ce2764146fe3f6c7bd07568c95993fdd24a8b12f85497b7780a",
    "tools/migrate_local_extensions.py": "9ccc68c09fc510a38db990499c64b0ba452b8e619b6279614748984e469b3bec",
    "tools/local_extension.py": "c3805742c1e33243937942412826894c86b5fb6cf68b26a93a85cf41fa36480f",
    "update_check/local_extensions.py": "3a6cf6eb29c53553a6687677c75685131708b7eed9bb7f81e1d21deb1fadc9c8",
    "tools/release_trust.py": "f04ea330b82bedbf44e1f8af2d124f7c665679e3fdbed1438088514bce580ecd",
    "update_check/login_update.py": "4f45d4eb138ef481e424ad80201cfdc5845081d7f5b81ec013e507ab859990c9",
    "update_check/check.sh": "a46a8ad58accaab9b74e5cd4bc24884d77cc37649258669d8ef782e79cb82d83"
  },
  "i18n": {
    "de": {
      "title": "Versionen, Settings und Initialkonfiguration",
      "description": "Controllerprüfung für Profile, Datei-SHA und optionale Bereinigung. `--remote` zeigt signierte stabile Releases an, `--apply` übernimmt sie. Beim interaktiven Login erscheinen verfügbare Updates kurz in Rot mit beiden Befehlen. `--auto` steht für einen separat eingerichteten Cronjob zur Verfügung. In `versions.txt` stehen Modulversion, HTTPS-Quelle und gegebenenfalls eine externe Token-Datei mit Modus 0600.\n\n## Zwischen den Release-Kanälen Stable und Staging wechseln\n\n| Kanal | Vorschau | Übernehmen |\n| --- | --- | --- |\n| Stable (`vX.Y.Z`) | `bin/control update-check --remote` | `bin/control update-check --apply` |\n| Staging (`staging/vX.Y.Z-test.N`) | `bin/control update-check --staging` | `bin/control update-check --apply --staging` |\n\nDie Auswahl gilt für diesen Aufruf und alle installierten Controller-Module. Der Checker prüft jeden gewählten Tag gegen die unabhängig bereitgestellte Vertrauensrichtlinie für Modul und Kanal und lädt dann den exakten Commit. `--auto` verwendet ausschließlich Stable. Ein Testcontroller kann dadurch beim nächsten geplanten Update zu Stable zurückkehren, wenn Release und lokale Prüfungen den Wechsel zulassen. Soll der Controller auf Staging bleiben, pausiere geplante Updates. Bei fester Release-Auswahl mit `--tag` oder `--version` prüft der Debian-Launcher `install-debian.sh` zusätzlich, ob der Commit des Tags vom gewählten Branch aus erreichbar ist. Die Optionen sind in `INSTALL.de.md` im Quellrepository unter „Optionen“ beschrieben.\n\nDie Ansible-CLI meldet ihre Version mit `ansible --version`. Mit `module-versions` siehst du die installierte Version jedes Moduls. Ist Ansible TUI für das aktuelle Konto installiert, wird auch ihre Version angezeigt. In einer neuen Controller-Shell steht der Alias bereit. Direkt geht es mit `bin/control module-versions`. In der lokalen `versions.txt` steht zum Beispiel `s1.2.3` für Staging und `1.2.3` für Stable. Beide leiten sich aus derselben numerischen Basis in `VERSION.txt` ab. Die Vorschau zeigt die Zielversionen. Erst das Übernehmen ändert die installierten Versionen.\n\nBeim Wechsel zu oder von Staging können verwaltete Dateien, die nur zum bisherigen Release gehören, gesichert und entfernt werden. Eigene Änderungen an solchen Dateien blockieren den Wechsel. Über `--rollback SICHERUNGSKENNUNG` lässt sich der gesicherte Stand wiederherstellen.\n\n### Einen älteren Controller testen\n\nBei einem älteren Prüfprogramm zuerst die Vertrauensdateien unabhängig bereitstellen und den [signierten Installer für Bestandscontroller](../configurations/signed-releases.md#deutsch) verwenden.\n\n## Lokale SHA-Prüfung\n\n### SSS aus einem älteren Controller übernehmen\n\nVor dem ersten Wechsel die eigene `versions.txt` sichern. Wer SSS bereits\nnutzt, ergänzt den unten gezeigten Eintrag. Veränderte Dateien aus dem alten\nSSS-Verzeichnis werden als Konflikt gemeldet. Eigene Konfiguration zuerst nach\nder [SSS-Anleitung](https://github.com/v4z00/Ansible-SSS/blob/main/README.de.md)\nprivat übernehmen. Den SHA-Konflikt vor dem Update einzeln prüfen.\n\nStelle die öffentlichen Schlüssel und den Bootstrap nach der [Anleitung für signierte Releases](../configurations/signed-releases.md#deutsch) bereit. Nimm das SSS-Repository in die lokale Vertrauensrichtlinie auf. Verwende das vorhandene Controllerprofil und die unten gezeigte SSS-Registrierung. Starte den bereitgestellten Bootstrap mit `--update`, prüfe den Dateiplan und übernimm ihn mit `--update --apply PLAN_SHA256`. Der Bootstrap prüft jedes Modul vor dem Download seiner Dateien.\n\nWenn ein lokales Schema-1-Register den Übergang blockiert, beziehe das Registerwerkzeug aus demselben verifizierten Release über deinen Bereitstellungsweg. Prüfe zuerst die Vorschau mit `--check`, übernimm danach die Registermigration und notiere den privaten Sicherungspfad. Starte die Codevorschau erneut, bevor du den Controller aktualisierst.\n\nFür die Rückkehr zum älteren Checker zuerst die Registersicherung einspielen, falls das Register migriert wurde. Verwende danach `bin/control update-check --rollback SICHERUNGSKENNUNG` mit der ausgegebenen Controller-Sicherung. Der Code-Rollback stellt auch die vorherige Quittung und `versions.txt` wieder her.\n\n### Git-Add-ons\n\nEin Controller kann ein Standortprofil und mehrere Git-Add-ons verwenden. Die\nvier Felder jeder Zeile bleiben erhalten. Ein eigener Kommentar registriert\ndas jeweilige Add-on. Beispiel für die lokale `versions.txt`:\n\n```text\n# addon=SSS\nSSS|0.0.0|https://github.com/v4z00/Ansible-SSS.git|\n```\n\nBei der ersten Registrierung dient `0.0.0` als Startwert. Die Vorschau zeigt\ndie angebotene Version. Die Übernahme schreibt die installierte Version in\ndie Datei. Andere Modulzeilen ohne Registrierung bleiben passive Einträge.\nEin privates Git-Add-on verwendet das vierte Feld für den Pfad seiner\nToken-Datei. Für die Vorschau müssen alle registrierten Module ein Release\nanbieten, das sich im gewählten Kanal verifizieren lässt.\n\nMit `bin/control update-check --remote` zuerst den Plan prüfen, danach\n`bin/control update-check --apply` ausführen. Passt die gespeicherte Vorschau nicht mehr,\ninstalliert `--apply` nichts und nennt die geänderten Teile: Updateplan, Release-Metadaten,\nGeneration der Vertrauensrichtlinie oder unbekannt. Dann die Vorschau mit `--remote` im selben\nKanal erneut prüfen und erst danach `--apply` ausführen. Für Staging beide Befehle mit\n`--staging` aufrufen. Für die Rücknahme\ndie ausgegebene Sicherungskennung mit `bin/control update-check --rollback KENNUNG`\nangeben. Zu einem bereits installierten Add-on müssen Eintrag und Registrierung\nvorhanden bleiben. Der Checker bricht bei fehlenden Modulquellen, geänderten\nverwalteten Add-on-Dateien oder belegten Zielpfaden vor dem Austausch ab.\n\n`--only local` zeigt den getrennten Dateibericht. Der Cronlauf mit `--auto` meldet den Status vor dem Git-Abruf. Unbekannte, fehlende oder geänderte lokale Dateien sowie beschädigte Archive blockieren die Übernahme. Der Bericht nennt bei einzeln gelieferten Zusätzen den Paketnamen. Ein Namenskonflikt mit einem Basisplaybook oder einer Basisrolle wird als `BASIS_KONFLIKT` gemeldet.\n\n## Lokales Erweiterungspaket anlegen\n\n| Pfad | Zweck |\n|---|---|\n| `bin/control` | Einstieg für Betrieb und Update-Check |\n| `playbooks/`, `roles/` | Gemeinsame, über Git aktualisierte Abläufe |\n| `tools/local_extension.py` | Lokale Dateien freigeben, installieren, ausführen und archivieren |\n| `/root/ansible-local/code/` | Separat installierte Rollen, Playbooks, Skripte und lokale Variablendateien |\n| `/root/ansible-local/register.json` | Freigegebene Pfade und SHA-256 |\n| `/root/ansible-local/runs/`, `archiv/` | Lokale Ausführungs- und Archivbelege |\n\nNach der [Basisinstallation](../configurations/installation-allgm.md) kann ein eigenes Erweiterungspaket hinzukommen. Lege es außerhalb eines Git-Checkouts an. Für ein erstes Beispiel auf einem Debian-Controller als root:\n\n```bash\nmkdir -p /root/mein-paket/code/scripts\ncat > /root/mein-paket/code/scripts/beispiel.sh <<'SH'\n#!/bin/bash\n# manuell-integriert: ja\n# bereinigung: nach-erfolg-archivieren\necho 'Lokale Beispielaufgabe abgeschlossen.'\nSH\ncd /root/ansible\ndatei=scripts/beispiel.sh\nsha=$(sha256sum \"/root/mein-paket/code/$datei\" | cut -d ' ' -f 1)\npython3 tools/local_extension.py approve /root/mein-paket \"$datei\" \"$sha\"\npython3 tools/local_extension.py install /root/mein-paket\nbin/control update-check --only local\npython3 tools/local_extension.py run \"$datei\"\npython3 tools/local_extension.py archive \"$datei\"\n```\n\nDer letzte Befehl zeigt die Vorschau. Nach Prüfung der Aufrufer archiviert `python3 tools/local_extension.py archive \"$datei\" --confirm-sha \"$sha\"` diese Dateiversion. Im ausgegebenen Archivordner liegen die Datei, `BELEG.json` mit freigegebenem SHA-256, gemessenem Archiv-SHA und Laufnachweis sowie `SHA256SUMS`. Dort prüft `sha256sum -c SHA256SUMS` die archivierten Bytes.\n\nFür dauerhafte Dateien verwende `# bereinigung: behalten`. In YAML stehen beide Kommentarzeilen direkt unter `---`, in ausführbaren Skripten unter der Shebang. Lokale Playbooks liegen unter `code/playbooks/` und laufen mit `python3 tools/local_extension.py run playbooks/beispiel.yml --limit ZIELGRUPPE`. Jede Änderung zuerst in der privaten Pflegequelle prüfen, mit ihrer neuen SHA freigeben und das Paket erneut installieren. Eine unveränderte archivierte Revision bleibt archiviert.\n\n`bin/control update-check` meldet lokale Erweiterungen in einem eigenen Abschnitt. `--json` enthält dafür `local_extensions`. Der bestehende Cron-Aufruf mit `--auto` prüft die lokalen SHA-256 vor dem Git-Abruf. Fehlende, zusätzliche oder veränderte Dateien blockieren den Wechsel. Ein Controller ohne eingerichtete Erweiterungen arbeitet wie bisher. Cron führt lokale Aufgaben und Archivierungen niemals selbst aus.\n\n## Vorhandenes Standortpaket ergänzen\n\nDie gemeinsamen Playbooks und Rollen unter `/root/ansible` beziehen ihre Updates aus Git. Für eine standortspezifische Aufgabe ein eigenes Playbook mit eindeutigem Namen schreiben. Es darf die regulären Basisrollen aufrufen. Ein lokales Zusatzpaket trägt dieselbe Standortkennung wie das vorhandene Standortpaket und einen eigenen Namen. Beide können getrennt gepflegt werden.\n\nIm privaten Arbeitsverzeichnis das vorhandene Standortpaket als ersten Parameter angeben. Der zweite Parameter ist ein neuer Ordner. Beispiel für Debian:\n\n```bash\nwerkzeug=/root/ansible/tools/local_extension.py\npython3 \"$werkzeug\" new-supplement ./standort ./zusatz dienstpruefung\nmkdir -p ./zusatz/code/playbooks\ncp ./local_dienst_pruefen.yml ./zusatz/code/playbooks/\ndatei=playbooks/local_dienst_pruefen.yml\nsha=$(sha256sum \"./zusatz/code/$datei\" | cut -d ' ' -f 1)\npython3 \"$werkzeug\" approve ./zusatz \"$datei\" \"$sha\"\n```\n\nDas oben beschriebene Kommentarformat gilt auch für den Zusatz. Das Standortpaket muss auf dem Ziel bereits registriert sein. Den Ordner `zusatz` auf diesen Controller kopieren. Dort als root registrieren und überprüfen:\n\n```bash\ncd /root/ansible\npython3 tools/local_extension.py install /root/eingang/zusatz\nbin/control update-check --only local\n```\n\nDer Checker meldet den Zusatznamen und prüft die Dateien auch beim Cronlauf. Fehlt eine lokale Datei in einer späteren Standortlieferung, bleibt die registrierte Revision erhalten. Nur eine bewusste Lieferung desselben lokalen Pakets kann dessen Datei aktualisieren. Ein fremder Paketpfad oder eine gleichnamige Controllerrolle blockiert die Übernahme. Den fachlichen Lauf separat und mit konkreter Zielauswahl starten, etwa mit `python3 tools/local_extension.py run playbooks/local_dienst_pruefen.yml --limit ZIELHOST`.\n\n## Lokales Register migrieren\n\nBei `MIGRATION_REQUIRED` zuerst die bestehende Freigabe prüfen. Im Controller-Verzeichnis:\n\n```sh\npython3 tools/migrate_local_extensions.py --check\npython3 tools/migrate_local_extensions.py --apply\nbin/control update-check --only local\n```\n\nDer zweite Befehl meldet den Pfad der privaten Schema-1-Sicherung (Modus `0600`). Die Migration ändert ausschließlich `register.json`. Skripte, YAML-Dateien und Laufbelege behalten ihre Bytes und Prüfsummen. Auch `archiv/<id>/datei`, `BELEG.json` und `SHA256SUMS` behalten ihre Namen, damit alte Belege weiter prüfbar sind.\n\nDeutsche Dateiköpfe bleiben gültig. Auf Englisch stehen direkt unter dem Shebang oder YAML-Dokumentanfang `# manually-integrated: yes` und `# cleanup: keep` oder `# cleanup: archive-after-success`. Vor dem Controller-Rollback auf einen älteren Prüfer zuerst das Register mit `python3 tools/migrate_local_extensions.py --rollback \"$BACKUP\"` zurücksetzen. Für `BACKUP` den vom Migrationsbefehl ausgegebenen Sicherungspfad einsetzen. Spätere Registeränderungen sperren diese Rücknahme.\n\nVerwende für die Erstmigration mit einem älteren Checker den signierten Bootstrap und die oben beschriebene Registermigration.\n\n## Lokales Zusatzregister im Controllerzustand\n\nNeben dem bisherigen Nachbarordner `<controller>-local` unterstützt der Prüfer\nauch `<controller>/.local/extensions`. Das vorhandene Register, der private Code,\nLaufbelege und Archive bleiben dabei zusammen; die Standortkennung bleibt in\n`.local/local-extension-id`. Das neue Layout wird nur verwendet, wenn sein Ordner\nbereits vorhanden ist. Neue Installationen und bestehende Nachbarordner bleiben\nbeim bisherigen Verhalten. Zwei gleichzeitige Ablagen werden als Konflikt gemeldet.\n\nFür eine bewusste Umstellung zuerst das Register und die Kennung privat sichern,\nden Schemawechsel mit `tools/migrate_local_extensions.py` prüfen und übernehmen.\nWährend kein Update- oder Registerschreibprozess läuft, den vollständigen Ordner\nin `.local/extensions` verschieben. Danach `bin/control update-check --only local`\nprüfen. Für einen Rückwechsel auf einen älteren Prüfer den Ordner vorher an die\nbisherige Nachbarposition zurückschieben und gegebenenfalls das Schema-1-Backup\nmit dem noch aktuellen Migrator wiederherstellen. Die Dateiinhalte und freigegebenen\nSHA-Werte ändern sich durch den Pfadwechsel nicht. Schema-Migration und deren\nRücknahme funktionieren mit beiden Ablagen.\n\nEin Ziel ohne deklarierte Unterstützung der internen Ablage wird bei Update und Rollback blockiert. Das gilt auch für automatische Stable-Updates; zuerst die komplette Ablage an den Nachbarpfad zurücklegen.",
      "fields": {
        "check": {
          "label": "check",
          "description": "Erweiterte lokale Konfigurations-/GET-API-Pruefung, keine Schreib-API."
        },
        "offline": {
          "label": "offline",
          "description": "Mit --check keine Netzwerkaufrufe."
        },
        "configure": {
          "label": "configure",
          "description": "Interaktive Einrichtung mit Vorschau/YES; Terminal erforderlich, nicht mit --json."
        },
        "sort_settings": {
          "label": "sort-settings",
          "description": "Nur Settings ordnen mit Vorschau/YES; Terminal erforderlich."
        },
        "details": {
          "label": "details",
          "description": "Auch passende/optionale Feldbefunde anzeigen."
        },
        "json": {
          "label": "json",
          "description": "Strukturierter Nur-Lese-Bericht ohne Credentialwerte."
        },
        "only": {
          "label": "only",
          "description": "Eine Komponente, settings, registry oder eine installierte Erweiterung prüfen."
        },
        "field": {
          "label": "field",
          "description": "Mit --configure gezielt bekannten Schluessel abfragen; im Terminal wiederholbar."
        },
        "find_usage": {
          "label": "find-usage",
          "description": "Statische Fundstellen einer Variable, keine automatische Loeschung."
        },
        "timeout": {
          "label": "timeout",
          "description": "API-Timeout 1 bis 30 Sekunden, Standard 8."
        },
        "color": {
          "label": "Farbausgabe",
          "description": "auto: nur Terminal; always: erzwingen; never: ausschalten. JSON immer farbfrei."
        },
        "cleanup": {
          "label": "cleanup",
          "description": "Freigegebene Altdateien nach Projekt-/Cron-/Systemd-Pruefung, Vorschau und YES archivieren; keine aktiven Dateien loeschen."
        },
        "no-prompt": {
          "label": "no-prompt",
          "description": "Keine optionale Bereinigungsfrage im normalen Terminalprueflauf."
        },
        "remote": {
          "label": "remote",
          "description": "Signierte Releases im Stable-Kanal anzeigen; mit --staging im Staging-Kanal."
        },
        "staging": {
          "label": "staging",
          "description": "Den Staging-Kanal für diesen manuellen Aufruf wählen. Ohne --apply nur Vorschau."
        }
      }
    },
    "en": {
      "title": "Check versions and settings or configure a new controller",
      "description": "Check controller profiles, file hashes and optional cleanup. `--remote` previews signed stable releases, and `--apply` installs them. Available updates appear in red at interactive login with both commands. `--auto` is available for an explicitly configured cron job. `versions.txt` stores each module version, HTTPS origin and optional external token file with mode 0600.\n\n## Switch between the Stable and Staging release channels\n\n| Channel | Preview | Apply |\n| --- | --- | --- |\n| Stable (`vX.Y.Z`) | `bin/control update-check --remote` | `bin/control update-check --apply` |\n| Staging (`staging/vX.Y.Z-test.N`) | `bin/control update-check --staging` | `bin/control update-check --apply --staging` |\n\nThe selection applies to this invocation and all installed controller modules. The checker verifies each selected tag against the independently provisioned policy for that module and channel, then fetches the exact commit. `--auto` uses Stable only, so the next scheduled update can return a test controller to Stable if the release and local checks pass. Pause scheduled updates if the controller should stay on Staging. When a release is explicitly pinned with `--tag` or `--version`, the Debian launcher `install-debian.sh` separately checks that the tag's commit is reachable from the selected branch. The source repository's `INSTALL.md`, under “One command”, documents these options.\n\n`ansible --version` shows the Ansible CLI version. `module-versions`, or directly `bin/control module-versions`, lists installed module versions and the current user’s installed TUI. The alias is available in a new controller shell. Local `versions.txt` uses `s1.2.3` for Staging and `1.2.3` for Stable, both derived from the numeric `VERSION.txt`. Preview shows target versions. Apply changes installed versions.\n\nA switch to or from Staging can back up and remove managed files exclusive to the previous release. Local edits to those files block the change. Restore the saved state with `--rollback BACKUP_ID`.\n\n### Test an older controller\n\nFor an older checker, provision the independent trust files and use the [signed installer for an existing controller](../configurations/signed-releases.md#install-and-preview).\n\n## Check local SHA-256 hashes\n\n### Migrate SSS from an older controller\n\nBack up the local `versions.txt` before switching. If SSS is in use, add the registration below. Modifications in the old SSS directory are reported as conflicts. Migrate personal settings privately as described in the [SSS guide](https://github.com/v4z00/Ansible-SSS/blob/main/README.md) and review each hash conflict before updating.\n\nProvision the public keys and bootstrap following the [signed-release instructions](../configurations/signed-releases.md). Include the SSS repository in the local trust policy. Use the existing controller profile and the SSS registration below. Run the trusted bootstrap with `--update`, review the file plan and pass its hash to `--update --apply PLAN_SHA256`. The bootstrap verifies each module before downloading its files.\n\nIf a schema-1 local register blocks the migration, obtain the register migrator from the same verified release through your provisioning channel. First run its preview with `--check`, then apply and record the private register backup. Run a fresh code preview before applying the controller update.\n\nFor rollback to the older checker, restore the register backup first if it was migrated. Then run `bin/control update-check --rollback BACKUP_ID` with the printed controller backup ID. Code rollback also restores the previous receipt and `versions.txt`.\n\n### Git add-ons\n\nA controller can have one site profile and multiple Git add-ons. Keep all four fields in each module row. A separate comment registers each add-on. Example for the local `versions.txt`:\n\n```text\n# addon=SSS\nSSS|0.0.0|https://github.com/v4z00/Ansible-SSS.git|\n```\n\nUse `0.0.0` for initial registration. Preview shows the offered version, and apply records the installed version. Rows without registration remain passive. For a private add-on the fourth field holds the token-file path. All registered modules must offer a release that verifies in the selected channel.\n\nPreview the plan with `bin/control update-check --remote` before `bin/control update-check --apply`. If the stored preview no longer matches, apply installs nothing and names the changed parts: update plan, release metadata, trust policy generation or unknown. Review the preview again with `--remote` on the same channel, then run `--apply`. For staging, add `--staging` to both commands. To revert, pass the printed backup ID to `bin/control update-check --rollback BACKUP_ID`. Keep both row and registration for installed add-ons. Missing sources, changed managed add-on files or occupied destinations stop the checker before replacement.\n\n`--only local` shows the separate file report. Cron reports this status before fetching from Git with `--auto`. Unknown, missing or modified local files and damaged archives block apply. Supplements are reported by package name. Conflicts with a base playbook or role are reported as `BASIS_KONFLIKT`.\n\n## Create a local extension package\n\n| Path | Purpose |\n|---|---|\n| `bin/control` | Controller commands and update checks |\n| `playbooks/`, `roles/` | Shared workflows managed through Git |\n| `tools/local_extension.py` | Approve, install, run and archive local files |\n| `/root/ansible-local/code/` | Separately installed roles, playbooks, scripts and local variables |\n| `/root/ansible-local/register.json` | Approved paths and SHA-256 values |\n| `/root/ansible-local/runs/`, `archiv/` | Local run and archive receipts |\n\nAfter [installing the base](../configurations/installation-allgm.md), create a local extension package outside any Git checkout. Example as root on a Debian controller:\n\n```bash\nmkdir -p /root/mein-paket/code/scripts\ncat > /root/mein-paket/code/scripts/beispiel.sh <<'SH'\n#!/bin/bash\n# manuell-integriert: ja\n# bereinigung: nach-erfolg-archivieren\necho 'Lokale Beispielaufgabe abgeschlossen.'\nSH\ncd /root/ansible\ndatei=scripts/beispiel.sh\nsha=$(sha256sum \"/root/mein-paket/code/$datei\" | cut -d ' ' -f 1)\npython3 tools/local_extension.py approve /root/mein-paket \"$datei\" \"$sha\"\npython3 tools/local_extension.py install /root/mein-paket\nbin/control update-check --only local\npython3 tools/local_extension.py run \"$datei\"\npython3 tools/local_extension.py archive \"$datei\"\n```\n\nThe last command previews the operation. Check callers, then archive this specific revision with `python3 tools/local_extension.py archive \"$datei\" --confirm-sha \"$sha\"`. The reported archive contains the file, `BELEG.json` with approved and measured hashes and the run receipt, and `SHA256SUMS`. Run `sha256sum -c SHA256SUMS` there to verify the archived bytes.\n\nFor permanent files, use `# bereinigung: behalten`. Place both marker comments directly under `---` in YAML or after the shebang in scripts. Put playbooks under `code/playbooks/` and run them with `python3 tools/local_extension.py run playbooks/beispiel.yml --limit TARGET_GROUP`. Verify each change in the private source, approve its new hash and reinstall the package. An unchanged archived revision stays archived.\n\n`bin/control update-check` reports extensions in a separate section. JSON reports use `local_extensions`. Cron with `--auto` verifies local SHA-256 before fetching from Git. Missing, extra or modified files block the switch. Controllers without local extensions continue to work as before. Cron does not run or archive local tasks.\n\n## Extend an existing site package\n\nShared playbooks and roles under `/root/ansible` receive updates from Git. Give site-specific playbooks unique names. They may call shared base roles. Give a supplement the same site ID as its parent package and a unique package name. Maintain them independently.\n\nIn the private workspace, pass the existing site package first, followed by a new directory. On Debian:\n\n```bash\nwerkzeug=/root/ansible/tools/local_extension.py\npython3 \"$werkzeug\" new-supplement ./standort ./zusatz dienstpruefung\nmkdir -p ./zusatz/code/playbooks\ncp ./local_dienst_pruefen.yml ./zusatz/code/playbooks/\ndatei=playbooks/local_dienst_pruefen.yml\nsha=$(sha256sum \"./zusatz/code/$datei\" | cut -d ' ' -f 1)\npython3 \"$werkzeug\" approve ./zusatz \"$datei\" \"$sha\"\n```\n\nUse the same marker comments for the supplement. The target must already have the site package registered. Copy the `zusatz` directory to the controller. Register and check it as root:\n\n```bash\ncd /root/ansible\npython3 tools/local_extension.py install /root/eingang/zusatz\nbin/control update-check --only local\n```\n\nThe checker reports the supplement by name and verifies its files during cron. A later site package that omits a registered file leaves that revision in place. Only a deliberate update from the same local package can replace it. Paths owned by another package or matching a controller role block installation. Run the operation separately with an explicit target, for example `python3 tools/local_extension.py run playbooks/local_dienst_pruefen.yml --limit TARGET_HOST`.\n\n## Migrate a local register\n\nIf the checker reports `MIGRATION_REQUIRED`, review the existing approvals. Run these commands from the controller directory:\n\n```sh\npython3 tools/migrate_local_extensions.py --check\npython3 tools/migrate_local_extensions.py --apply\nbin/control update-check --only local\n```\n\nThe second command prints the path to the private schema-1 backup (mode `0600`). Migration changes only `register.json`. Scripts, playbooks and run receipts keep their original bytes and checksums. The archive names `archiv/<id>/datei`, `BELEG.json` and `SHA256SUMS` are stable so older receipts remain verifiable.\n\nGerman headers remain valid. For English headers, put `# manually-integrated: yes` and either `# cleanup: keep` or `# cleanup: archive-after-success` directly after the shebang or YAML document start. Before rolling the controller back to an older checker, restore the register with `python3 tools/migrate_local_extensions.py --rollback \"$BACKUP\"`. Set `BACKUP` to the path printed during migration. The restore refuses to overwrite later register edits.\n\nFor a first migration from an older checker, use the signed bootstrap and register migration instructions above.\n\n## Keep the local extension register in controller state\n\nThe checker supports both the existing sibling `<controller>-local` and\n`<controller>/.local/extensions`. Keep the register, private code, run receipts and\narchives together; the site pin remains `.local/local-extension-id`. The internal\nlayout is selected only when its folder already exists. Existing installations\nand new installations retain the sibling default. Two simultaneous locations\nfail explicitly instead of choosing one silently.\n\nFor a deliberate move, back up the register and site pin privately, then check\nand apply any schema migration with `tools/migrate_local_extensions.py`. With no\nconcurrent update/register writer, move the complete folder into `.local/extensions`\nand run `bin/control update-check --only local`. Before rolling back to an older\nchecker, move it back to its sibling position and restore the schema-1 backup with\nthe current migrator if required. Moving does not change private code or approved\nhashes. Schema migration and rollback work in either location.\n\nAn update or rollback target without declared internal-layout support is blocked, including automatic Stable updates. Move the complete register to the sibling location before switching.",
      "fields": {
        "check": {
          "label": "Check mode",
          "description": "Run the extended local configuration and read-only GET API checks."
        },
        "offline": {
          "label": "Offline",
          "description": "With --check, skip network calls."
        },
        "configure": {
          "label": "configure",
          "description": "Configure interactively with a preview and YES confirmation. Requires a terminal and cannot be combined with --json."
        },
        "sort_settings": {
          "label": "sort-settings",
          "description": "Reorder settings only. Requires a terminal, a preview and YES confirmation."
        },
        "details": {
          "label": "details",
          "description": "Also show matching and optional field results."
        },
        "json": {
          "label": "JSON output",
          "description": "Produce a structured read-only report without credential values."
        },
        "only": {
          "label": "Component",
          "description": "Check one component, settings, the registry or an installed extension."
        },
        "field": {
          "label": "field",
          "description": "With --configure, prompt for a specific known key. Repeat this option for multiple keys."
        },
        "find_usage": {
          "label": "find-usage",
          "description": "List static references to a variable for review. No files are removed."
        },
        "timeout": {
          "label": "Timeout",
          "description": "API timeout in seconds, from 1 to 30. Defaults to 8."
        },
        "color": {
          "label": "Color output",
          "description": "auto: terminal only. always: force color. never: disable color. JSON is always plain text."
        },
        "cleanup": {
          "label": "cleanup",
          "description": "Preview and archive approved obsolete files after checking project, cron and systemd references. Type YES to confirm. Active files are preserved."
        },
        "no-prompt": {
          "label": "Skip cleanup prompt",
          "description": "Skip the optional cleanup prompt during a regular terminal check."
        },
        "remote": {
          "label": "Preview remote changes",
          "description": "Preview signed releases in the Stable channel, or in the Staging channel with --staging."
        },
        "staging": {
          "label": "Staging channel",
          "description": "Select the Staging channel for this manual invocation. Preview unless --apply is present."
        }
      }
    }
  }
}
```

</details>
