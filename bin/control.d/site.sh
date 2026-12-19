#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
CONTROL_INCLUDE_LOCALHOST=true CONTROL_OPERATION_NOTIFICATION_LABEL='Standort' run_base site playbooks/site.yml "$@"
