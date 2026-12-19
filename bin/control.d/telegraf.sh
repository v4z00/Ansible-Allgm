#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
playbook=playbooks/monitoring/deploy_telegraf.yml
platform=
args=()
playbook_target_args=()
while (($#)); do
  case "$1" in
    --platform)
      platform=${2-}
      case "$platform" in
        linux) playbook=playbooks/monitoring/deploy_telegraf.yml ;;
        windows) playbook=playbooks/monitoring/deploy_telegraf_windows.yml ;;
        *) printf 'Usage: telegraf [--platform linux|windows] [Ansible arguments]\n' >&2; exit 2 ;;
      esac
      shift
      ;;
    *) args+=("$1") ;;
  esac
  shift
done
if [[ -z "$platform" ]]; then
  for arg in "${args[@]}"; do
    case "$arg" in
      --limit|--limit=*|-l*) playbook=playbooks/monitoring/deploy_telegraf_all.yml; break ;;
    esac
  done
fi
prepare_playbook_targets "$playbook" false "${args[@]}"
run_playbook_notified telegraf Telegraf "$playbook" "${playbook_target_args[@]}"
