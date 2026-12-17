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
  "title": "Konfigurierte Skripte und Zeitpläne ausrollen",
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
    "bin/control.d/scripts-deploy.json",
    "bin/control.d/scripts-deploy.sh",
    "lib/control/helpers.sh",
    "playbooks/scripts/deploy_profiles.yml",
    "playbooks/scripts/deploy_jobs.yml",
    "playbooks/windows/deploy_profiles.yml"
  ],
  "source_hashes": {
    "bin/control.d/scripts-deploy.json": "36bd9a5ba2c2e6feeb18d08b1b7e24f74afe2258311edfdb296b655259737ce1",
    "bin/control.d/scripts-deploy.sh": "82b9a8923f18eefb6112f69ee67d70b33e39289bf33cf484c62f2cec91ed3b15",
    "lib/control/helpers.sh": "0e85c228bff745eb7ca81fa523a35588d5e935b83a976a66844f738ee119de6b",
    "playbooks/scripts/deploy_profiles.yml": "2c66b7960c83defc8b3653a22bee7c4430aa3924994e7dad2d199ee7c0fa0187",
    "playbooks/scripts/deploy_jobs.yml": "edd03410ebe85c1e8bb786784d938f0fc988288b890af940a46b0f29cfd71975",
    "playbooks/windows/deploy_profiles.yml": "e2b457ef4c619ec94a3a30cb6b0f92602eaded0301ebc83115c0a86b3d46d1ea"
  },
  "i18n": {
    "en": {
      "title": "Deploy configured scripts and schedules",
      "description": "Run `bin/control scripts-deploy --limit HOST --check` to preview the configured Linux cron jobs or Windows profiles. Apply without `--check`. The target platform is selected from the inventory. Private profiles and credentials stay local.",
      "fields": {
        "limit": {
          "label": "Target",
          "description": "Inventory host or group."
        },
        "check": {
          "label": "Check mode",
          "description": "Request Ansible check mode. Coverage depends on the playbook."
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
        },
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
