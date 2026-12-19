# Controller-Zeitpläne / Controller schedules

Set `features.schedules: true` and provide `controller_schedules` in the
controller's private settings. For example:

```yaml
controller_schedules:
  - name: inventory
    command: inventory-check
    args: ['--check']
    cron: {minute: '0', hour: '4', weekday: '0'}
    state: present
```

`bin/control schedules --check` reads the crontab, reports conflicts and
previews changes without writing cron entries. Run the command without
`--check` to apply the reviewed configuration. Jobs use the shared
Script Jobs runner and its locks. Set `controller_schedules_database` only
to override `script_jobs_database_path` (fallback `/var/lib/script-jobs/jobs.sqlite3`).
Use `state: absent` with the same name to remove the managed marker and job.

To replace a legacy job, set `legacy_command` to its exact simple `bin/control`
invocation in the existing crontab, with the same command and arguments.
An unmarked legacy job or one with an adjacent `#Ansible: NAME` marker matching
the schedule name can be replaced; an unrelated marker stays untouched even
when the command matches. Review conflicting markers separately. If removal
fails after writing the managed entry, the previous crontab is restored when
it still matches the expected state. Restart commands and legacy `@reboot`
jobs are not adopted or activated.

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "schedules",
  "title": "Controller-Zeitpläne verwalten",
  "documented": true,
  "fields": [
    {
      "id": "check",
      "label": "Vorschau",
      "description": "Crontab-Konflikte und Änderungen nur prüfen.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--check"
      }
    }
  ],
  "sources": [
    "bin/control.d/schedules.json",
    "bin/control.d/schedules.sh",
    "playbooks/maintenance/manage_controller_schedules.yml",
    "scripts/controller_schedules.py",
    "scripts/job_cron_guard.py"
  ],
  "source_hashes": {
    "bin/control.d/schedules.json": "103c9bab33b6778927482bbfe98609d7eac2d9ea2e15908d519253a9da928c82",
    "bin/control.d/schedules.sh": "fd2f75482a85192639ed152ef402af36bc2258b439f449c8d603b0ba011f666b",
    "playbooks/maintenance/manage_controller_schedules.yml": "27c6c9d2e1ca6784022b1d8feb2c9c54315a923497bb67323c4e761e6cd8170a",
    "scripts/controller_schedules.py": "a8e7027b5814108e492163e44802457326fc0c4e42f3a86a8274d95960d1de60",
    "scripts/job_cron_guard.py": "be0bb2445117bbb1e863e779b272a39af1e27b86b6b8222dcaa2b8f5072dc50d"
  },
  "i18n": {
    "de": {
      "title": "Controller-Zeitpläne verwalten",
      "description": "Explizite Controller-Zeitpläne mit dem gemeinsamen Script-Jobs-Cron-Schreiber abgleichen.",
      "fields": {
        "check": {
          "label": "Vorschau",
          "description": "Konflikte und geplante Änderungen ohne Schreibzugriff prüfen."
        }
      }
    },
    "en": {
      "title": "Manage controller schedules",
      "description": "Reconcile explicit controller schedules with the shared Script Jobs cron writer.",
      "fields": {
        "check": {
          "label": "Preview",
          "description": "Check conflicts and proposed changes without writing cron entries."
        }
      }
    }
  }
}
```

</details>
