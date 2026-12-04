# Install Ansible-Allgm on Debian

## Quick install

Provision the trusted bootstrap and per-module release keys on Debian 12 or 13. The bootstrap verifies the SSH-signed releases and then checks their SHA-256 manifests. It records the installed modules in `versions.txt`. [Provisioning and signed releases](signed-releases.md)

```sh
sudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --lang en
```

## Install from a checkout

Provide a verified source as a Git bundle containing the signed tag, using `--bundle NAME=PATH` for each supplied module. The provisioned bootstrap creates its own checkout of the verified commit before running the installer.

## Adopt an existing controller

Review the preview and use its exact plan hash. Provide all previously registered modules when running the bootstrap.

```sh
sudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --update
sudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --update --apply PLAN_SHA256
/root/ansible/bin/control update-check --remote
```

The installer preserves inventory, site variables and local files and reports a rollback ID. Use `/root/ansible/bin/control update-check --rollback BACKUP_ID` to restore the previous controller code.

Preserve naming conventions with local `checkmk_tenant_prefixes` and, if needed, `checkmk_folder_scopes`. Compare generated names and folders against the previous inventory before accepting a new host list. Set `ANSIBLE_DOCKER_CONFIG_ROOT` to the local export source for Docker users.

## Repair a missing password hashing dependency

The `security_ssh` break-glass password is hashed on the controller. If
`password_hash` reports that passlib is missing, install it in the same Python
environment that runs Ansible:

```sh
/root/ansible/.venv/bin/python -m pip install 'passlib==1.7.4'
```

Retry the original playbook command afterwards. Once the updated controller
requirements are installed, `bin/setup-runtime` also installs this dependency.

## Contribute

In the development checkout, enable Git hooks once with `git config core.hooksPath .githooks`. Commits refresh the SHA-256 manifest.

<details>
<summary>Deutsch</summary>

# Ansible-Allgm auf Debian installieren

## Schnellinstallation

Auf Debian 12 oder 13 zuerst den vertrauenswürdigen Bootstrap und die Schlüssel für die eingesetzten Module bereitstellen. Der Bootstrap prüft die SSH-signierten Releases und anschließend die SHA-256-Manifeste. Die installierten Module stehen in `versions.txt`. [Vertrauensbasis und signierte Releases](signed-releases.md)

```sh
sudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --lang de
```

## Installation aus einem Checkout

Eine Offline-Quelle als Git-Bundle mit signiertem Tag über `--bundle NAME=PFAD` bereitstellen. Der provisionierte Bootstrap startet den Installer aus einer frisch erstellten Arbeitskopie des geprüften Commits.

## Bestehenden Controller übernehmen

Die Vorschau prüfen und ihren Plan-Hash übernehmen. Beim Bootstrap alle bereits registrierten Module mitgeben.

```sh
sudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --update
sudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --update --apply PLAN_SHA256
/root/ansible/bin/control update-check --remote
```

Der Installer erhält Inventory, Standortvariablen und lokale Dateien und meldet eine Sicherungskennung. Den älteren Controllercode mit `/root/ansible/bin/control update-check --rollback SICHERUNGSKENNUNG` wiederherstellen.

Namenskonventionen die Zuordnungen in `checkmk_tenant_prefixes` und gegebenenfalls `checkmk_folder_scopes` lokal pflegen. Vor Übernahme einer neu erzeugten Hostliste die Namen und Ordner mit dem bisherigen Inventory vergleichen. Für den Docker-Benutzerexport die lokale Quelle über `ANSIBLE_DOCKER_CONFIG_ROOT` setzen.

## Fehlende Abhängigkeit für Passwort-Hashes reparieren

Das Break-glass-Passwort von `security_ssh` wird auf dem Controller gehasht.
Meldet `password_hash` ein fehlendes passlib, das Paket in derselben
Python-Umgebung installieren, in der Ansible läuft:

```sh
/root/ansible/.venv/bin/python -m pip install 'passlib==1.7.4'
```

Danach den ursprünglichen Playbook-Aufruf wiederholen. Nach Übernahme der
aktualisierten Controller-Abhängigkeiten installiert auch `bin/setup-runtime`
das Paket.

## Am Repo mitarbeiten

Aktiviere im Entwicklungs-Checkout einmalig die Git-Hooks mit `git config core.hooksPath .githooks`. Beim Commit aktualisieren sie das SHA-256-Manifest.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "configuration",
  "ref": "installation/allgm",
  "title": "Ansible-Allgm auf Debian installieren",
  "documented": true,
  "fields": [],
  "sources": [],
  "source_hashes": {},
  "i18n": {
    "de": {
      "title": "Ansible-Allgm auf Debian installieren",
      "description": "# Ansible-Allgm auf Debian installieren\n\n## Schnellinstallation\n\nAuf Debian 12 oder 13 zuerst den vertrauenswürdigen Bootstrap und die Schlüssel für die eingesetzten Module bereitstellen. Der Bootstrap prüft die SSH-signierten Releases und anschließend die SHA-256-Manifeste. Die installierten Module stehen in `versions.txt`. [Vertrauensbasis und signierte Releases](signed-releases.md)\n\n```sh\nsudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --lang de\n```\n\n## Installation aus einem Checkout\n\nEine Offline-Quelle als Git-Bundle mit signiertem Tag über `--bundle NAME=PFAD` bereitstellen. Der provisionierte Bootstrap startet den Installer aus einer frisch erstellten Arbeitskopie des geprüften Commits.\n\n## Bestehenden Controller übernehmen\n\nDie Vorschau prüfen und ihren Plan-Hash übernehmen. Beim Bootstrap alle bereits registrierten Module mitgeben.\n\n```sh\nsudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --update\nsudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --update --apply PLAN_SHA256\n/root/ansible/bin/control update-check --remote\n```\n\nDer Installer erhält Inventory, Standortvariablen und lokale Dateien und meldet eine Sicherungskennung. Den älteren Controllercode mit `/root/ansible/bin/control update-check --rollback SICHERUNGSKENNUNG` wiederherstellen.\n\nNamenskonventionen die Zuordnungen in `checkmk_tenant_prefixes` und gegebenenfalls `checkmk_folder_scopes` lokal pflegen. Vor Übernahme einer neu erzeugten Hostliste die Namen und Ordner mit dem bisherigen Inventory vergleichen. Für den Docker-Benutzerexport die lokale Quelle über `ANSIBLE_DOCKER_CONFIG_ROOT` setzen.\n\n## Fehlende Abhängigkeit für Passwort-Hashes reparieren\n\nDas Break-glass-Passwort von `security_ssh` wird auf dem Controller gehasht.\nMeldet `password_hash` ein fehlendes passlib, das Paket in derselben\nPython-Umgebung installieren, in der Ansible läuft:\n\n```sh\n/root/ansible/.venv/bin/python -m pip install 'passlib==1.7.4'\n```\n\nDanach den ursprünglichen Playbook-Aufruf wiederholen. Nach Übernahme der\naktualisierten Controller-Abhängigkeiten installiert auch `bin/setup-runtime`\ndas Paket.\n\n## Am Repo mitarbeiten\n\nAktiviere im Entwicklungs-Checkout einmalig die Git-Hooks mit `git config core.hooksPath .githooks`. Beim Commit aktualisieren sie das SHA-256-Manifest.",
      "fields": {}
    },
    "en": {
      "title": "Install Ansible-Allgm on Debian",
      "description": "# Install Ansible-Allgm on Debian\n\n## Quick install\n\nProvision the trusted bootstrap and per-module release keys on Debian 12 or 13. The bootstrap verifies the SSH-signed releases and then checks their SHA-256 manifests. It records the installed modules in `versions.txt`. [Provisioning and signed releases](signed-releases.md)\n\n```sh\nsudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --lang en\n```\n\n## Install from a checkout\n\nProvide a verified source as a Git bundle containing the signed tag, using `--bundle NAME=PATH` for each supplied module. The provisioned bootstrap creates its own checkout of the verified commit before running the installer.\n\n## Adopt an existing controller\n\nReview the preview and use its exact plan hash. Provide all previously registered modules when running the bootstrap.\n\n```sh\nsudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --update\nsudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --update --apply PLAN_SHA256\n/root/ansible/bin/control update-check --remote\n```\n\nThe installer preserves inventory, site variables and local files and reports a rollback ID. Use `/root/ansible/bin/control update-check --rollback BACKUP_ID` to restore the previous controller code.\n\nPreserve naming conventions with local `checkmk_tenant_prefixes` and, if needed, `checkmk_folder_scopes`. Compare generated names and folders against the previous inventory before accepting a new host list. Set `ANSIBLE_DOCKER_CONFIG_ROOT` to the local export source for Docker users.\n\n## Repair a missing password hashing dependency\n\nThe `security_ssh` break-glass password is hashed on the controller. If\n`password_hash` reports that passlib is missing, install it in the same Python\nenvironment that runs Ansible:\n\n```sh\n/root/ansible/.venv/bin/python -m pip install 'passlib==1.7.4'\n```\n\nRetry the original playbook command afterwards. Once the updated controller\nrequirements are installed, `bin/setup-runtime` also installs this dependency.\n\n## Contribute\n\nIn the development checkout, enable Git hooks once with `git config core.hooksPath .githooks`. Commits refresh the SHA-256 manifest.",
      "fields": {}
    }
  }
}
```

</details>
