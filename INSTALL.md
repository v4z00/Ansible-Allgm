🇬🇧 [English](INSTALL.md) | 🇩🇪 [Deutsch](INSTALL.de.md)

# Install Ansible-Allgm on Debian

[Back to README](README.md) · [Architecture](ARCHITECTURE.md) · [Extending](EXTENDING.md)

## Contents

- [Prepare once](#prepare-once)
- [One command](#one-command)
- [Install through an HTTPS proxy](#install-through-an-https-proxy)
- [Verify, update and roll back](#verify-update-and-roll-back)
- [Private launcher distribution, if needed](#private-launcher-distribution-if-needed)
- [Troubleshooting and migration](#troubleshooting-and-migration)

## Prepare once

Use Debian 12 or 13 with `ca-certificates`, `curl`, `git`, `openssh-client`,
`python3`, `python3-venv`, `python3-yaml`, `rsync` and `jq`. Provision any missing
Debian packages separately.
The installer does not run APT, configure an update cron job, or restart the host.

Obtain the installer bundle from your authorized provisioning channel. It
includes the stable and staging **public** release keys. Compare their
fingerprints with the authorized publisher and confirm once. The bootstrap
creates the controller policy under `/etc/ansible-controller/release-trust/`.
An existing independently provisioned policy is reused. See
[Signed releases](descriptions/configurations/signed-releases.md) for rotation
and add-on publisher enrollment.

## One command

Run this from the checkout containing the reviewed launcher:

```bash
sudo bash ./install-debian.sh
```

In the public `v4z00/Ansible-Allgm` repository, neither launcher download nor
release verification needs a token. With the reviewed bootstrap bundle already
installed, to fetch just the launcher without a checkout,
use the full commit ID and launcher digest supplied by your trusted channel:

```bash
(
  set -euo pipefail
  umask 077
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  curl -q --proto '=https' --fail --silent --show-error \
    "https://raw.githubusercontent.com/v4z00/Ansible-Allgm/${COMMIT_SHA}/install-debian.sh" \
    --output "$work/install-debian.sh"
  printf '%s  %s\n' "$LAUNCHER_SHA256" "$work/install-debian.sh" | sha256sum --check
  chmod 700 "$work/install-debian.sh"
  sudo bash "$work/install-debian.sh"
)
```

Run that block in Bash with `COMMIT_SHA` and `LAUNCHER_SHA256` set. GitHub TLS
protects the download; a digest obtained alongside an untrusted launcher cannot
authenticate it.

| Option | Effect |
|---|---|
| `--branch main` | Default. Use the independent bootstrap's latest stable release selection. |
| `--branch staging` | Select the separate signed staging channel; requires its provisioned policy. Use a disposable target. |
| `--tag vX.Y.Z` / `--version X.Y.Z` | Pin a stable release on `main`. With `--tag` a custom branch can be supplied; the tagged commit must be in that branch's history. |
| `--branch staging --tag staging/vX.Y.Z-test.N` | Pin an exact signed staging release. |
| `--target /absolute/path` | Install or preview at this location; default `/root/ansible`. |
| `--lang en` / `--lang de` | Initial controller language. Existing local settings are preserved. |
| `--https-proxy URL` | Use an explicit proxy for HTTPS: `https://HOST[:PORT]` or `http://127.0.0.1:PORT` for a local CONNECT listener. No credentials, path or query. |
| `--update [--apply PLAN_SHA256]` | Preview an existing controller or apply the exact reviewed plan. |

An untagged branch commit is never a release. The exact-tag path downloads Git
objects into a private temporary directory and passes a single-tag bundle to the
provisioned bootstrap. The bootstrap checks the tag signature, channel, version
floor and manifest before starting the installer.

## Install through an HTTPS proxy

The explicit option sets Git's proxy for the pinned fetch and passes
`https_proxy`/`HTTPS_PROXY` through the trusted bootstrap to runtime setup.
The pinned Git fetch still ignores inherited Git configuration and environment
overrides. Use the system certificate store for the proxy and HTTPS destinations.
Ensure `NO_PROXY`/`no_proxy` in the root environment do not exclude the required
hosts during runtime setup.

On `v1.1.8`, pip can use a TLS-to-proxy endpoint, but the collection downloader
uses Python's `urllib.request`, which sends a plain CONNECT request to the proxy
even with an `https://` proxy URL. For a full install via a TLS-only proxy, run
an approved local TLS forwarder in the guest. For example, with `stunnel`
already provisioned, use this client configuration:

```ini
foreground = yes
[allgm-https-proxy]
client = yes
accept = 127.0.0.1:18080
connect = proxy.example.org:8443
CAfile = /etc/ssl/certs/ca-certificates.crt
verifyChain = yes
checkHost = proxy.example.org
sni = proxy.example.org
```

In a separate session, run `stunnel /path/to/proxy.conf` with the actual proxy's
address. Only the local CONNECT hop is plaintext; TLS to the upstream proxy
and TLS to each destination are still checked. Then run:

```bash
sudo bash ./install-debian.sh --version 1.1.8 --target /root/allgm-test \
  --lang en --https-proxy http://127.0.0.1:18080
```

Pre-stage the verified launcher if needed. The pinned fetch needs `github.com`;
runtime setup also needs `pypi.org`, `files.pythonhosted.org`, `galaxy.ansible.com`
and the observed Galaxy artifact redirect host
`ansible-galaxy-ng.s3.dualstack.us-east-1.amazonaws.com` (all HTTPS).

## Verify, update and roll back

For a fresh isolated install use `--target /root/allgm-test`. After an install,
substitute the actual target:

```bash
cd /root/allgm-test
bin/control module-versions
bin/control list
bin/control update-check --check --offline
```

A rerun against a populated target is a preview. It preserves inventory, local
settings and unknown files and does not apply the proposed update. Take a separate
backup of local configuration and data before updating. For a base-only controller:

```bash
sudo bash ./install-debian.sh --target /root/allgm-test --update
sudo bash ./install-debian.sh --target /root/allgm-test --update --apply PLAN_SHA256
```

Use the same branch/tag on both calls. Save the backup ID printed by a successful
apply. To restore the previous controller code, run
`bin/control update-check --rollback BACKUP_ID` from the target. This changes
files; it is not a preview and does not restore separate runtime data. For an
existing profile or add-ons, use the installed `bin/control update-check` or
follow [the signed migration procedure](descriptions/configurations/signed-releases.md)
with all registered modules. If initial runtime setup fails after code was
installed, verify the installed release offline, then run `bin/setup-runtime`
inside the target to retry the runtime separately.

## Private launcher distribution, if needed

For a private distribution copy, use a short-lived fine-grained GitHub PAT scoped
to that repository with **Contents: Read-only**. In the download block above,
replace the public `curl` with the following lines; set `REPOSITORY` to the
private `owner/repo`. Use Bash in an interactive terminal. Keep the digest check,
`chmod 700` and execution after the credential has been cleared.

```bash
set +a +x +v
unset GH_TOKEN
read -rsp 'GitHub token (Contents: Read-only): ' GH_TOKEN </dev/tty
printf '\n' >&2
[[ $GH_TOKEN =~ ^[A-Za-z0-9_]+$ ]] || exit 2
printf 'Authorization: Bearer %s\n' "$GH_TOKEN" |
  curl -q --proto '=https' --fail --silent --show-error \
    --header @- --header 'Accept: application/vnd.github.raw' \
    "https://api.github.com/repos/${REPOSITORY}/contents/install-debian.sh?ref=${COMMIT_SHA}" \
    --output "$work/install-debian.sh"
unset GH_TOKEN
```

The PAT is for that HTTPS download only. The launcher installs releases from the
public Allgm source; private add-on releases use the existing independent trust
and protected token-file procedure.

## Troubleshooting and migration

* **Missing package, Debian version or root permission:** satisfy the named
  prerequisite separately and rerun. The launcher checks Debian 12/13 and root.
* **Missing bootstrap, unknown signer, revoked tag or version floor:** stop.
  Verify the independently supplied bootstrap, policy, channel, keys and release
  history; do not disable verification or fetch trust from the same untrusted
  release. Staging needs its own provisioned policy.
* **Network or proxy failure:** check DNS, certificates, required HTTPS endpoints,
  explicit proxy and `NO_PROXY`; the proxy example above documents the v1.1.8
  CONNECT limitation. Never put proxy credentials in the option.
* **Conflict or changed plan:** back up local state, inspect the reported paths
  and ownership, resolve deliberately, then obtain a fresh preview. Do not copy
  over private inventory or settings to force an update.
* **Controller 1.0.x or older:** pause any configured automatic updater before it
  can fetch unsigned code. Provision independent trust, back up data and migrate
  with the trusted bootstrap's `--update` and reviewed `--update --apply
  PLAN_SHA256`. See [signed releases](descriptions/configurations/signed-releases.md)
  and [update details](descriptions/commands/update-check.md).

`bin/control update-check --rollback BACKUP_ID` writes the restored code and
receipt even when JSON output is requested; it is not a dry run. The code
snapshot is not a substitute for independent backups of inventory, secrets,
configuration, runtime data and local extensions. Pause automatic updates
before rollback and check release history and compatibility before resuming.

The public launcher is the Debian entry point; `install.sh` is a separate wrapper
for the already provisioned bootstrap, not a way to bootstrap trust. It accepts
`--lang`, `--addon-url NAME=HTTPS_URL` and `--addon-token-file NAME=PATH` as
shown by `install.sh --help`. Private add-on authentication actually uses a
protected external token file; its path can be recorded in `versions.txt`.
Restrict that file to mode `0600`, keep it out of Git and logs, and remove or
rotate it according to your credential policy. This is different from the
file-free temporary PAT input for the launcher download above.
