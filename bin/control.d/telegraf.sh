#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
playbook=playbooks/monitoring/deploy_telegraf.yml
if [[ ${1-} == --platform ]]; then
    case "${2-}" in
        linux) ;;
        windows) playbook=playbooks/monitoring/deploy_telegraf_windows.yml ;;
        *) printf 'Usage: telegraf [--platform linux|windows] [Ansible arguments]\n' >&2; exit 2 ;;
    esac
    shift 2
fi
run_playbook_logged telegraf "$playbook" "$@"
