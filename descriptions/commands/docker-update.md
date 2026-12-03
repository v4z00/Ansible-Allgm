# Update Docker containers

Use `--limit` to select hosts for execution. The command rejects tag filters and starting mid-play because these could skip mandatory checks. Use syntax, list and check modes for previews.

Aliases: `docker-update-run`, `docker-update`.

Feature: `docker`.

Registry prerequisites:
- `playbooks/docker/vars/paths.yml`
- `lib/control/helpers.sh`
- `scripts/run_docker_update.sh`

## Check containers and Portainer

For each updated Compose stack, `bin/control docker-update --limit TARGET_HOST` waits up to 180 seconds for services to be running or healthy. It then checks Compose sources and Docker networks. A failed check fails the run.

Enable the additional TCP check with `portainer_check_enabled: true` in the Docker host’s **local host variables**. If absent or false, the controller skips the connection. The default is the host’s Ansible address, port 9443, with a five-second timeout. Override it with `portainer_check_host`, `portainer_check_port` and `portainer_check_timeout`. Run it separately with `.venv/bin/ansible-playbook playbooks/docker/check_portainer.yml --limit TARGET_HOST`.

## Parameters

## Sources and maintenance

- `bin/control.d/docker-update.json`
- `bin/control.d/docker-update.sh`

## Registry retries and local builds

Each stack pulls, builds and applies its own images. A registry rate limit triggers up to three retries with increasing delays and jitter. A failed pull or build leaves that stack running with its existing containers. The host still attempts the remaining stacks and the update reports the failure. Image pruning runs only after a fully successful update. The Compose health wait defaults to 180 seconds. Set `docker_compose_wait_timeout` for the host or `docker_compose_stack_wait_timeouts` by stack directory relative to the host configuration root. Set `docker_compose_build: false` to skip local builds. Build output is hidden because it may contain private build arguments.

<details>
<summary>Deutsch</summary>

# Docker-Container aktualisieren

Für einen ausführenden Lauf begrenzt `--limit` die Hosts. Tagfilter und ein Einstieg mitten im Playbook würden Pflichtprüfungen auslassen und werden abgewiesen. Syntax-, Listen- und Checkmodus dienen der Vorschau.

Vorhandene Kurzformen: `docker-update-run`, `docker-update`.

Der Befehl gehört zum Feature `docker`.

Voraussetzungen laut Registry:
- `playbooks/docker/vars/paths.yml`
- `lib/control/helpers.sh`
- `scripts/run_docker_update.sh`

## Container und Portainer prüfen

`bin/control docker-update --limit ZIELHOST` wartet bei jedem aktualisierten Compose-Stack auf laufende Dienste oder deren erfolgreichen Healthcheck (bis zu 180 Sekunden je Stack). Danach prüft es die Compose-Quellen und Docker-Netze. Ein Fehler lässt den Lauf fehlschlagen.

Nur der zusätzliche TCP-Test für Portainer ist schaltbar. In den **lokalen Hostvariablen** des betreffenden Docker-Hosts `portainer_check_enabled: true` setzen. Mit `false` oder ohne Eintrag entfällt der Verbindungsversuch. Standardmäßig prüft der Controller die Ansible-Adresse des Hosts auf Port 9443 mit fünf Sekunden Wartezeit. Ein abweichendes Ziel ist über `portainer_check_host`, `portainer_check_port` und `portainer_check_timeout` konfigurierbar. Der Einzelaufruf lautet `.venv/bin/ansible-playbook playbooks/docker/check_portainer.yml --limit ZIELHOST`.

## Parameter für die TUI

## Quellen und Pflege

- `bin/control.d/docker-update.json`
- `bin/control.d/docker-update.sh`

## Image-Abruf und lokale Builds

Jeder Stack ruft seine Images ab, baut sie und wird anschließend aktualisiert. Ein Registry-Limit löst bis zu drei Wiederholungen mit wachsender und leicht gestreuter Wartezeit aus. Schlägt das Abrufen oder Bauen fehl, laufen die vorhandenen Container des Stacks weiter. Der Host versucht die übrigen Stacks und meldet den Fehler. Images werden erst nach einem erfolgreichen Hostlauf bereinigt. Compose wartet standardmäßig bis zu 180 Sekunden auf die Container. `docker_compose_wait_timeout` gilt pro Host. `docker_compose_stack_wait_timeouts` verwendet relative Stack-Verzeichnisse als Schlüssel. `docker_compose_build: false` überspringt lokale Builds. Build-Ausgaben bleiben wegen möglicher privater Argumente verborgen.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

If Compose reports an unhealthy dependency or a health wait timeout, the updater pauses 20 seconds and retries the same stack once using the already prepared images. A second failure remains an error.

Meldet Compose einen Dienst als unhealthy oder läuft die Wartezeit ab, wartet der Updater 20 Sekunden und prüft denselben Stack mit den bereits vorbereiteten Images erneut. Ein zweiter Fehlschlag bleibt ein Fehler.

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "docker-update",
  "title": "Docker-Container aktualisieren",
  "documented": false,
  "fields": [],
  "constraints": [],
  "sources": [
    "bin/control.d/docker-update.json",
    "bin/control.d/docker-update.sh"
  ],
  "source_hashes": {
    "bin/control.d/docker-update.json": "a72a2620a52ec39d8f01285123a194ebada2b6f4842725d595c8389632f94edd",
    "bin/control.d/docker-update.sh": "473e7c7fcf7bc2bb8402d6ac602d0e4c47fba2acd42387a4716cd283553b2cdf"
  },
  "i18n": {
    "de": {
      "title": "Docker-Container aktualisieren",
      "description": "# Docker-Container aktualisieren\n\nFür einen ausführenden Lauf begrenzt `--limit` die Hosts. Tagfilter und ein Einstieg mitten im Playbook würden Pflichtprüfungen auslassen und werden abgewiesen. Syntax-, Listen- und Checkmodus dienen der Vorschau.\n\nVorhandene Kurzformen: `docker-update-run`, `docker-update`.\n\nDer Befehl gehört zum Feature `docker`.\n\nVoraussetzungen laut Registry:\n- `playbooks/docker/vars/paths.yml`\n- `lib/control/helpers.sh`\n- `scripts/run_docker_update.sh`\n\n## Container und Portainer prüfen\n\n`bin/control docker-update --limit ZIELHOST` wartet bei jedem aktualisierten Compose-Stack auf laufende Dienste oder deren erfolgreichen Healthcheck (bis zu 180 Sekunden je Stack). Danach prüft es die Compose-Quellen und Docker-Netze. Ein Fehler lässt den Lauf fehlschlagen.\n\nNur der zusätzliche TCP-Test für Portainer ist schaltbar. In den **lokalen Hostvariablen** des betreffenden Docker-Hosts `portainer_check_enabled: true` setzen. Mit `false` oder ohne Eintrag entfällt der Verbindungsversuch. Standardmäßig prüft der Controller die Ansible-Adresse des Hosts auf Port 9443 mit fünf Sekunden Wartezeit. Ein abweichendes Ziel ist über `portainer_check_host`, `portainer_check_port` und `portainer_check_timeout` konfigurierbar. Der Einzelaufruf lautet `.venv/bin/ansible-playbook playbooks/docker/check_portainer.yml --limit ZIELHOST`.\n\n## Parameter für die TUI\n\n## Quellen und Pflege\n\n- `bin/control.d/docker-update.json`\n- `bin/control.d/docker-update.sh`\n\n## Image-Abruf und lokale Builds\n\nJeder Stack ruft seine Images ab, baut sie und wird anschließend aktualisiert. Ein Registry-Limit löst bis zu drei Wiederholungen mit wachsender und leicht gestreuter Wartezeit aus. Schlägt das Abrufen oder Bauen fehl, laufen die vorhandenen Container des Stacks weiter. Der Host versucht die übrigen Stacks und meldet den Fehler. Images werden erst nach einem erfolgreichen Hostlauf bereinigt. Compose wartet standardmäßig bis zu 180 Sekunden auf die Container. `docker_compose_wait_timeout` gilt pro Host. `docker_compose_stack_wait_timeouts` verwendet relative Stack-Verzeichnisse als Schlüssel. `docker_compose_build: false` überspringt lokale Builds. Build-Ausgaben bleiben wegen möglicher privater Argumente verborgen.",
      "fields": {}
    },
    "en": {
      "title": "Update Docker containers",
      "description": "# Update Docker containers\n\nUse `--limit` to select hosts for execution. The command rejects tag filters and starting mid-play because these could skip mandatory checks. Use syntax, list and check modes for previews.\n\nAliases: `docker-update-run`, `docker-update`.\n\nFeature: `docker`.\n\nRegistry prerequisites:\n- `playbooks/docker/vars/paths.yml`\n- `lib/control/helpers.sh`\n- `scripts/run_docker_update.sh`\n\n## Check containers and Portainer\n\nFor each updated Compose stack, `bin/control docker-update --limit TARGET_HOST` waits up to 180 seconds for services to be running or healthy. It then checks Compose sources and Docker networks. A failed check fails the run.\n\nEnable the additional TCP check with `portainer_check_enabled: true` in the Docker host’s **local host variables**. If absent or false, the controller skips the connection. The default is the host’s Ansible address, port 9443, with a five-second timeout. Override it with `portainer_check_host`, `portainer_check_port` and `portainer_check_timeout`. Run it separately with `.venv/bin/ansible-playbook playbooks/docker/check_portainer.yml --limit TARGET_HOST`.\n\n## Parameters\n\n## Sources and maintenance\n\n- `bin/control.d/docker-update.json`\n- `bin/control.d/docker-update.sh`\n\n## Registry retries and local builds\n\nEach stack pulls, builds and applies its own images. A registry rate limit triggers up to three retries with increasing delays and jitter. A failed pull or build leaves that stack running with its existing containers. The host still attempts the remaining stacks and the update reports the failure. Image pruning runs only after a fully successful update. The Compose health wait defaults to 180 seconds. Set `docker_compose_wait_timeout` for the host or `docker_compose_stack_wait_timeouts` by stack directory relative to the host configuration root. Set `docker_compose_build: false` to skip local builds. Build output is hidden because it may contain private build arguments.",
      "fields": {}
    }
  }
}
```
</details>
