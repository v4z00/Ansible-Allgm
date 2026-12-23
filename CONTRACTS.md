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

## Host retirement and read-only reports

- [Host retirement](descriptions/commands/host-retire.md) takes exactly one
  literal hostname with `--host`. Retirement, `--retry` and `--restore`
  preview by default. In the TUI, review the preview for the exact host and
  action before enabling the optional `--apply` field and confirming the
  invocation with **Ctrl+P**. For background jobs, use **5 → Sessions → Enter**
  to return to the terminal. Bare `--apply` also requires typing the exact
  hostname at the terminal prompt. The CLI accepts `--apply PLAN_SHA256` only
  for the reviewed, unchanged plan. There is no `--yes`, and controller
  schedules cannot run `host-retire`.
  The journal describes the operation; after a partial failure, use it to
  determine what actually ran and preview the next step. Retirement removes
  controller management and deletes a Checkmk object only if safely
  associated with the host. It does not modify VMs, AD, DNS or remote host
  configuration. Existing backups are protected: the default
  `host_retire_backup_retention_days` is `365`, `0` is indefinite, and
  retirement never automatically deletes backups.
  Safe automatic schedules with an unchanged validated ticket and an explicit
  host list may continue for the verified remaining hosts. Restart schedules
  with affected or ambiguous targets stay blocked and require separate review.
- [Update reporting](descriptions/commands/update-report.md) reads
  available updates and reboot requirements; it performs no updates and
  triggers no reboots. [Certificate reporting](descriptions/commands/certificate-report.md)
  reads public certificates and CRLs only. Both commands accept `--limit`
  and `--json`. `--record` saves history and a Checkmk snapshot; `--notify`
  records the same data and sends due notifications.
- For both reports, `central_job_collection_enabled: false` is an expected
  skip, as is `update_report_enabled: false` for updates or
  `certificate_report_enabled: false` for certificates. An active retirement
  entry, including partial retirement or restoration, skips the host without
  contact. Report unavailable
  data or failed configured operations with a reason; do not present them as
  a successful check or hide them among expected skips.

### Checkmk activation

Pin `script_jobs_checkmk_health_enabled: true` as a YAML boolean in the
controller's private Ansible variables for `localhost` (default: `false`).
The report checks are a separate opt-in from the ordinary Script Jobs
checks. From the controller directory, run the first command to validate the
scope and preview installation; run the second only after reviewing the
preview. The preview does not write the private scope or produce measurements.

In den privaten Ansible-Variablen für `localhost`
`script_jobs_checkmk_health_enabled: true` als YAML-Boolean setzen
(Standard: `false`). Die Berichtsprüfungen werden separat von den normalen
Script-Jobs-Prüfungen aktiviert. Im Controller-Verzeichnis zuerst die
Vorschau ausführen, dann nach Prüfung übernehmen. Die Vorschau schreibt
weder die private Hostzuordnung noch Messwerte.

```sh
ansible-playbook playbooks/scripts/checkmk_jobs.yml --limit localhost --tags controller-health --check
ansible-playbook playbooks/scripts/checkmk_jobs.yml --limit localhost --tags controller-health
```

Both calls require the exact limit `localhost` and the `controller-health`
tag. The controller's
Checkmk agent serves the local check `controller_health`: results for other
hosts reach Checkmk via **piggyback**, under each host's `checkmk_hostname`
or its inventory name if unset. Names must match the hosts in Checkmk and
be unique. Measurements for `localhost` appear directly on the controller
agent. The playbook does not create Checkmk hosts; run service discovery in
Checkmk after the first recorded measurements are available. After changing
inventory membership, aliases, participation switches or maximum ages,
preview and apply the controller configuration again. To remove the
integration, set the switch to `false` and use the same commands.

Beide Aufrufe erfordern das exakte Limit `localhost` und das Tag
`controller-health`. Der
Checkmk-Agent des Controllers liefert `controller_health`. Messwerte für
andere Hosts kommen per **Piggyback** unter `checkmk_hostname` oder, wenn
nicht gesetzt, unter dem Inventarnamen an. Die Namen müssen eindeutig sein
und den Hosts in Checkmk entsprechen. Messwerte für `localhost` erscheinen
direkt beim Controller-Agenten. Das Playbook legt keine Checkmk-Hosts an;
nach der ersten Aufzeichnung die Dienste in Checkmk erkennen lassen.
Ändern sich Inventarzuordnung, Namen, Teilnahmeschalter oder Höchstalter,
den Abgleich erneut mit Vorschau und Übernahme ausführen. Zum Entfernen der
Integration den Schalter auf `false` setzen und dieselben Befehle verwenden.

| Report / Bericht | Checkmk services / Dienste | Default max age / Standard-Höchstalter |
|---|---|---:|
| `update-report` | `Ausstehende Updates`, `Neustartbedarf` | 8 days / Tage (`691200` s) |
| `certificate-report` | `Zertifikatsablauf` | 2 days / Tage (`172800` s) |

`script_jobs_checkmk_health_max_age_seconds` accepts positive whole seconds
keyed by `update-report` and `certificate-report`. Missing or stale
measurements show as `UNKNOWN`. After activation, both reports need a run
with `--record` (history and Checkmk snapshot) or `--notify` (also sends due
notifications). The controller agent only reads the stored measurements.

`script_jobs_checkmk_health_max_age_seconds` nimmt positive Ganzzahlen in
Sekunden für die Schlüssel `update-report` und `certificate-report` an.
Fehlende oder veraltete Messwerte erscheinen als `UNKNOWN`. Nach der
Aktivierung beide Berichte mit `--record` (Verlauf und Checkmk-Messstand)
oder `--notify` (zusätzlich Versand fälliger Meldungen) ausführen.
Der Controller-Agent liest nur gespeicherte Messwerte.

### Optional controller schedules

Example for a controller whose local cron time zone is `Europe/Berlin`.
Merge the entries into your private schedule configuration only if wanted.
Use `features.schedules: true` and review `bin/control schedules --check`
before applying. Installing or updating Allgm does not enable these jobs.
The example records history and keeps the optional Checkmk services current.
Replace `--record` with `--notify` to also send due notifications, or omit
`args` for a read-only run with no recording or delivery.

```yaml
controller_schedules:
  - name: update-report
    command: update-report
    mode: automatic
    args: ['--record']
    cron: {minute: '0', hour: '8', weekday: '1'}
    state: present
  - name: certificate-report
    command: certificate-report
    mode: automatic
    args: ['--record']
    cron: {minute: '15', hour: '8', weekday: '*'}
    state: present
```

### Regression checklist

- [ ] An exact single hostname previews; groups, patterns and multiple targets
  are rejected. Retirement, retry and restore previews leave controller and
  Checkmk state unchanged. A missing or declined confirmation cannot apply.
- [ ] Journaled partial failures remain visible. Retry and restore use the
  intended host and operation; unsafe Checkmk matches, existing backups and
  out-of-scope systems are left untouched. Cover the default retention and
  `0` without any automatic backup deletion.
- [ ] The update report distinguishes available updates, reboot needs and
  missing information without installing updates or rebooting. The certificate
  report reads only public certificates and CRLs. Exercise filters, JSON,
  default thresholds, expected skips and configured collection errors.
- [ ] A plain report neither records nor sends. Check that `--record` only
  saves and `--notify` also sends, including failure reporting. Review the optional
  Monday 08:00 and daily 08:15 schedules in the controller's local cron time
  zone and verify that neither is enabled by installation.
- [ ] Checkmk remains off by default. Check the `localhost` preview and the
  separate opt-in with both `--limit localhost` and `--tags controller-health`,
  exact piggyback names, controller-local measurements and
  `UNKNOWN` for missing or stale data. Reconcile aliases, scope or max ages
  after a configuration change.
- [ ] Open all three TUI forms in German and English and check the generated
  arguments against `bin/control`. For retirement, verify that `--apply` is
  off by default, that **Ctrl+P** shows the exact host and action, and that
  declining the invocation or omitting the exact hostname at the terminal
  prompt leaves state unchanged.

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
