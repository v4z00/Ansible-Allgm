# Playbook playbooks/maintenance/update_hosts.yaml

Playbook: `playbooks/maintenance/update_hosts.yaml`.

Play and task names as written in the playbook:

- Update Debian packages
- Require an explicit target
- Validate the Debian target
- Update the package index and installed packages
- Ignore the retired reboot option
- Check for a pending reboot
- Report a pending reboot without restarting
- Write the pending reboot report for the launcher

Run the corresponding Control command. Roles, inventory and site settings also affect this playbook. Check support for --limit and check mode before use.

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `playbooks/maintenance/update_hosts.yaml`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

## Pending reboots (changed in 1.0.2)

This playbook never restarts a host. Ansible cannot tell a command-line opt-in from a value in settings or group variables, so the former option `host_updates_reboot` is ignored and only produces a notice. After package updates, the playbook always checks `/var/run/reboot-required` and reports affected hosts as `NEUSTART AUSSTEHEND`. Restart them separately after approval. The host update launcher `scripts/run_host_updates.sh` prints the affected hosts and appends them to its operations notification. Check mode cannot predict a marker created only during package changes. The marker covers the reboot reasons reported by participating packages.

<details>
<summary>Deutsch</summary>

# Playbook playbooks/maintenance/update_hosts.yaml

Vorhandener Einstieg: `playbooks/maintenance/update_hosts.yaml`.

Im Quelltext benannte Plays/Aufgaben:

- Update Debian packages
- Require an explicit target
- Validate the Debian target
- Update the package index and installed packages
- Ignore the retired reboot option
- Check for a pending reboot
- Report a pending reboot without restarting
- Write the pending reboot report for the launcher

Ausfuehrung bevorzugt ueber den passenden Control-Befehl. Die Datei allein beschreibt nicht alle effektiven Variablen: Rollen, Inventar und lokale Standortkonfiguration wirken weiterhin. Keine allgemeinen --check-/Limit-Garantien daraus ableiten.


## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `playbooks/maintenance/update_hosts.yaml`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.

## Ausstehende Neustarts (geaendert in 1.0.2)

Dieses Playbook startet keine Hosts neu. Ansible kann eine Angabe auf der
Kommandozeile nicht von einem Wert in settings.yml oder group_vars unterscheiden.
Die fruehere Option host_updates_reboot wird deshalb ignoriert und erzeugt nur
einen Hinweis. Nach dem Paketupdate prueft das Playbook immer
/var/run/reboot-required und meldet betroffene Hosts als NEUSTART AUSSTEHEND.
Den Neustart nach Freigabe separat ausfuehren. Der Host-Update-Starter
scripts/run_host_updates.sh gibt die betroffenen Hosts aus und haengt sie an seine
Betriebsmeldung an. Check-Mode kann einen erst durch einen echten Paketlauf
entstehenden Marker nicht vorhersehen. Die Markerpruefung ist keine allgemeine
Erkennung aller Neustartgruende.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "playbook",
  "ref": "playbooks/maintenance/update_hosts.yaml",
  "title": "Playbook playbooks/maintenance/update_hosts.yaml",
  "documented": false,
  "fields": [],
  "constraints": [],
  "sources": [
    "playbooks/maintenance/update_hosts.yaml"
  ],
  "source_hashes": {
    "playbooks/maintenance/update_hosts.yaml": "9be58a03744ab016584bdb8b7b66b8dd248b28a7de6357641a4bad3c9b45ad33"
  },
  "i18n": {
    "de": {
      "title": "Playbook playbooks/maintenance/update_hosts.yaml",
      "description": "# Playbook playbooks/maintenance/update_hosts.yaml\n\nVorhandener Einstieg: `playbooks/maintenance/update_hosts.yaml`.\n\nIm Quelltext benannte Plays/Aufgaben:\n\n- Update Debian packages\n- Require an explicit target\n- Validate the Debian target\n- Update the package index and installed packages\n- Ignore the retired reboot option\n- Check for a pending reboot\n- Report a pending reboot without restarting\n- Write the pending reboot report for the launcher\n\nAusfuehrung bevorzugt ueber den passenden Control-Befehl. Die Datei allein beschreibt nicht alle effektiven Variablen: Rollen, Inventar und lokale Standortkonfiguration wirken weiterhin. Keine allgemeinen --check-/Limit-Garantien daraus ableiten.\n\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `playbooks/maintenance/update_hosts.yaml`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.\n\n## Ausstehende Neustarts (geaendert in 1.0.2)\n\nDieses Playbook startet keine Hosts neu. Ansible kann eine Angabe auf der\nKommandozeile nicht von einem Wert in settings.yml oder group_vars unterscheiden.\nDie fruehere Option host_updates_reboot wird deshalb ignoriert und erzeugt nur\neinen Hinweis. Nach dem Paketupdate prueft das Playbook immer\n/var/run/reboot-required und meldet betroffene Hosts als NEUSTART AUSSTEHEND.\nDen Neustart nach Freigabe separat ausfuehren. Der Host-Update-Starter\nscripts/run_host_updates.sh gibt die betroffenen Hosts aus und haengt sie an seine\nBetriebsmeldung an. Check-Mode kann einen erst durch einen echten Paketlauf\nentstehenden Marker nicht vorhersehen. Die Markerpruefung ist keine allgemeine\nErkennung aller Neustartgruende.",
      "fields": {}
    },
    "en": {
      "title": "Playbook playbooks/maintenance/update_hosts.yaml",
      "description": "# Playbook playbooks/maintenance/update_hosts.yaml\n\nPlaybook: `playbooks/maintenance/update_hosts.yaml`.\n\nPlay and task names as written in the playbook:\n\n- Update Debian packages\n- Require an explicit target\n- Validate the Debian target\n- Update the package index and installed packages\n- Ignore the retired reboot option\n- Check for a pending reboot\n- Report a pending reboot without restarting\n- Write the pending reboot report for the launcher\n\nRun the corresponding Control command. Roles, inventory and site settings also affect this playbook. Check support for --limit and check mode before use.\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `playbooks/maintenance/update_hosts.yaml`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.\n\n## Pending reboots (changed in 1.0.2)\n\nThis playbook never restarts a host. Ansible cannot tell a command-line opt-in from a value in settings or group variables, so the former option `host_updates_reboot` is ignored and only produces a notice. After package updates, the playbook always checks `/var/run/reboot-required` and reports affected hosts as `NEUSTART AUSSTEHEND`. Restart them separately after approval. The host update launcher `scripts/run_host_updates.sh` prints the affected hosts and appends them to its operations notification. Check mode cannot predict a marker created only during package changes. The marker covers the reboot reasons reported by participating packages.",
      "fields": {}
    }
  }
}
```

</details>
