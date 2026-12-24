# Shared interactive completion adapter; candidate lookup is data-only.

case $- in *i*) ;; *) return 0 ;; esac

_ALLGM_COMPLETION_ROOT=$ANSIBLE_PROJECT_ROOT

_allgm_candidates() {
    local python="${_ALLGM_COMPLETION_ROOT}/.venv/bin/python3"
    if [[ ! -x "$python" ]]; then
        python=$(command -v python3) || return 0
    fi
    "$python" -I -B "${_ALLGM_COMPLETION_ROOT}/scripts/control_completion.py" \
        "${ANSIBLE_PROJECT_ROOT}" "$PWD" "$1" </dev/null 2>/dev/null
}

_allgm_bash_complete() {
    local candidate current=$2
    COMPREPLY=()
    while IFS= read -r candidate; do
        case "$candidate" in
            @files)
                local leader=
                if [[ "$current" == --inventory=* ]]; then
                    leader=--inventory=
                    current=${current#*=}
                fi
                while IFS= read -r candidate; do COMPREPLY+=("$leader$candidate"); done \
                    < <(compgen -f -- "$current")
                if type compopt >/dev/null 2>&1; then compopt -o filenames; fi
                return 0
                ;;
            *=*)
                # Readline replaces the fragment after a word-break "=".
                if [[ "$current" != *=* && "$COMP_WORDBREAKS" == *=* ]]; then
                    candidate=${candidate#*=}
                fi
                ;;
        esac
        [[ -z "$candidate" ]] || COMPREPLY+=("$candidate")
    done < <(_allgm_candidates "${COMP_LINE:0:COMP_POINT}")
}

_allgm_zsh_complete() {
    local candidate index previous=
    local -a matches
    # Zsh's completion BUFFER can omit the opening quote. Its words retain
    # the shell spelling of arguments that precede the active word.
    for ((index = 1; index < CURRENT; index++)); do
        # shellcheck disable=SC2154
        previous+="${words[index]} "
    done
    while IFS= read -r candidate; do
        if [[ "$candidate" == @files ]]; then
            if [[ "$PREFIX" == --inventory=* ]]; then
                compset -P '--inventory='
            fi
            _files
            return 0
        fi
        [[ -z "$candidate" ]] || matches+=("$candidate")
    done < <(_allgm_candidates "${previous}${IPREFIX}${QIPREFIX}${PREFIX}")
    if ((${#matches[@]})); then
        compadd -a matches
    fi
    return 0
}

_allgm_zsh_register() {
    # OMZ or the profile had the first opportunity to initialize completion.
    if ! command -v compdef >/dev/null 2>&1; then
        autoload -Uz compinit
        # Ignore unsafe fpath entries; do not skip the normal ownership checks.
        compinit -i -D
    fi
    if command -v compdef >/dev/null 2>&1; then
        local name
        compdef _allgm_zsh_complete control bin/control ./bin/control my-help myhelp
        while IFS= read -r name; do
            if [[ -n "$name" ]] && alias "$name" >/dev/null 2>&1; then
                compdef _allgm_zsh_complete "$name"
            fi
        done <<< "${_CONTROL_MANAGED_ALIASES:-}"
    fi
    add-zsh-hook -d precmd _allgm_zsh_register
}

if [[ -n ${BASH_VERSION:-} ]]; then
    complete -o filenames -F _allgm_bash_complete control bin/control ./bin/control my-help myhelp
    while IFS= read -r _allgm_alias; do
        if [[ -n "$_allgm_alias" ]] && alias "$_allgm_alias" >/dev/null 2>&1; then
            complete -o filenames -F _allgm_bash_complete "$_allgm_alias"
        fi
    done <<< "${_CONTROL_MANAGED_ALIASES:-}"
    unset _allgm_alias
elif [[ -n ${ZSH_VERSION:-} ]]; then
    autoload -Uz add-zsh-hook
    add-zsh-hook precmd _allgm_zsh_register
fi
