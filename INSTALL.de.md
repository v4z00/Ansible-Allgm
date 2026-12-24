🇬🇧 [English](INSTALL.md) | 🇩🇪 [Deutsch](INSTALL.de.md)

# Ansible-Allgm auf Debian installieren

[Zurück zur README](README.de.md) · [Architektur](ARCHITECTURE.de.md) · [Erweiterungen](EXTENDING.de.md)

## Inhalt

- [Einmalig vorbereiten](#einmalig-vorbereiten)
- [Signierten Bootstrap und Launcher bereitstellen](#signierten-bootstrap-und-launcher-bereitstellen)
- [Installation aus geprüftem Checkout](#installation-aus-geprüftem-checkout)
- [Launcher einzeln beziehen](#launcher-einzeln-beziehen)
- [Optionen](#optionen)
- [Installation über HTTPS-Proxy](#installation-über-https-proxy)
- [Offline installieren](#offline-installieren)
- [Geführter Erstlauf](#geführter-erstlauf)
- [Shell-Vervollständigung](#shell-vervollständigung)
- [Prüfen, aktualisieren und zurückrollen](#prüfen-aktualisieren-und-zurückrollen)
- [Privater Launcher-Bezug](#privater-launcher-bezug)
- [Fehlersuche und Migration](#fehlersuche-und-migration)

## Einmalig vorbereiten

Debian 12 (Bookworm) oder 13 (Trixie) mit administrativem Zugang verwenden.
Debian-signierte Paketquellen für die installierte Suite oder einen geprüften
Offline-Pool derselben Suite bereitstellen. Paketlisten aktualisieren und den
Plan prüfen:

```bash
(
  set -e
  packages=(ca-certificates curl git openssh-client python3 python3-venv python3-yaml rsync jq)
  sudo apt-get update
  sudo apt-get -s --no-upgrade --no-remove --no-install-recommends install "${packages[@]}"
  read -r -p 'Nach Prüfung von Quellen, Paketplan und Hooks mit yes bestätigen: ' approval
  [ "$approval" = yes ] || exit 1
  sudo apt-get --no-upgrade --no-remove --no-install-recommends install "${packages[@]}"
)
```

Quelle, Versionen, verfügbare Pakete und Dienst-Hooks prüfen. Bei geplanten
Upgrades oder Entfernungen anhalten und diese getrennt klären. Der Block
fährt erst nach `yes` fort; auch die abschließende APT-Abfrage prüfen.
Der Debian-Launcher prüft alle neun Pakete und stoppt, wenn eines fehlt.
Beim direkten Aufruf von `release_bootstrap.py` oder `install.sh` kann der
nachgelagerte `bin/install-controller` auf einem frischen Debian-Ziel
`apt-get update` und `apt-get install` ausführen. Für beide Einstiegspfade
dieselben Voraussetzungen vorher installieren, damit im direkten Pfad kein
Paketabruf während der Installation nötig ist.

## Signierten Bootstrap und Launcher bereitstellen

Das Beispiel bindet den Bezug an das signierte Stable-Release `v1.2.2`.
Zuerst den **öffentlichen** Stable-Signaturschlüssel über den unabhängig
authentifizierten Bereitstellungskanal beziehen und den absoluten Dateipfad
bei der Abfrage eingeben (oder `ALLGM_STABLE_KEY` setzen). Die aktuell zugelassenen Stable- und
Staging-Fingerabdrücke über denselben vertrauenswürdigen Kanal bestätigen.
Die Werte im Beispiel gehören zu diesem Release. Ein Schlüssel aus dem noch
ungeprüften Git-Baum begründet kein Vertrauen.

Den Block in Bash ausführen. Ist Debian offline, die Quelle auf einem
vertrauenswürdigen Arbeitsplatz mit Netz prüfen und die verifizierten Dateien
samt Ein-Tag-Bundle über den authentifizierten Kanal übertragen. Dazu auf
dem Arbeitsplatz `ALLGM_BOOTSTRAP_OUT` und `ALLGM_BUNDLE_OUT` auf freie
absolute Pfade setzen. Der Block exportiert dann die geprüften Dateien, ohne
den Arbeitsplatz zu provisionieren. Auf Debian `bootstrap` wie unten setzen
und die drei `sudo`-Zeilen mit der geprüften Kopie ausführen (anstelle von
`"$work/bootstrap/."` deren Verzeichnis mit abschließendem `/.` einsetzen).
Einen bereits provisionierten Bootstrap nach Versions- und Datei-Abgleich
weiterverwenden; mit diesem Beispiel nicht überschreiben.

```bash
(
  set -euo pipefail
  umask 077
  if [[ -z ${ALLGM_STABLE_KEY:-} ]]; then
    read -r -p 'Absoluter Pfad zum unabhängig bezogenen Stable-Public-Key: ' ALLGM_STABLE_KEY
  fi
  [[ $ALLGM_STABLE_KEY = /* ]]
  stable='SHA256:QkWqD4undjb5t1x/tvhLJ3P60xP5sni8/oDJS4Z/jFI'
  staging='SHA256:VFET3/tT9B/c5mpVH02zNvAsltP7Tz8eHMbqPBMeupw'
  fingerprint() { ssh-keygen -lf "$1" | awk 'NR == 1 {print $2}'; }
  test "$(fingerprint "$ALLGM_STABLE_KEY")" = "$stable"
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  awk 'NR == 1 && $1 == "ssh-ed25519" && NF >= 2 {
    print "ansible-controller-release namespaces=\"git\" " $1 " " $2; ok=1
  } END { exit !ok }' "$ALLGM_STABLE_KEY" > "$work/allowed-signers"
  ref=refs/tags/v1.2.2
  git init -q "$work/release"
  git -C "$work/release" fetch --no-tags https://github.com/v4z00/Ansible-Allgm.git "$ref:$ref"
  git -C "$work/release" -c gpg.format=ssh \
    -c gpg.ssh.allowedSignersFile="$work/allowed-signers" verify-tag "$ref"
  test "$(git -C "$work/release" rev-parse "$ref")" = 931d91fb1947d88ed46d8f74f2a74f7c120a843e
  test "$(git -C "$work/release" rev-parse "$ref^{commit}")" = 48af03adfcb8f9ffba3315f369efe9e1de8afaa0

  mkdir "$work/bootstrap"
  git -C "$work/release" archive "$ref^{commit}" \
    install-debian.sh tools/release_bootstrap.py tools/release_trust.py \
    tools/release_policy.py tools/release-publishers scripts/controller_i18n.py lib/i18n |
    tar -xf - -C "$work/bootstrap"
  test "$(fingerprint "$work/bootstrap/tools/release-publishers/stable.pub")" = "$stable"
  test "$(fingerprint "$work/bootstrap/tools/release-publishers/staging.pub")" = "$staging"
  if [[ -n ${ALLGM_BUNDLE_OUT:-} ]]; then
    [[ $ALLGM_BUNDLE_OUT = /* && ! -e $ALLGM_BUNDLE_OUT && ! -L $ALLGM_BUNDLE_OUT ]]
    git -C "$work/release" bundle create "$ALLGM_BUNDLE_OUT" "$ref"
  fi

  if [[ -n ${ALLGM_BOOTSTRAP_OUT:-} ]]; then
    [[ $ALLGM_BOOTSTRAP_OUT = /* && ! -e $ALLGM_BOOTSTRAP_OUT && ! -L $ALLGM_BOOTSTRAP_OUT ]]
    install -d -m 0700 "$ALLGM_BOOTSTRAP_OUT"
    cp -R "$work/bootstrap/." "$ALLGM_BOOTSTRAP_OUT/"
  else
    bootstrap=/usr/local/lib/ansible-controller
    sudo test ! -e "$bootstrap" && sudo test ! -L "$bootstrap" || exit 1
    sudo install -d -m 0755 "$bootstrap"
    sudo cp -R "$work/bootstrap/." "$bootstrap/"
  fi
)
```

Der Launcher stammt zusammen mit dem Bootstrap aus dem verifizierten Git-Baum.
Der Bootstrap liegt rootgeschützt unter `/usr/local/lib/ansible-controller/`.
Vor der Ausführung die vorhandene, unabhängig provisionierte Richtlinie unter
`/etc/ansible-controller/release-trust/` beibehalten oder über den
vertrauenswürdigen Kanal einrichten. Fehlt dort eine Richtlinie, zeigt der
Bootstrap beide Fingerabdrücke an und verlangt eine interaktive Bestätigung.
Erst nach erneutem Abgleich mit den zugelassenen Werten `yes` eingeben; bei
Abweichung anhalten. Siehe
[Signierte Releases](descriptions/configurations/signed-releases.md#provision-controller-trust).

## Installation aus geprüftem Checkout

Der gerade bereitgestellte Launcher installiert den fest gewählten
Beispielstand in ein neues isoliertes Ziel:

```bash
sudo bash /usr/local/lib/ansible-controller/install-debian.sh \
  --version 1.2.2 --target /root/allgm-test --lang de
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

## Offline installieren

Vier Teile getrennt bereitstellen: Debian-Pakete und signierte APT-Indizes
zur installierten Suite, den authentifizierten Bootstrap von oben, das
verifizierte Ein-Tag-Git-Bundle und die zu Linux/Python passenden Wheels samt
Galaxy-Archiv nach den Release-Locks. Das Bundle ersetzt nur den Abruf des
Releases von GitHub. Der reguläre Runtime-Installer verwendet weiterhin PyPI
und Galaxy; `PIP_NO_INDEX` allein genügt nicht. Bookworm- und Trixie-Pakete
nicht mischen und keine Wheels einer anderen Python-ABI verwenden. Wenn
eine Quelle oder Datei nicht verifiziert werden kann, anhalten.

Nach Bereitstellung von Debian-Paketen und Trust `ALLGM_BUNDLE` auf den
absoluten Pfad zum verifizierten Bundle setzen. Den signierten Code ohne
Runtime-Aufbau installieren:

```bash
sudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py \
  --profile Allgm --bundle "Allgm=${ALLGM_BUNDLE:?Pfad zum verifizierten Bundle setzen}" \
  --target /root/allgm-test --lang de --skip-runtime
```

`--skip-runtime` lässt Signatur-, Richtlinien- und Manifestprüfung aktiv.
Für das feste Beispiel `v1.2.2` die `requirements-controller.txt` des Releases
und sein einziges gelocktes `checkmk.general`-Archiv verwenden.
`ALLGM_WHEELS` und `ALLGM_GALAXY` auf die absoluten Pfade zum Wheel-Verzeichnis
und Galaxy-Archiv setzen. Als derselbe Administrator aus dem installierten
Ziel mit UTF-8 ausführen:

```bash
(
  set -euo pipefail
  export LC_ALL=C.UTF-8
  cd /root/allgm-test
  : "${ALLGM_WHEELS:?Pfad zum verifizierten Wheel-Verzeichnis setzen}"
  : "${ALLGM_GALAXY:?Pfad zum Galaxy-Archiv setzen}"
  /usr/bin/python3 -m venv .venv
  env -i HOME="$HOME" PATH=/usr/bin:/bin LC_ALL=C.UTF-8 PIP_CONFIG_FILE=/dev/null \
    .venv/bin/python -m pip --disable-pip-version-check --no-cache-dir install \
    --no-index --find-links "$ALLGM_WHEELS" --only-binary=:all: --require-hashes \
    -r requirements-controller.txt
  expected=$(jq -er '.collections["checkmk.general"] |
    select(.version == "8.5.1") | .sha256 | select(test("^[0-9a-f]{64}$"))' collections.lock.json)
  actual=$(sha256sum < "$ALLGM_GALAXY")
  test "${actual%% *}" = "$expected"
  ANSIBLE_CONFIG="$PWD/ansible.cfg" .venv/bin/ansible-galaxy collection install \
    --offline --no-deps --force -p "$PWD/collections" "$ALLGM_GALAXY"
  .venv/bin/python -m pip check
)
```

## Geführter Erstlauf

Voraussetzung ist ein **signiertes Release mit `first-run`**.
Das Stable-Beispiel `v1.2.2` oben stellt den geprüften Bootstrap bereit,
enthält den neuen Befehl aber noch nicht. Für einen Pilot den zugelassenen
signierten Staging-Tag mit der Funktion sowie ein getrenntes, leeres Ziel
und einen eigenen Vertrauenskontext verwenden. Ein unsignierter Branch ist
keine Installationsquelle.

Auf einem frischen Debian 12/13 mit Netz beginnt die Strecke mit dem
unabhängig authentifizierten, schreibgeschützten **öffentlichen Bootstrap-
Medium** unter `/media/allgm`. Es enthält den Launcher, daneben den
Bootstrap mit Richtlinien und öffentlichen Schlüsseln in `tools`, sowie
`scripts/controller_i18n.py` und `lib/i18n`. Medienidentität und zugelassene
Fingerabdrücke unabhängig beziehen; Launcher und Bootstrap vor Ausführung
als Root authentifizieren. Das Stable-Beispiel oben zeigt die unabhängige
Prüfung; für das Medium den entsprechenden autorisierten signierten Stand
mit neuem Launcher verwenden. Keine privaten Schlüssel oder Dienstzugänge
auf dem Medium ablegen.

Vier einzelne Aufrufe (zugelassenen Tag einsetzen):

```bash
sudo bash /media/allgm/install-debian.sh --prepare
sudo bash /media/allgm/install-debian.sh --from-media --branch staging --tag staging/vX.Y.Z-test.N --target /root/allgm-test
sudo /root/allgm-test/bin/control first-run
sudo /root/allgm-test/bin/control first-run --accept
```

Beim ersten Aufruf signierte APT-Quellen, Simulation und Hooks vor der
Bestätigung prüfen. Der Launcher prüft den Plan unmittelbar danach erneut.
Der zweite Aufruf verifiziert das signierte Release über die reguläre
Vertrauensrichtlinie. Die letzten beiden Aufrufe führen `doctor` aus,
erfassen die minimale Konfiguration im Dialog und fragen vor externen
Schreibzugriffen getrennt nach.

Der Dialog ist auf eine frisch signiert installierte Allgm-Basis begrenzt.
Unterstützt werden ein Debian-Agent auf einer eigenen Checkmk-Test-Site,
Controller-Backup auf einem eigenen geprüften Mount und ein authentifizierter
HTTPS-ntfy-Kanal. Vorher SSH- und TLS-Vertrauen, vorhandenen Checkmk-Ordner,
API-/Registrierungszugänge, beschreibbaren Mount mit bekannter Quelle und
Dateisystemtyp sowie ein erreichbares Testtopic bereitstellen. Der SSH-Benutzer
des Agenten braucht die nötigen Rechte ohne Passwortabfrage. Der Dialog
fragt nur die nötigen Werte ab. Geheimnisse werden verdeckt eingegeben und
in der vorhandenen Variablenstruktur mit Dateimodus `0600` geschützt.
Agenten-SSH-Port eingeben (leer für 22, z. B. 2222), optional den absoluten
Pfad zur geprüften OpenSSH-Konfiguration des Controller-Kontos. Diese gilt
für Agent und Site-SSH zum Abruf und zur Registrierung. Den Port der Site
im eigenen `Host`-Eintrag für ihren Alias setzen. Vorab geprüfte
Known-Hosts-Einträge und Identitäten bereitstellen; der Dialog speichert
Konfigurationspfad und Port ohne SSH-Zugangsdaten.

Zur Abnahme gehören **UUID-gebundener Checkmk-Standard-Pull mit gegenseitigem
TLS**, ein **geprüftes synthetisches Backup mit bytegleichem Restore** auf
dem eingestellten Mount und der **bestätigte Empfang** einer ausdrücklich
angeforderten Testmeldung. Die Backup-Abnahme sichert keine echten
Controller-Daten. Der Checkmk-Apply aktiviert den gewählten Host auf der
eigenen Site und kann Agentendienste starten. Zuvor Agenten-Paketskripte und
Abhängigkeiten prüfen; bei nicht ausschließbarem Gastneustart nicht bestätigen.
Eine Site ohne fremde offene Änderungen und einen Agenten ohne
bestehende Registrierung verwenden. Abgelehnte Schritte bleiben offen.
Nach Korrekturen `--accept` wiederholen; erledigte Schritte laufen nicht erneut.
Der Backup-Mount muss private anonyme Linux-Dateien unterstützen
(`O_TMPFILE`, etwa tmpfs). Die Abnahme prüft exakte Quelle und Typ sowie
Archiv und Manifest auf diesem Mount. Es wird kein benanntes Testarchiv
publiziert. Nach Abbruch Wiederholung auf dem geprüften Mount bestätigen;
Altarchive früherer Fassungen vor einem manuellen Rückbau separat zuordnen.
Wenn eine Meldung
bereits versandt worden sein könnte, Empfänger prüfen und Empfang oder den
erneuten Versand bewusst bestätigen. Geänderte Projekte werden nicht
überschrieben.

Die vier Aufrufe beginnen nach der Bereitstellung. Vorgelagerten Aufwand
getrennt zählen: Herausgeber und Schlüssel authentifizieren, Medium prüfen
und zusammenstellen, übertragen und schreibgeschützt bereitstellen, signierte
APT-/Laufzeitquellen einrichten sowie Test-Site, Agent, SSH/TLS, ntfy und
Backup-Mount bereitstellen und prüfen. Tatsächliche Befehle und Bestätigungen
für diese Schritte, Offline-Medien, Korrekturen, Rückbau und Dauer je
Debian-Suite separat erfassen.

## Shell-Vervollständigung

Eine verifizierte Debian-Installation auf einem Root-kontrollierten Pfad
registriert den Controller für neue interaktive Root-Shells. Installer und `first-run` ergänzen je einen
Start-Hook in vorhandenen `/etc/bash.bashrc` und `/etc/zsh/zshrc` und behalten
das erste Controller-Ziel in `/etc/ansible-controller/shell-project`.
Benutzerprofile bleiben unverändert. Wird ein Shell-Paket später installiert,
den signierten Installer oder die Erstlaufprüfung erneut ausführen, um den
System-Hook für diese Shell einzutragen. Andere Projekt-Shells, die bereits
die verwaltete `config/bashrc` laden, erhalten die Vervollständigung ebenfalls.

TAB ergänzt `bin/control`, `control`, `my-help`, `myhelp` und Registry-Aliasse.
Beispiele: `my-help inventory-ch<TAB>` ergibt `inventory-check`;
`control help docker-net<TAB>` ergänzt ein Hilfethema. Optionen und feste
Werte stammen aus Registry und Befehlsbeschreibungen. Fest im Alias gebundene
Optionen werden berücksichtigt. Neue Add-on-Metadaten brauchen keine
Shell-Nachpflege; `reload` übernimmt die neuen ausführbaren Aliasse auch
direkt in einem bereits offenen Prompt.

Limits verwenden Namen aus statischem YAML-/JSON-/INI-Inventar, auch bei
explizitem `-i` oder `--inventory`; Pfade mit Leerzeichen zitieren.
Dynamische Quellen werden nie ausgeführt, statische Ausgaben daraus können
gelesen werden. TAB startet weder Ansible noch Handler, Vault-Abfragen oder
Netzabrufe. Bei fehlenden Paketen oder ungültigen Daten bleiben die
Vorschläge aus. Der kurze private Cache ist nach Projekt getrennt, reagiert
auf Änderungen und speichert nur Vorschläge und Dateimetadaten. Zsh übernimmt
das vorhandene Completion-System von Oh My Zsh oder dem Benutzer; Plain
Zsh initialisiert es bei Bedarf vor dem ersten Prompt.

## Prüfen, aktualisieren und zurückrollen

Nach einer Installation im isolierten Ziel, sonst den tatsächlichen Pfad einsetzen:

```bash
cd /root/allgm-test
bin/control module-versions
bin/control list
bin/control update-check --check --offline
bin/control doctor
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
Code-Rollout Ziel und Installationsbeleg erhalten. Im Ziel
`bin/control update-check --check --offline` aufrufen und bei Abweichung von
Release oder Manifest anhalten. Nach Wiederherstellung der Netzverbindung und
Voraussetzungen dort `bin/setup-runtime` ausführen und die Prüfungen oben
wiederholen. Muss das Ziel offline bleiben, die geprüften lokalen Wheel- und
Galaxy-Schritte verwenden. Ein erneuter Launcher-Aufruf auf einem belegten
Ziel zeigt eine Update-Vorschau; er setzt die Runtime nicht fort.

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
