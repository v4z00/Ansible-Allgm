# Playbook playbooks/docker/check_docker.yml

Playbook: `playbooks/docker/check_docker.yml`.

Play and task names as written in the playbook:

- Inspect Docker sources and existing networks
- Validate network definitions
- Check Compose sources on the controller without displaying configuration
- Show sanitized check results
- Require successful Compose validation
- Compare actual Docker networks with their definitions
- Validate fixed addresses in unmanaged external networks

Run the corresponding Control command. Roles, inventory and site settings also affect this playbook. Check support for --limit and check mode before use.

For an external Compose network with fixed addresses and no matching
`docker_networks` entry, the check reads the target host's Docker IPAM pools
once per resolved network name. It accepts only the exact name returned by
Docker, requires usable subnet and gateway data, and checks address family,
subnet membership, reserved addresses and duplicate fixed assignments.
The deployment still uses only `docker_networks`; its present definitions and
live comparisons take precedence, and `state: absent` is rejected for external
Compose assignments. With `--skip-tags docker_live`, no network is queried and
fixed addresses still require explicit IPAM to pass. Raw inspection data are
hidden.

Definitions adopted with [docker-networks-import](../commands/docker-networks-import.md)
provide explicit host-local IPAM and are compared with the current Docker
network separately under `docker_live`.

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `playbooks/docker/check_docker.yml`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

<details>
<summary>Deutsch</summary>

# Playbook playbooks/docker/check_docker.yml

Vorhandener Einstieg: `playbooks/docker/check_docker.yml`.

Im Quelltext benannte Plays/Aufgaben:

- Inspect Docker sources and existing networks
- Validate network definitions
- Check Compose sources on the controller without displaying configuration
- Show sanitized check results
- Require successful Compose validation
- Compare actual Docker networks with their definitions
- Validate fixed addresses in unmanaged external networks

Ausfuehrung bevorzugt ueber den passenden Control-Befehl. Die Datei allein beschreibt nicht alle effektiven Variablen: Rollen, Inventar und lokale Standortkonfiguration wirken weiterhin. Keine allgemeinen --check-/Limit-Garantien daraus ableiten.

Für externe Compose-Netze mit festen Adressen ohne passenden Eintrag in
`docker_networks` prüft das Playbook die Docker-IPAM-Pools des Zielhosts einmal
pro aufgelöstem Netzwerknamen. Es akzeptiert nur den exakt von Docker
zurückgegebenen Namen und brauchbare Subnetz- und Gateway-Daten. Adressfamilie,
Subnetzzugehörigkeit, reservierte Adressen und doppelte feste Zuordnungen werden
geprüft. Das Deployment nutzt weiterhin nur `docker_networks`. Vorhandene
Sollwerte und ihr Live-Abgleich haben Vorrang; `state: absent` führt bei
externer Nutzung zum Fehler. Mit `--skip-tags docker_live` entfallen die
Zielhostabfragen und feste Adressen benötigen weiterhin explizite IPAM-Daten.
Rohe Inspektionsdaten bleiben verborgen.

Mit [docker-networks-import](../commands/docker-networks-import.md)
übernommene Definitionen liefern explizite IPAM-Daten pro Host und werden
unter `docker_live` separat mit Docker abgeglichen.


## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `playbooks/docker/check_docker.yml`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "playbook",
  "ref": "playbooks/docker/check_docker.yml",
  "title": "Playbook playbooks/docker/check_docker.yml",
  "documented": false,
  "fields": [],
  "constraints": [],
  "sources": [
    "playbooks/docker/check_docker.yml"
  ],
  "source_hashes": {
    "playbooks/docker/check_docker.yml": "0af00a5348614700723c2863603da31a1e6406b19134afaad513302e95ce8b1c"
  },
  "i18n": {
    "de": {
      "title": "Playbook playbooks/docker/check_docker.yml",
      "description": "# Docker-Quellen und Netze prüfen\n\nDas Playbook `playbooks/docker/check_docker.yml` prüft Compose-Quellen auf dem Controller und gleicht verwaltete Netze auf dem Zielhost gegen `docker_networks` ab.\n\nFür externe Netze mit festen Compose-Adressen ohne passenden verwalteten Eintrag prüft es die Docker-IPAM-Pools auf dem Zielhost einmal pro exakt aufgelöstem Netzwerknamen. Adressfamilie, Subnetz, reservierte Adressen und doppelte Zuordnungen bleiben Pflichtprüfungen. Fehlende IPAM-Daten oder `state: absent` führen zum Fehler. Bei `--skip-tags docker_live` benötigen feste Adressen weiterhin explizite IPAM-Daten. Die Prüfung gibt keine rohen Docker-Daten aus und ändert die Deployment-Liste nicht.",
      "fields": {}
    },
    "en": {
      "title": "Playbook playbooks/docker/check_docker.yml",
      "description": "# Check Docker sources and networks\n\nThe `playbooks/docker/check_docker.yml` playbook checks Compose sources on the controller and compares managed networks on the target host with `docker_networks`.\n\nFor fixed Compose addresses on external networks without a matching managed entry, it checks the target host's Docker IPAM pools once per exact resolved name. Address family, subnet, reserved addresses and duplicate assignments are all checked. Missing IPAM data or `state: absent` fails validation. With `--skip-tags docker_live`, fixed addresses still require explicit IPAM. The check hides raw Docker data and leaves the deployment list untouched.",
      "fields": {}
    }
  }
}
```

</details>
