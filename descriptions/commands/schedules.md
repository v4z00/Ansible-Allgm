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

An installed add-on declares `schedule_policy` on its canonical command.
Aliases inherit that policy, including checks on their fixed arguments.
The string `automatic` allows both modes and defaults to automatic; `approval`
allows reminders only; `disabled` rejects both. An add-on without a declaration
cannot be scheduled. Existing base commands without a declaration keep their
automatic default. For a standalone reboot command that should default to a
reminder but accept explicit automatic authorization, declare:

```text
{"schedule_policy": {"modes": ["approval", "automatic"], "default": "approval"}}
```

In the job, only `mode: automatic` opts into its handler. Both the registry
policy and the canonical arguments are checked again at execution; a changed
policy requires a new plan. Inventory overrides (`-e`, `--extra-vars` including
attached values), `--install` and scheduling `schedules` itself remain blocked.
Post-update restarts are not enabled by this feature.

`mode: approval` records an individual approval reminder at each due time.
Optionally provide `approval.target`, `approval.reason`, `approval.interruption` and
`approval.manual_steps` as short, single-line text. Use the same controller
account that manages the private job database. The reminder records the time
with its UTC offset and the four fields as a warning in the Script Jobs
database. Configured Script Jobs reports can carry the reminder; otherwise
it is available in the local database. No handler or command arguments are
executed. With no `approval` block, the reminder asks the operator to check the
target, window and manual steps. Approval reminders do not adopt legacy jobs.
Follow the site's separate authorization rules before enabling a real restart job.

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
    "bin/control.d/schedules.json": "8468527a5a21c924230f76953fa7812228b359ae8ef252047d2ac85ab1dd1117",
    "bin/control.d/schedules.sh": "fd2f75482a85192639ed152ef402af36bc2258b439f449c8d603b0ba011f666b",
    "playbooks/maintenance/manage_controller_schedules.yml": "76ce69980b404658671bb755555ff8776e88f8a0c7ba6e11a93bc0478b058086",
    "scripts/controller_schedules.py": "13836346e73f870f61a802c1945892bbfde5b1bf37e93e44bcf6be389f537b76",
    "scripts/job_cron_guard.py": "7ac6c76c814c2f14876fb0ee085fac2abe879a5e764e559db152bfb4fee32ff7"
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
