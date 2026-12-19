#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
CONTROL_OPERATION_NOTIFICATION_LABEL='ADMX Central Store' run_base windows-admx playbooks/windows/admx.yml "$@"
