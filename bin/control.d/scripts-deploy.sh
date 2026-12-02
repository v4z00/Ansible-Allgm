#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
run_base scripts-deploy playbooks/scripts/deploy_profiles.yml "$@"
