# Install Ansible-Allgm on Debian

## Prepare once

Use Debian 12 or 13 with `ca-certificates`, `curl`, `git`, `openssh-client`,
`python3`, `python3-venv`, `python3-yaml`, `rsync` and `jq`. Provision any missing
Debian packages separately.
The installer does not run APT, configure an update cron job, or restart the host.

Obtain the bootstrap and its public release policy through your independently
authenticated provisioning channel. Install the bootstrap under
`/usr/local/lib/ansible-controller/` and the policy under
`/etc/ansible-controller/release-trust/` as described in
[Signed releases](descriptions/configurations/signed-releases.md). The launcher
does not supply or change trusted keys. Use only a launcher from your reviewed
checkout or verified against a SHA-256 digest received independently.

## One command

Run this from the checkout containing the reviewed launcher:

```bash
sudo bash ./install-debian.sh
```

In the public `v4z00/Ansible-Allgm` repository, neither launcher download nor
release verification needs a token. To fetch just the launcher without a checkout,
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
connect = proxy.example.net:8443
CAfile = /etc/ssl/certs/ca-certificates.crt
verifyChain = yes
checkHost = proxy.example.net
sni = proxy.example.net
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

## Deutsch

Debian 12 oder 13 mit den oben genannten Paketen vorbereiten. Bootstrap,
Vertrauensrichtlinie und öffentliche Schlüssel separat über den bereits
vertrauenswürdigen Weg bereitstellen. Im geprüften Checkout genügt:

```bash
sudo bash ./install-debian.sh --lang de
```

Standardziel ist `/root/ansible`, Standardkanal Stable (`main`). Mit
`--target /root/allgm-test` separat testen. `--version X.Y.Z` oder `--tag vX.Y.Z`
wählt einen festen Stable-Stand. Für einen signierten Vorschau-Tag
`--branch staging --tag staging/vX.Y.Z-test.N` angeben. Der zweite Aufruf für ein
belegtes Ziel zeigt eine Vorschau. Erst `--update --apply PLAN_SHA256` übernimmt
den geprüften Plan; der Installer meldet den Rückweg. Mit
`bin/control update-check --check --offline` den installierten Stand prüfen.
Für die öffentliche Quelle ist kein Token nötig. Für eine private Kopie des
Launchers gilt oben **Contents: Read-only**, nur für das betreffende Repository.
Für einen vollständigen Lauf über einen TLS-Proxy mit Stable `v1.1.8` die
[lokale CONNECT-Weiterleitung](#install-through-an-https-proxy) verwenden.
