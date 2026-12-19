# Controller contracts

[Security and automation rules](SECURITY-BALANCE.md) apply to the base and to
declarative add-on integration. The installer verifies the release before using
its add-on descriptor.

An add-on can declare the following optional keys in `controller-addon.json`:

- `requires_controller`: minimum Allgm version, for example `"1.1.12"`.
- `settings`: `contract` is a list of typed settings fields; `catalog` maps
  their keys to display metadata. Settings keys cannot collide with the base,
  active profile or another add-on.
- `features`: map of feature flags and their metadata. Missing flags are
  optional and can be enabled in the site's inventory.
- `check_hooks`: `dns` or `wan` lists of exported `bin/control` command names.
  Hooks take the same target arguments as the corresponding check. Independent
  hooks still run after a failure, and the final command exits nonzero.
- `menu_entries`: entries with `command` and `label`. Menu commands must accept
  the target and options selected in `configure_server_BASE.sh`.
- `exports`: map of signed source files to permitted command or documentation
  paths. `replaces` remains a migration declaration with a warning; an add-on
  cannot overwrite an occupied path.

See [signed releases](descriptions/configurations/signed-releases.md) for
publisher enrollment.

## Linux backup destinations

Install the `script_library` role with `script_library_root`, owner and group
on the execution host. Use `<script_library_root>/bin/backup-target-check
PATH [--source SOURCE] [--fstype TYPE]` from a role, script or add-on under the
same account and mount namespace as the backup. The source matches the literal
Linux mountinfo source (not a device alias); the type matches the Linux
filesystem type. Only an exact, writable mount other than `/` is accepted.
An existing regular `.mount_ok` is accepted, or created on the verified mount.
The marker alone never proves that the filesystem is mounted.

Homelab can declare this existing script-job field in its selected job sets:

```yaml
backup_targets:
  - /mnt/offsite
  - {path: /mnt/backup, source: "nas:/backup", fstype: nfs4}
```

The Script Jobs role validates and deploys the definitions. For these jobs it
sets `script-jobs run --backup-targets-file FILE`; the file is private JSON
mapping the job name to its target list. A failed gate exits nonzero before
launching the job and enters the normal Script Jobs status and notification
pipeline. Without `backup_targets`, existing job execution is unchanged.

For standalone jobs, run the checker immediately before each backup and only
continue on success. Examples (adjust commands and locations to the installation):

```sh
check=/opt/script-jobs/bin/backup-target-check
"$check" /mnt/backup && borg create /mnt/backup/borg::daily-{now} /srv
"$check" /mnt/backup && restic -r /mnt/backup/restic backup /srv
"$check" /mnt/backup && rsync -a /srv/ /mnt/backup/rsync/
"$check" /mnt/backup && vzdump 101 --dumpdir /mnt/backup
```

Cron example: `0 3 * * * /opt/script-jobs/bin/backup-target-check /mnt/backup && /usr/local/bin/my-backup`.
For systemd, `ExecCondition=/opt/script-jobs/bin/backup-target-check /mnt/backup`
skips the unit without marking it failed when the checker exits 1. Use
`ExecStartPre=` with the same command if an unavailable target should mark
the unit failed. Keep the mount active for the whole backup (for example with
the service's existing mount dependency); a standalone preflight cannot keep
a later backup process from resolving a path after an administrator unmounts it.
