# Optional shell hook for cmddeck structure-only usage tracking.
# Source this file in ~/.bashrc or ~/.zshrc:
#   source /usr/share/doc/cmddeck/shell-hook.sh

if command -v cmddeck >/dev/null 2>&1; then
    if [ -n "${BASH_VERSION:-}" ]; then
        _cmddeck_preexec() {
            local last_cmd
            # Strip only the history index + 2 separator spaces, preserving any leading space
            last_cmd=$(HISTTIMEFORMAT= history 1 | sed -E 's/^[ ]*[0-9]+[*]?  //')
            if [ -n "$last_cmd" ] && [ "$last_cmd" != "${_CMDDECK_LAST:-}" ]; then
                _CMDDECK_LAST="$last_cmd"
                (cmddeck --record "$last_cmd" >/dev/null 2>&1 &)
            fi
        }
        PROMPT_COMMAND="_cmddeck_preexec${PROMPT_COMMAND:+; $PROMPT_COMMAND}"
    elif [ -n "${ZSH_VERSION:-}" ]; then
        _cmddeck_zsh_preexec() {
            local cmd="$1"
            if [ -n "$cmd" ]; then
                (cmddeck --record "$cmd" >/dev/null 2>&1 &)
            fi
        }
        autoload -Uz add-zsh-hook 2>/dev/null || true
        if typeset -f add-zsh-hook >/dev/null 2>&1; then
            add-zsh-hook preexec _cmddeck_zsh_preexec
        fi
    fi
fi
