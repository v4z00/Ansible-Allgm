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

## Controller update and legacy Homelab cutover

1. Run `bin/control doctor` on the existing controller. Fix missing
   dependencies, inventory errors and broken variable paths first.
2. Run `bin/control update-check --check --offline` to compare installed code
   and configuration without applying changes, cleaning up or contacting
   targets. Add `--json` for a machine-readable report.
3. Use `bin/control update-check --remote` for the signed plan and
   `bin/control update-check --apply` after reviewing it. The controller and
   all registered add-ons share one plan, transaction and rollback. For an
   isolated Staging installation add `--staging` to both commands.

`addon_contract: 2` is the transition boundary. Checkers that understand only
contract 1 refuse the new base before they can layer old Homelab files over it.
For an older installation, use the independently provisioned and trusted
`release_bootstrap.py --update`. If Homelab is already installed as a profile,
explicitly select the new signed Homelab **add-on** rather than `--profile
Homelab`:

```sh
sudo python3 /path/to/provisioned/release_bootstrap.py --target /root/ansible \
  --update --addon-url Homelab=https://github.com/v4z00/Ansible-Homelab.git
```

Repeat with `--apply PLAN_SHA256` only after review. If the controller has
other add-ons, include their registered sources and any required private token
file paths in both invocations. Without a verified compatible Homelab add-on,
the legacy installation stays on its current Allgm version. Automatic updates
never perform the profile-to-add-on switch. The new receipt records Homelab as
an add-on and future updates use the normal `update-check` pair.

For H1, the signed `controller-addon.json` must name `Homelab`, use the
existing non-overwriting payload, exports, settings, features, check hooks
and menu contract, and explicitly declare
`"legacy_homelab": {"retire_settings": []}` (or list the confirmed retired
keys). Supported existing keys are read in place. A retired key must be
confirmed by both signed releases: the new Allgm descriptor lists the keys
owned by Homelab for the verified old pair (currently Allgm `v1.1.11` plus
Homelab `v0.5.12`), and the new add-on selects the keys to retire. Selected
keys must be absent from the new base and add-on contracts. Unrelated local
settings, scoped variables and secrets are preserved. The report names only
removed keys. For a supported
settings edit, the original private file and permissions are backed up in
the same transaction as the receipts and code. `bin/control update-check
--rollback BACKUP` restores that state, provided it has not since changed.
