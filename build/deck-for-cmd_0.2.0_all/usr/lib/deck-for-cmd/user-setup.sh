#!/bin/sh
# Run desktop_setup as the person installing or removing the package.
# Called by the maintainer scripts; does nothing without a desktop session.
if [ -n "${SUDO_USER:-}" ]; then
    TARGET_UID="$(id -u "$SUDO_USER" 2>/dev/null)" || exit 0
elif [ -n "${PKEXEC_UID:-}" ]; then
    TARGET_UID="$PKEXEC_UID"
else
    exit 0
fi
TARGET_USER="$(id -un "$TARGET_UID" 2>/dev/null)" || exit 0
[ "$TARGET_UID" -ne 0 ] && [ -S "/run/user/$TARGET_UID/bus" ] || exit 0

exec runuser -u "$TARGET_USER" -- env \
    HOME="$(getent passwd "$TARGET_UID" | cut -d: -f6)" \
    XDG_RUNTIME_DIR="/run/user/$TARGET_UID" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$TARGET_UID/bus" \
    PYTHONPATH=/usr/lib/deck-for-cmd \
    python3 -m deck_for_cmd.desktop_setup "$@"
