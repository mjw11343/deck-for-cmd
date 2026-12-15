#!/usr/bin/env bash
# Bind `deck-for-cmd --popup` to a global shortcut (default: Super+Shift+D).
# Usage: setup-shortcut.sh ['<Super><Shift>d']
set -euo pipefail

BINDING="${1:-<Super><Shift>d}"
CMD="/usr/bin/deck-for-cmd --popup"

if [[ "${XDG_CURRENT_DESKTOP:-}" == *GNOME* || "${XDG_CURRENT_DESKTOP:-}" == *Ubuntu* ]]; then
    PYTHONPATH=/usr/lib/deck-for-cmd exec python3 -m deck_for_cmd.desktop_setup --shortcut "${BINDING}"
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
  Suggested key: Super+Shift+D

Compositor examples:
  Sway / i3:   bindsym \$mod+Shift+d exec ${CMD}
  Hyprland:    bind = SUPER SHIFT, D, exec, ${CMD}
  KDE Plasma:  System Settings -> Shortcuts -> Custom Shortcuts -> Add Command: ${CMD}
EOF
