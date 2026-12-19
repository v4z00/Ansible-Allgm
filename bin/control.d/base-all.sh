#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
CONTROL_OPERATION_NOTIFICATION_LABEL='Base Linux und Windows' run_base base-all playbooks/base_all.yml "$@"
