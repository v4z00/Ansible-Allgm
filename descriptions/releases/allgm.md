# Changelog

## 1.3.1 – 2026-12-25

- **DE:** Die Shell-Vervollständigung für `--limit` behält statische Hosts und
  Gruppen bei, wenn einzelne Inventarquellen fehlerhaft, dynamisch oder
  unsicher sind. Durchreichende Befehle mit Zielauswahl werden berücksichtigt.
  Keine Umstellung nötig.
- **EN:** `--limit` shell completion retains static hosts and groups when
  individual inventory sources are invalid, dynamic, or unsafe. Commands that
  forward target options are included. No migration is needed.

## 1.3.0 – 2026-12-24

- **DE (P3-my-help):** Überschriften, lokale Helfer und Footer der Übersicht
  nutzen dieselbe Sprachwahl wie `control`, auch bei `my-help --lang en`.
  Keine Umstellung nötig.
- **EN (P3 my-help):** The overview headings, local helpers, and footer use
  the same language selection as `control`, including `my-help --lang en`.
  No migration is needed.

- **DE (P3-Postfix):** Hilfe und Katalog für `postfix-queue-clear` beschreiben
  den erneuten Zustellversuch für alle wartenden Nachrichten. Der Befehl löscht
  keine Nachrichten; unzustellbare können verbleiben. Keine Umstellung nötig.
- **EN (P3 Postfix):** Help and catalog for `postfix-queue-clear` explain that
  it retries delivery of all queued messages. It does not delete messages;
  undeliverable messages may remain queued. No migration is needed.

- **DE (P3-IP-Auswertung):** `docker-ips` erkennt unquotierte, einfach und
  doppelt quotierte IPv4-Adressen und ignoriert ungültige Werte.
- **EN (P3 IP audit):** `docker-ips` recognizes unquoted, single-quoted and
  double-quoted IPv4 addresses and ignores invalid values.
- **DE (P3-Docker):** Macvlan-Definitionen werden mit dem IP-Filter geprüft.
  `docker-deploy`, `docker-push` und `docker-deploy-all` prüfen mit `--check`
  die Quelldateien auf dem Controller (Docker Compose erforderlich), ohne auf
  Containerstarts zu warten oder einen Deployment-Bericht zu lesen.
- **EN (P3 Docker):** Macvlan definitions use the IP filter. In check mode,
  all Docker deployment commands validate sources on the controller (Docker
  Compose required) without startup waits or deployment report reads.
- **DE (ALLGM-P5-02):** `first-run` erkennt signiert installierte Allgm-Basen
  anhand des kanonischen Profilnamens `allgm` und des gebundenen
  Release-Eintrags `Allgm`. Der Installer muss seine Belege nicht umschreiben.
- **EN (ALLGM-P5-02):** `first-run` recognizes verified Allgm installations
  by the canonical `allgm` profile and bound `Allgm` release record.

- **DE:** Vier Einzelaufrufe ab unabhängig authentifiziertem öffentlichem
  Bootstrap-Medium: APT-Plan prüfen, signiert installieren, einrichten und
  abnehmen. Die vorgelagerte Medien- und Testbereitstellung wird separat gezählt.
- **EN:** Four individual calls from independently authenticated public
  bootstrap media cover the APT plan, verified install, wizard and acceptance.
  Upstream media and test provisioning are counted separately.

- **DE:** Die Backup-Abnahme prüft den tatsächlichen Mount und verwendet
  private anonyme Testdateien (`O_TMPFILE`, etwa auf tmpfs). Archiv und
  Manifest hinterlassen auch beim Abbruch keinen Eintrag auf dem Mount.
- **EN:** Backup acceptance verifies the actual mount and uses private
  unnamed files (`O_TMPFILE`, e.g. tmpfs). The archive and manifest leave
  no mount entries even if the run is interrupted.

- **DE:** `first-run` unterstützt einen eigenen Agenten-SSH-Port und eine
  geprüfte SSH-Konfiguration. Der Checkmk-Nachweis erkennt genau den lokal
  delegierten mTLS-Task; Apply kann den fehlenden Site-eigenen Receiver-Pfad anlegen.
- **EN:** `first-run` supports a custom agent SSH port and verified SSH
  configuration, recognizes the exact delegated mTLS task, and can create
  the missing site-owned Receiver directory during apply.

- **DE:** Bash und Zsh vervollständigen Allgm-Befehle, Aliasse, Optionen und
  statische Inventarnamen über TAB; der signierte Debian-Einstieg richtet
  den Start-Hook ohne Änderung von Benutzerprofilen ein.
- **EN:** Bash and Zsh complete Allgm commands, aliases, options and static
  inventory names; verified Debian installation registers the startup hook
  without changing user profiles.
- **DE:** Die Shell-Registrierung bleibt auf root-kontrollierte Projektpfade
  begrenzt; TAB-Abfragen halten ihre Registry von laufender Befehlsausführung getrennt.
- **EN:** Shell registration is limited to root-controlled project paths;
  TAB lookups keep their registry root separate from normal execution.
- **DE/EN:** Inventarpfade mit Leerzeichen werden beim TAB korrekt zitiert.
  TAB preserves quotation for inventory paths containing spaces.

- **DE:** `first-run` richtet eine neue signierte Debian-Basis ohne YAML-Handarbeit
  ein und prüft `doctor`, Checkmk-Pull, Backup/Restore und die gewählte
  ntfy-Testmeldung mit getrennten Bestätigungen.
- **EN:** `first-run` guides a fresh signed Debian setup without hand-editing YAML
  and verifies `doctor`, Checkmk Pull, backup/restore and the selected ntfy test
  message with separate confirmations.

- **DE:** Der Debian-Einstieg zeigt den verifizierten Bezug von Bootstrap und
  Launcher, die APT-Voraussetzungen je Einstieg und die getrennte
  Wiederaufnahme der Online- oder Offline-Laufzeit.
- **EN:** The Debian guide explains verified bootstrap and launcher
  provisioning, APT prerequisites per entry point, and how to resume
  online or offline runtime setup separately.

- **DE:** Der Zertifikatsbericht erhält auch die verschachtelten
  Zertifikatsdaten der Windows-WinRM-Listener. Der Update-Bericht unterscheidet
  Registry- und WUA-Neustartindikatoren. Bei unvollständig klassifizierten
  APT-Updates zeigt er eine belegte Sicherheits-Mindestzahl und die noch
  unklassifizierten Updates. Das Alter einer Paketliste weist keinen
  erfolgreichen Abruf nach. Die Checkmk-Stilllegung akzeptiert gültige
  ISO-Erstellungszeitpunkte mit Zeitzone; ein abweichender Ersteller bleibt
  ein manueller Fall.
- **EN:** The certificate report keeps the nested certificate data for
  Windows WinRM listeners. The update report distinguishes registry and WUA
  reboot indicators, and reports a confirmed minimum and the unclassified
  update count when APT classification is incomplete. Package-list age does
  not establish a successful refresh. Checkmk retirement accepts valid ISO
  creation timestamps with an offset; a different creator still requires
  manual review.

- **DE:** `update-report` zeigt ausstehende Updates und Neustartbedarf;
  `certificate-report` zeigt Zertifikatsstatus und Restlaufzeit. Beide sind
  per CLI und TUI verfügbar. Aufzeichnungen und Versand bleiben ausdrücklich
  wählbar; Checkmk kann gespeicherte Messungen als Piggyback ausgeben.
- **EN:** `update-report` shows pending updates and reboot requirements;
  `certificate-report` shows certificate status and expiry. Both are available
  in the CLI and TUI. Recording and sending are explicit options; Checkmk can
  expose recorded observations through piggyback.
- **DE:** [`host-retire`](../commands/host-retire.md) trägt einen einzelnen
  Inventory-Host am Controller aus. Begonnene Austragungen sperren den Host
  auch für beide neuen Reports. Harmlose automatische Mehrfachzeitpläne mit
  geprüftem Ticket laufen für die eindeutig verbleibenden Hosts weiter.
  Betroffene Neustartjobs bleiben gesperrt; nicht verwaltete Zeitpläne
  separat prüfen.
  Alte Hostbackups werden weder bei der Austragung noch nach Ablauf der
  Schutzfrist automatisch entfernt. Checkmk-Teilfehler über die geprüfte
  `--retry`-Vorschau fortsetzen; mehrdeutige Zuordnungen und Namenskonflikte
  müssen vorher geklärt werden. Die Wiederaufnahme legt kein Checkmk-Objekt an.
- **EN:** `host-retire` removes one inventory host from controller management.
  Both reports skip hosts as soon as retirement starts. Safe ticketed schedules
  can continue for verified remaining hosts. Affected restart jobs stay blocked;
  review unmanaged schedules separately.
  Existing host backups are never removed automatically on retirement or
  expiry of protection. Preview Checkmk retries and resolve ambiguous or
  conflicting names before applying. Restore does not recreate Checkmk objects.

## 1.2.2 – 2026-12-23

- **DE:** Neue Jobberichte lassen alte Sammel- und Erwartungsfehler für Hosts
  mit `central_job_collection_enabled: false` aus, auch bei Teilabfragen.
  Gespeicherte Zustände, Jobfehler und bereits erzeugte Berichte bleiben erhalten.
- **EN:** New job reports omit stale collection and expectation health for
  explicitly disabled hosts even when the query targets only some hosts.
  Stored health, failed runs and already generated reports are preserved.
- **DE:** Dienstberichte unterscheiden belegte Abschaltfenster von historischer
  Inaktivität mit späterer aktiver Beobachtung. Exit 143 erhält einen
  Abbruchhinweis; Controller-Backups eindeutige Namen. Eindeutig verknüpfte
  Wrapper-/Ansible-Läufe teilen eine Berichtszeile, ntfy wiederholt den Titel
  nicht im Text.
- **EN:** Service reports distinguish verified shutdown windows from historical
  inactivity followed by an active observation. Exit 143 shows an interruption,
  controller backups have distinct names, and explicitly linked wrapper/Ansible
  runs share one report line. ntfy no longer repeats the title in the message.

## 1.2.1 – 2026-12-23

- **DE:** [`host-participation`](../commands/host-participation.md) zeigt und
  pflegt die Ansible-Hostschalter für die zentrale Backup-Art `scripts` und die
  zentrale Jobsammlung einschließlich Fehlerabfrage. Ohne neue Variablen bleibt
  die bestehende Auswahl wirksam. Änderungen wirken beim nächsten Lauf.
- **EN:** `host-participation` previews and maintains host-level Ansible
  switches for central `scripts` backups and central job collection including
  failure queries. Existing selection remains in effect unless configured.

## 1.2.0 – 2026-12-22

### Deutsch

Nach dem Controller-Update zeigt
[`my-help docker-networks-import`](../commands/docker-networks-import.md)
die bestehenden Docker-Netze der ausgewählten Ansible-Ziele. Im Terminal
Netze aus der Vorschau auswählen und mit `ja` bestätigen; bei einem
CLI-Aufruf mit Argumenten dieselbe Auswahl nach Prüfung mit
`--apply PLAN_SHA256` wiederholen. Es gibt keine automatische Netzübernahme.
Der Import liest Docker und speichert nur die bestätigten Definitionen in
`.local/docker-networks.json`, das Controller-Backup und Restore erfassen.
Das Inventory bleibt unverändert.

Importe sind standardmäßig `external`. `docker-check` prüft diese live auf
Abweichungen; das Deployment ändert sie nicht. `--managed` ist eine explizite
Option für vollständig abbildbare lokale Bridge-Netze.
[Docker-Netzwerkprüfung](../playbooks/playbooks__docker__check_docker.md):
`docker-check` prüft feste Compose-IP-Adressen in externen Netzen auch ohne
Import gegen die live ermittelten IPAM-Pools des exakt benannten Netzes auf
dem Zielhost. Ohne Live-Prüfung (`--skip-tags docker_live`) sind dafür
explizite Sollwerte nötig.

Prüfstand: synthetische Docker-/IPAM-Tests, Ansible-Zielauswahl, interaktive
Übernahme und Abbruch sowie Controller-Backup und Restore. Kein Test gegen
einen echten Docker-Daemon.

### English

After updating the controller, run
[`my-help docker-networks-import`](../commands/docker-networks-import.md)
to preview existing Docker networks on selected Ansible targets. Select
networks and confirm with `yes`, or, when using CLI arguments, review the
plan and repeat the same selection with `--apply PLAN_SHA256`. Networks
are never adopted automatically. The import reads Docker and saves only
confirmed definitions to `.local/docker-networks.json`, which controller
backup and restore cover. Inventory is unchanged.

Imports default to `external`. `docker-check` checks them live for drift;
deployment never changes them. `--managed` is an explicit option for fully
representable local bridge networks.
[Docker network checks](../playbooks/playbooks__docker__check_docker.md)
also validate static Compose IP addresses in unimported external networks
against live IPAM pools for the exact network name on the target host.
Skipping live checks (`--skip-tags docker_live`) requires explicit expected
IPAM settings for those addresses.

Verification covered synthetic Docker/IPAM tests, Ansible target selection,
interactive confirmation and cancellation, and controller backup and
restore. No real Docker daemon was tested.

## 1.1.13 Staging – private additive controller settings

The optional private file `.local/controller-settings.yml` adds missing feature switches, the listed host and controller backup settings (target, source, file system type, SMB opt-in, retention, `host_backup_paths`/`host_backup_kinds`, also per host) and named `controller_schedules` without changing inventory files. Values are only added: feature maps and listed mappings already defined by groups, hosts or playbook `group_vars` keep all their entries and receive only missing ones; every overlap stops the run with the key name and without values. Without the file, the vars plugin returns exactly the `host_group_vars` result. The CLI, the scheduled runner, all playbooks started through `bin/control` (including installed add-on playbooks), `controller-backup`, `update-check`, `doctor` and `features-check` use the same rules. `bin/control schedules --local-only` plans only the supplemented schedules and lists inventory entries as not planned. Updates never ship or replace the file; `controller-backup` backs it up and restores it with mode 0600. Without the file, behavior is unchanged, also when Ansible created `.local` with a group-writable mode for its home; the directory permissions are only checked when the file exists. Host backups pass mount path, source, file system type and source paths only as JSON on stdin of `no_log` tasks (`backup-target-check --target-stdin`), never in process arguments or the environment. Host backup results, archive previews and `controller-backup` report archive names instead of paths on the mount. Loading `lib/controller_environment.sh` again (nested `bin/control`, add-on handlers) keeps `controller_local_settings` exactly once and other vars plugins unchanged, so group and host variables stay loaded. See [private local settings](../configurations/controller-local-settings.md).

Linux host backups again honor the backup groups of the public interface: `bond_monitor_backup_hosts` with `bond_monitor_backup_paths` and `certificate_backup_hosts` with `certificate_backup_paths`, besides `all_linux_systems`, `all_script_hosts` and `checkmk_proxmox_hosts`. Hosts outside `all_linux_systems` receive only their group kinds when `--limit` selects them. Missing paths and contradictions with `host_backup_paths`/`host_backup_kinds` are reported per kind. `bin/control backup --limit TARGETS --coverage` checks the selection status-only, without host contact or written data, and exits nonzero for gaps. An existing `playbooks/backup/vars/settings.yml` of the earlier backup playbooks is used again for its backup keys (for example a `backup_root` reference) where inventory and private settings leave them unset; other keys, differing values and an unsafe file are refused without showing values. See [Linux host backups](../commands/backup.md).

`checkmk-migration-plan` and `docker-users-export` start their helpers with the controller `python3` again; they failed with "Permission denied" because the helpers are not executable. Arguments and exit codes are unchanged. `syntax` stops at the first failing playbook with a short message and exit 1 instead of a Python traceback. `doctor` reads the mode of `group_vars/all/secrets.yml` portably; on GNU/Linux it no longer reports a correct 0600 file as wrong.

`checkmk-migration-plan` und `docker-users-export` starten ihre Hilfsskripte wieder über `python3` des Controllers (vorher „Permission denied“); `syntax` meldet ein fehlerhaftes Playbook knapp mit Exit 1 statt Traceback. `doctor` liest den Modus von `secrets.yml` portabel und meldet unter GNU/Linux eine korrekte 0600-Datei nicht mehr als fehlerhaft.

Linux-Host-Sicherungen berücksichtigen wieder die Sicherungsgruppen der öffentlichen Schnittstelle, darunter `bond_monitor_backup_hosts`/`bond_monitor_backup_paths` und `certificate_backup_hosts`/`certificate_backup_paths`; Hosts außerhalb von `all_linux_systems` erhalten bei passendem `--limit` nur ihre Gruppenarten. `bin/control backup --limit ZIELE --coverage` prüft die Auswahl nur als Status ohne Hostkontakt und endet bei Lücken mit Fehlercode. Eine vorhandene `playbooks/backup/vars/settings.yml` wird für ihre Backup-Schlüssel wieder genutzt, wo Inventar und private Ergänzung sie nicht setzen; fremde Schlüssel, abweichende Werte und eine unsichere Datei werden ohne Werteausgabe abgelehnt.

Die optionale private Datei `.local/controller-settings.yml` ergänzt fehlende Feature-Schalter, die aufgeführten Host- und Controller-Sicherungseinstellungen und benannte `controller_schedules`, ohne Inventardateien zu ändern. Werte werden nur ergänzt; jede Überschneidung stoppt den Lauf mit dem Schlüsselnamen und ohne Werte. `bin/control schedules --local-only` plant nur die ergänzten Zeitpläne. Updates liefern die Datei weder aus noch ersetzen sie; `controller-backup` sichert sie mit. Ohne Datei bleibt das Verhalten unverändert, auch wenn Ansible `.local` gruppenbeschreibbar angelegt hat; die Rechte von `.local` werden nur bei vorhandener Datei geprüft. Erneutes Laden von `lib/controller_environment.sh` (verschachteltes `bin/control`, Add-on-Handler) behält `controller_local_settings` genau einmal; Gruppen- und Hostvariablen bleiben geladen. Neustartrichtlinien und -automatik bleiben unverändert. Sicherungsergebnisse nennen Archivnamen statt Pfaden auf dem Mount. Nötiger Schritt: Add-on-Tests mit eigener Attrappe von `backup-target-check` müssen `--target-stdin` (JSON auf stdin) akzeptieren.

## 1.1.12 Staging – eigenständige Zeitplanbefehle

Die kanonische Registry bestimmt zulässige Zeitplanmodi und den Standard.
Eigenständige Neustartjobs können explizites `automatic` anbieten und ohne
Modus nur erinnern. Aliasse erben die Entscheidung; geänderte Richtlinien
stoppen alte Ausführungen. Nach-Update-Neustarts werden nicht aktiviert.

## 1.1.12 – 2026-12-19

The Checkmk role enrolls new Checkmk 2.5 Debian-family and Windows agents in Standard Pull during the normal run. It verifies the Receiver against the host-key-authenticated site and proves the imported UUID with mutual TLS. Existing direct registrations are left intact. See the [one-time site prerequisites](../roles/roles__checkmk_agent.md#enroll-a-new-agent).

Die Checkmk-Rolle registriert neue Checkmk-2.5-Agenten auf Debian-basierten Systemen und Windows im regulären Lauf für Standard-Pull. Sie prüft den Receiver gegen die hostkey-authentifizierte Site und weist die importierte UUID über gegenseitiges TLS nach. Bestehende direkte Registrierungen bleiben erhalten. Siehe [einmalige Site-Voraussetzungen](../roles/roles__checkmk_agent.md#neuen-agenten-registrieren).

Checkmk errors report an A1 unexpected skip for the affected host; independent tasks continue before the usual failed-host result. Checkmk-Fehler melden den A1-Ausfall für den betroffenen Host; unabhängige Aufgaben laufen vor dem regulären Fehlerergebnis weiter.

Bestandsaufnahme A10: Cron-Konflikte stoppen nur den betroffenen Job. Der
Skript-Deployment-Lauf meldet den Grund im Ergebnis und in konfigurierten
Betriebsbenachrichtigungen, nachdem die übrigen Jobs bearbeitet wurden.

Bestandsaufnahme A0–A3 und A8: Checkmk und Windows-Telegraf verwenden den
gemeinsamen Controller-Quellenweg. Ein Telegraf-SHA-256-Pin ist optional.
Postfix nutzt standardmäßig Systemvertrauen, auch bei IP-Freigabe; ein
öffentliches Relay-CA-Bundle kann es überschreiben.

A9: Die CA-Verteilung installiert das Stammzertifikat auch im System-Truststore
des Controllers. Checkmk-Paket- und Plugin-Downloads respektieren die
jeweiligen Zertifikatsprüfschalter; die SHA-256-Prüfung bleibt verpflichtend.

A5: GPOs behalten ihre belegte GUID bei Umbenennung; bisherige Besitznachweise
können migriert werden. Fremde GPOs und Verknüpfungen bleiben unangetastet.
ADMX kann ein A0-geprüftes Archiv über den eindeutigen PDC veröffentlichen.

A6: Der Installer bündelt öffentliche Release-Schlüssel, richtet die
Vertrauensbasis nach einmaliger Bestätigung ein und akzeptiert Rotation nur
über die bisherigen Signierer. `bin/control addon add` nutzt die signierte
Herausgeberliste und die vorhandene Update-Vorschau.

A7: Add-ons können kollisionsfreie Einstellungen, Features, DNS-/WAN-Hooks
und Menüeinträge deklarieren. Die CI meldet Änderungen an Pfaden, die das
aktuell signierte Homelab-Release ersetzt.

Abschlussintegration: optionale Receiver-Fingerprints und übertragene
Telegraf-Dateien werden vor Verwendung geprüft. Ausgeschaltete Features
bleiben erwartete Skips; auch einzelne Cron-Schreibfehler blockieren keine
anderen Jobs. Betriebsbenachrichtigungen übernehmen bereinigte Gründe aus
dem regulären Ergebnisweg.

Controller-Zeitpläne unterstützen exportierte Add-on-Befehle mit deklarierter
Zeitplan-Policy und Kalenderregeln wie „letzter Sonntag im Monat“. Der
Freigabemodus erfasst Ziel, Grund, Unterbrechung und manuelle Schritte als
Script-Jobs-Erinnerung, ohne den Befehl zu starten. Siehe
[Controller-Zeitpläne](../commands/schedules.md).

`Homelab-Addon` ist ab Add-on-Version `1.0.0` im signierten Herausgeberkatalog
für die bestehende Homelab-Quelle eingetragen. Der reguläre `addon add`-Weg
prüft pro Kanal den festgelegten signierten Homelab-Vorgänger und akzeptiert
für die neue Modulkennung nur denselben SSH-Signaturfingerabdruck.

Controller-Sicherungen können per Opt-in ein exakt an Quelle und Typ
gebundenes `root:root`-CIFS-Ziel mit Gruppenrechten nutzen. Der Standard
bleibt privat. Eine solche Sicherung ist nur mit separat aufbewahrtem
Manifest-Hash wiederherstellbar. Doctor berücksichtigt bei der
Syntaxprüfung auch Rollen in verifizierten Add-on-Mounts.

Linux-Host- und Add-on-Sicherungen unterstützen denselben vorhandenen
`root:root`-CIFS-Mount mit `backup_smb_group_access: true`, exakter
`backup_target_source` und `backup_target_fstype: cifs`. Die Veröffentlichung
prüft die tatsächlich geöffnete Mount-ID und lässt lokales Staging privat.
SMB-Retention prüft Manifest und Nutzdaten anhand lokaler, an Controller und
Sicherungsziel gebundener Belege. Unbelegte Altstände und manuelle Sicherungen
bleiben geschützt. `controller-backup --rotate` übernimmt diese Prüfung für
reguläre Sicherungen; `--retention-preview` prüft ohne Schreibzugriff.

## 1.1.11 – 2026-12-19

The Checkmk role (including Windows Base) and `checkmk-download` can discover the current agent and independently verify package and plugin downloads. Provision the [SSH checksum source](../commands/checkmk-download.md) once per site. Existing explicit SHA-256 pins still take precedence. No manual version or hash changes are needed for automatically managed artifacts.

Die Checkmk-Rolle (auch in Windows Base) und `checkmk-download` ermitteln den aktuellen Agenten und prüfen Paket- und Plugin-Downloads unabhängig. Die [SSH-Prüfsummenquelle](../commands/checkmk-download.md) einmal pro Site einrichten. Explizite SHA-256-Pins behalten Vorrang. Automatisch verwaltete Artefakte brauchen bei Updates keine manuelle Versions- oder Hashpflege.

## 1.1.10 – 2026-12-18

SSH rollback restores the last configuration and lets systemd recreate the SSH runtime directory if the service has stopped. If recovery fails, the rollback remains pending. No configuration change is required.

Der SSH-Rollback stellt die letzte Konfiguration wieder her und lässt systemd das SSH-Laufzeitverzeichnis neu anlegen, wenn der Dienst nicht mehr läuft. Schlägt die Wiederherstellung fehl, bleibt der Rollback offen. Keine Konfigurationsänderung erforderlich.

Debian 12/13 can start a signed installation with `install-debian.sh`. Existing targets get a preview; applying an update requires the reviewed plan hash. No migration or configuration changes are required.

Debian 12/13 kann eine signierte Installation mit `install-debian.sh` starten. Bei vorhandenen Zielen erscheint eine Vorschau; zur Übernahme ist der geprüfte Plan-Hash nötig. Keine Migration oder Konfigurationsänderung erforderlich.

For restricted networks, `--https-proxy` supports pinned GitHub downloads and runtime setup through a credential-free proxy. See the installation guide for the local CONNECT option required by older collection downloaders.

Für eingeschränkte Netze unterstützt `--https-proxy` den gepinnten GitHub-Abruf und die Laufzeitinstallation über einen Proxy ohne Anmeldedaten. Die Installationsanleitung beschreibt die lokale CONNECT-Weiterleitung für ältere Collection-Downloader.

### Host updates without automatic reboots / Host-Updates ohne automatischen Neustart

`playbooks/maintenance/update_hosts.yaml` no longer restarts hosts, neither from `bin/control updates` nor from the scheduled starter `scripts/run_host_updates.sh` (1.0.2). Ansible cannot tell a command-line opt-in from a value in settings or `group_vars`, so `host_updates_reboot` is now ignored and only produces a notice. Hosts with `/var/run/reboot-required` appear as a pending reboot in the output; the starter also appends them to its operations notification. Restart those hosts separately after approval. Remove `host_updates_reboot` from settings and group variables. If you relied on automatic reboots, schedule the restarts yourself.

`playbooks/maintenance/update_hosts.yaml` startet keine Hosts mehr neu, weder über `bin/control updates` noch über den zeitgesteuerten Starter `scripts/run_host_updates.sh` (1.0.2). Ansible kann eine Angabe auf der Kommandozeile nicht von einem Wert in den Einstellungen oder in `group_vars` unterscheiden. `host_updates_reboot` wird deshalb ignoriert und erzeugt nur einen Hinweis. Hosts mit `/var/run/reboot-required` erscheinen als ausstehender Neustart in der Ausgabe; der Starter hängt sie zusätzlich an seine Betriebsmeldung an. Diese Hosts nach Freigabe separat neu starten. `host_updates_reboot` aus Einstellungen und Gruppenvariablen entfernen. Wer sich auf automatische Neustarts verlassen hat, plant die Neustarts künftig selbst.

### Settings catalog / Einstellungskatalog

The catalog now describes all contract fields again, including `ssh_rollback_timeout_seconds` and the older notification keys `script_jobs_mail_to`, `script_jobs_smtp` and `script_security_channels`. A test keeps the catalog and contract aligned.

Der Katalog beschreibt wieder alle Vertragsfelder, darunter `ssh_rollback_timeout_seconds` und die älteren Benachrichtigungsschlüssel `script_jobs_mail_to`, `script_jobs_smtp` und `script_security_channels`. Ein Test hält Katalog und Vertrag synchron.

### Update checker 1.5.7 / Update-Prüfer 1.5.7

An extension manifest can set `"require_version_files": true` together with `check_version_markers`. Every declared version marker must then be delivered and carry the expected version; otherwise `update-check` reports `VERSIONSMARKER_FEHLT`. Manifests without the key keep the previous behavior, so released extensions such as NXTS3 0.2.6 keep their status. Set the key only in an extension release whose markers are all delivered. Older checkers ignore the key and keep checking as before; `minimum_checker_version` is informational and not enforced.

Ein Erweiterungsmanifest kann zusammen mit `check_version_markers` den Schlüssel `"require_version_files": true` setzen. Dann muss jeder deklarierte Versionsmarker geliefert werden und die erwartete Version tragen; sonst meldet `update-check` `VERSIONSMARKER_FEHLT`. Manifeste ohne den Schlüssel verhalten sich wie bisher, veröffentlichte Erweiterungen wie NXTS3 0.2.6 behalten also ihren Status. Den Schlüssel nur in einem Erweiterungsrelease setzen, dessen Marker alle geliefert werden. Ältere Prüfer ignorieren den Schlüssel und prüfen wie bisher; `minimum_checker_version` ist nur ein Hinweis und wird nicht erzwungen.

### Staging fixes / Korrekturen für Staging

- Host updates with no pending reboot now complete without an empty Ansible copy. Job deployment resolves its own notification library without `PYTHONPATH`.
- Signed staging switches retire unchanged files recorded in the previous install receipt, including obsolete profile wheels, through both the bootstrap and the online rollout. The reviewed plan backs them up for rollback. Local file conflicts block the switch.
- The settings catalog is reproducible from the reviewed examples and contract and keeps the existing descriptions and example-only fields. The extension guides declare the local development install explicitly. No migration is required.

- Host-Updates ohne ausstehenden Neustart laufen ohne leeren Ansible-Kopiervorgang durch. Die Job-Auslieferung findet ihre Benachrichtigungsbibliothek ohne `PYTHONPATH`.
- Signierte Staging-Wechsel entfernen unveränderte, im bisherigen Installationsnachweis geführte Altdateien wie Profil-Wheels sowohl über den Bootstrap als auch über den Online-Rollout. Der geprüfte Plan sichert diese Dateien für den Rückweg. Lokale Dateikonflikte blockieren den Wechsel.
- Der Einstellungskatalog lässt sich aus den geprüften Beispielen und dem Vertrag reproduzieren und behält die Beschreibungen sowie reine Beispielwerte. Die Erweiterungsanleitungen kennzeichnen die lokale Entwicklungsinstallation ausdrücklich. Eine Migration ist nicht nötig.

The update documentation distinguishes signed Stable and Staging releases from the branch reachability check used by the Debian launcher for pinned tags. Installed help names repository-only guides without linking to missing local files.

Die Update-Dokumentation unterscheidet signierte Stable- und Staging-Releases von der Branch-Erreichbarkeitsprüfung des Debian-Launchers bei fest gewählten Tags. Die installierte Hilfe nennt die Anleitungen aus dem Quellrepository ohne Links auf fehlende lokale Dateien.

The settings and credentials descriptions now verify managed, sealed reference copies. Existing controller examples remain untouched by updates; the configuration assistant still checks any local example before using its values.

Die Beschreibungen für Einstellungen und Zugangsdaten prüfen jetzt verwaltete, versiegelte Referenzkopien. Updates lassen vorhandene Controller-Beispiele unverändert. Der Konfigurationsassistent prüft weiterhin jedes lokale Beispiel, bevor er dessen Werte verwendet.

## 1.1.9 – 2026-12-16

### Delivery routes and command catalog / Versandrouten und Befehlskatalog

Daily heartbeat and summary reports keep their own delivery route. A single report no longer sends or completes a report from the other route. Results from superseded delivery attempts no longer change the channel status. The catalog entries for `notify-test` and `windows-gpo` can be used as forms again. Command forms now offer the `--check` preview wherever the command supports it as its preview.

Tägliche Lebenszeichen und Zusammenfassungen behalten ihre eigene Versandroute. Ein Einzelbericht versendet oder beendet keinen Bericht der anderen Route mehr. Ergebnisse überholter Versandversuche ändern den Kanalstatus nicht mehr. Die Katalogeinträge für `notify-test` und `windows-gpo` sind wieder als Formular nutzbar. Befehlsformulare bieten jetzt die Vorschau mit `--check` an, wenn der Befehl sie als Vorschau vorsieht.

### Docker Compose files / Docker-Compose-Dateien

`update-check --check` and `syntax` accept the Compose merge tags `!reset` and `!override` in Compose files below `playbooks`. Duplicate keys, other tags and invalid YAML are still rejected.

`update-check --check` und `syntax` akzeptieren die Compose-Merge-Tags `!reset` und `!override` in Compose-Dateien unter `playbooks`. Doppelte Schlüssel, andere Tags und ungültiges YAML werden weiterhin abgelehnt.

### Update preview / Update-Vorschau

When `--apply` is blocked because the stored preview is outdated, it now names the changed parts and the commands to run next. Review the preview with `--remote` on the same channel before applying.

Wenn `--apply` wegen einer veralteten Vorschau blockiert, nennt es jetzt die geänderten Teile und die nächsten Befehle. Vor der Übernahme die Vorschau mit `--remote` im selben Kanal prüfen.

### Job reports / Job-Berichte

Disabled notification channels no longer hold up later reports or queue cleanup. Their deliveries stay in the history as pending. Slow deliveries keep their reservation, and late results cannot overwrite a newer attempt. The last healthy run remains until a newer healthy run replaces it.

No configuration change is needed. The job database gains two tables on first use, so back up the private SQLite file before updating. Before downgrading, let active deliveries finish and review completed reports with pending deliveries on disabled channels.

Deaktivierte Benachrichtigungskanäle halten weder spätere Berichte noch die Bereinigung der Warteschlange auf. Ihre Zustellungen bleiben als offen in der Historie. Langsame Zustellungen behalten ihre Reservierung, und verspätete Ergebnisse überschreiben keinen neueren Versuch. Der letzte gesunde Lauf bleibt, bis ein neuerer gesunder Lauf ihn ersetzt.

Die Konfiguration bleibt unverändert. Die Job-Datenbank erhält beim ersten Aufruf zwei zusätzliche Tabellen. Vor dem Update die private SQLite-Datei sichern. Vor einer Rückkehr zur alten Version laufende Zustellungen abwarten und abgeschlossene Berichte mit offenen Zustellungen deaktivierter Kanäle prüfen.

## 1.1.8 – 2026-12-16

The SSH guard and drop-in now use the same forwarding policy. After updating, rerun SSH hardening on hosts rolled back because of `ssh_tcp_forwarding` membership.

SSH-Guard und Drop-in verwenden dieselbe Forwarding-Regel. Nach dem Update die SSH-Härtung auf Hosts wiederholen, bei denen die Mitgliedschaft in `ssh_tcp_forwarding` einen Rollback ausgelöst hat.

## 1.1.7 – 2026-12-16

### SSH TCP forwarding

The SSH hardening role now enables TCP forwarding for hosts in the `ssh_tcp_forwarding` inventory group. Proxmox's `ssh-forward` tag populates this group on inventory refresh; with a static inventory, add the host to the group manually. Existing manual settings still work. Apply SSH hardening to the affected hosts after updating the inventory.

Die SSH-Härtung erlaubt TCP-Forwarding jetzt für Hosts in der Inventory-Gruppe `ssh_tcp_forwarding`. Der Proxmox-Tag `ssh-forward` befüllt die Gruppe beim Aktualisieren des Inventorys. In einem statischen Inventory den Host manuell zur Gruppe hinzufügen. Bisherige manuelle Einstellungen gelten weiter. Nach der Inventory-Aktualisierung die SSH-Härtung auf die betroffenen Hosts anwenden.

### Controller update compatibility / Kompatibilität von Controller-Updates

The installed base/overlay checker accepts new repository tooling files without requiring an update to its publishing allowlist. Deployment paths, file types and hashes remain checked. Controllers with an older checker may require a one-time migration via the provisioned signed bootstrap.

Der installierte Basis-/Overlay-Prüfer akzeptiert neue Repository-Werkzeugdateien unabhängig von der Veröffentlichungsliste. Auslieferungspfade, Dateitypen und Prüfsummen werden weiterhin geprüft. Auf Controllern mit älterem Prüfer kann eine einmalige Migration über den bereitgestellten signierten Bootstrap nötig sein.

## s1.1.7 – 2026-12-09

Windows Base can provision the WinRM HTTPS certificate template, publish it on the configured CA, and prepare the GPO and signed listener script. Configure a designated writer, CA, signing workflow and controller source addresses. Link the GPO in GPMC after review.

Windows Base kann die WinRM-HTTPS-Zertifikatvorlage anlegen, auf der konfigurierten CA veröffentlichen und die GPO samt signiertem Listener-Skript vorbereiten. Verwaltungshost, CA, Signierung und Controller-Quellen konfigurieren. Die GPO nach Prüfung in GPMC verknüpfen.

Hyper-V inventory is WIP. It uses the configured WinRM account or an optional override with VM mappings under `C:\ansible`. Live acceptance is pending.

Das Hyper-V-Inventory ist WIP. Es verwendet das vorhandene WinRM-Konto oder ein optional abweichendes Konto. Die VM-Zuordnungen liegen unter `C:\ansible`. Die Live-Abnahme steht aus.

## 1.1.6 – 2026-12-06

Daily reports use the latest completed result for backups and updates. Configured frequent checks are green when at least three of their last five measured runs succeeded. Individual alerts and missed schedules are still reported separately.

Tagesberichte verwenden für Backups und Updates den letzten abgeschlossenen Lauf. Häufige Prüfungen sind bei mindestens drei erfolgreichen Läufen unter den letzten fünf Messungen grün. Einzelalarme und ausgebliebene Läufe werden weiterhin separat ausgewertet.

## 1.1.5 – 2026-12-06

Pin and verify controller dependencies, require signed installer provenance, and deliver queued notices in parallel.

Prüft festgeschriebene Controller-Abhängigkeiten, verlangt einen signierten Installationsnachweis und stellt Nachrichten aus der Warteschlange parallel zu.

## 2026-12-06 – Team and customer operations / Betrieb im Team und für Kunden

The deployment guide covers customer isolation, notification approval, recovery exercises and branch protection.

Die Betriebsdoku deckt Kundentrennung, Freigabe von Benachrichtigungen, Wiederherstellungsübungen und Branch-Schutz ab.

## 2026-12-06 – Notification delivery / Benachrichtigungszustellung

Independent workers deliver in parallel. The private queue reports prolonged channel outages and recovery. Telegram retries resume with the first unacknowledged part. Mail remains the default.

Unabhängige Worker versenden parallel. Die private Warteschlange meldet längere Kanalausfälle und die Wiederherstellung. Telegram beginnt Wiederholungen mit dem ersten unbestätigten Teil. Mail bleibt Standard.

## 2026-12-06 – CI and dependencies / CI und Abhängigkeiten

CI checks repository Ruff settings and formatting. Weekly grouped dependency updates target staging.

CI prüft die Ruff-Regeln des Repositories und die Formatierung. Wöchentlich gruppierte Abhängigkeitsupdates zielen auf staging.

## s1.1.4 – Signed migration for legacy controllers

**English.** Controllers through 1.0.x fetch unsigned updates from `main`. Disable the scheduled `--auto` invocation before it runs again. Provision the trusted bootstrap and migrate with `release_bootstrap.py --update`. Follow the [update guide](../commands/update-check.md).

**Deutsch.** Controller bis einschließlich 1.0.x beziehen unsignierte Updates von `main`. Den geplanten `--auto`-Aufruf vor dem nächsten Lauf deaktivieren. Den vertrauenswürdigen Bootstrap bereitstellen und mit `release_bootstrap.py --update` migrieren. Details stehen in der [Update-Anleitung](../commands/update-check.md).

## 1.1.4 – Notification channels / Benachrichtigungskanäle

Configure mail, ntfy and Telegram per route with the shared notification
settings. New security alerts default to mail on Linux and Windows.
Existing channel settings and queue entries are migrated automatically.

Mail, ntfy und Telegram lassen sich je Route einrichten. Neue
Sicherheitsalarme verwenden unter Linux und Windows standardmäßig Mail.
Bestehende Einstellungen und Warteschlangeneinträge werden automatisch
übernommen. [Notifications / Benachrichtigungen](../configurations/notifications.md)

## 1.1.3 – Daily job heartbeat and direct alerts

An optional daily report lists selected scripts and whether they finished
within 24 hours. An independent alert schedule reports configured failures
or warnings with retryable delivery and deduplication per incident.

## 1.1.2 – Controller CI and delivered job reports

Run the CI matrix across Ubuntu and Debian. Keep the latest healthy result per job and retain pending deliveries and recent failures. The PowerShell job store supports the SQLite CLI shipped with those distributions. Existing controllers need no new settings.

For a controller that still uses the former branch-based updater, use the signed bootstrap for migration.

## 1.1.1 – Accept larger controller installation receipts

The signed installer, updater and login notice read protected installation receipts from controllers with several Git add-ons. Reprovision the trusted bootstrap from this release before migrating a controller that rejected its existing receipt in 1.1.0.

## 1.1.0 – SSH-signed releases and login notice

The release bootstrap and controller updater verify SSH-signed module tags
before downloading release files. An interactive login shows available updates in red
with the manual preview and apply commands. Provision the trusted bootstrap,
release policy and publisher keys before migrating an existing controller.
[Signed-release setup](../configurations/signed-releases.md)

## s1.0.1 – Python and shell maintenance

Controller Python code follows a shared Ruff configuration for Python 3.11.
The scripts use expanded control flow, clearer line breaks and explicit
exception chaining. The shell installer documents when it expands its
cleanup trap, and server configuration exits if its working directory is
unavailable.

Existing controller configurations require no changes. For an update from
Allgm 1.0.0, use the [checkout migration](../configurations/installation-allgm.md#adopt-an-existing-controller)
so the source verifier recognizes the new repository-only development files.

## s1.0.0 – 2026-12-04 – Continuous integration

CI validates the Ubuntu and Debian 12/13 environments, including Windows
playbook parsing with the pinned Galaxy collections. Existing controllers need
no configuration changes to use the checks.

## 1.0.0 – Controller foundation for Linux and domain-joined Windows

The Linux and domain-joined Windows baseline workflows share one controller
and command interface. The offline integrity check verifies the exact files
installed for combined controller profiles. Ansible previews do not write
job results, skipped tasks are reported accurately, and Docker prune
failures retain their exit status.

Existing inventory and settings carry forward. Validate the release on a
pilot before broader deployment. Workgroup enrollment remains a separate
pilot scope.

## 0.9.50 – GPO backup defaults and Docker update recovery

An enabled GPO configuration supplies eligible Ansible-managed policies if
no explicit backup names are configured. Exact names still override this
selection. Writing a backup still requires the configured writer and
`--backup`.

Docker Push accepts `--build` and `--no-build` for one run. Stack updates
retry a health-related failure once using the already prepared images.
Persistent failures remain visible. No inventory migration is required.

## 0.9.48 – Keep Checkmk package previews read-only

Checkmk previews validate the controller artifact without running the installer
or touching the installer-dependent services. Normal deployments still install
and register the agent. No configuration changes are required.

## 0.9.47 – Manage and review Windows GPOs

Manage declarative registry policy, audit settings, user rights and PowerShell
wrapper deployment. The release includes separate commands for scoped GPO
backups and ADMX Central Store updates.

The GPO command lists reviewed policy objects and their GUIDs. Pass
`--check --diff` to review supported current and desired values before applying.
Existing profiles can pin an expected GUID. Applied settings are read back
for verification.

Existing inventory requires no changes for the new reporting. Configure
additional profiles explicitly to use the new policy operations.

## s0.9.47 – Render GPO reports on Windows PowerShell 5.1

Use syntax accepted by Windows PowerShell for the GUID and value report.

## s0.9.46 – Report and verify managed GPO settings

The GPO command lists reviewed policy objects and their GUIDs. Pass
`--diff` to see the reviewed before and desired values where display is safe.
An existing profile can pin its GPO GUID, and updates are read back.

## s0.9.45 – Preserve existing wrapper deployment behavior

The wrapper hash is read in GPO preview on Windows PowerShell. A reviewed
existing Files item can retain its current client-extension registration.

## s0.9.44 – Read native extension metadata on Windows PowerShell

Native GPO management reads existing extension GUIDs explicitly. Older
Ansible-prefixed policies can be bound by exact GUID in private inventory.

## s0.9.43 – Manage native Windows GPO settings

The existing `windows-gpo` command now previews and applies advanced audit,
user rights, PS Wrapper file delivery and qualified Windows LAPS encryption
principals. All four settings use private inventory.

## s0.9.42 – Build PS Wrapper and local administrator GPO preferences

The existing preference compiler accepts YAML in addition to JSON. It can
build hidden user tasks through a local wrapper and computer-group-scoped
local administrator tiers. Import reviewed candidates with the existing
`windows-gpo` workflow.

## s0.9.41 – Cover additional standard Windows GPO values

Review and apply explicit Windows Update, power, RDP, Firefox and selected
Windows component policy values through the existing GPO command.

## s0.9.40 – Show exact names in the backup preview

Display the validated list of policy names directly in the native backup plan.

## s0.9.39 – Accept named backups on Windows PowerShell

Treat the decoded JSON names as a flat list in Windows PowerShell 5.1.

## s0.9.38 – Back up named GPOs independently

Use `windows-gpo-backup` to preview a private list of existing objects or
write native backups with `--backup`. The backup workflow leaves the domain
objects alone. The regular deploy treats a final comma in the same TLS cipher
order as an equivalent encoding.

## s0.9.37 – Verify existing GPOs without taking ownership

A topic with `require_existing: true` and no settings or seed verifies the
presence of an existing object in the regular GPO run.

## s0.9.36 – Existing GPO names and ADMX Central Store

One private GPO configuration can address both prefixed and literal display
names and opt in to adoption per profile. Use `bin/control windows-admx` to
validate and stage a versioned Central Store from a private extracted artifact.
Activation is a separate choice and retains the former store.

## 0.9.35 – Direct prompts for missing targets

Start a command with `my-help COMMAND` or `bin/control COMMAND`.
Commands that support guided target selection ask for a missing host or group
at a terminal and show a reusable invocation before running. Calls with a
supplied target and unattended calls keep their existing behavior.
Guided targets cover remote deployment, maintenance and reporting commands.
Controller-only commands and workflows with a dedicated controller scope,
such as CRL renewal and Checkmk migration, keep their existing target handling.

### Also included from staging preview s0.9.34

`bin/control menu` asks for the action, target and execution mode, then prints
the reusable command. Use `bin/control help COMMAND` for a short reference.
Windows updates, private script deployment and job schedule setup now have
controller commands. Checkmk and Docker deployment include their local steps
when selecting specific hosts. Telegraf follows the target platform with an
explicit limit.

Docker stack deployment uses the same default at a terminal and in automation.
Scheduled calls that also manage Docker users and networks must use
`docker-deploy --all` or `docker-deploy-all`.

## 0.9.33 – Allow services with independent reporting

Set a managed systemd service to `mode: unmonitored` to keep its lifecycle
in Ansible and omit its snapshots from the central job collection. Existing
service profiles continue to report with their configured mode.

## 0.9.32 – Windows and mixed-platform baseline

`windows-base` configures Windows over existing WinRM HTTPS. Enable Fluent Bit,
Checkmk, Telegraf and the PowerShell/SQLite library using the documented
inventory settings. `base-all` applies the matching Windows or Linux
baseline by inventory group. The Linux-only `base` and the separate
`windows-gpo` workflow remain available. Existing inventories need no change.

Docker updates isolate Compose stack outcomes and retry registry rate limits.
Job collection can run independently of delivery, with backlog detection by
host. Keep your existing delivery schedule or set a separate collection
schedule in the controller settings.

## 0.9.30 – Link pending pilot tasks from the README

List the specific Windows pilot tasks at the start of the README. This
documentation update requires no configuration changes.

## 0.9.29 – Mark pending Windows acceptance checks

Mark pending Windows pilots in the GPO, LAPS, Checkmk and Fluent Bit
descriptions. No runtime or inventory changes are required.

## 0.9.28 – Windows deployment and controller runtime

Adds Windows LAPS and Checkmk enrollment, native and immediate Group Policy
tasks, explicit UDP transport for a Fluent Bit migration, and more reliable
Telegraf and PowerShell 5.1 profile deployments. Existing Windows settings
carry forward. Host deployments and GPO link changes remain explicit steps.
Run `bin/setup-runtime` on existing controllers before using SSH break-glass
password hashing, which now uses the included passlib dependency.

## s0.9.28 – Decode profile paths on Windows PowerShell 5.1

Unwrap the JSON arrays of profile paths before concatenating them. Each path
reaches the destination guard individually on Windows PowerShell 5.1 and 7.
No inventory changes are required.

## s0.9.27 – Check existing Windows script profile paths

Read file attributes from the exact filesystem path during profile deployment.
Existing paths, missing directories and reparse points are handled consistently
before any files or scheduled tasks change. No inventory changes are required.

## s0.9.26 – Preserve the Windows Telegraf service display name

Keep the existing service display name during configuration updates. Windows
can ignore a change that only affects capitalization, which previously caused
an unnecessary restart on every run. No inventory changes are required.

## s0.9.25 – Install the SSH password hashing dependency

Include passlib in the controller runtime so security_ssh can hash the
break-glass password. After updating an existing controller, run
`bin/setup-runtime` before retrying the playbook. For an immediate repair
before updating, run `.venv/bin/python -m pip install 'passlib==1.7.4'`
from `/root/ansible`.

## s0.9.24 – Preserve Windows Telegraf performance counters

Configure disk exclusions and structured Windows performance objects through
inventory variables. The Windows VictoriaMetrics output uses the same
ten-second timeout as Linux.

## s0.9.23 – Windows GPO task imports and execution host

Generate immediate Group Policy tasks or carry reviewed native tasks from
hash-pinned exports. The native form retains execution context, item-level
filters and wrapper arguments. A configurable Windows inventory host can
receive the explicitly selected central script profiles.

## s0.9.22 – Windows Fluent Bit transport selection

Allow an explicit UDP transport for migrations from an existing UDP syslog
input. The default remains verified TLS. Select UDP and its port only on
the hosts using that receiver. Verify the test event at the receiver.

## s0.9.21 – Windows private directory checks

Ignore Windows' auto-inheritance marker when comparing an already protected
directory ACL. Changes to the owner, protection or access rules still trigger
a repair. The Fluent Bit deployment can recheck existing private directories
without rewriting their permissions.

## s0.9.18 – Windows LAPS and Windows Checkmk

Inspect AD schema readiness and optionally delegate Windows LAPS to an explicit
reader group on selected OUs. Domain GPO topics accept the reader SID, managed
account, age and separate DSRM choice. Existing GPO links are managed in GPMC.

The Windows Checkmk agent checks the exact site and hostname before registering.
Optional discovery adds new services. The Windows job local check can now
verify and reuse an installed library. Existing deployments can keep their
current settings. Windows foundation 0.2.9, job module 0.6.9.

## 0.9.17 – Security baseline and standard GPO tasks

Use the baseline example to select deterministic Windows and LDAP settings in
private inventory. The offline GPO task builder turns private JSON profiles into
scheduled-task XML or a copy of a clean GPMC seed backup. Scheduled tasks, backups
and links have separate lifecycles. Verify native import and client registration
on a pilot. Upgrading makes the tools and examples available. Select and apply
a profile explicitly to configure any hosts. Windows foundation 0.2.8.

## 0.9.16 – Windows automation and logoff delivery controls

Choose mail and Telegram independently for interactive Windows logoff notices.
Keep SQLite history with both channels off, or turn off the managed logoff task.
Security alarms use the existing host channels. Reapply the security playbook
with the matching signed Windows library if changing logoff delivery. Job module
0.6.8, Windows foundation 0.2.7 and checker 1.5.6. The controller catalog now matches the current
English and German documentation and the associated source hashes.

This release includes Windows access via verified WinRM HTTPS and Kerberos,
signed script profiles, local SQLite, Checkmk, Windows Update and Telegraf.
Host security alerts can use Telegram or the configured SMTP relay. Grouped
GPO profiles support preview and protected backups. Operators link approved
objects separately in Group Policy Management.

Existing stable controllers use the documented verifier bridge before their
first update to this release. Reapply the relevant playbooks to deploy changed
Windows code or settings to selected hosts. Review each Windows profile and
its effective domain policy before rollout.


## s0.9.15 – Locale-independent Telegraf service account check

Validate an existing service against the local name of the Windows SYSTEM SID.
This allows repeated deployments on localized Windows installations. No new
settings are required.

## s0.9.14 – Separate display names for Windows Telegraf instances

Use a distinct display name for each non-default instance. Repeated deployments
report only persistent changes. No new settings are required.

## s0.9.13 – Named Telegraf services on Windows

Use the configured Windows service name in the Telegraf process arguments.
A newly installed or previously stopped service starts with the validated
configuration. Reapply the opt-in Telegraf playbook for an existing managed service.

## s0.9.12 – Windows Update, Telegraf and job status

Add Windows Update search and explicit install modes. Keep the configured
update source by default and verify domain controllers before and after an
install. Add a read-only Windows Telegraf check and an opt-in service
deployment. Resolve Windows job status from the effective library and SQLite
paths. Windows foundation 0.2.6 and job module 0.6.7.

## s0.9.11 – Windows TLS and native security GPO migration

Add explicit Schannel protocols, ordered cipher suites and selected Windows
security registry settings. A new unlinked GPO can inherit settings from a
reviewed same-domain source pinned to its AD and SYSVOL revisions. Existing
GPOs keep their links and are never reimported. Windows foundation 0.2.5.

## s0.9.10 – Source-address SMTP relay

Postfix supports a source-address-authorized relay with a dedicated CA and an
explicit certificate DNS name. The default keeps SMTP authentication. Reapply
the Postfix role to selected clients after provisioning the relay.

Postfix unterstützt die IP-Freigabe mit eigener CA und festem Zertifikatsnamen.
Die Standardkonfiguration verwendet weiter SMTP-Authentifizierung. Nach
Einrichtung des Relays die Postfix-Rolle auf die ausgewählten Clients anwenden.

## s0.9.9 – Use the installed Windows notification paths

Windows security tasks now use the same script, SQLite and state paths as the
installed library, including when a host overrides the standard directories.
Reapply the security playbook to update existing scheduled tasks. Job module 0.6.6.

## s0.9.8 – Check Windows logoff audit before deployment

The preflight lets auditpol create its temporary CSV and cleans it up even in
check mode. It verifies the audit before updating the Windows library. The job
module is 0.6.5. No host variables change.

## s0.9.7 – Accept typed YAML numeric LAPS settings

The GPO planner accepts integer values loaded by ansible-core 2.19 while
continuing to reject booleans and out-of-range settings. Windows foundation
is 0.2.4. No host configuration changes are required.

## s0.9.6 – Windows logoff notices and reusable hardening

Enable Windows interactive logoff notices per host. The signed Windows library
records the completed session in SQLite and queues the configured direct channels.
Windows mail remains opt-in and the outbox retains deliveries across retries.

Build granular domain policies and local Workgroup profiles from the shared
catalog. Approved GPMC templates can initialize new unlinked policy objects.
Workgroup registry changes have protected rollback receipts. Use client tags to
separate explicitly marked workstations from Windows servers. An existing WinRM
GPO can receive a controller-scoped HTTPS rule. The Windows foundation module
is 0.2.3 and the job module is 0.6.4.

## s0.9.5 – Windows security mail is opt-in

Windows security alerts use Telegram by default. Add `mail` to
`script_security_channels` and configure a relay to enable Windows host mail.
The Windows retry worker holds queued deliveries for disabled channels and
resumes them when the channel is re-enabled. Linux and the controller keep
their mail settings. Reapply the security role to update an existing host
configuration. Hosts with signing enabled need a signed bundle of the new library.

## s0.9.4 – Windows profiles and separate job failure delivery

The preflight accepts the Kerberos backend provided by the installed pywinrm
and still requires `kinit`. The pinned runtime can use pywinrm's bundled
authentication module without a separate requests-kerberos installation.

Approved Windows profiles can use the existing job database and a named
scheduled account. A scheduled task can run several profiles in a fixed order,
with a separate job result for each step. SYSVOL shares receive only
manifest-listed PowerShell code.
Selected jobs can send individual failures with per-channel receipts. Their
successful runs remain in the daily summary. The additional schedule starts
only when configured. The job module is 0.6.2.

## s0.9.3 – Separate WinRM DNS names from inventory addresses

WinRM accepts an environment DNS suffix, an explicit inventory name and a
complete host override. The DNS name is used for HTTPS and Kerberos while
Proxmox continues to refresh the inventory IP. Existing controllers can update
the byte-identical resolver via `windows-setup --upgrade-known-resolver --apply`.
With no DNS settings, the existing address is used.

## s0.9.2 – Scoped AD firewall and job monitoring

Active Directory firewall rules use explicit directory, RPC, member and
administration stages with named private network scopes. The standard invocation
previews changes on one domain controller at a time. Managed IDs are distinct
from existing local and GPO rules. Windows Checkmk queries go through the common
PowerShell entry point and support the configured Authenticode workflow.

## s0.9.1 – Windows Kerberos access

Keep the Windows account in the private secrets file. Enabled Kerberos requires
Kerberos for WinRM. Existing controllers can upgrade the known Windows resolver
with `bin/control windows-setup --upgrade-known-resolver` and `--apply`, then
prepare the Debian runtime with `bin/setup-runtime --windows-kerberos`.
See the [Windows access guide](../commands/windows-setup.md).

## s0.9.0 – Windows foundation and immediate host security alerts

The Windows foundation now also includes grouped, unlinked GPO registry hardening
with explicit switches, check-mode comparison and protected recovery backups. The
central signing pipeline accepts independent code bundles for add-ons; CoreDC is
maintained in its own repository and update module. No private host scripts or
SYSVOL exports are published. Native Windows/AD/logon pilots remain outstanding.

Staging source preview: WinRM HTTPS access preparation, separate Windows bootstrap,
portable PowerShell/SQLite APIs, shared schema/mail mapping, Windows event collection,
read-only job/Checkmk views and optional Windows Checkmk MSI rollout. Existing Linux
SSH and job workflows remain available. Job module 0.6.0; checker 1.5.5.

Security events can use a durable local mail/Telegram outbox with per-channel retry.
Ordinary jobs keep the central summary. SMTP authentication and TLS are separate;
an intended internal relay can use authentication none. Enable explicit host security
profiles and migrate each detector to the alarm API before relying on delivery.

Run bin/setup-runtime for pywinrm. Prepare the pinned SQLite executable separately;
it is not shipped in Git. First authenticated Windows/ACL/MSI/signing pilots are pending.
Optional central signing keeps private keys on a configured Windows signer and validates artifacts before execution. AllSigned cannot be bypassed by disabling the integration. Private
business-script migration, Task Scheduler profiles, SYSVOL background/Blackbox integration
and grouped GPO managed-content modules are not complete in this foundation checkpoint. GPO links stay manual.

Older updater allowlists reject the new SQL/PowerShell artifact paths. Use the current
staging checkout installer and its preview/backup/plan-hash flow for the first update;
a Homelab controller uses the matching Homelab installer with this Allgm checkout.
Do not install an Allgm-only profile over an existing Homelab controller. No automatic
host migration, cron replacement or promotion to main is included.

## 0.8.14 – Source-address SMTP relay

Postfix supports a source-address-authorized relay with a dedicated CA and an
explicit certificate DNS name. The default keeps SMTP authentication. Reapply
the Postfix role to selected clients after provisioning the relay.

Postfix unterstützt die IP-Freigabe mit eigener CA und festem Zertifikatsnamen.
Die Standardkonfiguration verwendet weiter SMTP-Authentifizierung. Nach
Einrichtung des Relays die Postfix-Rolle auf die ausgewählten Clients anwenden.

## 0.8.13 – Quiet service observations and Compose builds

Job module 0.5.5 keeps healthy and intentionally inactive systemd snapshots out of new job summaries while retaining status/history and all service problems. Observation provenance is stored additively on import; host configurations and running services do not need changes.

Docker deployment builds local Compose images by default (boolean `docker_compose_build`, optional false). Docker updates pull registry images with bounded retries before building local images and waiting for healthy/running containers. Failed preparation prevents container changes. Existing mandatory checks remain. Private build output is hidden.

## 0.8.12 – English documentation and language selection

The English README now walks through a maintenance run. Catalog pages open in English and include the German text. New installations suggest a language from the locale and accept an explicit choice. Existing controllers without a language preference still use German. The optional `tools/set-controller-language.py` changes just the local language setting and saves a backup.

## Previous releases

### 0.8.11

Fix systemd WorkingDirectory and PIDFile syntax. This release includes job module 0.5.4 and checker 1.5.4, resumable report delivery, recurring cron windows and explicitly selected service profiles. Preview new profiles with `--check`. Migrate a local approval register separately if required.

### s0.8.10

Job module 0.5.3 supports multiple cron windows and per-host or per-job tolerances. Running jobs are reported without being stopped. The service deployment passes role defaults to the library step.

### s0.8.9

Accept numeric time values from Ansible variables when validating service profiles.

### s0.8.8

Job module 0.5.1 can render private JSON from host variables and install a complete library in the service user’s directory. Select the new profile fields explicitly after a pilot.

### s0.8.7

Checker 1.5.4 supports an internal `.local/extensions` register and the established sibling location. Using both blocks migration. Older checkers need the sibling path before rollback.

### s0.8.6

Job module 0.5.0 can deploy private source directories and systemd units by profile. Preview with `--check`; enable, start and restart only through explicit profile fields.

### s0.8.5

Explicitly selected services can report snapshots to SQLite and central summaries. Long-running services, one-shots and optional services are evaluated separately. Units, processes and cron stay under their existing management.

### s0.8.4

Read-only discovery of custom services and timers leaves environment values, configuration bodies and command arguments on each host. Review user services and complex launch commands separately.

### s0.8.3

Pending report channels survive interruptions. An incomplete Ansible query retains the previous cursors so partial results are not treated as complete. No database or scheduling changes are required.

### 0.8.2

Checker 1.5.3 simplifies update, cleanup and feature checks while retaining the CLI, exit codes and JSON format.

### s0.8.2

Checker 1.5.3 previews the same compatible changes to update, cleanup and feature checks.

### 0.8.1

Install, validate and roll back one profile and multiple Git add-ons together. English and German CLI, descriptions and developer guides are available. Checkmk supports native OMD backups. Review the [migration guide](../commands/update-check.md) when upgrading an older controller.

### s0.8.1

English and German architecture and extension guides cover commands, profiles, Git add-ons and local packages. Add-on hooks can use `addon-index` and `addon-verify`.

### s0.8.0

Checkmk migration supports Docker or native OMD backups. Apache source and target paths are configurable, and Docker can skip its final summary pause. Removing obsolete stacks still requires confirmation.

### s0.7.0

Preview a local register migration with `tools/migrate_local_extensions.py --check`. Migration creates a private backup and retains approved hashes. [Register migration](../commands/update-check.md)

### s0.6.0

Select German or English with `--lang` or `controller_lang`. Both languages share sources and checksums. JSON reports add machine-readable status codes.

### s0.5.0

SSS moves into a separate optional add-on. Register an active SSS installation before changing controller versions. [Migration and rollback](../commands/update-check.md)

### s0.4.1

Git add-ons are checked with the base and site profile. The install receipt tracks file ownership and rollback restores it alongside files and module versions.

### s0.4.0

The controller sends email and Telegram reports while hosts keep their local SQLite records and cron. Use `jobs-last --limit TARGET` or `bin/job-status` to inspect results. Pilot the library and explicitly choose a summary schedule. Homelab backups require Homelab 0.3.0.

### 0.3.1

Use `module-versions` or `bin/control update-check --versions` to inspect installed modules. Open a new shell or run `reload` after updating.

### 0.3.0

My first GitHub release. The controller records script job results, handles the first Compose file when stopping stacks and requests privilege escalation for maintenance and root CA distribution.

<details>
<summary>Deutsch · frühere Versionshinweise</summary>

## 0.8.11 – Gültige systemd-Pfadangaben

Diese Freigabe bündelt die Änderungen seit 0.8.2: zentrale Jobberichte setzen offene Versandkanäle nach Abbrüchen fort, bewerten wiederkehrende Cronfenster und können ausdrücklich ausgewählte systemd-Profile samt privaten Dienstordnern verwalten. Enthalten sind Jobmodul 0.5.4 und Controller-Prüfer 1.5.4.

Für bestehende Controller ist keine automatische Host-/Cronumstellung vorgesehen. Neue Dienstprofile zuerst mit privaten Quellen und `--check` prüfen. Ein lokales Freigaberegister bleibt an seinem vorhandenen Ort; eine gewünschte Schema- oder Pfadmigration erfolgt separat mit Vorschau und Sicherung. Siehe [Update und lokale Register](../commands/update-check.md) und [Dienstdeployment](../configurations/systemd-job-deployment.md).

Jobmodul 0.5.4 erzeugt WorkingDirectory und PIDFile ohne Anführungszeichen.
Die erzeugten Dienstdefinitionen werden dadurch von systemd korrekt geladen.
Bestehende Profile behalten ihre Pfade und ausdrücklichen Aktivierungseinstellungen.

## s0.8.10 – Cronfenster und Standardwerte im Dienstdeployment

Jobmodul 0.5.3 wertet mehrere tägliche und häufige Cronfenster korrekt aus.
Fristen lassen sich zentral vorgeben und pro Host, Job oder Eintrag überschreiben.
Lange laufende Jobs bleiben beim nächsten Termin sichtbar. Die Prüfung beendet
keine Prozesse und verändert keine Zeitpläne. Bestehende unvollständige Fenster
bleiben als unkonfiguriert erkennbar.

Das eigenständige Dienstdeployment stellt seine Rollen-Standardwerte auch dem
nachfolgenden Library-Schritt bereit. Root-Owner und -Group müssen nicht zusätzlich
in host_vars wiederholt werden. Vorhandene explizite Benutzer haben weiter Vorrang.

## s0.8.9 – Numerische Zeitwerte in Dienstprofilen

Jobmodul 0.5.2 akzeptiert Ansible-markierte Zahlen für Start-/Stop- und
Neustartzeiten. Boolesche Werte, unendliche und ungültige Zahlen bleiben gesperrt.
Zuvor konnte eine korrekte lokale JSON-/YAML-Profilkonfiguration bei der Vorprüfung
stoppen; vor diesem Fehler wurden keine Dateien oder Dienste verändert.

## s0.8.8 – Private Dienstkonfiguration nach Benutzer

Jobmodul 0.5.1 rendert optionale JSON-Einträge aus Hostvariablen und kann je
Systemd-Profil eine vollständige Library im privaten Benutzerordner installieren.
Dienste benötigen dadurch keine erweiterten Rechte am root-Skriptordner. Bestehende
Profile bleiben unverändert; neue Felder nur nach explizitem Pilot auswählen.

## s0.8.7 – Lokales Zusatzregister im Controllerzustand

Prüfer 1.5.4 erkennt auf ausdrückliche Einrichtung auch `.local/extensions`
innerhalb des Controllers. Der bisherige Nachbarordner bleibt unterstützt.
Schemawechsel, Rücknahme und weitere lokale Paketupdates funktionieren mit beiden
Ablagen; zwei gleichzeitige Register blockieren. Dateiinhalte und Freigabe-SHA
bleiben erhalten. Kein automatisches Verschieben beim Update. Für ältere Prüfer
den Registerordner vor dem Code-Rollback an den Nachbarpfad zurücklegen.

## s0.8.6 – Private Dienstordner und Units per Profil

Jobmodul 0.5.0 ergänzt explizite Quell-/Zielordner mit erhaltenen relativen Pfaden.
Geprüfte private Dateien bleiben außerhalb von Git; systemd-Units entstehen aus
Profilwerten. Das eigenständige Playbook `playbooks/scripts/deploy_systemd.yml`
benötigt kein altes Hostmanifest. Bestehende Listenprofile bleiben status-only.

Für die Nutzung private Profilmanifeste prüfen und zuerst mit `--check` planen.
Aktivieren, Starten oder Neustarten erfolgt ausschließlich durch explizite
Profilfelder. Kein automatischer Altbestandabbau, keine Konfigurationsmigration.
Die bestehende SQLite-Historie und zentralen Berichte bleiben erhalten.

## s0.8.5 – Systemd-Statusprofile im Skript-Deployment

Bestehende Dienste lassen sich ueber zentrale Profile und eine ausdrueckliche
Hostauswahl in lokale SQLite und die zentrale Summary einbinden. Das bestehende
Skript-Deployment verteilt die feste Statuskonfiguration; Zuordnungen werden
nicht aus Skript- oder Unitdateien erraten. Units, MainPID, Starts und Cron bleiben
bei dieser Statusanbindung unveraendert. Dauerlaeufer, Oneshots und optionale
Dienste werden getrennt bewertet; es handelt sich um Momentaufnahmen.

Fuer die Nutzung erst Library und ausgewaehlte Profile bereitstellen. Ohne
Profilauswahl bleibt das bisherige Verhalten erhalten. Bestandsabfrage 0.1.1
behandelt uninstanziierte Vorlagen separat statt als fehlgeschlagene Units.

## s0.8.4 – Custom-systemd-Bestand ohne Secret-Export

Ein eigenständiger lesender Ansible-Sammler findet Custom-/Skriptservices und
zugehörige Timer. Umgebungswerte, Konfigurationsinhalte und Befehlsargumente
bleiben auf dem Host. Ergebnisse liegen ungepackt pro Host vor; komplexe Starts
und Userdienste benötigen weitere Prüfung. Der Sammler ändert keine Units oder
Crons und übernimmt noch keine Schedulerzuordnung automatisch.

## s0.8.3 – Jobberichte nach Abbrüchen fortsetzen

Alle konfigurierten Versandkanäle werden zusammen mit dem Bericht vorgemerkt.
Nach einem Abbruch direkt nach der Mailbestätigung bleibt Telegram offen.
Ein fehlgeschlagener Ansible-Abfragelauf gilt auch bei einzelnen vorhandenen
Antworten als unvollständig; seine Teildaten werden nicht als vollständige
Sammlung übernommen. Der nächste Abruf setzt an den bisherigen Cursorn fort.

Keine Konfigurations- oder Datenbankmigration nötig. Hostjobs und Cron bleiben
unverändert. Zusätzliche Tests decken Abbrüche, Parallelversand, veraltete Abfragen
und die Übernahme vorhandener SQLite-Datenbanken ab.

## 0.8.2 – Controller-Prüfer 1.5.3

Die Prüfungen für Updates, Bereinigung und Feature-Schalter sind leichter zu pflegen. Befehle, Exitcodes und die Struktur der JSON-Berichte bleiben kompatibel. Eine Konfigurationsmigration ist für diesen Patch nicht nötig.

## s0.8.2 – Controller-Prüfer 1.5.3

Die Prüfungen für Updates, Bereinigung und Feature-Schalter sind leichter zu pflegen. Befehle, Exitcodes und die Struktur der JSON-Berichte bleiben kompatibel. Eine Konfigurationsmigration ist für diesen Patch nicht nötig.

## 0.8.1 – Profile, Add-ons und zweisprachige Bedienung

Ein Controller kann ein Standortprofil und mehrere Git-Add-ons gemeinsam installieren, prüfen und zurückrollen. CLI, Beschreibungen und Entwicklerleitfäden gibt es auf Deutsch und Englisch. Checkmk unterstützt native OMD-Backups. Für vorhandene Controller mit dem älteren Checker oder lokalen Freigaben zuerst den [Migrationsweg](https://github.com/v4z00/Ansible-Allgm/blob/main/descriptions/commands/update-check.md#sss-aus-einem-älteren-controller-übernehmen) mit Vorschau und Sicherung verwenden. Der erste Wechsel ist ein manueller Wartungsschritt.

## s0.8.1 – Developer guides / Entwicklerleitfäden

English and German guides cover the controller architecture, custom commands, profiles, Git add-ons and local packages. Add-on authors can create and verify their Git manifests with `addon-index` and `addon-verify`.

Die zweisprachigen Leitfäden zeigen die Architektur und den Weg vom ersten eigenen Befehl bis zum geprüften Zusatzpaket. Die neuen Manifestbefehle lassen sich direkt in Git-Hooks verwenden. Der Cleaner unterscheidet das Einlesen eines Git-Checkouts von einem tatsächlichen Aufrufer lokaler Skripte.

## s0.8.0 – Wählbare Betriebspfade und Backup-Modi

Checkmk sichert vor einer Migration wahlweise im Docker-Container oder direkt mit OMD auf dem Zielhost. Bei Apache sind Quellen, Dateinamen und Ziele einstellbar. Das Docker-Deployment kann die Abschlussanzeige ohne Pause schreiben. Verwaiste Stacks brauchen weiterhin eine bestätigte Löschfreigabe.

Alternative Controllerverzeichnisse werden von Shell, Job-Sammlung und Berichten berücksichtigt. Die bisherigen Befehlsnamen und Playbookpfade, darunter `postfix-queue-clear` und `clear_postfix_que.yaml`, bleiben für vorhandene Cronjobs und direkte Playbook-Aufrufe gültig.

## s0.7.0 – Lokale Freigaben migrieren

Neue Standortpakete verstehen deutsche und englische Dateiköpfe. Für einen
bestehenden Controller zeigt `tools/migrate_local_extensions.py --check` die
anstehende Registermigration an. Beim Übernehmen entsteht eine private
Sicherung. Die freigegebenen Skripte und Archivbelege behalten ihre SHA-256.
Die [Anleitung](../commands/update-check.md#lokales-register-migrieren)
beschreibt Vorschau, Wechsel und Rücknahme.

## s0.6.0 – Deutsch und Englisch auf einem Controller

`bin/control --lang en help` zeigt die englische Hilfe. Dauerhaft lässt sich
die Sprache über `controller_lang` einstellen. Beschreibungen teilen sich in
beiden Sprachen dieselben Quellen und SHA-Prüfsummen. Technische Tasknamen
stehen auf Englisch. JSON-Berichte ergänzen maschinenlesbare Statuscodes.

## s0.5.0 – SSS als eigenes Git-Add-on

Die Basis liefert den SSS-Notfallkoffer jetzt über das optionale Add-on.
Bestehende Installationen mit aktivem SSS brauchen dessen Registrierung vor
dem Wechsel. Der [Migrationsweg](../commands/update-check.md#sss-aus-einem-%C3%A4lteren-controller-%C3%BCbernehmen)
erhält lokale Anpassungen und beschreibt die Rücknahme.

## s0.4.1 – Gemeinsame Updates für Profile und Add-ons

Der Checker prüft registrierte Git-Add-ons zusammen mit der Basis und dem Standortprofil.
Die lokale Installationsquittung hält je Datei fest, welches Modul sie geliefert hat.
Bei einem Rollback werden die Dateien, die Modulversionen und die vorherige Quittung gemeinsam wiederhergestellt.

## s0.4.0 – Zentrale Jobberichte und lokale Statusabfrage

26. November 2026

Telegram und Mail zeigen eine kompakte Zeile je Host/Job mit passendem Symbol;
Details stehen nur unter Fehlern und Warnungen. Allgemeine und getrennte
Vzdump-Berichte sendet der Controller. Hosts arbeiten mit lokaler SQLite und Cron
weiter und erhalten keine Versandzugangsdaten. `jobs-last --limit ZIEL` und der
lokale Helfer `bin/job-status` zeigen den neuesten Zustand je Job. Eigene
Ansible-Ergebnisse und Vorabfehler werden zentral erfasst.

Zum Umstieg zuerst die Hostlibrary in einem Testpfad aktualisieren und anschließend
den Controller mit den bestehenden Kanalwerten und einem ausdrücklichen
Summary-Zeitplan einrichten. Git-Update allein ändert keine Host-Crons.
Homelab-Backups benötigen dazu Homelab 0.3.0.

## 0.3.1 – Versionsanzeige für Controller-Module

`module-versions` zeigt die installierten Controller-Module an. In Skripten funktioniert auch `bin/control update-check --versions`. Nach dem Update eine neue Shell öffnen oder `reload` aufrufen.

## 0.3.0 – Mein Start mit GitHub

24. November 2026

Mit diesem Release fange ich an, die Änderungen an meiner Ansible-Basis auf GitHub festzuhalten. Hier steht künftig, was sich für den Controller ändert.

- Skript-Jobs lassen sich auf dem Controller auswerten. Die Übersicht zeigt Läufe und Ergebnisse.
- Beim Stoppen eines Compose-Projekts verwendet Ansible die erste gemeldete Compose-Datei. Das funktioniert auch bei mehreren Dateien und bei Sonderzeichen im Pfad.
- Die Wartungsplaybooks und die Verteilung der Root-CA fordern die nötigen Rechte an. Der Update-Checker berücksichtigt getrennt installierte Erweiterungen.

</details>
