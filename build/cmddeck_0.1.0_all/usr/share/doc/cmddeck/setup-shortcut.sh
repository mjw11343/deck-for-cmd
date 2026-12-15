#!/usr/bin/env bash
# Helper script to bind `cmddeck --popup` to a global desktop shortcut.
set -euo pipefail

BINDING="${1:-<Super><Shift>space}"
CMD="/usr/bin/cmddeck --popup"
NAME="cmddeck Quick Deck"

echo "Configuring global shortcut (${BINDING}) -> ${CMD}"

if command -v gsettings >/dev/null 2>&1 && [[ "${XDG_CURRENT_DESKTOP:-}" == *GNOME* || "${XDG_CURRENT_DESKTOP:-}" == *Ubuntu* ]]; then
    SCHEMA="org.gnome.settings-daemon.plugins.media-keys"
    CUSTOM_PATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/cmddeck/"
    EXISTING="$(gsettings get "${SCHEMA}" custom-keybindings)"
    if [[ "${EXISTING}" != *"${CUSTOM_PATH}"* ]]; then
        if [[ "${EXISTING}" == "@as []" || "${EXISTING}" == "[]" ]]; then
            NEW_LIST="['${CUSTOM_PATH}']"
        else
            NEW_LIST="${EXISTING%]*}, '${CUSTOM_PATH}']"
        fi
        gsettings set "${SCHEMA}" custom-keybindings "${NEW_LIST}"
    fi
    gsettings set "${SCHEMA}.custom-keybinding:${CUSTOM_PATH}" name "${NAME}"
    gsettings set "${SCHEMA}.custom-keybinding:${CUSTOM_PATH}" command "${CMD}"
    gsettings set "${SCHEMA}.custom-keybinding:${CUSTOM_PATH}" binding "${BINDING}"
    echo "GNOME shortcut configured: ${BINDING}"
    if command -v gnome-extensions >/dev/null 2>&1; then
        gnome-extensions enable cmddeck@local >/dev/null 2>&1 && \
            echo "GNOME top-bar icon enabled (cmddeck@local). Log out/in once if newly installed on Wayland." || true
    fi
    exit 0
fi

if command -v xfconf-query >/dev/null 2>&1 && [[ "${XDG_CURRENT_DESKTOP:-}" == *XFCE* ]]; then
    xfconf-query -c xfce4-keyboard-shortcuts -p "/commands/custom/${BINDING}" -n -t string -s "${CMD}"
    echo "XFCE shortcut configured: ${BINDING}"
    exit 0
fi

cat <<EOF
Automatic binding is not available for your current desktop (${XDG_CURRENT_DESKTOP:-unknown}).
Add the following binding manually in your compositor or desktop settings:

  Command: ${CMD}
  Suggested key: Super+Shift+Space

Compositor examples:
  Sway / i3:   bindsym \$mod+Shift+space exec ${CMD}
  Hyprland:    bind = SUPER SHIFT, SPACE, exec, ${CMD}
  KDE Plasma:  System Settings -> Shortcuts -> Custom Shortcuts -> Add Command: ${CMD}
EOF
