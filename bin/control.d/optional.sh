#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
run_playbook_notified optional 'Optionale zentrale Dienste' playbooks/optional.yml "$@"
