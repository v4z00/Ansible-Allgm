🇬🇧 [English](INSTALL.md) | 🇩🇪 [Deutsch](INSTALL.de.md)

# Ansible-Allgm auf Debian installieren

[Zurück zur README](README.de.md) · [Architektur](ARCHITECTURE.de.md) · [Erweiterungen](EXTENDING.de.md)

## Inhalt

- [Einmalig vorbereiten](#einmalig-vorbereiten)
- [Installation aus geprüftem Checkout](#installation-aus-geprüftem-checkout)
- [Launcher einzeln beziehen](#launcher-einzeln-beziehen)
- [Optionen](#optionen)
- [Installation über HTTPS-Proxy](#installation-über-https-proxy)
- [Prüfen, aktualisieren und zurückrollen](#prüfen-aktualisieren-und-zurückrollen)
- [Privater Launcher-Bezug](#privater-launcher-bezug)
- [Fehlersuche und Migration](#fehlersuche-und-migration)

## Einmalig vorbereiten

Debian 12 oder 13 und Root-Rechte beziehungsweise `sudo` verwenden. Die Debian-Pakete
`ca-certificates`, `curl`, `git`, `openssh-client`, `python3`, `python3-venv`,
`python3-yaml`, `rsync` und `jq` müssen bereits installiert sein; fehlende Pakete
separat bereitstellen. Der Debian-Launcher führt kein APT aus, richtet keinen
Update-Cronjob ein und startet den Host nicht neu.

Bootstrap und öffentliche Release-Richtlinie unabhängig authentifiziert
bereitstellen, nicht aus derselben ungeprüften Quelle wie den Launcher. Die
Vertrauensbasis unter `/usr/local/lib/ansible-controller/` sowie Richtlinie und
öffentliche Schlüssel unter `/etc/ansible-controller/release-trust/` wie in
[Signierte Releases](descriptions/configurations/signed-releases.md#provision-controller-trust)
beschrieben rootgeschützt installieren. Der Launcher liefert keine vertrauenswürdigen
Schlüssel und ändert sie nicht. Den Launcher nur aus geprüftem Checkout verwenden
oder mit unabhängig bezogenem SHA-256 verifizieren.

## Installation aus geprüftem Checkout

Im Verzeichnis des geprüften Launchers:

```bash
sudo bash ./install-debian.sh --lang de
```

Das ist eine tatsächliche Installation, keine Vorschau. Das Standardziel ist
`/root/ansible`. Für einen isolierten Ersttest kann `--target /root/allgm-test`
ergänzt werden. Ein bereits belegtes Ziel führt standardmäßig zur Vorschau.
Der öffentliche Bezug benötigt kein Token.

## Launcher einzeln beziehen

In Bash `COMMIT_SHA` und `LAUNCHER_SHA256` vorab mit dem vollständigen Commit
und dem über einen unabhängigen vertrauenswürdigen Kanal erhaltenen Hash setzen.
Ein Hash aus demselben ungeprüften Download authentifiziert den Launcher nicht.

```bash
(
  set -euo pipefail
  umask 077
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  curl -q --proto '=https' --fail --silent --show-error \
    "https://raw.githubusercontent.com/v4z00/Ansible-Allgm/${COMMIT_SHA}/install-debian.sh" \
    --output "$work/install-debian.sh"
  printf '%s  %s\n' "$LAUNCHER_SHA256" "$work/install-debian.sh" | sha256sum --check
  chmod 700 "$work/install-debian.sh"
  sudo bash "$work/install-debian.sh" --lang de
)
```

TLS schützt den Transport; die unabhängig gelieferte Prüfsumme bindet die
konkreten Launcher-Bytes an die geprüfte Freigabe.

## Optionen

| Option | Wirkung |
|---|---|
| `--branch main` | Standard: Stable-Auswahl des unabhängigen Bootstraps. |
| `--branch staging` | Separater signierter Testkanal; eigene Vertrauensrichtlinie und isoliertes Ziel verwenden. |
| `--tag vX.Y.Z` / `--version X.Y.Z` | Festes Stable-Release; `--version` gilt nur für `main`. Bei `--tag` kann ein anderer Branch angegeben werden, der den Tag-Commit enthalten muss. |
| `--branch staging --tag staging/vX.Y.Z-test.N` | Genaues signiertes Staging-Release. |
| `--target /absoluter/pfad` | Eigenes Ziel; Standard `/root/ansible`. Kein Symlink als Ziel. |
| `--lang de` / `--lang en` | Sprache für die Erstinstallation; vorhandene lokale Einstellungen bleiben erhalten. |
| `--https-proxy URL` | `https://HOST[:PORT]` oder lokaler CONNECT-Endpunkt `http://127.0.0.1:PORT`, ohne Zugangsdaten, Pfad oder Query. |
| `--update [--apply PLAN_SHA256]` | Bestand zunächst vorschlagen, mit exakt geprüftem Plan-Hash übernehmen. |

Ein ungetaggter Branch-Commit ist kein Release. Für einen expliziten Tag lädt der
Launcher Git-Objekte in ein privates temporäres Verzeichnis und übergibt ein
Bundle mit genau diesem Tag. Der Bootstrap prüft Signatur, Kanal, Mindestversion
und Manifest, bevor der Installer startet. Beispiel für den geprüften Stable-Stand
`v1.1.8`: `--version 1.1.8`; diese Release-Version ist nicht die Version der
Ansible-CLI oder eines separat installierten Add-ons.

## Installation über HTTPS-Proxy

Die explizite Option setzt den Git-Proxy für den gepinnten Abruf und reicht
`https_proxy`/`HTTPS_PROXY` für die Laufzeitinstallation weiter. Der Git-Abruf
ignoriert dabei geerbte Git-Konfiguration und Git-Umgebungsüberschreibungen.
System-Zertifikatsspeicher für Proxy und Ziele vorbereiten; `NO_PROXY`/`no_proxy`
der Root-Umgebung darf benötigte Ziele nicht ausnehmen.

Bei `v1.1.8` kann pip einen TLS-Proxy nutzen, der Collection-Downloader mit
Python `urllib.request` sendet aber auch bei `https://` einen unverschlüsselten
CONNECT an den Proxy. Für einen reinen TLS-Proxy eine freigegebene lokale
TLS-Weiterleitung verwenden, beispielsweise mit bereits installiertem `stunnel`:

```ini
foreground = yes
[allgm-https-proxy]
client = yes
accept = 127.0.0.1:18080
connect = proxy.example.org:8443
CAfile = /etc/ssl/certs/ca-certificates.crt
verifyChain = yes
checkHost = proxy.example.org
sni = proxy.example.org
```

Die Konfiguration mit der tatsächlichen Proxyadresse versehen und in einer
separaten Sitzung `stunnel /path/to/proxy.conf` starten. Nur die lokale
CONNECT-Strecke ist unverschlüsselt; TLS zu Proxy und Ziel bleibt geprüft.
Danach im geprüften Checkout:

```bash
sudo bash ./install-debian.sh --version 1.1.8 --target /root/allgm-test \
  --lang de --https-proxy http://127.0.0.1:18080
```

Der gepinnte Git-Abruf benötigt `github.com`, die Laufzeit zusätzlich
`pypi.org`, `files.pythonhosted.org`, `galaxy.ansible.com` und den beobachteten
Galaxy-Artefakt-Redirect `ansible-galaxy-ng.s3.dualstack.us-east-1.amazonaws.com`,
jeweils über HTTPS. Launcher gegebenenfalls zuvor geprüft bereitstellen.

## Prüfen, aktualisieren und zurückrollen

Nach einer Installation im isolierten Ziel, sonst den tatsächlichen Pfad einsetzen:

```bash
cd /root/allgm-test
bin/control module-versions
bin/control list
bin/control update-check --check --offline
```

Ein erneuter Aufruf gegen ein belegtes Ziel ist eine Vorschau und erhält
Inventory, lokale Einstellungen und unbekannte Dateien. Vor Updates alle lokalen
Konfigurationen, Secrets und Betriebsdaten separat sichern. Für einen reinen
Basiscontroller im Verzeichnis des geprüften Launchers zunächst:

```bash
sudo bash ./install-debian.sh --target /root/allgm-test --update
```

Plan und Konflikte prüfen. Erst danach `PLAN_SHA256` durch den ausgegebenen,
vollständig geprüften Hash ersetzen und mit denselben Branch-/Tag-Optionen:

```bash
sudo bash ./install-debian.sh --target /root/allgm-test --update --apply PLAN_SHA256
```

Die ausgegebene Backup-ID aufbewahren. Aus dem Ziel stellt
`bin/control update-check --rollback BACKUP_ID` Controller-Code, vorherigen
Beleg und `versions.txt` zurück. Das schreibt Dateien, **auch mit JSON-Ausgabe**,
und ist keine Vorschau. Getrennte Betriebsdaten stellt es nicht wieder her.
Automatische Updates zuvor pausieren und Release-Historie sowie Kompatibilität
vor Wiederaufnahme prüfen. Bei Profilen oder Add-ons alle registrierten Module
mit dem installierten `bin/control update-check` oder dem
[signierten Migrationsverfahren](descriptions/configurations/signed-releases.md)
berücksichtigen. Scheitert nur die initiale Laufzeitinstallation nach dem
Code-Rollout, Release offline prüfen und im Ziel `bin/setup-runtime` erneut starten.

## Privater Launcher-Bezug

Nur für eine private Distributionskopie einen kurzlebigen Fine-grained-PAT
verwenden, ausschließlich für das betreffende Repository mit **Contents:
Read-only**. In der Download-Subshell oben `REPOSITORY` auf `owner/repo` setzen
und den öffentlichen `curl` durch die folgenden Zeilen ersetzen; Hashprüfung,
`chmod` und Ausführung folgen nach dem Löschen der Variable. Interaktives
Bash-Terminal verwenden:

```bash
set +a +x +v
unset GH_TOKEN
read -rsp 'GitHub token (Contents: Read-only): ' GH_TOKEN </dev/tty
printf '\n' >&2
[[ $GH_TOKEN =~ ^[A-Za-z0-9_]+$ ]] || exit 2
printf 'Authorization: Bearer %s\n' "$GH_TOKEN" |
  curl -q --proto '=https' --fail --silent --show-error \
    --header @- --header 'Accept: application/vnd.github.raw' \
    "https://api.github.com/repos/${REPOSITORY}/contents/install-debian.sh?ref=${COMMIT_SHA}" \
    --output "$work/install-debian.sh"
unset GH_TOKEN
```

Das Token nicht in URL, Argumente, Dateien, Git-Konfiguration, Shell-Historie
oder Logs schreiben. Es dient hier nur dem Launcher-Download; der Launcher bezieht
Allgm weiterhin öffentlich. Private Add-ons benötigen dagegen tatsächlich eine
separat geschützte externe Token-Datei: `install.sh --help` nennt
`--addon-token-file NAME=PATH` und `--addon-url NAME=HTTPS_URL`. Der Pfad kann in
`versions.txt` stehen. Datei mit Modus `0600` außerhalb von Git halten und nach
lokaler Richtlinie entfernen oder rotieren. `install.sh` setzt den unabhängig
bereitgestellten Bootstrap ebenfalls voraus; es ersetzt keine Vertrauensbasis.

## Fehlersuche und Migration

- **Paket, Debian-Version oder Root-Recht fehlt:** gemeldete Voraussetzung separat
  herstellen; der Launcher prüft Debian 12/13 und Root-Rechte.
- **Bootstrap fehlt, Signatur ungültig, Schlüssel widerrufen oder Mindestversion
  verletzt:** anhalten und unabhängig bereitgestellte Vertrauensbasis, Kanal,
  Schlüssel und Release-Historie prüfen. Prüfung nicht umgehen. Staging benötigt
  eine eigene Richtlinie.
- **Netzwerk oder Proxy:** DNS, Zertifikate, HTTPS-Ziele, expliziten Proxy und
  `NO_PROXY` prüfen; für die Besonderheit von v1.1.8 die obige
  CONNECT-Weiterleitung beachten. Keine Proxy-Zugangsdaten als Option übergeben.
- **Konflikt oder geänderter Plan:** lokale Daten sichern, gemeldete Dateien und
  Zuständigkeiten prüfen, Konflikt bewusst lösen und neue Vorschau erstellen.
  Inventory und Einstellungen nicht zum Erzwingen überschreiben.
- **Controller bis einschließlich 1.0.x:** vorhandenen automatischen Updater
  pausieren, bevor er unsignierten Code bezieht. Vertrauen unabhängig einrichten,
  Daten sichern und den vertrauenswürdigen Bootstrap mit `--update`, danach mit
  geprüftem `--update --apply PLAN_SHA256` ausführen. Siehe
  [Release-Vertrauen](descriptions/configurations/signed-releases.md#deutsch)
  und [Update-Handbuch](descriptions/commands/update-check.md).
