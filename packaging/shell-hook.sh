# Optional shell hook for deck-for-cmd structure-only usage tracking.
# Source this file in ~/.bashrc or ~/.zshrc:
#   source /usr/share/doc/deck-for-cmd/shell-hook.sh

if command -v deck-for-cmd >/dev/null 2>&1; then
    if [ -n "${BASH_VERSION:-}" ]; then
        _deck_for_cmd_preexec() {
            local last_cmd
            # Strip only the history index + 2 separator spaces, preserving any leading space
            last_cmd=$(HISTTIMEFORMAT= history 1 | sed -E 's/^[ ]*[0-9]+[*]?  //')
            if [ -n "$last_cmd" ] && [ "$last_cmd" != "${_DECK_FOR_CMD_LAST:-}" ]; then
                _DECK_FOR_CMD_LAST="$last_cmd"
                (deck-for-cmd --record "$last_cmd" >/dev/null 2>&1 &)
            fi
        }
        PROMPT_COMMAND="_deck_for_cmd_preexec${PROMPT_COMMAND:+; $PROMPT_COMMAND}"
    elif [ -n "${ZSH_VERSION:-}" ]; then
        _deck_for_cmd_zsh_preexec() {
            local cmd="$1"
            if [ -n "$cmd" ]; then
                (deck-for-cmd --record "$cmd" >/dev/null 2>&1 &)
            fi
        }
        autoload -Uz add-zsh-hook 2>/dev/null || true
        if typeset -f add-zsh-hook >/dev/null 2>&1; then
            add-zsh-hook preexec _deck_for_cmd_zsh_preexec
        fi
    fi
fi
