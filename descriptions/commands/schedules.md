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

For a scheduled `controller-backup` that should apply its verified retention,
set `args: ['--rotate']`. Review `bin/control controller-backup --retention-preview`
and the separate Linux and OpenWrt retention previews before enabling the jobs.
Keep existing per-kind site policies where configured.

`bin/control schedules --check` reads the crontab, reports conflicts and
previews changes without writing cron entries. Run the command without
`--check` to apply the reviewed configuration. Jobs use the shared
Script Jobs runner and its locks. Set `controller_schedules_database` only
to override `script_jobs_database_path` (fallback `/var/lib/script-jobs/jobs.sqlite3`).
Use `state: absent` with the same name to remove the managed marker and job.

With `features.schedules: false`, the command and playbook skip successfully,
and existing managed jobs do not invoke their handlers. The crontab is unchanged.

## Exported commands and approvals

An installed add-on declares `schedule_policy` in the command object of its
exported `bin/control.d/COMMAND.json`. Use `automatic` only if the handler
cannot restart a system under any supported argument or configuration.
Use `approval` for commands that can restart a system. Without a declaration,
an add-on command cannot be scheduled. The policy is checked again before an
automatic invocation, so a later change to `approval` stops existing autojobs.

`mode: approval` records an individual approval reminder at each due time.
Provide `approval.target`, `approval.reason`, `approval.interruption` and
`approval.manual_steps` as short, single-line text. Use the same controller
account that manages the private job database. The reminder records the time
with its UTC offset and the four fields as a warning in the Script Jobs
database. Configured Script Jobs reports can carry the reminder; otherwise
it is available in the local database. No handler or command arguments are
executed. Any actual restart requires separate approval for that target and
time, followed by manual execution. Approval reminders do not adopt legacy jobs.

## Calendar rules and legacy entries

Use `cron: {minute: '0', hour: '4', weekday: '0', month_week: last}` for
04:00 on the last Sunday of each month, in the controller's local cron time
zone. `month_week: last` requires one weekday and a fixed hour and minute;
omit `day` or leave it at `'*'`. It works in both modes and does not take a
shell expression.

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
    "playbooks/maintenance/manage_controller_schedules.yml": "76ce69980b404658671bb755555ff8776e88f8a0c7ba6e11a93bc0478b058086",
    "scripts/controller_schedules.py": "8d6790be0284378ec7f96cde0e5b23a2da43df2addb8429bbba7c20456bffa72",
    "scripts/job_cron_guard.py": "be0bb2445117bbb1e863e779b272a39af1e27b86b6b8222dcaa2b8f5072dc50d"
  },
  "i18n": {
    "de": {
      "title": "Controller-Zeitpläne verwalten",
      "description": "Controller-Zeitpläne und Einzelfreigabe-Erinnerungen mit Script Jobs verwalten.",
      "fields": {
        "check": {
          "label": "Vorschau",
          "description": "Konflikte und geplante Änderungen ohne Schreibzugriff prüfen."
        }
      }
    },
    "en": {
      "title": "Manage controller schedules",
      "description": "Manage controller schedules and individual approval reminders with Script Jobs.",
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
