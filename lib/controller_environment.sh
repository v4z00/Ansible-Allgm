# Set by entry points after resolving their project directory.
export ANSIBLE_PROJECT_ROOT="$ROOT_DIR"
if [[ -x "$ROOT_DIR/.venv/bin/python3" ]]; then
  export PATH="$ROOT_DIR/.venv/bin:$PATH"
fi
if [[ -f "$ROOT_DIR/ansible.cfg" ]]; then
  export ANSIBLE_CONFIG="$ROOT_DIR/ansible.cfg"
fi
# controller_local_settings loads group_vars/host_vars like host_group_vars and adds
# the optional private .local/controller-settings.yml without replacing values.
# It takes the place of host_group_vars; other enabled vars plugins stay enabled.
# Sourcing this file again (nested bin/control, add-on handlers) yields the same
# list: controller_local_settings is kept exactly once and never dropped.
allgm_vars_enabled() {
  local configured=${ANSIBLE_VARS_ENABLED:-}
  if [[ -z "$configured" && -f "$ROOT_DIR/ansible.cfg" ]]; then
    configured=$(sed -nE 's/^[[:space:]]*vars_plugins_enabled[[:space:]]*=[[:space:]]*//p' "$ROOT_DIR/ansible.cfg" | tail -n 1)
  fi
  [[ -n "$configured" ]] || configured=host_group_vars
  local result='' item
  local -a items
  IFS=',' read -r -a items <<< "$configured"
  for item in "${items[@]}"; do
    item=${item//[[:space:]]/}
    case "$item" in
      '') continue ;;
      host_group_vars|ansible.builtin.host_group_vars) item=controller_local_settings ;;
    esac
    case ",$result," in
      *",$item,"*) continue ;;
    esac
    result+="${result:+,}$item"
  done
  printf '%s\n' "$result"
}
if [[ -z "${ANSIBLE_VARS_PLUGINS:-}" && -f "$ROOT_DIR/ansible.cfg" ]]; then
  ANSIBLE_VARS_PLUGINS=$(sed -nE 's/^[[:space:]]*vars_plugins[[:space:]]*=[[:space:]]*//p' "$ROOT_DIR/ansible.cfg" | tail -n 1)
fi
case ":${ANSIBLE_VARS_PLUGINS:-}:" in
  *":$ROOT_DIR/lib/ansible_plugins/vars:"*) ;;
  *) ANSIBLE_VARS_PLUGINS="$ROOT_DIR/lib/ansible_plugins/vars${ANSIBLE_VARS_PLUGINS:+:$ANSIBLE_VARS_PLUGINS}" ;;
esac
export ANSIBLE_VARS_PLUGINS
# Shared backup filters for add-on playbooks that include the shared backup tasks.
if [[ -z "${ANSIBLE_FILTER_PLUGINS:-}" && -f "$ROOT_DIR/ansible.cfg" ]]; then
  ANSIBLE_FILTER_PLUGINS=$(sed -nE 's/^[[:space:]]*filter_plugins[[:space:]]*=[[:space:]]*//p' "$ROOT_DIR/ansible.cfg" | tail -n 1)
fi
case ":${ANSIBLE_FILTER_PLUGINS:-}:" in
  *":$ROOT_DIR/playbooks/backup/filter_plugins:"*) ;;
  *) ANSIBLE_FILTER_PLUGINS="$ROOT_DIR/playbooks/backup/filter_plugins${ANSIBLE_FILTER_PLUGINS:+:$ANSIBLE_FILTER_PLUGINS}" ;;
esac
export ANSIBLE_FILTER_PLUGINS
ANSIBLE_VARS_ENABLED=$(allgm_vars_enabled)
export ANSIBLE_VARS_ENABLED
unset -f allgm_vars_enabled
