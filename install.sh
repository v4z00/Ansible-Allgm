#!/usr/bin/env bash
# This entry point requires the separately provisioned release bootstrap.
set +x +v
set -euo pipefail
if [[ ${!#} == --help ]]; then
  printf '%s\n' 'install.sh [--lang de|en] [--addon-url NAME=HTTPS_URL] [--addon-token-file NAME=PATH]'
  exit 0
fi
bootstrap=/usr/local/lib/ansible-controller/tools/release_bootstrap.py
if [[ ! -r $bootstrap ]]; then
  printf '%s\n' 'Release-Vertrauensbasis zuerst bereitstellen. / Provision release trust first.' >&2
  exit 2
fi
exec /usr/bin/python3 -I -B "$bootstrap" --profile Allgm "$@"
