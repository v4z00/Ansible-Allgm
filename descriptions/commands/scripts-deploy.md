# Deploy configured scripts and schedules

Run `bin/control scripts-deploy --limit HOST --check` to preview the configured Linux cron jobs or Windows profiles. Apply without `--check`. The target platform is selected from the inventory. Private profiles and credentials stay local.

<details>
<summary>Deutsch</summary>

# Konfigurierte Skripte und Zeitpläne ausrollen

`bin/control scripts-deploy --limit HOST --check` prüft die konfigurierten Linux-Cronjobs oder Windows-Profile. Ohne `--check` übernehmen. Die Plattform kommt aus dem Inventory. Private Profile und Zugangsdaten bleiben lokal.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "scripts-deploy",
  "title": "Deploy configured scripts and schedules",
  "documented": true,
  "fields": [
    {
      "id": "limit",
      "label": "Target",
      "description": "Inventory host or group.",
      "type": "string",
      "required": true,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--limit"
      },
      "completion": {
        "source": "inventory.targets"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/scripts-deploy.json",
    "bin/control.d/scripts-deploy.sh",
    "lib/control/helpers.sh",
    "playbooks/scripts/deploy_profiles.yml",
    "playbooks/scripts/deploy_jobs.yml",
    "playbooks/windows/deploy_profiles.yml"
  ],
  "source_hashes": {
    "bin/control.d/scripts-deploy.json": "462eb85577883084aa616d9a01795906c04fabc4d7745a6874134bec2e74d8e6",
    "bin/control.d/scripts-deploy.sh": "82b9a8923f18eefb6112f69ee67d70b33e39289bf33cf484c62f2cec91ed3b15",
    "lib/control/helpers.sh": "084ff9317ee9ee8252752208a69f7fb4f706bc2ed16b1718288e3973da5ab6f5",
    "playbooks/scripts/deploy_profiles.yml": "2c66b7960c83defc8b3653a22bee7c4430aa3924994e7dad2d199ee7c0fa0187",
    "playbooks/scripts/deploy_jobs.yml": "2130e09fdf591f239dce5959d61e3f3a5642625dc93e61f0f94e7b0738c5da1c",
    "playbooks/windows/deploy_profiles.yml": "86d31bfeaa987310270b604c28045bfc484a3fd3052d8c0b1be6734dd1604b9f"
  },
  "i18n": {
    "en": {
      "title": "Deploy configured scripts and schedules",
      "description": "Run `bin/control scripts-deploy --limit HOST --check` to preview the configured Linux cron jobs or Windows profiles. Apply without `--check`. The target platform is selected from the inventory. Private profiles and credentials stay local.",
      "fields": {
        "limit": {
          "label": "Target",
          "description": "Inventory host or group."
        }
      }
    },
    "de": {
      "title": "Konfigurierte Skripte und Zeitpläne ausrollen",
      "description": "`bin/control scripts-deploy --limit HOST --check` prüft die konfigurierten Linux-Cronjobs oder Windows-Profile. Ohne `--check` übernehmen. Die Plattform kommt aus dem Inventory. Private Profile und Zugangsdaten bleiben lokal.",
      "fields": {
        "limit": {
          "label": "Ziel",
          "description": "Inventory-Host oder -Gruppe."
        }
      }
    }
  }
}
```

</details>
