🇬🇧 English | 🇩🇪 Deutsch: `README.de.md` in the source repository

# Ansible-Allgm

[Security and automation rules](SECURITY-BALANCE.md)
· [Controller contracts](CONTRACTS.md)

[![CI (staging)](https://github.com/v4z00/Ansible-Allgm/actions/workflows/ci.yml/badge.svg?branch=staging)](https://github.com/v4z00/Ansible-Allgm/actions/workflows/ci.yml?query=branch%3Astaging)

Documentation update 2026-12-17: expanded installation, signed update and
recovery guidance in both languages; the previously tested stable release is
`v1.1.8`, not a guarantee about any particular installation.

**[Install on Debian 12 or 13](descriptions/configurations/installation-allgm.md)** · Signed setup, updates and rollback

A hardened Ansible controller framework for Debian 12 and 13. The shared core generates inventory from Proxmox, manages Docker stacks, integrates with Checkmk and records jobs in a local SQLite database. One optional site profile and additional add-ons share the same SHA-256 update and rollback process.

## Contents

- [Who is it for?](#who-is-it-for)
- [A first look at the controller](#a-first-look-at-the-controller)
- [Architecture and prerequisites](#architecture-and-prerequisites)
- [Get started](#get-started)
- [Updates, recovery and diagnosis](#updates-recovery-and-diagnosis)
- [Security](#security)
- [Language on an existing controller](#language-on-an-existing-controller)
- [Related projects](#related-projects)
- [Windows automation](#windows-automation)

Source repository guides: `INSTALL.md` (installation), `ARCHITECTURE.md`
(architecture), and `EXTENDING.md` (extending the controller).

Use [windows-base](descriptions/commands/windows-base.md) to set up Windows
hosts. [base-all](descriptions/commands/base-all.md) covers both platforms by
inventory group. DC Group Policy hardening has a
[separate command](descriptions/commands/windows-gpo.md).

Run `my-help` to see the commands. Start a command directly with
`my-help base` or `bin/control base`. When the target is missing, Control
prompts for it at a terminal and prints the command for reuse in a shell
or scheduled job before it runs. Supply a target to run directly.
Use `bin/control menu` if you want to choose an action first.

## Who is it for?

This is the base I use for repeatable maintenance across a fleet. It fits internal IT teams, service providers and larger Proxmox or Docker homelabs where someone needs to see what ran, which version is installed and how to undo a rollout. For three Raspberry Pis, a single role or a few shell functions will usually be easier to run on their own. [Roles](roles/) · [Script library](artifacts/script-library/) · [Standalone SSS recovery kit](https://github.com/v4z00/Ansible-SSS)

[Team and customer operations](descriptions/configurations/team-und-kunden.md)

## A first look at the controller

Suppose you want to patch a group of Debian guests. Start in the controller directory and inspect what it knows. These commands can be run before choosing a target:

```sh
bin/control module-versions
bin/control list
bin/control --lang en help
```

The inventory identifies the hosts. The command registry connects each operation to a script or playbook. The catalog describes the parameters, so the same operation can be opened in the TUI. For example, the baseline asks you to supply an inventory limit or explicitly select all targets. [Baseline and target selection](descriptions/commands/base.md)

| Where to look | What lives there |
| --- | --- |
| [playbooks/](playbooks/) and [roles/](roles/) | Operations such as host maintenance, certificate deployment and Docker stack updates. |
| [bin/control.d/](bin/control.d/) and [descriptions/](descriptions/) | Command registrations and the instructions shown to operators. |
| [examples/first_run/](examples/first_run/) | Starter inventory and settings for a new controller. Real host and group variables belong on the controller. |
| [artifacts/script-library/](artifacts/script-library/) | Functions and job reporting shared with local scripts. |

For a release check, `bin/control update-check --remote` compares the installed modules with the signed releases in the Stable channel. Review the preview before running `--apply`.

## Architecture and prerequisites

The base owns managed controller code; one optional site profile and independently
versioned add-ons have their own ownership. Private inventory, host variables,
secrets and local extensions are separate from shipped code and require separate
backups. `ARCHITECTURE.md` in the source repository explains the layers and receipts.

| Path | Purpose |
|---|---|
| [bin/](bin/) | Controller commands, registry and installer entry points |
| [config/](config/) | Shipped configuration resources |
| [playbooks/](playbooks/) | Ansible workflows |
| [roles/](roles/) | Reusable Ansible roles |
| [tools/](tools/) | Release, language and local-extension tools |
| [update_check/](update_check/) | Update checker and verification |
| [examples/](examples/) | Example configuration and inventory, not production secrets |
| [artifacts/script-library/](artifacts/script-library/) | Shared shell functions and job reporting |

Use Debian 12 or 13, root for installation and the separately provisioned,
root-protected release bootstrap, policy and trusted public keys. Install the
Debian prerequisites listed in `INSTALL.md` (section “Prepare once”) in the
source repository first.
The installer needs HTTPS access to the release source and runtime dependencies;
target access depends on the selected inventory and transport. Limit privileges
and targets to the operation approved. Windows access requires its own setup and
verification. A private add-on may additionally require a protected token file.

## Get started

On a fresh system, first [prepare the Debian packages](INSTALL.md#prepare-once)
and [provision the bootstrap and launcher from the signed release](INSTALL.md#provision-the-signed-bootstrap-and-launcher).
Then run the verified launcher. This example installs Stable `v1.2.2` into a
new isolated target; it is not a dry run:

```bash
sudo bash /usr/local/lib/ansible-controller/install-debian.sh \
  --version 1.2.2 --target /root/allgm-test --lang en
cd /root/allgm-test
bin/control module-versions
bin/control list
bin/control update-check --check --offline
bin/control doctor
```

Default target is `/root/ansible`; choose a dedicated absolute path that is not
a symlink. Existing populated targets are previewed rather than automatically
replaced. The public source requires no token. A launcher obtained separately
must be checked against an independently supplied digest. Installation and
runtime setup normally require network access. Follow the
[offline path](INSTALL.md#install-offline) when the Debian host has no network;
a release bundle alone does not provide Debian packages, wheels, or collections.
For a signed release with `first-run`, see the [guided first run](INSTALL.md#guided-first-run).
Existing controllers need the migration procedure before updating.

The launcher supports `--branch`, `--tag` or `--version`, `--lang`, `--target`,
`--https-proxy`, `--update` and `--apply PLAN_SHA256`; exact combinations and
trust requirements are in the “One command” option table in `INSTALL.md`.
For example `--version 1.1.8` pins the Stable tag `v1.1.8`. For a pinned Staging
release, use `--branch staging --tag staging/vX.Y.Z-test.N` and provision Staging
trust independently. When `--tag` or `--version` pins a release, the launcher
also checks that the tag's commit is reachable from the selected branch. The
normal update checker selects signed tags by channel. Release versions,
installed module versions and the separately installed Ansible version are not
interchangeable. `ansible --version` reports the latter.

Existing controllers default to German when no preference is set. For English
CLI output, use `CONTROLLER_LANG=en` or `bin/control --lang en help`.
Language precedence is `--lang`, `CONTROLLER_LANG`, `controller_lang` in local
settings, then German. The launcher `--https-proxy` accepts a credential-free
HTTPS proxy URL or loopback HTTP CONNECT endpoint; `https_proxy` and
`HTTPS_PROXY` are passed to runtime setup, while `NO_PROXY`/`no_proxy` can affect
runtime access. See “Install through an HTTPS proxy” in the same guide.

Development and testing take place on the `staging` branch. The installer and scheduled updates select signed releases from the Stable channel by default. [Changelog](descriptions/releases/allgm.md) · [GitHub releases](https://github.com/v4z00/Ansible-Allgm/releases)

## Updates, recovery and diagnosis

Back up private inventory, settings, secrets, runtime data and local extensions
independently. Pause configured automatic updates when migrating or rolling back.
From the installed directory, `bin/control update-check --remote` previews signed
stable releases for registered modules; review versions, ownership and conflicts
before `bin/control update-check --apply`. The latter writes files. For staging,
use `--staging` on both calls and provision the corresponding trust first. If
the plan or trust changes, obtain a fresh preview. The installer update path
instead requires the reviewed plan hash; see “Verify, update and roll back” in the
source repository's `INSTALL.md`.

Keep the backup ID printed by apply. `bin/control update-check --rollback BACKUP_ID`
restores code and the prior receipt; it **writes even with `--json`**. It does not
restore separately held data. Inspect release history and compatibility before
re-enabling automation. A local hash check is available offline with
`bin/control update-check --check --offline`. On failure, check the exact error:
missing trust or invalid signatures require independently verified policy and keys;
network failures require DNS, TLS and proxy checks; modified managed files and
occupied paths require deliberate conflict resolution and a new preview. Never
disable signature checks to make an update succeed. See the
[update guide](descriptions/commands/update-check.md).

## Security

Release tags are verified using independently provisioned trust; SHA-256 file
checks alone do not authenticate an origin. Keep signing keys off the controller,
protect local secrets and backups, and review inventory limits before any
operational command. Public Allgm downloads require no PAT. For a private
distribution use a short-lived repository-scoped fine-grained PAT with only
Contents: Read-only, entered without echo as documented in
the “Private launcher distribution, if needed” section of `INSTALL.md`; avoid URLs,
arguments, history and logs. Private add-ons use an actual protected external
token file instead, with its path recorded as applicable. See `SECURITY.md` in the
source repository for the security policy.

## Language on an existing controller

No migration is needed to keep German. To try English for a single command, run `bin/control --lang en help`. To save German explicitly, run the [language helper](tools/set-controller-language.py) from the controller directory. It defaults to German, previews with `--check` and backs up the settings file before a change.

```sh
.venv/bin/python tools/set-controller-language.py --check
.venv/bin/python tools/set-controller-language.py
```

## Related projects

| Project | Purpose |
|---|---|
| [Ansible-Allgm](README.md) | Controller, inventory and signed updates |
| [Ansible-Homelab](https://github.com/v4z00/Ansible-Homelab/blob/main/README.md) | Additional infrastructure roles for the controller |
| [Ansible-TUI](https://github.com/v4z00/Ansible-TUI/blob/main/README.md) | Terminal interface, catalog and jobs |
| [Ansible-SSS](https://github.com/v4z00/Ansible-SSS/blob/main/README.md) | Secret sharing as a separate project or add-on |
| [Windows-Core-DC](https://github.com/v4z00/Windows-Core-DC/blob/main/README.md) | PowerShell tools for domain controllers |
| [V4Z00-Mail-Relay](https://github.com/v4z00/V4Z00-Mail-Relay/blob/main/README.md) | SMTP relay with Postfix and Compose (WIP) |

I use AI to help write and maintain this project. I do little of the implementation by hand. If a workflow behaves differently on your system, an issue with the command, version and expected result helps me reproduce it. [Issues](https://github.com/v4z00/Ansible-Allgm/issues) · MIT licence (`LICENSE` in the source repository)

## Windows automation

Start with the Windows access setup and the read-only connection check. Windows roles support signed PowerShell and SQLite job tracking, Checkmk, Windows Update and Telegraf. Direct security alerts use the host outbox. Informational Windows logoff notices have their own delivery settings. [Windows access](descriptions/commands/windows-setup.md) · [Connection check](descriptions/commands/windows-check.md) · [Security alerts](descriptions/configurations/security-alerts.md)

Preview grouped GPO hardening to review its managed registry settings and backups. Set GPO links separately in Group Policy Management. [GPO hardening](descriptions/commands/windows-gpo.md)

Configure shared delivery for mail, ntfy and Telegram. [Notification settings](descriptions/configurations/notifications.md)
