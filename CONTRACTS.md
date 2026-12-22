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

For time planning, set `schedule_policy` in the exported command's registry
entry. `automatic` is an explicit declaration that the command cannot restart
a system for any supported input or configuration. `approval` permits only
an individual approval reminder; the scheduler never invokes that handler.
Omit the field for commands that should not be schedulable. See
[Controller schedules](descriptions/commands/schedules.md).

## Private local settings

`.local/controller-settings.yml` (private, `schema: 1`) adds missing feature
switches, the listed backup settings and named `controller_schedules` without
changing inventory files. Values are only added; overlaps stop the run with the
key name. Add-on playbooks started through `bin/control` see the supplemented
`features` and settings like inventory values; they need no own logic and must
not print them (use `no_log` where a task handles paths or sources). See
[private local settings](descriptions/configurations/controller-local-settings.md).

`docker-networks-import` owns the private, additive `.local/docker-networks.json`
store (`schema: 1`, keyed by inventory hostname and exact network name). It has
no precedence over `docker_networks`: an overlap stops Docker checks and network
deployment. External imports are read-only definitions for `docker-check`; only
explicit, representable managed imports participate in deployment. The
controller backup and restore include the store. See
[Docker network import](descriptions/commands/docker-networks-import.md).

## Linux backup destinations

Install the `script_library` role with `script_library_root`, owner and group
on the execution host. Use `<script_library_root>/bin/backup-target-check
PATH [--source SOURCE] [--fstype TYPE]` (or `--target-stdin` with the JSON object
`{"path": ..., "source": ..., "fstype": ...}` on standard input, which keeps the
values out of process arguments and the environment) from a role, script or add-on under the
same account and mount namespace as the backup. The source matches the literal
Linux mountinfo source (not a device alias); the type matches the Linux
filesystem type. Only an exact, writable mount on a filesystem other than
the root filesystem is accepted.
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

## Controller and add-on update

1. Run `bin/control doctor` on the existing controller. Fix missing
   dependencies, inventory errors and broken variable paths first.
2. Run `bin/control update-check --check --offline` to compare installed code
   and configuration without applying changes, cleaning up or contacting
   targets. Add `--json` for a machine-readable report.
3. Use `bin/control update-check --remote` for the signed plan and
   `bin/control update-check --apply` after reviewing it. The controller and
   all registered add-ons share one plan, transaction and rollback. For an
   isolated Staging installation add `--staging` to both commands.

Use `bin/control update-check --rollback BACKUP` to restore the previous
controller and add-on set. Rollback checks that the installed files still
match the transaction before replacing them.

## Host archive interface for collectors

The built-in collector handles Linux file backups. An add-on can provide its
own collector without changing those tasks. Include
`playbooks/backup/tasks/load_defaults.yml` then `preflight.yml` before collecting.
Set `backup_root` to the exact controller mount, set `backup_kind: openwrt` for
OpenWrt, and supply the Ansible inventory hostname as the archive identity.
Optional `backup_target_source`, `backup_target_fstype` and
`backup_controller_library_root` use the shared mount-check contract.
`preflight.yml` sets `backup_target_check_argv` and `backup_target_spec`; run the
check command with `backup_target_spec | to_json` as stdin in a `no_log` task.
`commit.yml` does both itself and reports the archive by name only.
`load_defaults.yml` also applies the permitted keys of an existing
`playbooks/backup/vars/settings.yml` (see [Linux host backups](descriptions/commands/backup.md));
`bin/control` provides its filter through `ANSIBLE_FILTER_PLUGINS`.

Stage a validated `backup.tar.gz` and nonempty `packages.txt` in a private local
directory, pass that directory as `backup_local_temp.path`, and include
`playbooks/backup/tasks/commit.yml`. The helper owns publication and verified
retention at `Confbackups/openwrt/autobackup/<inventory_hostname>`. The collector
owns source selection, capture/transfer and cleanup of its local staging
directory. With `backup_retention_preview: true`, preflight and commit check the
live mount and report retention without creating a marker or requiring staged
files. No OpenWrt collection or configuration is installed by this interface.
