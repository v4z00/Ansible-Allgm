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
  "title": "Configure job collection and reporting",
  "documented": true,
  "fields": [],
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
    "lib/control/helpers.sh": "c2ed73fe1df234686be8e83592154f97cb74ffe5642379642f85f893f71a2f92",
    "playbooks/scripts/setup_controller.yml": "7d6e336721b80f30686c4eb87e412a7343142edf2ade81182471c68d275d66c8"
  },
  "i18n": {
    "en": {
      "title": "Configure job collection and reporting",
      "description": "Run `bin/control jobs-setup --check` to preview the local schedules and remove `--check` to apply. Set the private targets, summary schedule and delivery settings first. This command schedules collection and reporting.",
      "fields": {}
    },
    "de": {
      "title": "Ergebnissammlung und Berichte einrichten",
      "description": "`bin/control jobs-setup --check` zeigt die lokalen Zeitpläne in der Vorschau. Ohne `--check` übernehmen. Ziele, Zusammenfassungszeit und Versandwerte vorher privat konfigurieren.",
      "fields": {}
    }
  }
}
```

</details>
