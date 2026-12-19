# Telegraf on Windows

Run `bin/control telegraf --platform windows --limit INVENTORY_HOST` with
`features.telegraf: true` to read the existing service status. Set
`windows_telegraf_manage: true` to deploy the Windows inputs and use the same
VictoriaMetrics variables as the Linux deployment. Set `windows_telegraf_exe`
to the existing executable when it uses a custom path. For a new installation
or a versioned binary replacement, provide `windows_telegraf_exe_src` on the
controller. A0 computes and records the SHA-256 and copies the verified artifact
from its controller cache. Optional `windows_telegraf_exe_sha256` must match.

The managed service runs as LocalSystem and reads a private configuration.
The role validates the candidate with `--test` before replacing a configuration.
The previous managed configuration is backed up. Existing custom service
accounts need their own configuration access and are left for review. Linux
remains the default platform for the control command.

Use `windows_telegraf_disk_ignore_fs` to exclude filesystem types from the
disk input. Use `windows_telegraf_perf_objects` to retain performance
measurements from an existing Windows configuration, for example:

```yaml
windows_telegraf_perf_objects:
  - object_name: LogicalDisk
    instances: ["*"]
    counters: ["% Disk Time", "Current Disk Queue Length"]
    measurement: win_diskio
```

An empty list uses only the baseline inputs. Keep the same measurement
names and counter names when moving an existing dashboard to this role.

[Telegraf Windows service](https://docs.influxdata.com/telegraf/v1/administer/run-as-service/)
