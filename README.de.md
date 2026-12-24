🇬🇧 [English](README.md) | 🇩🇪 [Deutsch](README.de.md)

# Ansible-Allgm

[Sicherheit und Automatik](SECURITY-BALANCE.md)
· [Controller-Verträge](CONTRACTS.md)

**[Auf Debian 12 oder 13 installieren](INSTALL.de.md)** · Signierte Installation, Update und Rückweg

[![CI (staging)](https://github.com/v4z00/Ansible-Allgm/actions/workflows/ci.yml/badge.svg?branch=staging)](https://github.com/v4z00/Ansible-Allgm/actions/workflows/ci.yml?query=branch%3Astaging)

Dokumentationsstand 17.12.2026: Installation, signiertes Update und Rückweg in
beiden Sprachen erweitert; der zuvor getestete Stable-Stand `v1.1.8` ist keine
Zusage über den Zustand einer konkreten Installation.

23.12.2026 (Staging): Bedienhinweise für Host-Austragung, Update- und
Zertifikatsberichte ergänzt. Für regelmäßige Berichte die gewünschten
Zeitpläne separat konfigurieren und prüfen.

Hallöchen! Hier liegt meine gehärtete Ansible-Controller-Basis für Debian 12 und 13. Sie erzeugt Inventories aus Proxmox, verwaltet Docker-Stacks, bindet Checkmk an und erfasst Jobs lokal in SQLite. Ein optionales Standortprofil und weitere Add-ons nutzen dieselbe SHA-256-Prüfung und denselben Rollback.

## Inhalt

- [Für wen lohnt sich das?](#für-wen-lohnt-sich-das)
- [Ein erster Blick auf den Controller](#ein-erster-blick-auf-den-controller)
- [Architektur und Voraussetzungen](#architektur-und-voraussetzungen)
- [Einstieg](#einstieg)
- [Updates, Rückweg und Diagnose](#updates-rückweg-und-diagnose)
- [Sicherheit](#sicherheit)
- [Sprache im Bestand](#sprache-im-bestand)
- [Weitere Projekte](#weitere-projekte)
- [Windows-Automatisierung](#windows-automatisierung)

Anleitungen: [Installation](INSTALL.de.md) · [Architektur](ARCHITECTURE.de.md) · [Erweiterungen](EXTENDING.de.md).

Windows-Hosts lassen sich über [windows-base](descriptions/commands/windows-base.md)
einrichten. [base-all](descriptions/commands/base-all.md) bedient beide Plattformen
nach Inventory-Gruppe. DC-GPO-Hardening bleibt ein
[eigener Befehl](descriptions/commands/windows-gpo.md).

## Für wen lohnt sich das?

Ich nutze die Basis für wiederkehrende Wartung auf mehreren Hosts. Sie passt zu IT-Dienstleistern, internen IT-Teams und größeren Proxmox- oder Docker-Homelabs, wenn man wissen will, welcher Stand läuft, was ein Job gemacht hat und wie man ein Update zurücknimmt. Für drei Raspberry Pis ist der ganze Controller meist zu groß. Einzelne Rollen, die Bash-Bibliothek und der SSS-Notfallkoffer lassen sich auch für sich nutzen. [Rollen](roles/) · [Skriptbibliothek](artifacts/script-library/) · [SSS-Notfallkoffer](https://github.com/v4z00/Ansible-SSS)

[Betrieb im Team und für Kunden](descriptions/configurations/team-und-kunden.md)

## Ein erster Blick auf den Controller

`my-help` zeigt die Befehle. Mit `my-help base` oder `bin/control base`
startest du direkt. Fehlt im Terminal das Ziel, fragt Control danach und
zeigt vor dem Start den fertigen Aufruf zum Kopieren, auch für Cron.
Mit einem angegebenen Ziel startet der Befehl direkt. Für die
Aktionsauswahl gibt es weiterhin `bin/control menu`.

Angenommen, du willst eine Gruppe Debian-Gäste warten. Im Controller-Verzeichnis kannst du zuerst nachsehen, was installiert ist und welche Befehle bereitstehen:

```sh
bin/control module-versions
bin/control list
bin/control --lang de help
```

Das Inventory liefert die Ziele. Die Befehlsregistrierung verbindet eine Aktion mit dem passenden Skript oder Playbook. Der Katalog beschreibt die Parameter, damit dieselbe Aktion auch in der TUI funktioniert. Beim Baseline-Lauf wählst du zum Beispiel gezielt eine Inventory-Gruppe oder ausdrücklich alle Hosts. [Baseline und Zielauswahl](descriptions/commands/base.md)

[Skriptbackup und Jobsammlung je Host](descriptions/commands/host-participation.md#kurzbedienung) lassen sich per TUI, CLI oder direkt in den privaten Ansible-Variablen unabhängig pflegen.

[Host austragen](descriptions/commands/host-retire.md#kurzbedienung) beginnt
mit einer Vorschau für genau einen Host. Der
[Update-Bericht](descriptions/commands/update-report.md#kurzbedienung) zeigt
verfügbare Updates und Neustartbedarf; der
[Zertifikatsbericht](descriptions/commands/certificate-report.md#kurzbedienung)
prüft öffentliche Zertifikate und Sperrlisten. Beide Berichte lassen sich
[freiwillig einplanen](CONTRACTS.md#optional-controller-schedules).

| Verzeichnis | Was du dort findest |
| --- | --- |
| [playbooks/](playbooks/) und [roles/](roles/) | Wartung, Zertifikatsverteilung und Updates von Docker-Stacks. |
| [bin/control.d/](bin/control.d/) und [descriptions/](descriptions/) | Registrierte Befehle und die dazugehörigen Bedienhinweise. |
| [examples/first_run/](examples/first_run/) | Vorlagen für ein neues Inventory und die lokalen Einstellungen. Die echten Host- und Gruppenvariablen liegen auf dem Controller. |
| [artifacts/script-library/](artifacts/script-library/) | Funktionen und Jobberichte für eigene Skripte. |

Vor einem Update vergleichst du die installierten Module mit den signierten Releases im Stable-Kanal über `bin/control update-check --remote`. Nach Prüfung der Vorschau kannst du den Wechsel mit `--apply` auslösen.

## Architektur und Voraussetzungen

Die Basis verwaltet den ausgelieferten Controller-Code; ein optionales
Standortprofil und unabhängig versionierte Add-ons besitzen eigene Zuständigkeiten.
Private Inventories, Hostvariablen, Geheimnisse und lokale Erweiterungen bleiben
vom ausgelieferten Code getrennt und benötigen eigene Sicherungen. Die
[Architektur](ARCHITECTURE.de.md) erklärt Ebenen und Installationsbelege.

| Pfad | Zweck |
|---|---|
| [bin/](bin/) | Controller-Befehle, Registry und Installer-Einstiege |
| [config/](config/) | Mitgelieferte Konfigurationsressourcen |
| [playbooks/](playbooks/) | Ansible-Abläufe |
| [roles/](roles/) | Wiederverwendbare Ansible-Rollen |
| [tools/](tools/) | Werkzeuge für Releases, Sprache und lokale Erweiterungen |
| [update_check/](update_check/) | Update-Checker und Verifikation |
| [examples/](examples/) | Beispielkonfiguration und Inventory, keine produktiven Secrets |
| [artifacts/script-library/](artifacts/script-library/) | Gemeinsame Shell-Funktionen und Jobberichte |

Debian 12 oder 13, Root-Rechte für die Installation sowie unabhängig
bereitgestellten und rootgeschützten Release-Bootstrap, Richtlinie und öffentliche
Schlüssel verwenden. Zuerst die Debian-Pakete aus der
[Installationsanleitung](INSTALL.de.md#einmalig-vorbereiten) bereitstellen.
Der Installer benötigt HTTPS zu Release-Quelle und Laufzeitabhängigkeiten; der
Zielzugriff hängt von Inventory und Transport ab. Rechte und Zielauswahl auf
die freigegebene Aufgabe begrenzen. Windows-Zugang separat einrichten und
prüfen. Ein privates Add-on kann eine geschützte Token-Datei benötigen.

## Einstieg

Auf einem frischen System zuerst die [Debian-Pakete vorbereiten](INSTALL.de.md#einmalig-vorbereiten)
und [Bootstrap und Launcher aus dem signierten Release bereitstellen](INSTALL.de.md#signierten-bootstrap-und-launcher-bereitstellen).
Dann den verifizierten Launcher aufrufen. Das Beispiel installiert Stable
`v1.2.2` in ein neues isoliertes Ziel; es ist keine Simulation:

```bash
sudo bash /usr/local/lib/ansible-controller/install-debian.sh \
  --version 1.2.2 --target /root/allgm-test --lang de
cd /root/allgm-test
bin/control module-versions
bin/control list
bin/control update-check --check --offline
bin/control doctor
```

Standardziel ist `/root/ansible`; einen eigenen absoluten Pfad ohne Ziel-Symlink
wählen. Bereits belegte Ziele werden zunächst nur vorgeschlagen. Die öffentliche
Quelle benötigt kein Token. Ein einzeln bezogener Launcher muss gegen eine
unabhängig gelieferte Prüfsumme geprüft werden. Installation und Laufzeitaufbau
brauchen normalerweise Netz. Für einen Debian-Host ohne Netz den
[Offline-Pfad](INSTALL.de.md#offline-installieren) verwenden; das Release-Bundle
allein enthält keine Debian-Pakete, Wheels oder Collections.
Für ein signiertes Release mit `first-run` siehe [geführten Erstlauf](INSTALL.de.md#geführter-erstlauf).
Bei bestehenden Controllern zuerst das Migrationsverfahren lesen.

Der Launcher unterstützt `--branch`, `--tag` oder `--version`, `--lang`,
`--target`, `--https-proxy`, `--update` und `--apply PLAN_SHA256`; Kombinationen
und Vertrauensanforderungen stehen in der [Optionstabelle](INSTALL.de.md#optionen).
Beispielsweise legt `--version 1.1.8` den Stable-Tag `v1.1.8` fest. Für ein fest
gewähltes Staging-Release verwende `--branch staging --tag staging/vX.Y.Z-test.N`
und stelle das Staging-Vertrauen unabhängig bereit. Bei einer festen Auswahl
mit `--tag` oder `--version` prüft der Launcher zusätzlich, ob der Commit des
Tags vom gewählten Branch aus erreichbar ist. Der reguläre Update-Checker
wählt signierte Tags nach Kanal.
Release-, installierte Modul- und separat installierte Ansible-Version sind
nicht gleichzusetzen. Letztere zeigt `ansible --version`.

Bestehende Controller verwenden ohne Vorgabe Deutsch. Die Sprachpriorität ist
`--lang`, `CONTROLLER_LANG`, `controller_lang` in lokalen Einstellungen, dann
Deutsch. Für Englisch etwa `CONTROLLER_LANG=en` oder `bin/control --lang en help`
nutzen. `--https-proxy` akzeptiert eine zugangsdatenfreie HTTPS-Proxy-URL oder
einen lokalen HTTP-CONNECT-Endpunkt; `https_proxy` und `HTTPS_PROXY` werden an
den Laufzeitaufbau weitergereicht, `NO_PROXY`/`no_proxy` können ihn beeinflussen.
Details stehen beim [Proxyverfahren](INSTALL.de.md#installation-über-https-proxy).

Entwickelt und getestet wird auf dem Branch `staging`. Der Installer und geplante Updates wählen standardmäßig signierte Releases aus dem Stable-Kanal. [Architektur](ARCHITECTURE.de.md) · [Eigene Erweiterungen](EXTENDING.de.md) · [Changelog](descriptions/releases/allgm.md) · [GitHub-Releases](https://github.com/v4z00/Ansible-Allgm/releases)

## Updates, Rückweg und Diagnose

Private Inventories, Einstellungen, Secrets, Betriebsdaten und lokale
Erweiterungen separat sichern. Bei Migration oder Rücknahme eingerichtete
automatische Updates pausieren. Im installierten Verzeichnis zeigt
`bin/control update-check --remote` signierte Stable-Releases registrierter
Module. Versionen, Zuständigkeiten und Konflikte prüfen, bevor
`bin/control update-check --apply` Dateien ändert. Für Staging bei beiden
Aufrufen `--staging` ergänzen und vorher das zugehörige Vertrauen bereitstellen.
Bei geändertem Plan oder Vertrauen eine neue Vorschau erstellen. Der Updateweg
des Installers benötigt stattdessen den geprüften Plan-Hash; siehe
[Installation](INSTALL.de.md#prüfen-aktualisieren-und-zurückrollen).

Die ausgegebene Backup-ID aufbewahren. `bin/control update-check --rollback BACKUP_ID`
stellt Code und vorherigen Beleg wieder her und **schreibt auch mit `--json`**.
Separat gehaltene Daten stellt er nicht wieder her. Release-Historie und
Kompatibilität vor Wiederaufnahme der Automatik prüfen. Eine lokale Hashprüfung
ist offline mit `bin/control update-check --check --offline` möglich.
Bei Fehlern die Meldung gezielt prüfen: fehlendes Vertrauen oder ungültige
Signaturen erfordern unabhängig geprüfte Richtlinie und Schlüssel; Netzwerkfehler
DNS, TLS und Proxy; geänderte verwaltete Dateien oder belegte Ziele eine bewusste
Konfliktlösung und neue Vorschau. Signaturprüfung niemals umgehen. Siehe
[Update-Handbuch](descriptions/commands/update-check.md).

## Sicherheit

Release-Tags werden mit unabhängig bereitgestelltem Vertrauen geprüft;
SHA-256-Dateiprüfungen allein authentifizieren keine Quelle. Signaturschlüssel
bleiben außerhalb des Controllers, lokale Geheimnisse und Backups geschützt.
Vor ausführenden Befehlen Inventory und Zielbegrenzung prüfen. Öffentliche
Allgm-Downloads brauchen keinen PAT. Für eine private Kopie nur einen kurzlebigen
Fine-grained-PAT für das eine Repo mit Contents: Read-only verwenden und wie in
der [Installation](INSTALL.de.md#privater-launcher-bezug) verdeckt eingeben;
keine Tokens in URLs, Argumenten, Historie oder Logs. Private Add-ons nutzen
stattdessen tatsächlich eine geschützte externe Token-Datei, deren Pfad bei
Bedarf gespeichert wird. Siehe [SECURITY.md](SECURITY.md).

## Sprache im Bestand

Ohne Sprachvorgabe verwendet der Controller weiter Deutsch. Für einen einzelnen Aufruf reicht zum Beispiel `bin/control --lang en help`. Um Deutsch ausdrücklich zu speichern, gibt es den [Sprachhelfer](tools/set-controller-language.py). Er zeigt auf Wunsch eine Vorschau und sichert die vorhandene Datei vor der Änderung.

```sh
.venv/bin/python tools/set-controller-language.py --check
.venv/bin/python tools/set-controller-language.py
```

## Weitere Projekte

| Projekt | Aufgabe |
|---|---|
| [Ansible-Allgm](README.de.md) | Controller-Basis, Inventar und signierte Updates |
| [Ansible-Homelab](https://github.com/v4z00/Ansible-Homelab/blob/main/README.de.md) | Ergänzende Infrastrukturrollen für den Controller |
| [Ansible-TUI](https://github.com/v4z00/Ansible-TUI/blob/main/README.de.md) | Terminaloberfläche, Katalog und Aufträge |
| [Ansible-SSS](https://github.com/v4z00/Ansible-SSS/blob/main/README.de.md) | Geheimnisteilung als eigenes Projekt oder Add-on |
| [Windows-Core-DC](https://github.com/v4z00/Windows-Core-DC/blob/main/README.de.md) | PowerShell-Werkzeuge für Domänencontroller |
| [V4Z00-Mail-Relay](https://github.com/v4z00/V4Z00-Mail-Relay/blob/main/README.de.md) | SMTP-Relay mit Postfix und Compose (WIP) |

Ich programmiere nur selten selbst und entwickle das Projekt mit KI-Unterstützung. Wenn etwas bei dir anders läuft, schreib mir gern ein Issue mit Befehl, Version und erwartetem Ergebnis. Damit kann ich den Fehler nachstellen. [Issues](https://github.com/v4z00/Ansible-Allgm/issues) · [MIT-Lizenz](LICENSE)

## Windows-Automatisierung

Mit dem Windows-Zugang und dem lesenden Verbindungscheck beginnen. Die Windows-Rollen unterstützen signierte PowerShell-Skripte, SQLite-Jobstatus, Checkmk, Windows Update und Telegraf. Sicherheitsalarme versendet der Host direkt. Windows-Abmeldemeldungen haben eigene Versandoptionen. [Windows-Zugang](descriptions/commands/windows-setup.md) · [Verbindungscheck](descriptions/commands/windows-check.md) · [Sicherheitsalarme](descriptions/configurations/security-alerts.md)

Registry-Einstellungen und Sicherungen für das GPO-Basishardening lassen sich in der Vorschau prüfen. GPO-Verknüpfungen werden in der Gruppenrichtlinienverwaltung gesetzt. Windows-Core-DC ist ein eigenständiges Add-on mit eigener Updatequelle. [GPO-Hardening](descriptions/commands/windows-gpo.md) · [Windows-Core-DC](https://github.com/v4z00/Windows-Core-DC)

Gemeinsame Zustellung für Mail, ntfy und Telegram einrichten. [Benachrichtigungseinstellungen](descriptions/configurations/notifications.md)
