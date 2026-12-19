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
