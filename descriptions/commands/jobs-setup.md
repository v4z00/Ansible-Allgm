# Configure job collection and reporting

Run `bin/control jobs-setup --check` to preview the local schedules and remove `--check` to apply. Set the private targets, summary schedule and delivery settings first. This command schedules collection and reporting.

<details>
<summary>Deutsch</summary>

# Ergebnissammlung und Berichte einrichten

`bin/control jobs-setup --check` zeigt die lokalen Zeitpläne in der Vorschau. Ohne `--check` übernehmen. Ziele, Zusammenfassungszeit und Versandwerte vorher privat konfigurieren.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "jobs-setup",
  "title": "Ergebnissammlung und Berichte einrichten",
  "documented": true,
  "fields": [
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
    "bin/control.d/jobs-setup.json",
    "bin/control.d/jobs-setup.sh",
    "lib/control/helpers.sh",
    "playbooks/scripts/setup_controller.yml"
  ],
  "source_hashes": {
    "bin/control.d/jobs-setup.json": "63f430f3a1d80bda375415318e53f93178042deded2bc1ab0da12d072a644e1a",
    "bin/control.d/jobs-setup.sh": "f8a0f70ed8b305ec857d72a3e7c56c1a300594e10ab15d9800d3f7279675647d",
    "lib/control/helpers.sh": "e60ee7c50f52937f7a00c0b96f37cb693659efc1f1ef80df46a3365c7312c65e",
    "playbooks/scripts/setup_controller.yml": "7d6e336721b80f30686c4eb87e412a7343142edf2ade81182471c68d275d66c8"
  },
  "i18n": {
    "en": {
      "title": "Configure job collection and reporting",
      "description": "Run `bin/control jobs-setup --check` to preview the local schedules and remove `--check` to apply. Set the private targets, summary schedule and delivery settings first. This command schedules collection and reporting.",
      "fields": {
        "check": {
          "label": "Check mode",
          "description": "Request Ansible check mode. Coverage depends on the playbook."
        }
      }
    },
    "de": {
      "title": "Ergebnissammlung und Berichte einrichten",
      "description": "`bin/control jobs-setup --check` zeigt die lokalen Zeitpläne in der Vorschau. Ohne `--check` übernehmen. Ziele, Zusammenfassungszeit und Versandwerte vorher privat konfigurieren.",
      "fields": {
        "check": {
          "label": "Nur Vorschau",
          "description": "Ansible-Check-Mode anfordern. Den Umfang bestimmt das Playbook."
        }
      }
    }
  }
}
```

</details>
