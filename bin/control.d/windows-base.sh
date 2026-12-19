#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
CONTROL_OPERATION_NOTIFICATION_LABEL='Windows Base' run_base windows-base playbooks/windows/base.yml "$@"
