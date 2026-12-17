# Playbook playbooks/maintenance/update_hosts.yaml

Playbook: `playbooks/maintenance/update_hosts.yaml`.

Play and task names as written in the playbook:

- Update Debian packages
- Require an explicit target
- Validate the Debian target
- Update the package index and installed packages
- Check for a pending reboot
- Report a pending reboot without restarting
- Write the pending reboot report for the launcher
- Reboot only after an explicit manual opt-in and wait for the host to return

Run the corresponding Control command. Roles, inventory and site settings also affect this playbook. Check support for --limit and check mode before use.

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

## Sources and maintenance

- `playbooks/maintenance/update_hosts.yaml`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

## Optional reboot (added in 1.0.1, changed in 1.0.2)

After package updates, the playbook always checks `/var/run/reboot-required` and reports affected hosts as `NEUSTART AUSSTEHEND`. It does not restart them. Run the restart separately after approval. Since 1.0.2 the host update launcher `scripts/run_host_updates.sh` forces `host_updates_reboot=false` as an extra variable. This also overrides a stray value in settings or group variables. The launcher prints the affected hosts and appends them to the operations notification.

Only a manual run with `host_updates_reboot=true` reboots. Hosts then update one at a time and reboot if the marker exists. Ansible allows 600 seconds for reconnection, then waits another 15 seconds. Failure stops the play before the next host. Keep the option out of global settings and group variables. Check mode never reboots and cannot predict a marker created only during package changes. The marker covers the reboot reasons reported by participating packages.

To opt in manually, use `--extra-vars '{"host_updates_reboot": true}'`. There is no verified form binding for this extra variable.

<details>
<summary>Deutsch</summary>

# Playbook playbooks/maintenance/update_hosts.yaml

Vorhandener Einstieg: `playbooks/maintenance/update_hosts.yaml`.

Im Quelltext benannte Plays/Aufgaben:

- Update Debian packages
- Require an explicit target
- Validate the Debian target
- Update the package index and installed packages
- Check for a pending reboot
- Report a pending reboot without restarting
- Write the pending reboot report for the launcher
- Reboot only after an explicit manual opt-in and wait for the host to return

Ausfuehrung bevorzugt ueber den passenden Control-Befehl. Die Datei allein beschreibt nicht alle effektiven Variablen: Rollen, Inventar und lokale Standortkonfiguration wirken weiterhin. Keine allgemeinen --check-/Limit-Garantien daraus ableiten.


## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

## Quellen und Pflege

- `playbooks/maintenance/update_hosts.yaml`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.

## Optionaler Neustart (Ergaenzung 1.0.1, geaendert in 1.0.2)

Nach dem Paketupdate prueft das Playbook immer /var/run/reboot-required und meldet
betroffene Hosts als NEUSTART AUSSTEHEND, ohne sie neu zu starten. Den Neustart
nach Freigabe separat ausfuehren. Der Host-Update-Starter scripts/run_host_updates.sh
erzwingt seit 1.0.2 host_updates_reboot=false als Extra-Variable. Das gilt auch
gegenueber einem versehentlich gesetzten Wert in settings.yml oder group_vars. Der
Starter gibt die betroffenen Hosts aus und haengt sie an die Betriebsmeldung an.

Nur ein manueller Aufruf mit host_updates_reboot=true startet neu. Dann werden Hosts
einzeln aktualisiert und bei vorhandenem Marker neu gestartet. Ansible prueft die
Rueckkehr bis zu 600 Sekunden und wartet danach 15 Sekunden. Fehler stoppen den
gesamten Play vor dem naechsten Host. Keine Aktivierung in settings.yml oder
group_vars vornehmen. Check-Mode rebootet nicht; ein durch einen echten Paketlauf
erst entstehender Marker ist dabei nicht vorhersehbar. Die Markerpruefung ist keine
allgemeine Erkennung aller Neustartgruende.

CLI-Uebergabe bei manueller Anwendung: `--extra-vars '{"host_updates_reboot": true}'`.
Fuer diese Extra-Variable besteht kein geprueftes Formularbinding.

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
  "fields": [
    {
      "id": "host_updates_reboot",
      "label": "Neustart nach Paketupdate",
      "description": "Nur bei manuell ausdruecklich true und vorhandenem /var/run/reboot-required. Dann seriell mit Abbruch bei Fehler; Standard false. Der Cronstarter erzwingt false und meldet ausstehende Neustarts.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "default": false
    }
  ],
  "constraints": [],
  "sources": [
    "playbooks/maintenance/update_hosts.yaml"
  ],
  "source_hashes": {
    "playbooks/maintenance/update_hosts.yaml": "a7ce4e5c8892eb6899b20345f0bd1a70018f1a4a6f8190d8f4c8ab8b8790cdfd"
  },
  "i18n": {
    "de": {
      "title": "Playbook playbooks/maintenance/update_hosts.yaml",
      "description": "# Playbook playbooks/maintenance/update_hosts.yaml\n\nVorhandener Einstieg: `playbooks/maintenance/update_hosts.yaml`.\n\nIm Quelltext benannte Plays/Aufgaben:\n\n- Update Debian packages\n- Require an explicit target\n- Validate the Debian target\n- Update the package index and installed packages\n- Check for a pending reboot\n- Report a pending reboot without restarting\n- Write the pending reboot report for the launcher\n- Reboot only after an explicit manual opt-in and wait for the host to return\n\nAusfuehrung bevorzugt ueber den passenden Control-Befehl. Die Datei allein beschreibt nicht alle effektiven Variablen: Rollen, Inventar und lokale Standortkonfiguration wirken weiterhin. Keine allgemeinen --check-/Limit-Garantien daraus ableiten.\n\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\n## Quellen und Pflege\n\n- `playbooks/maintenance/update_hosts.yaml`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.\n\n## Optionaler Neustart (Ergaenzung 1.0.1, geaendert in 1.0.2)\n\nNach dem Paketupdate prueft das Playbook immer /var/run/reboot-required und meldet\nbetroffene Hosts als NEUSTART AUSSTEHEND, ohne sie neu zu starten. Den Neustart\nnach Freigabe separat ausfuehren. Der Host-Update-Starter scripts/run_host_updates.sh\nerzwingt seit 1.0.2 host_updates_reboot=false als Extra-Variable. Das gilt auch\ngegenueber einem versehentlich gesetzten Wert in settings.yml oder group_vars. Der\nStarter gibt die betroffenen Hosts aus und haengt sie an die Betriebsmeldung an.\n\nNur ein manueller Aufruf mit host_updates_reboot=true startet neu. Dann werden Hosts\neinzeln aktualisiert und bei vorhandenem Marker neu gestartet. Ansible prueft die\nRueckkehr bis zu 600 Sekunden und wartet danach 15 Sekunden. Fehler stoppen den\ngesamten Play vor dem naechsten Host. Keine Aktivierung in settings.yml oder\ngroup_vars vornehmen. Check-Mode rebootet nicht; ein durch einen echten Paketlauf\nerst entstehender Marker ist dabei nicht vorhersehbar. Die Markerpruefung ist keine\nallgemeine Erkennung aller Neustartgruende.\n\nCLI-Uebergabe bei manueller Anwendung: `--extra-vars '{\"host_updates_reboot\": true}'`.\nFuer diese Extra-Variable besteht kein geprueftes Formularbinding.",
      "fields": {
        "host_updates_reboot": {
          "label": "Neustart nach Paketupdate",
          "description": "Nur bei manuell ausdruecklich true und vorhandenem /var/run/reboot-required. Dann seriell mit Abbruch bei Fehler; Standard false. Der Cronstarter erzwingt false und meldet ausstehende Neustarts."
        }
      }
    },
    "en": {
      "title": "Playbook playbooks/maintenance/update_hosts.yaml",
      "description": "# Playbook playbooks/maintenance/update_hosts.yaml\n\nPlaybook: `playbooks/maintenance/update_hosts.yaml`.\n\nPlay and task names as written in the playbook:\n\n- Update Debian packages\n- Require an explicit target\n- Validate the Debian target\n- Update the package index and installed packages\n- Check for a pending reboot\n- Report a pending reboot without restarting\n- Write the pending reboot report for the launcher\n- Reboot only after an explicit manual opt-in and wait for the host to return\n\nRun the corresponding Control command. Roles, inventory and site settings also affect this playbook. Check support for --limit and check mode before use.\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\n## Sources and maintenance\n\n- `playbooks/maintenance/update_hosts.yaml`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.\n\n## Optional reboot (added in 1.0.1, changed in 1.0.2)\n\nAfter package updates, the playbook always checks `/var/run/reboot-required` and reports affected hosts as `NEUSTART AUSSTEHEND`. It does not restart them. Run the restart separately after approval. Since 1.0.2 the host update launcher `scripts/run_host_updates.sh` forces `host_updates_reboot=false` as an extra variable. This also overrides a stray value in settings or group variables. The launcher prints the affected hosts and appends them to the operations notification.\n\nOnly a manual run with `host_updates_reboot=true` reboots. Hosts then update one at a time and reboot if the marker exists. Ansible allows 600 seconds for reconnection, then waits another 15 seconds. Failure stops the play before the next host. Keep the option out of global settings and group variables. Check mode never reboots and cannot predict a marker created only during package changes. The marker covers the reboot reasons reported by participating packages.\n\nTo opt in manually, use `--extra-vars '{\"host_updates_reboot\": true}'`. There is no verified form binding for this extra variable.",
      "fields": {
        "host_updates_reboot": {
          "label": "Reboot after package updates",
          "description": "Reboot only when manually set to true and /var/run/reboot-required exists. Process one host at a time and stop on failure. Defaults to false. The cron launcher forces false and reports pending reboots."
        }
      }
    }
  }
}
```

</details>
