# Playbook playbooks/docker/update_containers.yml

Playbook: `playbooks/docker/update_containers.yml`.

Play and task names as written in the playbook:

- Docker Container Updates (Ansible Watchtower)
- Clean Summary File
- Find Docker Compose Files
- Require Compose files for the mandatory check
- Update each stack independently
- Pull registry images before changing containers
- Build locally defined images before changing containers
- Update containers and wait for running or healthy services
- Record the changed stack in the update report
- Prune Images and Log
- Fetch Report to Management Server
- Report stacks that could not be updated
- Check Docker sources and networks on the updated hosts
- Run the site-specific Portainer check

Run the corresponding Control command. Roles, inventory and site settings also affect this playbook. Check support for --limit and check mode before use.

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `playbooks/docker/update_containers.yml`
- `playbooks/docker/tasks/update_compose_stack.yml`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

## Registry retries and local builds

Each stack pulls, builds and applies its own images. A registry rate limit triggers up to three retries with increasing delays and jitter. A failed pull or build leaves that stack running with its existing containers. The host still attempts the remaining stacks and the update reports the failure. Image pruning runs only after a fully successful update. The Compose health wait defaults to 180 seconds. Set `docker_compose_wait_timeout` for the host or `docker_compose_stack_wait_timeouts` by stack directory relative to the host configuration root. Set `docker_compose_build: false` to skip local builds. Build output is hidden because it may contain private build arguments.

<details>
<summary>Deutsch</summary>

# Playbook playbooks/docker/update_containers.yml

Vorhandener Einstieg: `playbooks/docker/update_containers.yml`.

Im Quelltext benannte Plays/Aufgaben:

- Docker Container Updates (Ansible Watchtower)
- Clean Summary File
- Find Docker Compose Files
- Require Compose files for the mandatory check
- Update each stack independently
- Pull registry images before changing containers
- Build locally defined images before changing containers
- Update containers and wait for running or healthy services
- Record the changed stack in the update report
- Prune Images and Log
- Fetch Report to Management Server
- Report stacks that could not be updated
- Check Docker sources and networks on the updated hosts
- Run the site-specific Portainer check

Ausfuehrung bevorzugt ueber den passenden Control-Befehl. Die Datei allein beschreibt nicht alle effektiven Variablen: Rollen, Inventar und lokale Standortkonfiguration wirken weiterhin. Keine allgemeinen --check-/Limit-Garantien daraus ableiten.


## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `playbooks/docker/update_containers.yml`
- `playbooks/docker/tasks/update_compose_stack.yml`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.

## Image-Abruf und lokale Builds

Jeder Stack ruft seine Images ab, baut sie und wird anschließend aktualisiert. Ein Registry-Limit löst bis zu drei Wiederholungen mit wachsender und leicht gestreuter Wartezeit aus. Schlägt das Abrufen oder Bauen fehl, laufen die vorhandenen Container des Stacks weiter. Der Host versucht die übrigen Stacks und meldet den Fehler. Images werden erst nach einem erfolgreichen Hostlauf bereinigt. Compose wartet standardmäßig bis zu 180 Sekunden auf die Container. `docker_compose_wait_timeout` gilt pro Host. `docker_compose_stack_wait_timeouts` verwendet relative Stack-Verzeichnisse als Schlüssel. `docker_compose_build: false` überspringt lokale Builds. Build-Ausgaben bleiben wegen möglicher privater Argumente verborgen.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "playbook",
  "ref": "playbooks/docker/update_containers.yml",
  "title": "Playbook playbooks/docker/update_containers.yml",
  "documented": false,
  "fields": [],
  "constraints": [],
  "sources": [
    "playbooks/docker/update_containers.yml",
    "playbooks/docker/tasks/update_compose_stack.yml"
  ],
  "source_hashes": {
    "playbooks/docker/update_containers.yml": "35fe05ddbcb2fa890ea7af3f728409a3a7794046516bc092dfdb9f1082594322",
    "playbooks/docker/tasks/update_compose_stack.yml": "c1064d053f2be25564be0d8edb4d9d68f10fef94c6966e0e1ad3ce88c0a7f23d"
  },
  "i18n": {
    "de": {
      "title": "Playbook playbooks/docker/update_containers.yml",
      "description": "# Playbook playbooks/docker/update_containers.yml\n\nVorhandener Einstieg: `playbooks/docker/update_containers.yml`.\n\nIm Quelltext benannte Plays/Aufgaben:\n\n- Docker Container Updates (Ansible Watchtower)\n- Clean Summary File\n- Find Docker Compose Files\n- Require Compose files for the mandatory check\n- Update each stack independently\n- Pull registry images before changing containers\n- Build locally defined images before changing containers\n- Update containers and wait for running or healthy services\n- Record the changed stack in the update report\n- Prune Images and Log\n- Fetch Report to Management Server\n- Report stacks that could not be updated\n- Check Docker sources and networks on the updated hosts\n- Run the site-specific Portainer check\n\nAusfuehrung bevorzugt ueber den passenden Control-Befehl. Die Datei allein beschreibt nicht alle effektiven Variablen: Rollen, Inventar und lokale Standortkonfiguration wirken weiterhin. Keine allgemeinen --check-/Limit-Garantien daraus ableiten.\n\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `playbooks/docker/update_containers.yml`\n- `playbooks/docker/tasks/update_compose_stack.yml`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.\n\n## Image-Abruf und lokale Builds\n\nJeder Stack ruft seine Images ab, baut sie und wird anschließend aktualisiert. Ein Registry-Limit löst bis zu drei Wiederholungen mit wachsender und leicht gestreuter Wartezeit aus. Schlägt das Abrufen oder Bauen fehl, laufen die vorhandenen Container des Stacks weiter. Der Host versucht die übrigen Stacks und meldet den Fehler. Images werden erst nach einem erfolgreichen Hostlauf bereinigt. Compose wartet standardmäßig bis zu 180 Sekunden auf die Container. `docker_compose_wait_timeout` gilt pro Host. `docker_compose_stack_wait_timeouts` verwendet relative Stack-Verzeichnisse als Schlüssel. `docker_compose_build: false` überspringt lokale Builds. Build-Ausgaben bleiben wegen möglicher privater Argumente verborgen.",
      "fields": {}
    },
    "en": {
      "title": "Playbook playbooks/docker/update_containers.yml",
      "description": "# Playbook playbooks/docker/update_containers.yml\n\nPlaybook: `playbooks/docker/update_containers.yml`.\n\nPlay and task names as written in the playbook:\n\n- Docker Container Updates (Ansible Watchtower)\n- Clean Summary File\n- Find Docker Compose Files\n- Require Compose files for the mandatory check\n- Update each stack independently\n- Pull registry images before changing containers\n- Build locally defined images before changing containers\n- Update containers and wait for running or healthy services\n- Record the changed stack in the update report\n- Prune Images and Log\n- Fetch Report to Management Server\n- Report stacks that could not be updated\n- Check Docker sources and networks on the updated hosts\n- Run the site-specific Portainer check\n\nRun the corresponding Control command. Roles, inventory and site settings also affect this playbook. Check support for --limit and check mode before use.\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `playbooks/docker/update_containers.yml`\n- `playbooks/docker/tasks/update_compose_stack.yml`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.\n\n## Registry retries and local builds\n\nEach stack pulls, builds and applies its own images. A registry rate limit triggers up to three retries with increasing delays and jitter. A failed pull or build leaves that stack running with its existing containers. The host still attempts the remaining stacks and the update reports the failure. Image pruning runs only after a fully successful update. The Compose health wait defaults to 180 seconds. Set `docker_compose_wait_timeout` for the host or `docker_compose_stack_wait_timeouts` by stack directory relative to the host configuration root. Set `docker_compose_build: false` to skip local builds. Build output is hidden because it may contain private build arguments.",
      "fields": {}
    }
  }
}
```
</details>
