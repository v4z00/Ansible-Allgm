# Distribute the public Bash library

From the controller, run `.venv/bin/ansible-playbook playbooks/scripts/stage_library.yml --limit TARGET_HOST`. The role copies the loader, shared functions and email mapping to `/root/script-config/lib/`. It does not execute the functions on target hosts.

Select target hosts explicitly with `--limit`.

<details>
<summary>Deutsch</summary>

# Öffentliche Bash-Bibliothek verteilen

Auf dem Controller `.venv/bin/ansible-playbook playbooks/scripts/stage_library.yml --limit ZIELHOST` ausführen. Die Rolle kopiert Loader, gemeinsame Funktionen und Mailtabelle nach `/root/script-config/lib/`. Sie führt die Funktionen auf den Zielhosts nicht aus.

Eine explizite Hostauswahl mit `--limit` ist erforderlich.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "playbook",
  "ref": "playbooks/scripts/stage_library.yml",
  "title": "Öffentliche Bash-Bibliothek verteilen",
  "documented": true,
  "fields": [],
  "constraints": [],
  "sources": [
    "playbooks/scripts/stage_library.yml",
    "roles/script_library/tasks/main.yml"
  ],
  "source_hashes": {
    "playbooks/scripts/stage_library.yml": "4cfa3ce405a991da4a211f5848e32ebb65fb68839469c155f0423b8fbf5ccb01",
    "roles/script_library/tasks/main.yml": "8a77a5020f5cb9cd69531fab2d610f7ff37153ff31d2878fb83f067bb867b89b"
  },
  "i18n": {
    "de": {
      "title": "Öffentliche Bash-Bibliothek verteilen",
      "description": "# Öffentliche Bash-Bibliothek verteilen\n\nAuf dem Controller `.venv/bin/ansible-playbook playbooks/scripts/stage_library.yml --limit ZIELHOST` ausführen. Die Rolle kopiert Loader, gemeinsame Funktionen und Mailtabelle nach `/root/script-config/lib/`. Sie führt die Funktionen auf den Zielhosts nicht aus.\n\nEine explizite Hostauswahl mit `--limit` ist erforderlich.",
      "fields": {}
    },
    "en": {
      "title": "Distribute the public Bash library",
      "description": "# Distribute the public Bash library\n\nFrom the controller, run `.venv/bin/ansible-playbook playbooks/scripts/stage_library.yml --limit TARGET_HOST`. The role copies the loader, shared functions and email mapping to `/root/script-config/lib/`. It does not execute the functions on target hosts.\n\nSelect target hosts explicitly with `--limit`.",
      "fields": {}
    }
  }
}
```

</details>
