#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
CONTROL_ALLOW_ONLY_LOCALHOST=true CONTROL_INCLUDE_LOCALHOST=true \
  run_base ca-distribute playbooks/pki/distribute_root_ca.yml "$@"
