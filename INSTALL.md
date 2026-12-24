🇬🇧 [English](INSTALL.md) | 🇩🇪 [Deutsch](INSTALL.de.md)

# Install Ansible-Allgm on Debian

[Back to README](README.md) · [Architecture](ARCHITECTURE.md) · [Extending](EXTENDING.md)

## Contents

- [Prepare once](#prepare-once)
- [Provision the signed bootstrap and launcher](#provision-the-signed-bootstrap-and-launcher)
- [One command](#one-command)
- [Install through an HTTPS proxy](#install-through-an-https-proxy)
- [Install offline](#install-offline)
- [Guided first run](#guided-first-run)
- [Shell completion](#shell-completion)
- [Verify, update and roll back](#verify-update-and-roll-back)
- [Private launcher distribution, if needed](#private-launcher-distribution-if-needed)
- [Troubleshooting and migration](#troubleshooting-and-migration)

## Prepare once

Use Debian 12 (Bookworm) or 13 (Trixie) with administrative access. Enable
Debian-signed package sources for the installed suite, or provision a verified
offline pool for that suite. Refresh the package lists and review the plan:

```bash
(
  set -e
  packages=(ca-certificates curl git openssh-client python3 python3-venv python3-yaml rsync jq)
  sudo apt-get update
  sudo apt-get -s --no-upgrade --no-remove --no-install-recommends install "${packages[@]}"
  read -r -p 'After reviewing sources, package changes and hooks, type yes to install: ' approval
  [ "$approval" = yes ] || exit 1
  sudo apt-get --no-upgrade --no-remove --no-install-recommends install "${packages[@]}"
)
```

Check the source, versions, package availability and service hooks. If the
plan asks for upgrades or removals, stop and resolve them separately. The block
only proceeds after an explicit `yes`; also review APT's final prompt. The Debian
launcher checks all nine packages and stops if one is missing. When you
invoke `release_bootstrap.py` or `install.sh` directly, the downstream
`bin/install-controller` can run `apt-get update` and `apt-get install` for a
fresh Debian target. Preinstall the same prerequisites for either entry point
so the direct path does not need to fetch packages during installation.

## Provision the signed bootstrap and launcher

The following example pins the signed Stable release `v1.2.2`. Before running
it, obtain the **public** Stable signing key via your independently
authenticated provisioning channel and provide its absolute file path when
prompted (or set `ALLGM_STABLE_KEY`). Confirm the currently authorized Stable and Staging fingerprints
with that channel. The values in the example are for this release. A key
downloaded from the unverified Git tree does not establish trust.

Run in Bash. If the Debian target is offline, perform the source verification
on a trusted connected workstation and transfer the verified files and
one-tag bundle through the authenticated provisioning channel. On the
workstation set `ALLGM_BOOTSTRAP_OUT` and `ALLGM_BUNDLE_OUT` to unused
absolute paths to retain both. The script then exports the verified files
instead of provisioning the workstation. On Debian set `bootstrap` as below
and run the three `sudo` lines against the verified copy (replace
`"$work/bootstrap/."` with the transferred directory followed by `/.`).
Reuse an already provisioned bootstrap only after checking that its version
and files match the intended source; do not overwrite it with this example.

```bash
(
  set -euo pipefail
  umask 077
  if [[ -z ${ALLGM_STABLE_KEY:-} ]]; then
    read -r -p 'Absolute path to the independently obtained Stable public key: ' ALLGM_STABLE_KEY
  fi
  [[ $ALLGM_STABLE_KEY = /* ]]
  stable='SHA256:QkWqD4undjb5t1x/tvhLJ3P60xP5sni8/oDJS4Z/jFI'
  staging='SHA256:VFET3/tT9B/c5mpVH02zNvAsltP7Tz8eHMbqPBMeupw'
  fingerprint() { ssh-keygen -lf "$1" | awk 'NR == 1 {print $2}'; }
  test "$(fingerprint "$ALLGM_STABLE_KEY")" = "$stable"
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  awk 'NR == 1 && $1 == "ssh-ed25519" && NF >= 2 {
    print "ansible-controller-release namespaces=\"git\" " $1 " " $2; ok=1
  } END { exit !ok }' "$ALLGM_STABLE_KEY" > "$work/allowed-signers"
  ref=refs/tags/v1.2.2
  git init -q "$work/release"
  git -C "$work/release" fetch --no-tags https://github.com/v4z00/Ansible-Allgm.git "$ref:$ref"
  git -C "$work/release" -c gpg.format=ssh \
    -c gpg.ssh.allowedSignersFile="$work/allowed-signers" verify-tag "$ref"
  test "$(git -C "$work/release" rev-parse "$ref")" = 931d91fb1947d88ed46d8f74f2a74f7c120a843e
  test "$(git -C "$work/release" rev-parse "$ref^{commit}")" = 48af03adfcb8f9ffba3315f369efe9e1de8afaa0

  mkdir "$work/bootstrap"
  git -C "$work/release" archive "$ref^{commit}" \
    install-debian.sh tools/release_bootstrap.py tools/release_trust.py \
    tools/release_policy.py tools/release-publishers scripts/controller_i18n.py lib/i18n |
    tar -xf - -C "$work/bootstrap"
  test "$(fingerprint "$work/bootstrap/tools/release-publishers/stable.pub")" = "$stable"
  test "$(fingerprint "$work/bootstrap/tools/release-publishers/staging.pub")" = "$staging"
  if [[ -n ${ALLGM_BUNDLE_OUT:-} ]]; then
    [[ $ALLGM_BUNDLE_OUT = /* && ! -e $ALLGM_BUNDLE_OUT && ! -L $ALLGM_BUNDLE_OUT ]]
    git -C "$work/release" bundle create "$ALLGM_BUNDLE_OUT" "$ref"
  fi

  if [[ -n ${ALLGM_BOOTSTRAP_OUT:-} ]]; then
    [[ $ALLGM_BOOTSTRAP_OUT = /* && ! -e $ALLGM_BOOTSTRAP_OUT && ! -L $ALLGM_BOOTSTRAP_OUT ]]
    install -d -m 0700 "$ALLGM_BOOTSTRAP_OUT"
    cp -R "$work/bootstrap/." "$ALLGM_BOOTSTRAP_OUT/"
  else
    bootstrap=/usr/local/lib/ansible-controller
    sudo test ! -e "$bootstrap" && sudo test ! -L "$bootstrap" || exit 1
    sudo install -d -m 0755 "$bootstrap"
    sudo cp -R "$work/bootstrap/." "$bootstrap/"
  fi
)
```

The archive is taken directly from the verified Git tree, including the
launcher. The root-owned bootstrap lives under `/usr/local/lib/ansible-controller/`.
Before running it, keep an existing independently provisioned policy under
`/etc/ansible-controller/release-trust/` or provision one through your trusted
channel. With no existing policy, the bootstrap displays both fingerprints and
requires an interactive confirmation. Compare both again with the authorized
values before typing `yes`; stop on any mismatch. See
[Signed releases](descriptions/configurations/signed-releases.md#provision-controller-trust).

## One command

With the verified launcher and bootstrap provisioned above, this installs the
exact example release into a new isolated target. It is not a preview:

```bash
sudo bash /usr/local/lib/ansible-controller/install-debian.sh \
  --version 1.2.2 --target /root/allgm-test --lang en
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

## Install offline

Supply four inputs separately: suite-matched Debian packages and signed APT
indices, the authenticated bootstrap above, the verified one-tag Git bundle,
and matching Linux/Python wheels plus the Galaxy archive from the release
locks. A bundle replaces the GitHub release fetch only. The normal runtime
installer still uses PyPI and Galaxy; `PIP_NO_INDEX` alone cannot take it
offline. Do not mix Bookworm and Trixie packages or use wheels for the wrong
Python ABI. Stop if a source or artifact cannot be verified.

After provisioning APT packages and trust, set `ALLGM_BUNDLE` to the verified
bundle's absolute path. Install the signed code without running runtime setup:

```bash
sudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py \
  --profile Allgm --bundle "Allgm=${ALLGM_BUNDLE:?Set the verified bundle path}" \
  --target /root/allgm-test --lang en --skip-runtime
```

`--skip-runtime` leaves signature, policy, and release-manifest checks enabled.
For the pinned `v1.2.2` example use the release's `requirements-controller.txt`
and its single locked `checkmk.general` archive. Set `ALLGM_WHEELS` and
`ALLGM_GALAXY` to the absolute wheel directory and Galaxy archive paths.
Run as the same administrator from the installed target, with UTF-8:

```bash
(
  set -euo pipefail
  export LC_ALL=C.UTF-8
  cd /root/allgm-test
  : "${ALLGM_WHEELS:?Set the verified wheel directory}"
  : "${ALLGM_GALAXY:?Set the Galaxy archive path}"
  /usr/bin/python3 -m venv .venv
  env -i HOME="$HOME" PATH=/usr/bin:/bin LC_ALL=C.UTF-8 PIP_CONFIG_FILE=/dev/null \
    .venv/bin/python -m pip --disable-pip-version-check --no-cache-dir install \
    --no-index --find-links "$ALLGM_WHEELS" --only-binary=:all: --require-hashes \
    -r requirements-controller.txt
  expected=$(jq -er '.collections["checkmk.general"] |
    select(.version == "8.5.1") | .sha256 | select(test("^[0-9a-f]{64}$"))' collections.lock.json)
  actual=$(sha256sum < "$ALLGM_GALAXY")
  test "${actual%% *}" = "$expected"
  ANSIBLE_CONFIG="$PWD/ansible.cfg" .venv/bin/ansible-galaxy collection install \
    --offline --no-deps --force -p "$PWD/collections" "$ALLGM_GALAXY"
  .venv/bin/python -m pip check
)
```

## Guided first run

This procedure requires a **signed release that contains `first-run`**.
The Stable `v1.2.2` example above provisions the reviewed bootstrap, but
does not contain the new command. For a pilot, use the authorized signed
Staging tag for the feature and a separate, empty target and trust context.
An unsigned branch is not an installation source.

On a connected fresh Debian 12/13 host, start with the independently
authenticated, read-only **public bootstrap medium** available at
`/media/allgm`. It must contain this launcher, its sibling `tools` bootstrap
and policies/public keys, and `scripts/controller_i18n.py` and `lib/i18n`.
Obtain the medium identity and authorized key fingerprints independently;
authenticate the launcher and bootstrap themselves before running as root.
The Stable example above provides the independent verification procedure;
use the corresponding authorized signed revision containing the new launcher.
No private keys or service credentials belong on the medium.

Enter these four individual commands (substitute the approved tag):

```bash
sudo bash /media/allgm/install-debian.sh --prepare
sudo bash /media/allgm/install-debian.sh --from-media --branch staging --tag staging/vX.Y.Z-test.N --target /root/allgm-test
sudo /root/allgm-test/bin/control first-run
sudo /root/allgm-test/bin/control first-run --accept
```

In the first call, review signed APT sources, the simulated changes and
hooks before approving the install. The launcher checks the plan again
before applying. The second call verifies the signed release and uses the
normal trust policy. The last two calls run `doctor`, collect the minimal
configuration interactively and ask separately before external writes.

The wizard only accepts a fresh signed Allgm base. It supports a single Debian
Checkmk agent on a dedicated test site, controller backup on a dedicated
verified mount, and one authenticated HTTPS ntfy channel. Have verified SSH
and TLS trust in place, an existing Checkmk folder and suitable API and
registration credentials, a writable mount with known source and filesystem,
and an accessible test topic. The agent's selected SSH user needs the necessary
privileges without a password prompt. The dialog collects only the required
values. Secrets use hidden input and the existing `0600` variables file.
Enter the agent SSH port (blank for 22; e.g. 2222) and optionally the
absolute path to the controller-owned OpenSSH config. The same config is
used for the agent and Checkmk artifact/enrollment SSH; use a separate
`Host` entry for the site alias and set its port there. Use verified
known-hosts entries and pre-provisioned identities. The dialog stores
the config path and port, with no SSH credentials.

Acceptance means **UUID-bound Checkmk Standard Pull over mutual TLS**, a
**verified synthetic backup and byte-identical restore** on the configured
mount, and **operator-confirmed receipt** of one explicitly requested test
message. It does not back up the real controller as an acceptance fixture.
The Checkmk apply activates the selected host on the dedicated site and can
start agent services. Check the agent package hooks and dependencies first;
do not confirm if a guest reboot cannot be ruled out. Use a site without
unrelated pending changes and an agent without an existing registration.
Each declined operation stays open. Repeat `--accept` after fixing a
failure; completed steps are not repeated. Backup acceptance requires a mount
supporting private Linux unnamed files (`O_TMPFILE`, e.g. tmpfs). It uses the
exact source/type, verifies the archive and manifest on that mount, and
cannot publish a named test backup. If interrupted, confirm a retry on the
same checked mount. For archives left by older builds, identify them
independently before manual cleanup. If a message may already have
been sent, check the recipient and confirm receipt or explicitly approve a
resend. A changed project is refused rather than rewritten.

The four calls begin after provisioning. Count upstream work separately:
authenticate the publisher/key, verify and assemble the medium, deliver and
expose it read-only, prepare signed APT/runtime access, and provision and
check the test site, agent, SSH/TLS, ntfy and backup mount. Record the actual
commands and confirmations for those steps, offline media, repairs, cleanup
and elapsed time separately per Debian suite.

## Shell completion

A verified Debian install in a root-controlled path registers the controller
for new interactive root shells. The installer and `first-run` add one guarded hook to existing
`/etc/bash.bashrc` and `/etc/zsh/zshrc` files and retain the first controller
path in `/etc/ansible-controller/shell-project`. They leave user profiles
untouched. If a shell package is installed later, run the signed installer
or the first-run check again to register its system hook. Other project shells
that already load the managed `config/bashrc` also gain completion.

Use TAB on `bin/control`, `control`, `my-help`, `myhelp` and registered
shortcuts. For example, `my-help inventory-ch<TAB>` completes
`inventory-check`, and `control help docker-net<TAB>` completes a help topic.
Options and fixed choices come from the registry and command descriptions;
options already fixed by a shortcut are accounted for. New add-on metadata is
picked up without editing a completion file. An already open shell can run
`reload` to expose new executable aliases directly in that shell.

Limits use names from static YAML/JSON/INI inventory sources, including an
explicit `-i` or `--inventory`; put paths with spaces in quotes. Dynamic
sources are never executed. Their already generated static inventory is
eligible. TAB does not run Ansible, handlers, vault lookups or network
requests. Missing dependencies and invalid data produce no suggestions.
The short private cache is keyed by project and invalidated by changes to
tracked metadata or inventory; it stores only suggestions and file metadata.
Zsh uses the existing completion initialized by Oh My Zsh or the user, and
initializes Plain Zsh at the first prompt if needed.

## Verify, update and roll back

For a fresh isolated install use `--target /root/allgm-test`. After an install,
substitute the actual target:

```bash
cd /root/allgm-test
bin/control module-versions
bin/control list
bin/control update-check --check --offline
bin/control doctor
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
installed, keep the target and release receipt. From the target run
`bin/control update-check --check --offline` and stop if the installed release
or manifest does not match. Once network access and prerequisites are fixed,
run `bin/setup-runtime` there and repeat the checks above. If the target must
remain offline, use the verified local wheel and Galaxy steps instead. A
launcher rerun on a populated target is an update preview, not a runtime retry.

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
