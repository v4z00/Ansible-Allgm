# Run all Docker deployment steps

Run all Docker deployment steps

Run: `bin/control docker-deploy-all [options]`.

Aliases: `docker-deploy-all`.

Feature: docker. Control checks availability at runtime.

`--check` includes user and network checks, then uses the same Compose preview
as [docker-deploy](docker-deploy.md), without starting containers or producing a deployment report.

Set `docker_deploy_pause_summary: false` in your settings or pass `-e '{"docker_deploy_pause_summary":false}'` to print the summary without waiting for Enter. The default is to pause. The report is saved under `x/reports/docker/`. Removing orphan stacks still requires typing `yes` at the terminal. An unattended run leaves them in place. The command adds `localhost` for the confirmation and report plays when you limit the target hosts.

By default, Compose sources live in `docker-configs` next to the controller project (`/root/docker-configs` for `/root/ansible`). The controller uses `local_base_dir`, then `docker_local_base_dir`, then `ANSIBLE_DOCKER_CONFIG_ROOT`. For targets it uses `remote_base_dir`, then `docker_remote_base_dir`, or `/srv/docker-configs` by default. For reports, `controller_reports_dir` takes precedence over `ANSIBLE_REPORTS_DIR`. The default is `x/reports` inside the project. Set `ANSIBLE_PROJECT_ROOT` to override the project path.

Registry prerequisites:
- `playbooks/docker/vars/paths.yml`
- `lib/control/helpers.sh`
- `playbooks/docker/deploy_docker_networks.yaml`
- `playbooks/docker/deploy_docker_stacks.yml`
- `playbooks/docker/deploy_docker_users.yml`
- `playbooks/docker/prepare_deployment.yml`

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `bin/control.d/docker-deploy-all.json`
- `bin/control.d/docker-deploy-all.sh`
- `lib/control/helpers.sh`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

## Build Compose images

The docker-push/docker-deploy workflow builds Compose services with a build section on the selected target before starting them. The boolean docker_compose_build defaults to true; set it to false in private host/group variables to request --no-build instead. Critical stacks still start before standard stacks. The explicitly selected Compose file is passed as one argument; build output stays hidden because it may contain private build arguments.

<details>
<summary>Deutsch</summary>

`--check` prüft auch Benutzer und Netze. Danach folgt dieselbe Compose-Vorschau
wie bei [docker-deploy](docker-deploy.md), ohne Containerstart oder Deployment-Bericht.

# Alle Docker-Schritte ausrollen

Alle Docker-Schritte ausrollen

Aufruf: `bin/control docker-deploy-all [Optionen]`.

Vorhandene Kurzformen: `docker-deploy-all`.

Feature: docker. Die aktuelle Aktivierung prueft weiterhin Control.

Für einen Lauf ohne abschließende Enter-Pause setze `docker_deploy_pause_summary: false` in den Einstellungen oder übergib `-e '{"docker_deploy_pause_summary":false}'`. Das Playbook gibt die Zusammenfassung aus und speichert sie unter `x/reports/docker/`. Ohne Angabe wartet es am Ende auf Enter. Zum Entfernen verwaister Stacks ist weiterhin die Eingabe `yes` am Terminal erforderlich. Ohne Bestätigung bleiben sie bestehen.

Die Compose-Quellen liegen standardmäßig im Ordner `docker-configs` neben dem Controllerprojekt (`/root/docker-configs` bei `/root/ansible`). Ein gesetztes `local_base_dir` oder `docker_local_base_dir` geht vor `ANSIBLE_DOCKER_CONFIG_ROOT`. Auf den Zielhosts gilt `remote_base_dir`, danach `docker_remote_base_dir`, sonst `/srv/docker-configs`. Für Berichte überschreibt `controller_reports_dir` den Umgebungspfad `ANSIBLE_REPORTS_DIR`. Ohne Vorgabe gilt `x/reports` im Projekt. `ANSIBLE_PROJECT_ROOT` kann den Projektpfad vorgeben.

Voraussetzungen laut Registry:
- `playbooks/docker/vars/paths.yml`
- `lib/control/helpers.sh`
- `playbooks/docker/deploy_docker_networks.yaml`
- `playbooks/docker/deploy_docker_stacks.yml`
- `playbooks/docker/deploy_docker_users.yml`
- `playbooks/docker/prepare_deployment.yml`

## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `bin/control.d/docker-deploy-all.json`
- `bin/control.d/docker-deploy-all.sh`
- `lib/control/helpers.sh`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.

## Compose-Images bauen

Docker-Push/Docker-Deploy baut Compose-Dienste mit einem build-Abschnitt auf dem ausgewählten Ziel vor dem Start. Der boolesche Wert docker_compose_build ist standardmäßig true; false in privaten Host-/Gruppenvariablen fordert stattdessen --no-build an. Kritische Stacks starten weiterhin vor den übrigen. Die ausgewählte Compose-Datei wird als einzelnes Argument übergeben; Build-Ausgaben bleiben wegen möglicher privater Build-Argumente verborgen.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "docker-deploy-all",
  "title": "Alle Docker-Schritte ausrollen",
  "documented": true,
  "fields": [
    {
      "id": "targets",
      "label": "targets",
      "description": "Ausgewaehlte Inventory-Hosts/-Gruppen als --limit fuer bestehenden Docker-Ablauf.",
      "type": "array",
      "required": true,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--limit",
        "separator": ","
      },
      "completion": {
        "source": "inventory.targets"
      }
    },
    {
      "id": "check",
      "label": "Nur Vorschau",
      "description": "Ansible-Check-Mode anfordern. Den Umfang bestimmt das Playbook.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--check"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/docker-deploy-all.json",
    "bin/control.d/docker-deploy-all.sh",
    "lib/control/helpers.sh"
  ],
  "source_hashes": {
    "bin/control.d/docker-deploy-all.json": "4d934e7b946a173cb2aa5d47132e2170fc3220775cda3d34426f0152268b6ffc",
    "bin/control.d/docker-deploy-all.sh": "6b68ffcd6b2aad57fcc3dcad565edd6a59da0b9faa86347bf42acb61ae5634c1",
    "lib/control/helpers.sh": "0c677af37e107d991059f976f9991a1b0bfd36f9543c7932a194f13ae8964049"
  },
  "i18n": {
    "de": {
      "title": "Alle Docker-Schritte ausrollen",
      "description": "`--check` prüft auch Benutzer und Netze. Danach folgt dieselbe Compose-Vorschau\nwie bei [docker-deploy](docker-deploy.md), ohne Containerstart oder Deployment-Bericht.\n\n# Alle Docker-Schritte ausrollen\n\nAlle Docker-Schritte ausrollen\n\nAufruf: `bin/control docker-deploy-all [Optionen]`.\n\nVorhandene Kurzformen: `docker-deploy-all`.\n\nFeature: docker. Die aktuelle Aktivierung prueft weiterhin Control.\n\nFür einen Lauf ohne abschließende Enter-Pause setze `docker_deploy_pause_summary: false` in den Einstellungen oder übergib `-e '{\"docker_deploy_pause_summary\":false}'`. Das Playbook gibt die Zusammenfassung aus und speichert sie unter `x/reports/docker/`. Ohne Angabe wartet es am Ende auf Enter. Zum Entfernen verwaister Stacks ist weiterhin die Eingabe `yes` am Terminal erforderlich. Ohne Bestätigung bleiben sie bestehen.\n\nDie Compose-Quellen liegen standardmäßig im Ordner `docker-configs` neben dem Controllerprojekt (`/root/docker-configs` bei `/root/ansible`). Ein gesetztes `local_base_dir` oder `docker_local_base_dir` geht vor `ANSIBLE_DOCKER_CONFIG_ROOT`. Auf den Zielhosts gilt `remote_base_dir`, danach `docker_remote_base_dir`, sonst `/srv/docker-configs`. Für Berichte überschreibt `controller_reports_dir` den Umgebungspfad `ANSIBLE_REPORTS_DIR`. Ohne Vorgabe gilt `x/reports` im Projekt. `ANSIBLE_PROJECT_ROOT` kann den Projektpfad vorgeben.\n\nVoraussetzungen laut Registry:\n- `playbooks/docker/vars/paths.yml`\n- `lib/control/helpers.sh`\n- `playbooks/docker/deploy_docker_networks.yaml`\n- `playbooks/docker/deploy_docker_stacks.yml`\n- `playbooks/docker/deploy_docker_users.yml`\n- `playbooks/docker/prepare_deployment.yml`\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `bin/control.d/docker-deploy-all.json`\n- `bin/control.d/docker-deploy-all.sh`\n- `lib/control/helpers.sh`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.\n\n## Compose-Images bauen\n\nDocker-Push/Docker-Deploy baut Compose-Dienste mit einem build-Abschnitt auf dem ausgewählten Ziel vor dem Start. Der boolesche Wert docker_compose_build ist standardmäßig true; false in privaten Host-/Gruppenvariablen fordert stattdessen --no-build an. Kritische Stacks starten weiterhin vor den übrigen. Die ausgewählte Compose-Datei wird als einzelnes Argument übergeben; Build-Ausgaben bleiben wegen möglicher privater Build-Argumente verborgen.",
      "fields": {
        "targets": {
          "label": "targets",
          "description": "Ausgewaehlte Inventory-Hosts/-Gruppen als --limit fuer bestehenden Docker-Ablauf."
        },
        "check": {
          "label": "Nur Vorschau",
          "description": "Ansible-Check-Mode anfordern. Den Umfang bestimmt das Playbook."
        }
      }
    },
    "en": {
      "title": "Run all Docker deployment steps",
      "description": "# Run all Docker deployment steps\n\nRun all Docker deployment steps\n\nRun: `bin/control docker-deploy-all [options]`.\n\nAliases: `docker-deploy-all`.\n\nFeature: docker. Control checks availability at runtime.\n\n`--check` includes user and network checks, then uses the same Compose preview\nas [docker-deploy](docker-deploy.md), without starting containers or producing a deployment report.\n\nSet `docker_deploy_pause_summary: false` in your settings or pass `-e '{\"docker_deploy_pause_summary\":false}'` to print the summary without waiting for Enter. The default is to pause. The report is saved under `x/reports/docker/`. Removing orphan stacks still requires typing `yes` at the terminal. An unattended run leaves them in place. The command adds `localhost` for the confirmation and report plays when you limit the target hosts.\n\nBy default, Compose sources live in `docker-configs` next to the controller project (`/root/docker-configs` for `/root/ansible`). The controller uses `local_base_dir`, then `docker_local_base_dir`, then `ANSIBLE_DOCKER_CONFIG_ROOT`. For targets it uses `remote_base_dir`, then `docker_remote_base_dir`, or `/srv/docker-configs` by default. For reports, `controller_reports_dir` takes precedence over `ANSIBLE_REPORTS_DIR`. The default is `x/reports` inside the project. Set `ANSIBLE_PROJECT_ROOT` to override the project path.\n\nRegistry prerequisites:\n- `playbooks/docker/vars/paths.yml`\n- `lib/control/helpers.sh`\n- `playbooks/docker/deploy_docker_networks.yaml`\n- `playbooks/docker/deploy_docker_stacks.yml`\n- `playbooks/docker/deploy_docker_users.yml`\n- `playbooks/docker/prepare_deployment.yml`\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `bin/control.d/docker-deploy-all.json`\n- `bin/control.d/docker-deploy-all.sh`\n- `lib/control/helpers.sh`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.\n\n## Build Compose images\n\nThe docker-push/docker-deploy workflow builds Compose services with a build section on the selected target before starting them. The boolean docker_compose_build defaults to true; set it to false in private host/group variables to request --no-build instead. Critical stacks still start before standard stacks. The explicitly selected Compose file is passed as one argument; build output stays hidden because it may contain private build arguments.",
      "fields": {
        "targets": {
          "label": "Target hosts or groups",
          "description": "Pass the selected hosts or inventory groups to the existing Docker workflow as --limit."
        },
        "check": {
          "label": "Check mode",
          "description": "Request Ansible check mode. Coverage depends on the playbook."
        }
      }
    }
  }
}
```
</details>
