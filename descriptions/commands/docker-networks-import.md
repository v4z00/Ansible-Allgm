# Inspect and adopt existing Docker networks

`bin/control docker-networks-import` uses the ordinary Ansible inventory and
intersects `--limit` with `docker_deployment_hosts`. The limit is mandatory.
`my-help docker-networks-import` and `bin/control docker-net-import` invoke
the same command. An explicit `-i` or Vault option can be supplied as with
Ansible. Docker and Python 3 must be available on the targets.

In a terminal, start with `my-help`, then run `my-help docker-networks-import`
without further arguments. Choose the Docker group or enter a host/group,
review the per-host report and select the numbers of the networks to adopt.
Confirm with `yes` to save external definitions. Enter cancels. The dialog
revalidates the selection before saving and requires no hash entry.

```sh
# Inspect, without writing controller definitions.
bin/control docker-networks-import --limit docker_deployment_hosts

# Select only this network on this host and review the plan hash.
bin/control docker-networks-import --limit docker_deployment_hosts \
  --select docker-example/mail-net

# Repeat the same selection to adopt it, substituting the displayed hash.
bin/control docker-networks-import --limit docker_deployment_hosts \
  --select docker-example/mail-net --apply PLAN_SHA256
```

Repeat `--select` for more networks. The apply run reads Docker and compares
inventory again before atomically adding the selected definitions. A changed
plan or an existing conflicting definition (including `state: absent`)
blocks the entire selection. Running an already satisfied selection is a
no-op. System, ingress, configuration-only, Swarm/stack-managed and
Compose-labelled networks are excluded. The report shows local host names,
network properties, IPAM pools and observed container names. Container
membership is neither persisted nor reconciled. Labels and unrecognized option
values are hidden; the report records only whether unrepresented metadata
exists. Drift checks compare the recorded fields, not redacted values.

The default `external` mode is appropriate for separately operated networks,
including an external mail relay network. It supplies explicit IPAM to
`docker-check`; that command checks recorded network properties live unless
`--skip-tags docker_live` is used. Network deployment never creates, updates
or deletes external imports.

Use the same `--managed` flag on the selected preview and apply to opt into
deployment. This is limited to local bridge networks with the default IPAM
driver, one explicit IPv4 pool and at most one enabled IPv6 pool, gateways,
and no options, ranges, auxiliary addresses, unrepresented settings or
attachable flag. Macvlan/ipvlan and networks with several pools can only be
imported as external. Deployment checks existing managed imports for drift
before changes. It creates missing ones using the standard IPAM validation and
a create-only Docker command, so even a concurrent name collision cannot cause
replacement or removal of an existing network.
An existing import cannot be converted to a different mode by importing again.

The controller stores definitions by inventory hostname in private
`.local/docker-networks.json` (0600). Updates do not own this file, and
`controller-backup` and `controller-restore` include it. Ansible inventory and
`docker_networks` are unchanged. The import operation itself only reads Docker.

## Deutsch

`bin/control docker-networks-import --limit docker_deployment_hosts` zeigt
eine getrennte Vorschau je Ansible-Zielhost. Ein Limit ist Pflicht. Mit
`--select HOST/NETZ` wählst du die gewünschten Definitionen aus. Wiederhole
dieselbe Auswahl erst nach Sichtprüfung mit `--apply PLAN_SHA256`; der Lauf
erhebt die Daten erneut und prüft den Hash. Ohne bestätigten Plan werden keine
Definitionen gespeichert. Vorhandene Einträge werden auch bei `state: absent`
nicht übernommen oder überschrieben. Wiederholung mit unverändertem Bestand
schreibt nichts.

Interaktiv: `my-help` zeigt den Eintrag. Danach `my-help docker-networks-import`
ohne weitere Argumente öffnen, `1` für die Docker-Gruppe oder `2` für einen
bestimmten Host bzw. eine andere Gruppe wählen. In der Vorschau die Nummern
der gewünschten Netze auswählen und mit `ja` bestätigen. Enter bricht ab.
Der Dialog prüft die Auswahl unmittelbar vor dem Schreiben erneut. Der
Plan-Hash ist nur für den Aufruf mit Argumenten nötig.

Standard ist `external`: `docker-check` nutzt die gespeicherten IPAM-Pools und
prüft Abweichungen live; das Netzwerk-Deployment ändert externe Importe nie.
`--managed` muss bei Vorschau und Übernahme gesetzt sein und ist auf vollständig
abbildbare lokale Bridge-Netze eingeschränkt. Macvlan/IPvlan und mehrere Pools
sind nur als externe Importe möglich. Verbundene Container werden nur angezeigt.
Rohe Labels, unbekannte Optionswerte und Docker-Inspect-Rohdaten bleiben verborgen.

Die separate, private Ablage `.local/docker-networks.json` wird vom
Controller-Backup erfasst. Inventory und Hostvars bleiben unverändert.

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "docker-networks-import",
  "title": "Bestehende Docker-Netze prüfen und gezielt übernehmen",
  "documented": true,
  "fields": [],
  "constraints": [],
  "sources": [
    "bin/control.d/docker-networks-import.json",
    "bin/control.d/docker-networks-import.sh",
    "playbooks/docker/import_networks.yml",
    "scripts/docker_network_import.py",
    "scripts/docker_network_inventory.py"
  ],
  "source_hashes": {
    "bin/control.d/docker-networks-import.json": "20a5a38d28a1ff6dff8c2df6fd3acf08a338dd1b0c3793e07c469dce44b51007",
    "bin/control.d/docker-networks-import.sh": "02041187b3daa4cacc8a9d574bda9b2cf8d66d0de67b757d64d9658138c1a9e9",
    "playbooks/docker/import_networks.yml": "0c30950c4086bbf872d069e24ce364e3c660fcc361be9165ebfe7778711ef91a",
    "scripts/docker_network_import.py": "b36240efae3633ff8b924bd0864c108fe90535d83e948fea80f4125167020a64",
    "scripts/docker_network_inventory.py": "e74ad433b6cf7aea4807d0f7e14d1107dddeeb0669f30142ce747a2c4449557e"
  },
  "i18n": {
    "de": {
      "title": "Bestehende Docker-Netze prüfen und gezielt übernehmen",
      "description": "Liest Docker-Netze je gewähltem Ansible-Zielhost. Speichert nur die mit --select und geprüftem Plan-Hash bestätigte Auswahl in der privaten Controller-Ablage. Extern ist Standard; --managed erfordert vollständig abbildbare Bridge-Netze.",
      "fields": {}
    },
    "en": {
      "title": "Inspect and adopt existing Docker networks",
      "description": "Reads Docker networks per selected Ansible target. Saves only entries selected with --select and confirmed by their plan hash. External is the default; --managed requires fully representable bridge networks.",
      "fields": {}
    }
  }
}
```
