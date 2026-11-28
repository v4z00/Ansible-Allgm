# Telegraf on Windows

Run `bin/control telegraf --platform windows --limit INVENTORY_HOST` with
`features.telegraf: true` to read the existing service status. Set
`windows_telegraf_manage: true` to deploy the Windows inputs and use the same
VictoriaMetrics variables as the Linux deployment. Set `windows_telegraf_exe`
to the existing executable when it uses a custom path. For a new installation
or a versioned binary replacement, provide `windows_telegraf_exe_src` and
`windows_telegraf_exe_sha256` on the controller.

The managed service runs as LocalSystem and reads a private configuration.
The role validates the candidate with `--test` before replacing a configuration.
The previous managed configuration is backed up. Existing custom service
accounts need their own configuration access and are left for review. Linux
remains the default platform for the control command.

[Telegraf Windows service](https://docs.influxdata.com/telegraf/v1/administer/run-as-service/)
