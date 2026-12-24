#!/bin/bash
# Debian entry point for the independently provisioned Allgm release bootstrap.
set +x +v
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin

usage() {
  cat <<'EOF'
Usage: install-debian.sh --prepare
       install-debian.sh [--from-media] [--branch BRANCH] [--tag TAG | --version X.Y.Z]
                         [--target PATH] [--lang en|de]
                         [--https-proxy URL]
                         [--update [--apply PLAN_SHA256]]

main (default) selects stable releases; staging selects signed staging releases.
Other branches require an exact tag reachable from that branch.
--version selects vX.Y.Z on main; use --tag for staging.
--https-proxy accepts an HTTPS URL or a local HTTP CONNECT endpoint without credentials.
Default target: /root/ansible. Existing targets are previewed by default.
Run --prepare from independently authenticated public media to review and
install Debian prerequisites. --from-media uses that medium's signed-release
bootstrap instead of an already provisioned bootstrap on the target.
EOF
}

fail() {
  printf '%s\n' "$*" >&2
  exit 2
}

branch=main
tag=
version=
target=/root/ansible
lang=
proxy=
update=false
apply=
prepare=false
from_media=false
if [[ $# == 1 && $1 == --prepare ]]; then
  prepare=true
  shift
fi
while (( $# )); do
  case "$1" in
    -h|--help) usage; exit 0 ;;
    --prepare) fail 'Use --prepare by itself.' ;;
    --from-media) from_media=true; shift ;;
    --update) update=true; shift ;;
    --branch|--tag|--version|--target|--lang|--https-proxy|--apply)
      (( $# >= 2 )) && [[ -n $2 && $2 != --* ]] || fail "Missing value for $1"
      case "$1" in
        --branch) branch=$2 ;;
        --tag) tag=$2 ;;
        --version) version=$2 ;;
        --target) target=$2 ;;
        --lang) lang=$2 ;;
        --https-proxy) proxy=$2 ;;
        --apply) apply=$2 ;;
      esac
      shift 2 ;;
    *) fail "Unknown option: $1" ;;
  esac
done

[[ $target == /* ]] || fail 'Use an absolute target path.'
[[ -z $lang || $lang == en || $lang == de ]] || fail 'Use --lang en or --lang de.'
if [[ -n $proxy ]]; then
  # A local CONNECT listener can tunnel to a certificate-verified HTTPS proxy.
  proxy_url='^(https://[a-zA-Z0-9][a-zA-Z0-9.-]*(:([1-9][0-9]{0,4}))?|http://127\.0\.0\.1:([1-9][0-9]{0,4}))$'
  [[ $proxy =~ $proxy_url ]] ||
    fail 'Use https://HOST[:PORT] or http://127.0.0.1:PORT without credentials, path or query.'
  proxy_port=${BASH_REMATCH[3]:-${BASH_REMATCH[4]:-443}}
  (( proxy_port <= 65535 )) || fail 'Proxy port must be between 1 and 65535.'
fi
if [[ -n $apply ]]; then
  [[ $update == true && $apply =~ ^[0-9a-f]{64}$ ]] ||
    fail 'Use --update --apply PLAN_SHA256 with a reviewed plan.'
fi

semver='(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)'
if [[ -n $version ]]; then
  [[ -z $tag && $branch == main && $version =~ ^${semver}$ ]] ||
    fail 'Use --version X.Y.Z on main, or supply an exact --tag.'
  tag=v$version
fi
channel=stable
if [[ $branch == staging || $tag == staging/* ]]; then
  channel=staging
fi
if [[ -n $tag ]]; then
  if [[ $channel == staging ]]; then
    [[ $branch != main && $tag =~ ^staging/v${semver}-test\.[1-9][0-9]*$ ]] ||
      fail 'A staging tag needs a staging branch and the form staging/vX.Y.Z-test.N.'
  else
    [[ $tag =~ ^v${semver}$ ]] || fail 'A stable tag must have the form vX.Y.Z.'
  fi
elif [[ $branch != main && $branch != staging ]]; then
  fail 'Select an exact --tag for a custom branch.'
fi

[[ -r /etc/os-release ]] || fail 'Debian 12 or 13 is required.'
# shellcheck source=/dev/null
. /etc/os-release
[[ ${ID:-} == debian && ${VERSION_ID:-} =~ ^(12|13)$ ]] || fail 'Debian 12 or 13 is required.'
(( EUID == 0 )) || fail 'Run as root, for example: sudo bash ./install-debian.sh'

packages=(ca-certificates curl git openssh-client python3 python3-venv python3-yaml rsync jq)
if [[ $prepare == true ]]; then
  [[ -t 0 ]] || fail 'APT preparation requires an interactive terminal.'
  apt-get -o APT::Update::Error-Mode=any update
  apt_args=(--no-upgrade --no-remove --no-install-recommends install "${packages[@]}")
  plan=$(LC_ALL=C apt-get -s "${apt_args[@]}")
  printf '%s\n' "$plan"
  if grep -Eq '^Remv |^Inst [^ ]+ \[' <<< "$plan"; then
    fail 'The APT plan contains a removal or upgrade; resolve it separately.'
  fi
  read -r -p 'After reviewing sources, package changes and hooks, type yes to install: ' approval
  [[ $approval == yes ]] || fail 'APT installation cancelled.'
  [[ $(LC_ALL=C apt-get -s "${apt_args[@]}") == "$plan" ]] || fail 'APT plan changed; review it again.'
  exec apt-get "${apt_args[@]}"
fi

# Include the signed installer's fresh-install dependencies so its APT fallback
# is not needed, including when installing the previous stable release.
for package in "${packages[@]}"; do
  status=$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null) || status=
  [[ $status == installed ]] ||
    fail "Missing Debian package: $package. See INSTALL.md for the required packages."
done
bootstrap=/usr/local/lib/ansible-controller/tools/release_bootstrap.py
if [[ $from_media == true || ! -r $bootstrap ]]; then
  installer_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
  bootstrap="$installer_root/tools/release_bootstrap.py"
  [[ -r $bootstrap ]] || fail 'Use the authorized installer bundle with its public release keys; see INSTALL.md.'
fi

# Check the original leaf before canonicalizing parent paths and trailing slashes.
while [[ $target == */ && $target != / ]]; do target=${target%/}; done
[[ ! -L $target ]] || fail 'The target must not be a symlink.'
target=$(realpath -m -- "$target")
[[ $target != / && ( ! -e $target || -d $target ) ]] || fail 'Use a dedicated target directory.'

args=(--profile Allgm --target "$target")
if [[ $channel == staging ]]; then args+=(--staging); fi
if [[ -n $lang ]]; then args+=(--lang "$lang"); fi
contents=
if [[ -d $target ]]; then
  contents=$(find "$target" -mindepth 1 -maxdepth 1 -printf x -quit)
fi
if [[ $update == true || -n $contents ]]; then
  args+=(--update)
fi
if [[ -n $apply ]]; then args+=(--apply "$apply"); fi
if [[ -n $proxy ]]; then
  export https_proxy="$proxy" HTTPS_PROXY="$proxy"
fi

if [[ -z $tag ]]; then
  exec /usr/bin/python3 -I -B "$bootstrap" "${args[@]}"
fi

# Give the trusted bootstrap one exact ref. No checkout or execution of downloaded
# code occurs here; the bootstrap still checks the tag, source, floor and manifest.
git_public() {
  env -i PATH="$PATH" HOME=/root GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
    GIT_TERMINAL_PROMPT=0 GIT_ALLOW_PROTOCOL=https GIT_NO_REPLACE_OBJECTS=1 \
    git -c credential.helper= -c http.followRedirects=false -c "http.proxy=$proxy" "$@"
}
git_public check-ref-format "refs/heads/$branch" || fail 'Invalid Git branch.'
scratch=$(mktemp -d /tmp/allgm-installer.XXXXXXXX)
trap 'rm -rf -- "$scratch"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
git_public init --bare --quiet --template= "$scratch/git"
git_public -C "$scratch/git" fetch --quiet --no-tags -- https://github.com/v4z00/Ansible-Allgm.git \
  "refs/heads/$branch:refs/heads/selected" "refs/tags/$tag:refs/tags/$tag"
commit=$(git_public -C "$scratch/git" rev-parse --verify "refs/tags/$tag^{commit}")
git_public -C "$scratch/git" merge-base --is-ancestor "$commit" refs/heads/selected ||
  fail 'The selected tag is not reachable from the selected branch.'
git_public -C "$scratch/git" bundle create "$scratch/Allgm.bundle" "refs/tags/$tag"
/usr/bin/python3 -I -B "$bootstrap" "${args[@]}" --bundle "Allgm=$scratch/Allgm.bundle"
