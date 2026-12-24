# Manage an existing CoreDC MSI installation

Use the `core_dc_msi` role on explicitly selected Windows hosts that already
have CoreDC installed as an MSI and have the independent CoreDC release
trust policy provisioned. The role leaves existing configuration and history
in place; `coredc setup` updates the owned task actions after a package upgrade.

- Leave `core_dc_msi_release_tag` empty to report the installed product,
  configuration and local jobs. Set it to an exact signed Stable or Staging
  tag to allow an upgrade. An equal or newer installed version is accepted
  without invoking Windows Installer.
- Set `core_dc_msi_mode` and `core_dc_msi_channel` only to change local update
  policy. For pinned mode also set `core_dc_msi_pin` to the exact tag.
- For a reviewed common configuration, set `core_dc_msi_settings_src` to the
  controller-local private settings file. The CLI replaces the runtime
  configuration only if its previously read SHA-256 still matches.

The installed CoreDC verifier checks the release and stages it in a protected
directory. Installation uses `win_package` with the verified product code and
SHA-256. A temporary worker holds the same mutex used by local self-updates.
The role suppresses Windows Installer reboots and reports a reboot requirement.
