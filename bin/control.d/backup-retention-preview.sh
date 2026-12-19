#!/usr/bin/env bash
set -euo pipefail
cd "${CONTROL_PROJECT_ROOT:?}"
args=()
for arg in "$@"; do
  case "$arg" in
    -C|--check) ;;
    *) args+=("$arg") ;;
  esac
done
SCRIPT_JOBS_CALLBACK=0 ansible-playbook playbooks/backup/preview_retention.yml "${args[@]}"
