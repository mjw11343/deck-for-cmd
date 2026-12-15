"""GNOME integration: global shortcut and top-bar icon.

Run as the desktop user. The package's postinst runs `--post-install`, and
`setup-shortcut.sh` runs `--shortcut`.
"""

from __future__ import annotations

import argparse
import re
from typing import FrozenSet, List, Optional, Tuple

from gi.repository import Gio


DEFAULT_SHORTCUT = "<Super><Shift>d"
EXTENSION_UUID = "deck-for-cmd@local"
LEGACY_UUID = "cmddeck@local"  # name used before 0.2.0

MEDIA_KEYS = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM_KEY = f"{MEDIA_KEYS}.custom-keybinding"
CUSTOM_ROOT = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings"
SHORTCUT_PATH = f"{CUSTOM_ROOT}/deck-for-cmd/"
LEGACY_SHORTCUT_PATH = f"{CUSTOM_ROOT}/cmddeck/"

KEYBINDING_SCHEMAS = (
    "org.gnome.desktop.wm.keybindings",
    "org.gnome.mutter.keybindings",
    "org.gnome.mutter.wayland.keybindings",
    "org.gnome.shell.keybindings",
    MEDIA_KEYS,
)


def _settings(schema: str, path: Optional[str] = None) -> Optional[Gio.Settings]:
    """Open a schema, or None when it is not installed (opening it would abort)."""
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(schema, True) is None:
        return None
    return Gio.Settings.new_with_path(schema, path) if path else Gio.Settings.new(schema)


def parse_accelerator(text: str) -> Tuple[FrozenSet[str], str]:
    """Normalize `<Shift><Super>D` and `<Super><Shift>d` to the same value."""
    aliases = {"primary": "control", "ctrl": "control", "mod4": "super"}
    mods = [m.lower() for m in re.findall(r"<([^>]+)>", text)]
    key = re.sub(r"<[^>]+>", "", text).strip().lower()
    return frozenset(aliases.get(m, m) for m in mods), key


def find_shortcut_conflict(accelerator: str) -> Optional[str]:
    """Return what already uses a shortcut, or None when it is free."""
    wanted = parse_accelerator(accelerator)
    for schema in KEYBINDING_SCHEMAS:
        settings = _settings(schema)
        if settings is None:
            continue
        for key in settings.props.settings_schema.list_keys():
            value = settings.get_value(key)
            kind = value.get_type_string()
            if kind not in ("s", "as") or key == "custom-keybindings":
                continue
            bindings = value.unpack() if kind == "as" else [value.unpack()]
            if any(b and parse_accelerator(b) == wanted for b in bindings):
                return key.replace("-", " ")

    media = _settings(MEDIA_KEYS)
    for path in media.get_strv("custom-keybindings") if media else []:
        if path in (SHORTCUT_PATH, LEGACY_SHORTCUT_PATH):
            continue
        custom = _settings(CUSTOM_KEY, path)
        if custom and parse_accelerator(custom.get_string("binding")) == wanted:
            return custom.get_string("name") or path
    return None


def _remove_shortcut(path: str) -> Optional[str]:
    """Remove one of our shortcuts and return the keys it was bound to."""
    media = _settings(MEDIA_KEYS)
    if media is None or path not in media.get_strv("custom-keybindings"):
        return None
    custom = _settings(CUSTOM_KEY, path)
    binding = custom.get_string("binding")
    media.set_strv(
        "custom-keybindings", [p for p in media.get_strv("custom-keybindings") if p != path]
    )
    for key in ("name", "command", "binding"):
        custom.reset(key)
    return binding


def set_shortcut(accelerator: str) -> bool:
    media = _settings(MEDIA_KEYS)
    if media is None:
        return False
    custom = _settings(CUSTOM_KEY, SHORTCUT_PATH)
    custom.set_string("name", "deck-for-cmd Quick Deck")
    custom.set_string("command", "/usr/bin/deck-for-cmd --popup")
    custom.set_string("binding", accelerator)
    paths = media.get_strv("custom-keybindings")
    if SHORTCUT_PATH not in paths:
        media.set_strv("custom-keybindings", [*paths, SHORTCUT_PATH])
    return True


def enable_extension(enabled: bool = True) -> bool:
    """Turn the top-bar icon on or off.

    This edits the setting directly because `gnome-extensions enable` refuses
    an extension the running shell has not loaded yet, which is always the case
    right after installing. GNOME then loads it at the next login.
    """
    shell = _settings("org.gnome.shell")
    if shell is None:
        return False

    def update(key: str, include: bool) -> None:
        current: List[str] = shell.get_strv(key)
        wanted = [u for u in current if u not in (EXTENSION_UUID, LEGACY_UUID)]
        if include:
            wanted.append(EXTENSION_UUID)
        if wanted != current:
            shell.set_strv(key, wanted)

    update("enabled-extensions", enabled)
    update("disabled-extensions", False)
    return True


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--shortcut", metavar="KEYS", nargs="?", const=DEFAULT_SHORTCUT)
    group.add_argument("--post-install", action="store_true")
    group.add_argument("--remove", action="store_true")
    args = parser.parse_args(argv)

    status = 0
    if args.remove:
        _remove_shortcut(SHORTCUT_PATH)
        enable_extension(False)
    elif args.post_install:
        # Carry over a shortcut set up under the old name; never add a new one.
        old = _remove_shortcut(LEGACY_SHORTCUT_PATH)
        if old:
            set_shortcut(DEFAULT_SHORTCUT if find_shortcut_conflict(old) else old)
        enable_extension()
    else:
        conflict = find_shortcut_conflict(args.shortcut)
        if conflict:
            print(f"{args.shortcut} is already used by: {conflict}. Pass a different shortcut.")
            return 1
        _remove_shortcut(LEGACY_SHORTCUT_PATH)
        if set_shortcut(args.shortcut):
            print(f"Shortcut ready: {args.shortcut} opens the Quick Deck.")
        else:
            print("GNOME keyboard settings are not available here.")
            status = 1
        if enable_extension():
            print("Top-bar icon enabled. If it is not visible yet, log out and back in once.")
    Gio.Settings.sync()
    return status


if __name__ == "__main__":
    raise SystemExit(main())
