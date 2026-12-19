#!/usr/bin/env bash
set -euo pipefail
root=${CONTROL_PROJECT_ROOT:?}
if [[ ${1:-} != add || $# -lt 2 ]]; then
  printf 'Usage: bin/control addon add NAME=HTTPS_URL [--publisher-key NAME=PATH] [--apply PLAN_SHA256]\n' >&2
  exit 2
fi
source=$2
shift 2
exec /usr/bin/python3 -I -B "$root/tools/release_bootstrap.py" \
  --target "$root" --add-to-installed --addon-url "$source" "$@"
