"""Modern GTK 3 Quick Pop-Up, Search Explorer, and All-Commands Directory UI for deck-for-cmd."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional

# GTK 3 cannot keep a window above others on Wayland, so "Pin Above" needs X11
# (Xwayland). Must be set before GTK is imported; an explicit choice wins.
if os.environ.get("WAYLAND_DISPLAY") and os.environ.get("DISPLAY"):
    os.environ.setdefault("GDK_BACKEND", "x11,wayland")

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from .config import load_config, save_config
from .db import CommandDB
from .indexer import is_destructive_command, scan_system_commands
from .learning import (
    ESSENTIAL_COMMANDS,
    STARTER_PACKS,
    get_example_command,
    get_impact_and_safe_alternative,
    get_plain_summary,
    get_value_hint,
    is_beginner_friendly_command,
    search_starters,
)
from .learning_ui import (
    LEARNING_DARK_CSS,
    LEARNING_LIGHT_CSS,
    CommandBreakdown,
    SafePreviewDialog,
    build_glossary,
)
from .normalizer import record_safe_usage
from .sudo_auth import (
    is_sudo_active,
    lock_sudo_mode,
    remaining_sudo_seconds,
    unlock_sudo_mode,
)


# Lets the desktop match windows to deck-for-cmd.desktop (icon, dock grouping).
GLib.set_prgname("deck-for-cmd")
Gdk.set_program_class("deck-for-cmd")

PLACEHOLDER_RE = re.compile(r"<([a-zA-Z0-9_-]+)>")
APT_STAMP_PATH = Path("/var/lib/deck-for-cmd/last_apt_refresh")
LOCAL_STAMP_PATH = Path.home() / ".local" / "share" / "deck-for-cmd" / "last_sync"

_CSS_PROVIDER: Optional[Gtk.CssProvider] = None


DARK_CSS = """
window, dialog, .deck-for-cmd-root {
    background-color: #150f24;
    color: #e9e3f6;
}
headerbar {
    background: linear-gradient(to bottom, #241a3b, #1c1430);
    border-bottom: 1px solid #43345f;
    color: #faf8ff;
    padding: 4px 8px;
}
headerbar .title {
    font-weight: 700;
    color: #faf8ff;
}
headerbar .subtitle {
    color: #a99fc4;
    font-size: 0.85em;
}
entry, searchentry {
    background-color: #241a3b;
    color: #f4f0fb;
    border: 1px solid #43345f;
    border-radius: 8px;
    padding: 6px 10px;
}
entry:focus, searchentry:focus {
    border-color: #a78bfa;
    box-shadow: 0 0 0 1px rgba(167, 139, 250, 0.35);
}
button {
    background-color: #241a3b;
    background-image: none;
    color: #e9e3f6;
    border: 1px solid #43345f;
    border-radius: 8px;
    padding: 5px 11px;
}
button:hover {
    background-color: #35285a;
    border-color: #5b4785;
}
button:checked, button.suggested-action, button.accent-btn {
    background-color: #7c3aed;
    border-color: #8b5cf6;
    color: #ffffff;
}
button.suggested-action:hover, button.accent-btn:hover {
    background-color: #6d28d9;
}
button.warning-btn {
    background-color: #451a03;
    border-color: #d97706;
    color: #fbbf24;
}
button.danger-btn {
    background-color: #450a0a;
    border-color: #dc2626;
    color: #fca5a5;
}
scrolledwindow {
    border: 1px solid #33274c;
    border-radius: 10px;
    background-color: #1a132b;
}
list, treeview {
    background-color: #1a132b;
    color: #e9e3f6;
}
list row {
    border-radius: 8px;
    margin: 2px 6px;
    padding: 4px 6px;
}
list row:hover {
    background-color: #241a3b;
}
list row:selected {
    background-color: #3f2670;
    color: #ffffff;
}
treeview.view:selected {
    background-color: #3f2670;
    color: #ffffff;
}
treeview.view header button {
    background-color: #211838;
    border-radius: 0;
    border: none;
    border-bottom: 1px solid #43345f;
    color: #a99fc4;
    font-weight: 600;
}
textview, textview text {
    background-color: #100a1c;
    color: #d6cee8;
    font-family: monospace;
}
.card-box {
    background-color: #1e1632;
    border: 1px solid #35285a;
    border-radius: 10px;
    padding: 10px;
}
.cmd-mono {
    font-family: monospace;
    color: #c4b5fd;
}
.muted-label {
    color: #a99fc4;
}
.status-ok {
    color: #4ade80;
    font-weight: 600;
}
.status-warn {
    color: #fbbf24;
    font-weight: 600;
}
.section-header {
    color: #a78bfa;
    font-weight: 700;
    font-size: 0.9em;
}
"""


LIGHT_CSS = """
window, dialog, .deck-for-cmd-root {
    background-color: #faf8ff;
    color: #150f24;
}
headerbar {
    background: linear-gradient(to bottom, #ffffff, #f4f0fb);
    border-bottom: 1px solid #d6cee8;
    color: #150f24;
    padding: 4px 8px;
}
headerbar .subtitle {
    color: #6b6088;
    font-size: 0.85em;
}
entry, searchentry {
    background-color: #ffffff;
    color: #150f24;
    border: 1px solid #d6cee8;
    border-radius: 8px;
    padding: 6px 10px;
}
entry:focus, searchentry:focus {
    border-color: #7c3aed;
}
button {
    background-color: #ffffff;
    background-image: none;
    color: #150f24;
    border: 1px solid #d6cee8;
    border-radius: 8px;
    padding: 5px 11px;
}
button:hover {
    background-color: #f4f0fb;
}
button:checked, button.suggested-action, button.accent-btn {
    background-color: #7c3aed;
    border-color: #6d28d9;
    color: #ffffff;
}
button.warning-btn {
    background-color: #fef3c7;
    border-color: #f59e0b;
    color: #92400e;
}
button.danger-btn {
    background-color: #fee2e2;
    border-color: #ef4444;
    color: #991b1b;
}
scrolledwindow {
    border: 1px solid #d6cee8;
    border-radius: 10px;
    background-color: #ffffff;
}
list, treeview {
    background-color: #ffffff;
    color: #150f24;
}
list row {
    border-radius: 8px;
    margin: 2px 6px;
    padding: 4px 6px;
}
list row:hover {
    background-color: #f4f0fb;
}
list row:selected {
    background-color: #ede9fe;
    color: #4c1d95;
}
textview, textview text {
    background-color: #faf8ff;
    color: #241a3b;
    font-family: monospace;
}
.card-box {
    background-color: #ffffff;
    border: 1px solid #e9e3f6;
    border-radius: 10px;
    padding: 10px;
}
.cmd-mono {
    font-family: monospace;
    color: #6d28d9;
}
.muted-label {
    color: #6b6088;
}
.status-ok {
    color: #15803d;
    font-weight: 600;
}
.status-warn {
    color: #b45309;
    font-weight: 600;
}
.section-header {
    color: #6d28d9;
    font-weight: 700;
    font-size: 0.9em;
}
"""


def apply_theme(dark_mode: bool) -> None:
    """Apply modern Dark or Light CSS theme globally across GTK windows."""
    global _CSS_PROVIDER
    settings = Gtk.Settings.get_default()
    if settings is not None:
        settings.set_property("gtk-application-prefer-dark-theme", bool(dark_mode))

    screen = Gdk.Screen.get_default()
    if screen is None:
        return

    if _CSS_PROVIDER is None:
        _CSS_PROVIDER = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            screen, _CSS_PROVIDER, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    css = DARK_CSS + LEARNING_DARK_CSS if dark_mode else LIGHT_CSS + LEARNING_LIGHT_CSS
    _CSS_PROVIDER.load_from_data(css.encode("utf-8"))


def copy_to_clipboard(text: str) -> None:
    """Copy text to desktop clipboard and persist via Wayland/X11 helper when available."""
    display = Gdk.Display.get_default()
    if display:
        clipboard = Gtk.Clipboard.get_default(display)
        clipboard.set_text(text, -1)
        clipboard.store()

    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
        try:
            subprocess.run(
                ["wl-copy"],
                input=text,
                text=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.0,
                check=False,
            )
            return
        except (OSError, subprocess.TimeoutExpired):
            pass

    if os.environ.get("DISPLAY"):
        for tool in (["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]):
            if shutil.which(tool[0]):
                try:
                    subprocess.run(
                        tool,
                        input=text,
                        text=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=1.0,
                        check=False,
                    )
                    return
                except (OSError, subprocess.TimeoutExpired):
                    pass


def optional_type_into_active_terminal(text: str) -> bool:
    """Optionally type text into the previously active terminal window via wtype or xdotool."""
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wtype"):
        try:
            proc = subprocess.run(
                ["wtype", "--", text],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
                check=False,
            )
            return proc.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    if os.environ.get("DISPLAY") and shutil.which("xdotool"):
        try:
            proc = subprocess.run(
                ["xdotool", "type", "--clearmodifiers", "--", text],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
                check=False,
            )
            return proc.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    return False


def needs_apt_sync() -> bool:
    if not APT_STAMP_PATH.is_file():
        return False
    if not LOCAL_STAMP_PATH.is_file():
        return True
    try:
        apt_ts = int(APT_STAMP_PATH.read_text(encoding="utf-8").strip())
        local_ts = int(LOCAL_STAMP_PATH.read_text(encoding="utf-8").strip())
        return apt_ts > local_ts
    except (OSError, ValueError):
        return False


def mark_synced() -> None:
    try:
        LOCAL_STAMP_PATH.parent.mkdir(parents=True, exist_ok=True)
        if APT_STAMP_PATH.is_file():
            LOCAL_STAMP_PATH.write_text(
                APT_STAMP_PATH.read_text(encoding="utf-8").strip(), encoding="utf-8"
            )
    except OSError:
        pass


def _run_index_async(
    db: CommandDB,
    include_sudo: bool,
    on_done: Callable[[int], None],
) -> None:
    def worker() -> None:
        count = scan_system_commands(
            db=db,
            include_sudo_paths=include_sudo,
            enrich_docs=True,
        )
        mark_synced()
        GLib.idle_add(on_done, count)

    threading.Thread(target=worker, daemon=True).start()


class PlaceholderDialog(Gtk.Dialog):
    """Prompts the user to fill <placeholder> tokens before copying/using a command."""

    def __init__(
        self,
        parent: Gtk.Window,
        template: str,
        warning_text: Optional[str] = None,
    ) -> None:
        super().__init__(title="Fill Command Arguments", transient_for=parent, flags=0)
        self.add_buttons(
            "Cancel", Gtk.ResponseType.CANCEL, "Use Command", Gtk.ResponseType.OK
        )
        self.set_default_size(480, 230)
        self.template = template
        self.entries: Dict[str, Gtk.Entry] = {}

        box = self.get_content_area()
        box.set_spacing(10)
        box.set_margin_top(14)
        box.set_margin_bottom(14)
        box.set_margin_start(14)
        box.set_margin_end(14)

        if warning_text:
            warn_lbl = Gtk.Label()
            warn_lbl.set_markup(
                f"<span foreground='#f87171'><b>Heads up:</b> {GLib.markup_escape_text(warning_text)}</span>"
            )
            warn_lbl.set_xalign(0)
            warn_lbl.set_line_wrap(True)
            box.add(warn_lbl)

        self.preview_label = Gtk.Label()
        self.preview_label.set_xalign(0)
        self.preview_label.set_line_wrap(True)
        box.add(self.preview_label)

        seen: List[str] = []
        for match in PLACEHOLDER_RE.finditer(template):
            key = match.group(1)
            if key not in seen:
                seen.append(key)

        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        for row_idx, key in enumerate(seen):
            lbl = Gtk.Label(label=f"{key.replace('_', ' ')}:")
            lbl.set_xalign(1)
            entry = Gtk.Entry()
            entry.set_placeholder_text(f"<{key}>")
            entry.set_hexpand(True)
            entry.set_activates_default(True)
            entry.connect("changed", lambda _e: self._update_preview())
            grid.attach(lbl, 0, row_idx, 1, 1)
            grid.attach(entry, 1, row_idx, 1, 1)
            self.entries[key] = entry

        box.add(grid)

        self.hint_label = Gtk.Label()
        self.hint_label.set_xalign(0)
        self.hint_label.set_line_wrap(True)
        self.hint_label.set_max_width_chars(50)
        self.hint_label.get_style_context().add_class("status-warn")
        box.add(self.hint_label)

        self._update_preview()
        self.set_default_response(Gtk.ResponseType.OK)
        self.show_all()

    def _update_preview(self) -> None:
        self.preview_label.set_markup(
            f"<tt>{GLib.markup_escape_text(self.build_command())}</tt>"
        )
        hints = [
            get_value_hint(self.template, key, entry.get_text())
            for key, entry in self.entries.items()
        ]
        self.hint_label.set_text("\n".join(h for h in hints if h))

    def build_command(self) -> str:
        result = self.template
        for key, entry in self.entries.items():
            val = entry.get_text().strip()
            if val:
                result = result.replace(f"<{key}>", val)
        return result


def command_text_for(item: Dict[str, Any], beginner_mode: bool) -> str:
    """Return the text a catalog entry copies.

    Beginner Mode offers a worked example where others get the bare name.
    """
    text = item.get("custom_template") or item.get("example_structure") or item["name"]
    if beginner_mode and text == item["name"]:
        return get_example_command(text) or text
    return text


def is_flagged_alias(item: Dict[str, Any]) -> bool:
    """True for a [caution] alias, whose text does not reveal what it runs."""
    return item.get("scope") == "alias" and bool(item.get("is_destructive"))


class ChosenCommand(NamedTuple):
    text: str
    is_original: bool  # False when a safe or print-only version was chosen
    is_risky: bool


def choose_command_text(
    parent: Gtk.Window,
    template: str,
    scope: str = "user",
    flagged: bool = False,
    force_preview: bool = False,
) -> Optional[ChosenCommand]:
    """Fill placeholders and, when warranted, show the safe preview.

    Returns None if the user cancels. Beginner Mode previews every [caution] or
    sudo command before it is copied; otherwise only `force_preview` does.
    """
    text = template
    if PLACEHOLDER_RE.search(text):
        impact = get_impact_and_safe_alternative(text, scope=scope, flagged=flagged)
        dlg = PlaceholderDialog(parent, text, warning_text=impact["impact"] if impact else None)
        response = dlg.run()
        text = dlg.build_command()
        dlg.destroy()
        if response != Gtk.ResponseType.OK:
            return None

    impact = get_impact_and_safe_alternative(text, scope=scope, flagged=flagged)
    is_risky = flagged or is_destructive_command(text) or (
        impact is not None and impact["level"] == "danger"
    )
    needs_preview = is_risky or scope == "sudo" or re.search(r"\bsudo\b", text) is not None
    if not force_preview and not (needs_preview and load_config()["beginner_mode"]):
        return ChosenCommand(text, True, is_risky)

    preview = SafePreviewDialog(parent, text, scope=scope, flagged=flagged)
    response = preview.run()
    chosen = preview.chosen_text(response)
    preview.destroy()
    if chosen is None:
        return None
    is_original = response == Gtk.ResponseType.OK
    return ChosenCommand(chosen, is_original, is_risky and is_original)


def _scrolled(child: Gtk.Widget) -> Gtk.ScrolledWindow:
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.add(child)
    return scroll


class PasswordPromptDialog(Gtk.Dialog):
    """Transient password prompt dialog; entry buffer is cleared on close."""

    def __init__(self, parent: Gtk.Window, message: str) -> None:
        super().__init__(title="Unlock sudo Mode", transient_for=parent, flags=0)
        self.add_buttons(
            "Cancel", Gtk.ResponseType.CANCEL, "Unlock (5 min)", Gtk.ResponseType.OK
        )
        self.set_default_size(380, 150)

        box = self.get_content_area()
        box.set_spacing(10)
        box.set_margin_top(14)
        box.set_margin_bottom(14)
        box.set_margin_start(14)
        box.set_margin_end(14)

        lbl = Gtk.Label(label=message)
        lbl.set_xalign(0)
        box.add(lbl)

        self.entry = Gtk.Entry()
        self.entry.set_visibility(False)
        self.entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.entry.set_activates_default(True)
        box.add(self.entry)

        self.set_default_response(Gtk.ResponseType.OK)
        self.show_all()

    def get_password_and_clear(self) -> Optional[str]:
        pw = self.entry.get_text()
        self.entry.set_text("")
        return pw if pw else None


class QuickPopupWindow(Gtk.Window):
    """Level 1: Fast pop-up for saved recipes, pinned commands, and frequent structures.

    Stays open between uses so multiple commands can be copied without reopening.
    """

    def __init__(
        self,
        db: CommandDB,
        app: "DeckForCmdApplication",
        keep_above: bool = False,
    ) -> None:
        super().__init__(application=app, title="deck-for-cmd")
        self.db = db
        self.app_ref = app
        self.config = load_config()
        self._keep_above = bool(keep_above or self.config.get("keep_above", False))

        self.set_default_size(
            int(self.config.get("popup_width", 620)),
            int(self.config.get("popup_height", 540)),
        )
        self.set_position(Gtk.WindowPosition.CENTER)
        self.get_style_context().add_class("deck-for-cmd-root")

        self.header = Gtk.HeaderBar()
        self.header.set_show_close_button(True)
        self.header.set_title("deck-for-cmd")
        self.set_titlebar(self.header)

        # Left HeaderBar: Pin Above + Theme toggle
        self.pin_above_btn = Gtk.ToggleButton(label="Pin Above")
        self.pin_above_btn.set_tooltip_text("Keep window pinned above other windows (double-click tray icon)")
        self.pin_above_btn.set_active(self._keep_above)
        self.pin_above_btn.connect("toggled", self._on_toggle_keep_above)
        self.header.pack_start(self.pin_above_btn)

        self.theme_btn = Gtk.Button()
        self.theme_btn.connect("clicked", self._on_toggle_theme)
        self.header.pack_start(self.theme_btn)

        # Right HeaderBar: Explorer (Search) + sudo
        self.explorer_btn = Gtk.Button()
        self.explorer_btn.get_style_context().add_class("accent-btn")
        self.explorer_btn.connect("clicked", self._on_open_explorer)
        self.header.pack_end(self.explorer_btn)

        self.sudo_btn = Gtk.Button()
        self.sudo_btn.connect("clicked", self._on_toggle_sudo)
        self.header.pack_end(self.sudo_btn)

        self.connect("key-press-event", self._on_key_press)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(14)
        root.set_margin_end(14)
        self.add(root)

        # Search input
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Filter saved commands & recipes… (Enter to use, stays open)")
        self.search_entry.connect("search-changed", lambda _: self.refresh())
        self.search_entry.connect("activate", self._on_search_activate)
        self.search_entry.connect("key-press-event", self._on_search_key_press)
        root.pack_start(self.search_entry, False, False, 0)

        # Scrollable list
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.connect("row-activated", self._on_row_activated)
        scrolled.add(self.listbox)
        root.pack_start(scrolled, True, True, 0)

        # Footer status + toggles
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.status_label = Gtk.Label(label="Click or press Enter to copy a command • Stays open between uses")
        self.status_label.set_xalign(0)
        self.status_label.set_hexpand(True)
        self.status_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.status_label.get_style_context().add_class("muted-label")
        footer.pack_start(self.status_label, True, True, 0)

        self.type_check = Gtk.CheckButton(label="Type to terminal")
        self.type_check.set_active(bool(self.config.get("type_to_terminal", False)))
        self.type_check.connect("toggled", self._on_toggle_type_mode)
        footer.pack_end(self.type_check, False, False, 0)

        self.pause_check = Gtk.CheckButton(label="Pause history")
        self.pause_check.set_active(self.db.is_history_paused())
        self.pause_check.connect("toggled", self._on_toggle_pause)
        footer.pack_end(self.pause_check, False, False, 0)

        root.pack_start(footer, False, False, 0)

        self._apply_keep_above_state()
        self._update_theme_button()
        self.refresh()
        GLib.timeout_add_seconds(5, self._tick_sudo_badge)

    def set_keep_above_mode(self, enabled: bool) -> None:
        self.pin_above_btn.set_active(enabled)

    def _apply_keep_above_state(self) -> None:
        self.set_keep_above(self._keep_above)
        if self._keep_above:
            self.header.set_subtitle("Pinned above other windows • Saved Deck")
            self.pin_above_btn.set_label("Pinned Above")
        else:
            self.header.set_subtitle("Saved Commands & Recipes")
            self.pin_above_btn.set_label("Pin Above")

    def _on_toggle_keep_above(self, btn: Gtk.ToggleButton) -> None:
        self._keep_above = btn.get_active()
        self._apply_keep_above_state()
        self.app_ref.save_keep_above(self._keep_above)

    def _update_theme_button(self) -> None:
        dark = bool(self.config.get("dark_mode", True))
        self.theme_btn.set_label("☀ Light" if dark else "☾ Dark")

    def _on_toggle_theme(self, _btn: Gtk.Button) -> None:
        dark = not bool(self.config.get("dark_mode", True))
        self.config["dark_mode"] = dark
        save_config(self.config)
        apply_theme(dark)
        self._update_theme_button()

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _first_selectable_row(self) -> Optional[Gtk.ListBoxRow]:
        for row in self.listbox.get_children():
            if getattr(row, "item_data", None) is not None:
                return row
        return None

    def _on_search_activate(self, _entry: Gtk.SearchEntry) -> None:
        first = self._first_selectable_row()
        if first:
            self.listbox.select_row(first)
            self._on_row_activated(self.listbox, first)

    def _on_search_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Down:
            first = self._first_selectable_row()
            if first:
                self.listbox.select_row(first)
                first.grab_focus()
                return True
        return False

    def _tick_sudo_badge(self) -> bool:
        if not self.get_visible():
            return False
        self._update_sudo_button()
        return True

    def _update_sudo_button(self) -> None:
        ctx = self.sudo_btn.get_style_context()
        if is_sudo_active(self.db):
            rem = remaining_sudo_seconds(self.db)
            mins, secs = divmod(rem, 60)
            self.sudo_btn.set_label(f"Lock sudo ({mins}:{secs:02d})")
            ctx.add_class("warning-btn")
        else:
            self.sudo_btn.set_label("Unlock sudo")
            ctx.remove_class("warning-btn")

    def _prompt_password(self, message: str) -> Optional[str]:
        dlg = PasswordPromptDialog(self, message)
        resp = dlg.run()
        pw = dlg.get_password_and_clear() if resp == Gtk.ResponseType.OK else None
        dlg.destroy()
        return pw

    def _on_toggle_sudo(self, _btn: Gtk.Button) -> None:
        if is_sudo_active(self.db):
            lock_sudo_mode(self.db)
            self.status_label.set_text("sudo mode locked.")
        else:
            ok = unlock_sudo_mode(self.db, password_prompt_fn=self._prompt_password)
            self.status_label.set_text(
                "sudo mode unlocked for 5 minutes." if ok else "sudo unlock cancelled or failed."
            )
        self.refresh()

    def _on_toggle_pause(self, btn: Gtk.CheckButton) -> None:
        paused = btn.get_active()
        self.db.set_history_paused(paused)
        self.status_label.set_text(
            "History recording paused." if paused else "History recording active."
        )

    def _on_toggle_type_mode(self, btn: Gtk.CheckButton) -> None:
        enabled = btn.get_active()
        self.config["type_to_terminal"] = enabled
        save_config(self.config)
        self.status_label.set_text(
            "Auto-type to active terminal enabled." if enabled else "Clipboard-only mode active."
        )

    def _on_open_explorer(self, _btn: Gtk.Button) -> None:
        self.app_ref.open_window("explorer", keep_above=self._keep_above)
        self.close()

    def _add_section_header(self, title: str) -> None:
        row = Gtk.ListBoxRow()
        row.set_selectable(False)
        row.set_activatable(False)
        lbl = Gtk.Label()
        lbl.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
        lbl.set_xalign(0)
        lbl.set_margin_top(6)
        lbl.set_margin_bottom(2)
        lbl.get_style_context().add_class("section-header")
        row.add(lbl)
        self.listbox.add(row)

    def _add_item_row(self, item: Dict[str, Any], kind: str) -> None:
        row = Gtk.ListBoxRow()
        row.item_data = item  # type: ignore[attr-defined]
        row.item_kind = kind  # type: ignore[attr-defined]

        outer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        outer.set_margin_top(4)
        outer.set_margin_bottom(4)
        outer.set_margin_start(6)
        outer.set_margin_end(6)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        box.set_hexpand(True)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        if kind == "command":
            title_text = item["name"]
            cmd_text = command_text_for(item, self.config["beginner_mode"])
        else:
            title_text = item["title"]
            cmd_text = item["template"]

        title_lbl = Gtk.Label()
        title_lbl.set_markup(f"<b>{GLib.markup_escape_text(title_text)}</b>")
        title_lbl.set_xalign(0)
        top.pack_start(title_lbl, False, False, 0)

        scope = item.get("scope", "user")
        if scope == "sudo":
            badge = Gtk.Label()
            badge.set_markup("<span foreground='#fbbf24'><b>[sudo]</b></span>")
            top.pack_start(badge, False, False, 0)

        if item.get("is_destructive") or is_destructive_command(cmd_text):
            warn = Gtk.Label()
            warn.set_markup("<span foreground='#f87171'><b>[caution]</b></span>")
            top.pack_start(warn, False, False, 0)

        box.pack_start(top, False, False, 0)

        sub = Gtk.Label(label=cmd_text)
        sub.set_xalign(0)
        sub.set_ellipsize(Pango.EllipsizeMode.END)
        sub.get_style_context().add_class("cmd-mono")
        box.pack_start(sub, False, False, 0)

        outer.pack_start(box, True, True, 0)

        use_btn = Gtk.Button(label="Use")
        use_btn.set_valign(Gtk.Align.CENTER)
        use_btn.connect("clicked", lambda _b, r=row: self._activate_row_item(r))
        outer.pack_end(use_btn, False, False, 0)

        explain_btn = Gtk.Button(label="Explain")
        explain_btn.set_tooltip_text("See what each part does, and safer versions, before copying")
        explain_btn.set_valign(Gtk.Align.CENTER)
        explain_btn.connect(
            "clicked", lambda _b, r=row: self._activate_row_item(r, force_preview=True)
        )
        outer.pack_end(explain_btn, False, False, 0)

        if kind == "command":
            pinned = bool(item.get("pinned"))
            pin_btn = Gtk.Button(label="Unpin" if pinned else "Pin")
            pin_btn.set_valign(Gtk.Align.CENTER)
            pin_btn.connect("clicked", self._on_pin_clicked, item["name"], not pinned)
            outer.pack_end(pin_btn, False, False, 0)

        row.add(outer)
        self.listbox.add(row)

    def _on_pin_clicked(self, _btn: Gtk.Button, name: str, pinned: bool) -> None:
        self.db.set_pinned(name, pinned)
        self.status_label.set_text(f"{'Pinned' if pinned else 'Unpinned'} {name}.")
        self.refresh()

    def on_beginner_mode_changed(self, enabled: bool) -> None:
        self.config["beginner_mode"] = enabled
        self.refresh()

    def refresh(self) -> None:
        self._update_sudo_button()
        self.explorer_btn.set_label(
            "Learn & Explore →" if self.config["beginner_mode"] else "Search & Explorer →"
        )
        for child in self.listbox.get_children():
            self.listbox.remove(child)

        sudo_active = is_sudo_active(self.db)
        query = self.search_entry.get_text().strip().lower()

        pinned = self.db.get_pinned_commands(include_sudo=sudo_active)
        top_used = self.db.get_most_used_structures(include_sudo=sudo_active, limit=8)
        recipes = self.db.get_recipes(include_sudo=sudo_active, limit=12)

        def matches(item: Dict[str, Any]) -> bool:
            if not query:
                return True
            hay = " ".join(
                str(item.get(k, ""))
                for k in ("name", "title", "template", "custom_template", "example_structure", "user_note")
            ).lower()
            return query in hay

        pinned = [p for p in pinned if matches(p)]
        top_used = [t for t in top_used if matches(t)]
        recipes = [r for r in recipes if matches(r)]

        if pinned:
            self._add_section_header("Pinned Commands")
            for item in pinned:
                self._add_item_row(item, "command")

        if recipes:
            self._add_section_header("Saved Recipes")
            for item in recipes:
                self._add_item_row(item, "recipe")

        if top_used:
            self._add_section_header("Frequently Used")
            for item in top_used:
                self._add_item_row(item, "command")

        # Plain-English goals ("why is my disk full") are found by searching.
        starters = search_starters(query)[:6] if query and self.config["beginner_mode"] else []
        if starters:
            self._add_section_header("I want to…")
            for goal in starters:
                self._add_item_row({"title": goal["goal"], "template": goal["template"]}, "starter")

        if not (pinned or recipes or top_used or starters):
            self._add_section_header("No matches yet — click Search & Explorer to browse & pin commands")

        self.listbox.show_all()

    def _on_row_activated(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        self._activate_row_item(row)

    def _activate_row_item(self, row: Gtk.ListBoxRow, force_preview: bool = False) -> None:
        item = getattr(row, "item_data", None)
        kind = getattr(row, "item_kind", None)
        if not item:
            return

        if kind == "command":
            template = command_text_for(item, self.config["beginner_mode"])
        else:
            template = item["template"]
        chosen = choose_command_text(
            self,
            template,
            scope=item.get("scope", "user"),
            flagged=is_flagged_alias(item),
            force_preview=force_preview,
        )
        if chosen is None:
            return
        text_to_use, is_risky = chosen.text, chosen.is_risky

        copy_to_clipboard(text_to_use)
        if chosen.is_original:
            if kind == "recipe":
                self.db.increment_recipe_usage(int(item["id"]))
            else:
                record_safe_usage(text_to_use, self.db)

        if self.type_check.get_active():
            self.hide()

            def _do_type() -> bool:
                typed = optional_type_into_active_terminal(text_to_use)
                self.present()
                self._apply_keep_above_state()
                if typed:
                    self.status_label.set_text(f"✓ Copied & typed: {text_to_use}")
                else:
                    self.status_label.set_text(
                        f"✓ Copied: {text_to_use} (install wtype/xdotool to auto-type)"
                    )
                return False

            GLib.timeout_add(160, _do_type)
            return

        # Stay open between uses so the user can copy multiple commands seamlessly
        prefix = "[!] " if is_risky else "✓ "
        self.status_label.set_text(f"{prefix}Copied to clipboard: {text_to_use}")


class FullExplorerWindow(Gtk.Window):
    """Level 2 (Search & Recipes) + Level 3 (All Commands Directory) window."""

    def __init__(
        self,
        db: CommandDB,
        app: "DeckForCmdApplication",
        initial_page: str = "catalog",
        keep_above: bool = False,
    ) -> None:
        super().__init__(application=app, title="deck-for-cmd — Explorer")
        self.db = db
        self.app_ref = app
        self.config = load_config()
        self._keep_above = bool(keep_above or self.config.get("keep_above", False))
        self.selected_command: Optional[Dict[str, Any]] = None
        self.selected_recipe: Optional[Dict[str, Any]] = None
        self.selected_starter: Optional[Dict[str, str]] = None
        self._all_commands_cache: List[Dict[str, Any]] = []
        self._updating_ui = False
        self._updating_nav = False

        self.set_default_size(1040, 680)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.get_style_context().add_class("deck-for-cmd-root")

        # Modern HeaderBar with 3-level navigation
        self.header = Gtk.HeaderBar()
        self.header.set_show_close_button(True)
        self.header.set_title("deck-for-cmd Explorer")
        self.set_titlebar(self.header)

        quick_btn = Gtk.Button(label="← Quick Deck")
        quick_btn.connect("clicked", self._on_open_quick_deck)
        self.header.pack_start(quick_btn)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.set_transition_duration(180)

        self.nav_learn_btn = Gtk.ToggleButton(label="Learn")
        self.nav_catalog_btn = Gtk.ToggleButton(label="Search")
        self.nav_recipes_btn = Gtk.ToggleButton(label="Recipes")
        self.nav_all_btn = Gtk.ToggleButton(label="All Commands")

        self.nav_learn_btn.connect("clicked", lambda _: self._switch_page("learn"))
        self.nav_catalog_btn.connect("clicked", lambda _: self._switch_page("catalog"))
        self.nav_recipes_btn.connect("clicked", lambda _: self._switch_page("recipes"))
        self.nav_all_btn.connect("clicked", lambda _: self._switch_page("all"))

        nav_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        nav_box.pack_start(self.nav_learn_btn, False, False, 0)
        nav_box.pack_start(self.nav_catalog_btn, False, False, 0)
        nav_box.pack_start(self.nav_recipes_btn, False, False, 0)
        nav_box.pack_start(self.nav_all_btn, False, False, 0)
        self.header.set_custom_title(nav_box)

        self.pin_above_btn = Gtk.ToggleButton(label="Pin Above")
        self.pin_above_btn.set_active(self._keep_above)
        self.pin_above_btn.connect("toggled", self._on_toggle_keep_above)
        self.header.pack_start(self.pin_above_btn)

        self.theme_btn = Gtk.Button()
        self.theme_btn.connect("clicked", self._on_toggle_theme)
        self.header.pack_end(self.theme_btn)

        self.reindex_btn = Gtk.Button(label="Re-index")
        self.reindex_btn.connect("clicked", self._on_reindex)
        self.header.pack_end(self.reindex_btn)

        self.sudo_btn = Gtk.Button()
        self.sudo_btn.connect("clicked", self._on_toggle_sudo)
        self.header.pack_end(self.sudo_btn)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        outer.set_margin_top(12)
        outer.set_margin_bottom(12)
        outer.set_margin_start(14)
        outer.set_margin_end(14)
        self.add(outer)

        # Beginner landing page: goals, explanations, glossary
        self.stack.add_named(self._build_learn_page(), "learn")
        # Level 2A: Search & Details
        self.stack.add_named(self._build_catalog_page(), "catalog")
        # Level 2B: Recipes Manager
        self.stack.add_named(self._build_recipes_page(), "recipes")
        # Level 3: Full All-Commands Directory
        self.stack.add_named(self._build_all_commands_page(), "all")

        outer.pack_start(self.stack, True, True, 0)

        # Shared Footer
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.status_label = Gtk.Label(label="Ready — stays open between command uses")
        self.status_label.set_xalign(0)
        self.status_label.set_hexpand(True)
        self.status_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.status_label.get_style_context().add_class("muted-label")
        footer.pack_start(self.status_label, True, True, 0)

        self.type_check = Gtk.CheckButton(label="Type to terminal")
        self.type_check.set_active(bool(self.config.get("type_to_terminal", False)))
        self.type_check.connect("toggled", self._on_toggle_type_mode)
        footer.pack_end(self.type_check, False, False, 0)

        self.pause_check = Gtk.CheckButton(label="Pause history")
        self.pause_check.set_active(self.db.is_history_paused())
        self.pause_check.connect("toggled", self._on_toggle_pause)
        footer.pack_end(self.pause_check, False, False, 0)

        self.beginner_check = Gtk.CheckButton(label="Beginner Mode")
        self.beginner_check.set_tooltip_text(
            "Show only everyday commands, in plain English, and preview risky ones before copying"
        )
        self.beginner_check.set_active(self.config["beginner_mode"])
        self.beginner_check.connect(
            "toggled", lambda btn: self.app_ref.set_beginner_mode(btn.get_active())
        )
        footer.pack_end(self.beginner_check, False, False, 0)

        outer.pack_start(footer, False, False, 0)

        self._apply_keep_above_state()
        self._update_theme_button()
        self.reload_starters()
        self.reload_commands()
        self.reload_recipes()
        self.reload_all_commands()
        self._switch_page(initial_page)
        GLib.timeout_add_seconds(5, self._tick_sudo_badge)

    def switch_page(self, page_name: str) -> None:
        self._switch_page(page_name)

    def _switch_page(self, page_name: str) -> None:
        # set_active() below emits "clicked", which would call back into here.
        if self._updating_nav:
            return
        self._updating_nav = True
        try:
            self.stack.set_visible_child_name(page_name)
            self.nav_learn_btn.set_active(page_name == "learn")
            self.nav_catalog_btn.set_active(page_name == "catalog")
            self.nav_recipes_btn.set_active(page_name == "recipes")
            self.nav_all_btn.set_active(page_name == "all")
        finally:
            self._updating_nav = False

    def set_keep_above_mode(self, enabled: bool) -> None:
        self.pin_above_btn.set_active(enabled)

    def _apply_keep_above_state(self) -> None:
        self.set_keep_above(self._keep_above)
        self.pin_above_btn.set_label("Pinned Above" if self._keep_above else "Pin Above")

    def _on_toggle_keep_above(self, btn: Gtk.ToggleButton) -> None:
        self._keep_above = btn.get_active()
        self._apply_keep_above_state()
        self.app_ref.save_keep_above(self._keep_above)

    def _update_theme_button(self) -> None:
        dark = bool(self.config.get("dark_mode", True))
        self.theme_btn.set_label("☀ Light" if dark else "☾ Dark")

    def _on_toggle_theme(self, _btn: Gtk.Button) -> None:
        dark = not bool(self.config.get("dark_mode", True))
        self.config["dark_mode"] = dark
        save_config(self.config)
        apply_theme(dark)
        self._update_theme_button()

    def on_beginner_mode_changed(self, enabled: bool) -> None:
        self.config["beginner_mode"] = enabled
        self.beginner_check.set_active(enabled)
        self.reload_commands()
        self.reload_all_commands()

    # ---- Learn (beginner landing page) ----

    def _build_learn_page(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(400)

        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        heading = Gtk.Label()
        heading.set_markup("<big><b>I want to…</b></big>")
        heading.set_xalign(0)
        left_box.pack_start(heading, False, False, 0)

        self.starter_search_entry = Gtk.SearchEntry()
        self.starter_search_entry.set_placeholder_text("Try: disk full, find a file, permission…")
        self.starter_search_entry.connect("search-changed", lambda _: self.reload_starters())
        left_box.pack_start(self.starter_search_entry, False, False, 0)

        self.starter_listbox = Gtk.ListBox()
        self.starter_listbox.connect("row-selected", self._on_starter_selected)
        left_box.pack_start(_scrolled(self.starter_listbox), True, True, 0)
        paned.pack1(left_box, resize=True, shrink=False)

        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right_box.get_style_context().add_class("card-box")

        self.starter_title = Gtk.Label()
        self.starter_title.set_xalign(0)
        self.starter_title.set_line_wrap(True)
        self.starter_title.set_max_width_chars(40)
        right_box.pack_start(self.starter_title, False, False, 0)

        self.starter_command = Gtk.Label()
        self.starter_command.set_xalign(0)
        self.starter_command.set_line_wrap(True)
        self.starter_command.set_max_width_chars(40)
        self.starter_command.get_style_context().add_class("cmd-mono")
        right_box.pack_start(self.starter_command, False, False, 0)

        self.starter_note = Gtk.Label()
        self.starter_note.set_xalign(0)
        self.starter_note.set_line_wrap(True)
        self.starter_note.set_max_width_chars(40)
        self.starter_note.get_style_context().add_class("muted-label")
        right_box.pack_start(self.starter_note, False, False, 0)

        self.starter_breakdown = CommandBreakdown()
        right_box.pack_start(self.starter_breakdown, False, False, 0)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.starter_copy_btn = Gtk.Button(label="Copy / Use")
        self.starter_copy_btn.get_style_context().add_class("accent-btn")
        self.starter_copy_btn.connect("clicked", lambda _: self._use_starter())
        btn_row.pack_start(self.starter_copy_btn, False, False, 0)
        self.starter_preview_btn = Gtk.Button(label="Safe Preview…")
        self.starter_preview_btn.connect("clicked", lambda _: self._use_starter(force_preview=True))
        btn_row.pack_start(self.starter_preview_btn, False, False, 0)
        right_box.pack_start(btn_row, False, False, 0)

        right_box.pack_start(Gtk.Separator(), False, False, 4)
        right_box.pack_start(build_glossary(), False, False, 0)

        right_scroll = _scrolled(right_box)
        right_scroll.set_margin_start(12)
        paned.pack2(right_scroll, resize=True, shrink=False)
        return paned

    def reload_starters(self) -> None:
        for child in self.starter_listbox.get_children():
            self.starter_listbox.remove(child)

        subtitles = {pack["category"]: pack["subtitle"] for pack in STARTER_PACKS}
        first: Optional[Gtk.ListBoxRow] = None
        category = None
        for item in search_starters(self.starter_search_entry.get_text()):
            if item["category"] != category:
                category = item["category"]
                header = Gtk.ListBoxRow()
                header.set_selectable(False)
                header.set_activatable(False)
                header_lbl = Gtk.Label(label=category)
                header_lbl.set_tooltip_text(subtitles[category])
                header_lbl.set_xalign(0)
                header_lbl.set_margin_top(6)
                header_lbl.get_style_context().add_class("section-header")
                header.add(header_lbl)
                self.starter_listbox.add(header)

            row = Gtk.ListBoxRow()
            row.starter_data = item  # type: ignore[attr-defined]
            lbl = Gtk.Label(label=item["goal"])
            lbl.set_xalign(0)
            lbl.set_line_wrap(True)
            lbl.set_max_width_chars(36)
            for side in ("top", "bottom", "start", "end"):
                getattr(lbl, f"set_margin_{side}")(4)
            row.add(lbl)
            self.starter_listbox.add(row)
            first = first or row

        self.starter_listbox.show_all()
        if first:
            self.starter_listbox.select_row(first)
        else:
            self.selected_starter = None
            self.starter_title.set_text("No goals match. Try a simpler word, or the Search tab.")
            self.starter_command.set_text("")
            self.starter_note.set_text("")
            self.starter_breakdown.set_command("")
        self.starter_copy_btn.set_sensitive(first is not None)
        self.starter_preview_btn.set_sensitive(first is not None)

    def _on_starter_selected(self, _listbox: Gtk.ListBox, row: Optional[Gtk.ListBoxRow]) -> None:
        item = getattr(row, "starter_data", None)
        if not item:
            return
        self.selected_starter = item
        self.starter_title.set_markup(f"<big><b>{GLib.markup_escape_text(item['goal'])}</b></big>")
        self.starter_command.set_text(item["template"])
        self.starter_note.set_text(item["note"])
        self.starter_breakdown.set_command(item["template"])

    def _use_starter(self, force_preview: bool = False) -> None:
        if self.selected_starter:
            self._use_text(self.selected_starter["template"], force_preview=force_preview)

    def _build_catalog_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Search commands, packages, tldr summaries, or notes…")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", lambda _: self.reload_commands())
        toolbar.pack_start(self.search_entry, True, True, 0)

        self.scope_combo = Gtk.ComboBoxText()
        for scope_id, label in [
            ("all", "All Scopes"),
            ("user", "User ($PATH)"),
            ("sudo", "sudo (/sbin)"),
            ("builtin", "Built-ins"),
            ("alias", "Aliases"),
        ]:
            self.scope_combo.append(scope_id, label)
        self.scope_combo.set_active(0)
        self.scope_combo.connect("changed", lambda _: self.reload_commands())
        toolbar.pack_start(self.scope_combo, False, False, 0)

        self.view_all_level_btn = Gtk.Button(label="Browse All Commands →")
        self.view_all_level_btn.get_style_context().add_class("accent-btn")
        self.view_all_level_btn.connect("clicked", lambda _: self._switch_page("all"))
        toolbar.pack_start(self.view_all_level_btn, False, False, 0)

        page.pack_start(toolbar, False, False, 0)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(340)

        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.cmd_listbox = Gtk.ListBox()
        self.cmd_listbox.connect("row-selected", self._on_command_selected)
        left_box.pack_start(_scrolled(self.cmd_listbox), True, True, 0)

        self.show_hidden_btn = Gtk.Button()
        self.show_hidden_btn.set_no_show_all(True)
        self.show_hidden_btn.set_tooltip_text("Turns off Beginner Mode")
        self.show_hidden_btn.connect("clicked", lambda _: self.app_ref.set_beginner_mode(False))
        left_box.pack_start(self.show_hidden_btn, False, False, 0)
        paned.pack1(left_box, resize=True, shrink=False)

        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right_box.get_style_context().add_class("card-box")

        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.detail_title = Gtk.Label()
        self.detail_title.set_xalign(0)
        self.detail_title.set_hexpand(True)
        header_row.pack_start(self.detail_title, True, True, 0)

        self.pin_toggle = Gtk.ToggleButton(label="Pin to Quick Deck")
        self.pin_toggle.connect("toggled", self._on_pin_toggled)
        header_row.pack_start(self.pin_toggle, False, False, 0)

        preview_btn = Gtk.Button(label="Safe Preview…")
        preview_btn.connect("clicked", self._on_preview_selected)
        header_row.pack_start(preview_btn, False, False, 0)

        copy_btn = Gtk.Button(label="Copy / Use")
        copy_btn.get_style_context().add_class("accent-btn")
        copy_btn.connect("clicked", self._on_copy_selected)
        header_row.pack_start(copy_btn, False, False, 0)
        right_box.pack_start(header_row, False, False, 0)

        self.meta_label = Gtk.Label(label="Select a command from the list.")
        self.meta_label.set_xalign(0)
        self.meta_label.set_line_wrap(True)
        self.meta_label.get_style_context().add_class("muted-label")
        right_box.pack_start(self.meta_label, False, False, 0)

        self.example_label = Gtk.Label()
        self.example_label.set_xalign(0)
        self.example_label.set_line_wrap(True)
        self.example_label.set_max_width_chars(40)
        right_box.pack_start(self.example_label, False, False, 0)

        self.cmd_breakdown = CommandBreakdown()
        right_box.pack_start(self.cmd_breakdown, False, False, 0)

        doc_scroll = Gtk.ScrolledWindow()
        doc_scroll.set_min_content_height(150)
        self.doc_view = Gtk.TextView()
        self.doc_view.set_editable(False)
        self.doc_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.doc_view.set_left_margin(10)
        self.doc_view.set_right_margin(10)
        self.doc_view.set_top_margin(8)
        self.doc_view.set_bottom_margin(8)
        doc_scroll.add(self.doc_view)
        right_box.pack_start(doc_scroll, True, True, 0)

        tmpl_lbl = Gtk.Label(label="Custom Template (use <placeholder> tokens):")
        tmpl_lbl.set_xalign(0)
        right_box.pack_start(tmpl_lbl, False, False, 0)

        self.template_entry = Gtk.Entry()
        self.template_entry.connect("changed", lambda _: self._update_command_breakdown())
        right_box.pack_start(self.template_entry, False, False, 0)

        note_lbl = Gtk.Label(label="Personal Note:")
        note_lbl.set_xalign(0)
        right_box.pack_start(note_lbl, False, False, 0)

        self.note_entry = Gtk.Entry()
        right_box.pack_start(self.note_entry, False, False, 0)

        save_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        save_btn = Gtk.Button(label="Save Note & Template")
        save_btn.connect("clicked", self._on_save_metadata)
        save_row.pack_start(save_btn, False, False, 0)
        right_box.pack_start(save_row, False, False, 0)

        right_scroll = _scrolled(right_box)
        right_scroll.set_margin_start(12)
        paned.pack2(right_scroll, resize=True, shrink=False)
        page.pack_start(paned, True, True, 0)
        return page

    def _build_recipes_page(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(340)

        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.recipe_search_entry = Gtk.SearchEntry()
        self.recipe_search_entry.set_placeholder_text("Filter saved recipes…")
        self.recipe_search_entry.connect("search-changed", lambda _: self.reload_recipes())
        left_box.pack_start(self.recipe_search_entry, False, False, 0)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.recipe_listbox = Gtk.ListBox()
        self.recipe_listbox.connect("row-selected", self._on_recipe_selected)
        scroll.add(self.recipe_listbox)
        left_box.pack_start(scroll, True, True, 0)
        paned.pack1(left_box, resize=True, shrink=False)

        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right_box.get_style_context().add_class("card-box")

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = Gtk.Label()
        lbl.set_markup("<big><b>Recipe Editor</b></big>")
        lbl.set_xalign(0)
        lbl.set_hexpand(True)
        top_row.pack_start(lbl, True, True, 0)

        new_btn = Gtk.Button(label="New Recipe")
        new_btn.connect("clicked", self._on_new_recipe)
        top_row.pack_start(new_btn, False, False, 0)

        preview_btn = Gtk.Button(label="Safe Preview…")
        preview_btn.connect("clicked", lambda _: self._use_recipe(force_preview=True))
        top_row.pack_start(preview_btn, False, False, 0)

        use_btn = Gtk.Button(label="Copy / Use Recipe")
        use_btn.get_style_context().add_class("accent-btn")
        use_btn.connect("clicked", lambda _: self._use_recipe())
        top_row.pack_start(use_btn, False, False, 0)
        right_box.pack_start(top_row, False, False, 0)

        title_lbl = Gtk.Label(label="Title:")
        title_lbl.set_xalign(0)
        right_box.pack_start(title_lbl, False, False, 0)
        self.recipe_title_entry = Gtk.Entry()
        self.recipe_title_entry.set_placeholder_text("e.g., Inspect systemd service logs")
        right_box.pack_start(self.recipe_title_entry, False, False, 0)

        tmpl_lbl = Gtk.Label(label="Command Template (use <placeholder> tokens):")
        tmpl_lbl.set_xalign(0)
        right_box.pack_start(tmpl_lbl, False, False, 0)
        self.recipe_template_entry = Gtk.Entry()
        self.recipe_template_entry.set_placeholder_text("e.g., journalctl -u <service_name> -n 50 --no-pager")
        self.recipe_template_entry.connect("changed", lambda _: self._update_recipe_breakdown())
        right_box.pack_start(self.recipe_template_entry, False, False, 0)

        self.recipe_breakdown = CommandBreakdown()
        right_box.pack_start(self.recipe_breakdown, False, False, 0)

        scope_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        scope_lbl = Gtk.Label(label="Scope:")
        scope_row.pack_start(scope_lbl, False, False, 0)
        self.recipe_scope_combo = Gtk.ComboBoxText()
        self.recipe_scope_combo.append("user", "user")
        self.recipe_scope_combo.append("sudo", "sudo")
        self.recipe_scope_combo.set_active(0)
        self.recipe_scope_combo.connect("changed", lambda _: self._update_recipe_breakdown())
        scope_row.pack_start(self.recipe_scope_combo, False, False, 0)
        right_box.pack_start(scope_row, False, False, 0)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        save_btn = Gtk.Button(label="Save Recipe")
        save_btn.get_style_context().add_class("accent-btn")
        save_btn.connect("clicked", self._on_save_recipe)
        btn_row.pack_start(save_btn, False, False, 0)

        self.delete_recipe_btn = Gtk.Button(label="Delete Recipe")
        self.delete_recipe_btn.get_style_context().add_class("danger-btn")
        self.delete_recipe_btn.connect("clicked", self._on_delete_recipe)
        btn_row.pack_start(self.delete_recipe_btn, False, False, 0)
        right_box.pack_start(btn_row, False, False, 0)

        right_scroll = _scrolled(right_box)
        right_scroll.set_margin_start(12)
        paned.pack2(right_scroll, resize=True, shrink=False)
        return paned

    def _build_all_commands_page(self) -> Gtk.Widget:
        """Level 3: Complete table of every discovered command on the system."""
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        back_btn = Gtk.Button(label="← Back to Search")
        back_btn.connect("clicked", lambda _: self._switch_page("catalog"))
        top_bar.pack_start(back_btn, False, False, 0)

        self.all_filter_entry = Gtk.SearchEntry()
        self.all_filter_entry.set_placeholder_text("Filter full directory by command, package, or description…")
        self.all_filter_entry.set_hexpand(True)
        self.all_filter_entry.connect("search-changed", lambda _: self._refilter_all_commands())
        top_bar.pack_start(self.all_filter_entry, True, True, 0)

        self.all_scope_combo = Gtk.ComboBoxText()
        for fid, label in [
            ("all", "All Scopes"),
            ("user", "User ($PATH)"),
            ("sudo", "sudo (/sbin)"),
            ("builtin", "Built-ins"),
            ("alias", "Aliases"),
            ("pinned", "Pinned Only"),
            ("destructive", "Caution Only"),
        ]:
            self.all_scope_combo.append(fid, label)
        self.all_scope_combo.set_active(0)
        self.all_scope_combo.connect("changed", lambda _: self._refilter_all_commands())
        top_bar.pack_start(self.all_scope_combo, False, False, 0)

        self.all_count_label = Gtk.Label(label="0 commands")
        self.all_count_label.get_style_context().add_class("muted-label")
        top_bar.pack_end(self.all_count_label, False, False, 0)
        page.pack_start(top_bar, False, False, 0)

        # Columns: name, scope, package, summary, pinned_str, uses, search_blob, beginner_friendly
        self.all_store = Gtk.ListStore(str, str, str, str, str, int, str, bool)
        self.all_filter_model = self.all_store.filter_new()
        self.all_filter_model.set_visible_func(self._all_row_visible)

        self.all_tree = Gtk.TreeView(model=self.all_filter_model)
        self.all_tree.set_headers_clickable(True)
        self.all_tree.connect("row-activated", self._on_all_row_activated)

        columns_spec = [
            ("Command", 0, 170, False),
            ("Scope", 1, 90, False),
            ("Package", 2, 160, False),
            ("Summary", 3, 420, True),
            ("Pinned", 4, 70, False),
            ("Uses", 5, 65, False),
        ]
        for title, col_idx, min_w, expand in columns_spec:
            renderer = Gtk.CellRendererText()
            if col_idx == 3:
                renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
            col = Gtk.TreeViewColumn(title, renderer, text=col_idx)
            col.set_sort_column_id(col_idx)
            col.set_resizable(True)
            col.set_min_width(min_w)
            col.set_expand(expand)
            self.all_tree.append_column(col)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.all_tree)
        page.pack_start(scroll, True, True, 0)

        action_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        inspect_btn = Gtk.Button(label="Inspect in Search View")
        inspect_btn.connect("clicked", lambda _: self._inspect_selected_from_all())
        action_bar.pack_start(inspect_btn, False, False, 0)

        pin_btn = Gtk.Button(label="Toggle Pin")
        pin_btn.connect("clicked", self._on_toggle_pin_from_all)
        action_bar.pack_start(pin_btn, False, False, 0)

        copy_btn = Gtk.Button(label="Copy Selected Command")
        copy_btn.get_style_context().add_class("accent-btn")
        copy_btn.connect("clicked", self._on_copy_from_all)
        action_bar.pack_end(copy_btn, False, False, 0)

        page.pack_start(action_bar, False, False, 0)
        return page

    def _all_row_visible(self, model: Gtk.TreeModel, tree_iter: Gtk.TreeIter, _data: Any) -> bool:
        scope_filter = self.all_scope_combo.get_active_id() or "all"
        query = self.all_filter_entry.get_text().strip().lower()

        if self.config["beginner_mode"] and not model[tree_iter][7]:
            return False

        scope = model[tree_iter][1]
        pinned_str = model[tree_iter][4]
        blob = model[tree_iter][6]

        if scope_filter == "pinned":
            if not pinned_str:
                return False
        elif scope_filter == "destructive":
            if "[!]" not in blob:
                return False
        elif scope_filter != "all" and scope != scope_filter:
            return False

        if query and query not in blob:
            return False
        return True

    def _refilter_all_commands(self) -> None:
        self.all_filter_model.refilter()
        shown = len(self.all_filter_model)
        total = len(self.all_store)
        suffix = " (Beginner Mode)" if self.config["beginner_mode"] else ""
        self.all_count_label.set_text(f"Showing {shown} of {total} commands{suffix}")

    def reload_all_commands(self) -> None:
        sudo_active = is_sudo_active(self.db)
        rows = self.db.search_commands(query="", include_sudo=sudo_active, limit=None)
        self._all_commands_cache = rows
        self.all_store.clear()

        for item in rows:
            summary_raw = item.get("man_summary") or item.get("tldr_summary") or ""
            first_line = summary_raw.splitlines()[0] if summary_raw else ""
            plain = get_plain_summary(item["name"]) if self.config["beginner_mode"] else None
            pkg = item.get("package_name") or ""
            pinned_str = "★" if item.get("pinned") else ""
            warn_tag = "[!]" if item.get("is_destructive") else ""
            blob = f"{item['name']} {item['scope']} {pkg} {summary_raw} {item.get('user_note', '')} {plain or ''} {warn_tag}".lower()
            self.all_store.append([
                item["name"],
                item["scope"],
                pkg,
                plain or first_line,
                pinned_str,
                int(item.get("use_count", 0)),
                blob,
                is_beginner_friendly_command(item),
            ])

        self.nav_all_btn.set_label(f"All Commands ({len(rows)})")
        self.view_all_level_btn.set_label(f"Browse All Commands ({len(rows)}) →")
        self._refilter_all_commands()

    def _get_selected_all_command_name(self) -> Optional[str]:
        sel = self.all_tree.get_selection()
        model, tree_iter = sel.get_selected()
        if tree_iter is None:
            return None
        return model[tree_iter][0]

    def _on_all_row_activated(self, _tree: Gtk.TreeView, _path: Gtk.TreePath, _col: Gtk.TreeViewColumn) -> None:
        self._inspect_selected_from_all()

    def _inspect_selected_from_all(self) -> None:
        cmd_name = self._get_selected_all_command_name()
        if not cmd_name:
            return
        self.scope_combo.set_active_id("all")
        self.search_entry.set_text(cmd_name)
        self._switch_page("catalog")

    def _on_toggle_pin_from_all(self, _btn: Gtk.Button) -> None:
        cmd_name = self._get_selected_all_command_name()
        if not cmd_name:
            self.status_label.set_text("Select a command in the list first, then pin it.")
            return
        cmd = self.db.get_command(cmd_name)
        new_pin = not bool(cmd and cmd.get("pinned"))
        self.db.set_pinned(cmd_name, new_pin)
        self.status_label.set_text(f"{'Pinned' if new_pin else 'Unpinned'} {cmd_name}.")
        self.reload_all_commands()
        self.reload_commands()
        self.app_ref.on_pins_changed()
        for row in self.all_filter_model:  # keep the row selected after the reload
            if row[0] == cmd_name:
                self.all_tree.get_selection().select_iter(row.iter)
                self.all_tree.scroll_to_cell(row.path, None, False, 0, 0)
                break

    def _on_copy_from_all(self, _btn: Gtk.Button) -> None:
        cmd_name = self._get_selected_all_command_name()
        if not cmd_name:
            return
        cmd = self.db.get_command(cmd_name) or {"name": cmd_name, "scope": "user", "is_destructive": 0}
        self._use_command_item(cmd)

    def _tick_sudo_badge(self) -> bool:
        if not self.get_visible():
            return False
        self._update_sudo_button()
        return True

    def _update_sudo_button(self) -> None:
        ctx = self.sudo_btn.get_style_context()
        if is_sudo_active(self.db):
            rem = remaining_sudo_seconds(self.db)
            mins, secs = divmod(rem, 60)
            self.sudo_btn.set_label(f"Lock sudo ({mins}:{secs:02d})")
            ctx.add_class("warning-btn")
        else:
            self.sudo_btn.set_label("Unlock sudo")
            ctx.remove_class("warning-btn")

    def _prompt_password(self, message: str) -> Optional[str]:
        dlg = PasswordPromptDialog(self, message)
        resp = dlg.run()
        pw = dlg.get_password_and_clear() if resp == Gtk.ResponseType.OK else None
        dlg.destroy()
        return pw

    def _on_open_quick_deck(self, _btn: Gtk.Button) -> None:
        self.app_ref.open_window("popup", keep_above=self._keep_above)
        self.close()

    def _on_toggle_pause(self, btn: Gtk.CheckButton) -> None:
        paused = btn.get_active()
        self.db.set_history_paused(paused)
        self.status_label.set_text(
            "History recording paused." if paused else "History recording active."
        )

    def _on_toggle_type_mode(self, btn: Gtk.CheckButton) -> None:
        enabled = btn.get_active()
        self.config["type_to_terminal"] = enabled
        save_config(self.config)
        self.status_label.set_text(
            "Auto-type to active terminal enabled." if enabled else "Clipboard-only mode active."
        )

    def _on_toggle_sudo(self, _btn: Gtk.Button) -> None:
        if is_sudo_active(self.db):
            lock_sudo_mode(self.db)
            self.status_label.set_text("sudo mode locked.")
        else:
            ok = unlock_sudo_mode(self.db, password_prompt_fn=self._prompt_password)
            self.status_label.set_text(
                "sudo mode unlocked for 5 minutes." if ok else "sudo unlock cancelled or failed."
            )
        self.reload_commands()
        self.reload_recipes()
        self.reload_all_commands()

    def _on_reindex(self, _btn: Gtk.Button) -> None:
        self.reindex_btn.set_sensitive(False)
        self.status_label.set_text("Indexing system commands…")

        def done(count: int) -> bool:
            self.reindex_btn.set_sensitive(True)
            self.status_label.set_text(f"Indexed {count} commands.")
            self.reload_commands()
            self.reload_all_commands()
            return False

        _run_index_async(self.db, include_sudo=is_sudo_active(self.db), on_done=done)

    def reload_commands(self) -> None:
        sudo_active = is_sudo_active(self.db)
        self._update_sudo_button()

        for child in self.cmd_listbox.get_children():
            self.cmd_listbox.remove(child)

        beginner = self.config["beginner_mode"]
        query = self.search_entry.get_text().strip()
        scope_filter = self.scope_combo.get_active_id()
        # Filter after an unlimited search: a limit could drop essentials.
        rows = self.db.search_commands(
            query=query,
            include_sudo=sudo_active,
            scope_filter=scope_filter,
            limit=None if beginner else 300,
        )
        hidden = 0
        if beginner:
            found = len(rows)
            rows = [r for r in rows if is_beginner_friendly_command(r)]
            hidden = found - len(rows)
            if query:
                # Also match the plain-English summaries, which the DB lacks.
                seen = {r["name"] for r in rows}
                rows += [
                    r
                    for r in self.db.search_commands(
                        include_sudo=sudo_active, scope_filter=scope_filter, limit=None
                    )
                    if r["name"] not in seen
                    and r["name"] in ESSENTIAL_COMMANDS
                    and query.lower() in (get_plain_summary(r["name"]) or "").lower()
                ]
        self.show_hidden_btn.set_label(f"Beginner Mode hides {hidden} more. Show all")
        self.show_hidden_btn.set_visible(hidden > 0)

        for item in rows:
            row = Gtk.ListBoxRow()
            row.cmd_data = item  # type: ignore[attr-defined]
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            box.set_margin_top(4)
            box.set_margin_bottom(4)
            box.set_margin_start(6)
            box.set_margin_end(6)

            pin_mark = "★ " if item.get("pinned") else ""
            lbl = Gtk.Label(label=f"{pin_mark}{item['name']}")
            lbl.set_xalign(0)
            lbl.set_hexpand(True)
            row.name_label = lbl  # type: ignore[attr-defined]
            essential = beginner and item["name"] in ESSENTIAL_COMMANDS
            if essential:
                text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                text_box.pack_start(lbl, False, False, 0)
                sub = Gtk.Label(label=get_plain_summary(item["name"]))
                sub.set_xalign(0)
                sub.set_ellipsize(Pango.EllipsizeMode.END)
                sub.get_style_context().add_class("muted-label")
                text_box.pack_start(sub, False, False, 0)
                box.pack_start(text_box, True, True, 0)
            else:
                box.pack_start(lbl, True, True, 0)

            tag = Gtk.Label(label="essential" if essential else item["scope"])
            tag.get_style_context().add_class("essential-tag" if essential else "muted-label")
            box.pack_end(tag, False, False, 0)

            row.add(box)
            self.cmd_listbox.add(row)

        self.cmd_listbox.show_all()
        first = self.cmd_listbox.get_row_at_index(0)
        if first:
            self.cmd_listbox.select_row(first)

    def _on_command_selected(self, _listbox: Gtk.ListBox, row: Optional[Gtk.ListBoxRow]) -> None:
        if row is None:
            return
        item = getattr(row, "cmd_data", None)
        if not item:
            return
        self.selected_command = item
        self._updating_ui = True
        try:
            badges = []
            if item.get("scope") == "sudo":
                badges.append("<span foreground='#fbbf24'> [sudo]</span>")
            if item.get("is_destructive"):
                badges.append("<span foreground='#f87171'> [caution]</span>")
            self.detail_title.set_markup(
                f"<big><b>{GLib.markup_escape_text(item['name'])}</b></big>{''.join(badges)}"
            )
            pkg = item.get("package_name") or "unknown"
            bpath = item.get("binary_path") or "shell"
            self.meta_label.set_text(
                f"Scope: {item['scope']}  •  Package: {pkg}  •  Path: {bpath}  •  Uses: {item.get('use_count', 0)}"
            )
            self._show_pin_state(bool(item.get("pinned")))
            self.template_entry.set_text(item.get("custom_template") or "")
            self.note_entry.set_text(item.get("user_note") or "")

            doc_parts = []
            plain = get_plain_summary(item["name"]) if self.config["beginner_mode"] else None
            if plain:
                doc_parts.append("=== In plain English ===\n" + plain)
            if item.get("tldr_summary"):
                doc_parts.append("=== tldr Examples ===\n" + item["tldr_summary"])
            if item.get("man_summary") and not plain:
                doc_parts.append("=== Summary ===\n" + item["man_summary"])
            if item.get("example_structure"):
                doc_parts.append("=== Learned Structure ===\n" + item["example_structure"])
            if not doc_parts:
                doc_parts.append("No tldr or whatis summary cached yet. Click Re-index or install tealdeer.")
            self.doc_view.get_buffer().set_text("\n\n".join(doc_parts))
        finally:
            self._updating_ui = False
        self._update_command_breakdown()

    def _show_pin_state(self, pinned: bool) -> None:
        self.pin_toggle.set_active(pinned)
        self.pin_toggle.set_label("★ Pinned" if pinned else "Pin to Quick Deck")

    def _on_pin_toggled(self, btn: Gtk.ToggleButton) -> None:
        if self._updating_ui or not self.selected_command:
            return
        name = self.selected_command["name"]
        pinned = btn.get_active()
        self.db.set_pinned(name, pinned)
        self._show_pin_state(pinned)
        self.selected_command["pinned"] = 1 if pinned else 0
        row = self.cmd_listbox.get_selected_row()
        if row is not None and hasattr(row, "name_label"):
            pin_mark = "★ " if pinned else ""
            row.name_label.set_text(f"{pin_mark}{name}")  # type: ignore[attr-defined]
        self.status_label.set_text(
            f"Pinned {name}. It is now in your Quick Deck." if pinned else f"Unpinned {name}."
        )
        self.reload_all_commands()
        self.app_ref.on_pins_changed()

    def _on_save_metadata(self, _btn: Gtk.Button) -> None:
        if not self.selected_command:
            return
        name = self.selected_command["name"]
        note = self.note_entry.get_text()
        tmpl = self.template_entry.get_text()
        self.db.update_user_metadata(name, user_note=note, custom_template=tmpl)
        self.selected_command["user_note"] = note
        self.selected_command["custom_template"] = tmpl.strip() or None
        self.status_label.set_text(f"Saved note & template for {name}.")

    def _dispatch_command_text(self, text_to_use: str, is_risky: bool) -> None:
        copy_to_clipboard(text_to_use)
        if self.type_check.get_active():
            self.hide()

            def _do_type() -> bool:
                typed = optional_type_into_active_terminal(text_to_use)
                self.present()
                self._apply_keep_above_state()
                if typed:
                    self.status_label.set_text(f"✓ Copied & typed: {text_to_use}")
                else:
                    self.status_label.set_text(
                        f"✓ Copied: {text_to_use} (install wtype/xdotool to auto-type)"
                    )
                return False

            GLib.timeout_add(160, _do_type)
            return

        prefix = "[!] " if is_risky else "✓ "
        self.status_label.set_text(f"{prefix}Copied to clipboard: {text_to_use}")

    def _use_text(
        self,
        template: str,
        scope: str = "user",
        flagged: bool = False,
        force_preview: bool = False,
    ) -> None:
        chosen = choose_command_text(
            self, template, scope=scope, flagged=flagged, force_preview=force_preview
        )
        if chosen is None:
            return
        if chosen.is_original:
            record_safe_usage(chosen.text, self.db)
        self._dispatch_command_text(chosen.text, chosen.is_risky)

    def _use_command_item(self, item: Dict[str, Any], force_preview: bool = False) -> None:
        self._use_text(
            command_text_for(item, self.config["beginner_mode"]),
            scope=item.get("scope", "user"),
            flagged=is_flagged_alias(item),
            force_preview=force_preview,
        )

    def _on_copy_selected(self, _btn: Gtk.Button) -> None:
        if self.selected_command:
            self._use_command_item(self.selected_command)

    def _on_preview_selected(self, _btn: Gtk.Button) -> None:
        if self.selected_command:
            self._use_command_item(self.selected_command, force_preview=True)

    def _update_command_breakdown(self) -> None:
        """Explain the selected command, following edits to its template."""
        item = self.selected_command
        if self._updating_ui or not item:
            return
        copied = self.template_entry.get_text().strip() or command_text_for(
            {**item, "custom_template": None}, self.config["beginner_mode"]
        )
        # A bare name teaches nothing, so explain a typical use instead.
        text = copied
        if copied == item["name"]:
            text = get_example_command(item["name"]) or copied
        heading = "Example" if text != copied else "Command"
        self.example_label.set_markup(f"{heading}: <tt>{GLib.markup_escape_text(text)}</tt>")
        self.cmd_breakdown.set_command(
            text, scope=item.get("scope", "user"), flagged=is_flagged_alias(item)
        )

    # ---- Recipes Management ----

    def reload_recipes(self) -> None:
        sudo_active = is_sudo_active(self.db)
        for child in self.recipe_listbox.get_children():
            self.recipe_listbox.remove(child)

        query = self.recipe_search_entry.get_text().strip().lower()
        recipes = self.db.get_recipes(include_sudo=sudo_active, limit=200)
        for r in recipes:
            if query and query not in f"{r['title']} {r['template']}".lower():
                continue
            row = Gtk.ListBoxRow()
            row.recipe_data = r  # type: ignore[attr-defined]
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            box.set_margin_top(4)
            box.set_margin_bottom(4)
            box.set_margin_start(6)
            box.set_margin_end(6)

            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            title_lbl = Gtk.Label()
            title_lbl.set_markup(f"<b>{GLib.markup_escape_text(r['title'])}</b>")
            title_lbl.set_xalign(0)
            title_lbl.set_hexpand(True)
            top.pack_start(title_lbl, True, True, 0)

            if r["scope"] == "sudo":
                badge = Gtk.Label()
                badge.set_markup("<span foreground='#fbbf24'><b>[sudo]</b></span>")
                top.pack_end(badge, False, False, 0)

            box.pack_start(top, False, False, 0)
            sub = Gtk.Label(label=r["template"])
            sub.set_xalign(0)
            sub.set_ellipsize(Pango.EllipsizeMode.END)
            sub.get_style_context().add_class("cmd-mono")
            box.pack_start(sub, False, False, 0)
            row.add(box)
            self.recipe_listbox.add(row)

        self.recipe_listbox.show_all()
        first = self.recipe_listbox.get_row_at_index(0)
        if first:
            self.recipe_listbox.select_row(first)
        else:
            self._on_new_recipe(None)

    def _on_recipe_selected(self, _listbox: Gtk.ListBox, row: Optional[Gtk.ListBoxRow]) -> None:
        if row is None:
            return
        r = getattr(row, "recipe_data", None)
        if not r:
            return
        self.selected_recipe = r
        self.recipe_title_entry.set_text(r["title"])
        self.recipe_template_entry.set_text(r["template"])
        self.recipe_scope_combo.set_active_id(r["scope"])
        self.delete_recipe_btn.set_sensitive(True)

    def _on_new_recipe(self, _btn: Optional[Gtk.Button]) -> None:
        self.selected_recipe = None
        self.recipe_listbox.unselect_all()
        self.recipe_title_entry.set_text("")
        self.recipe_template_entry.set_text("")
        self.recipe_scope_combo.set_active_id("user")
        self.delete_recipe_btn.set_sensitive(False)
        self.recipe_title_entry.grab_focus()

    def _on_save_recipe(self, _btn: Gtk.Button) -> None:
        title = self.recipe_title_entry.get_text().strip()
        template = self.recipe_template_entry.get_text().strip()
        scope = self.recipe_scope_combo.get_active_id() or "user"
        if not title or not template:
            self.status_label.set_text("Recipe title and template are required.")
            return
        if self.selected_recipe:
            self.db.update_recipe(int(self.selected_recipe["id"]), title, template, scope)
            self.status_label.set_text(f"Updated recipe: {title}")
        else:
            self.db.add_recipe(title, template, scope)
            self.status_label.set_text(f"Added recipe: {title}")
        self.reload_recipes()

    def _on_delete_recipe(self, _btn: Gtk.Button) -> None:
        if not self.selected_recipe:
            return
        title = self.selected_recipe["title"]
        self.db.delete_recipe(int(self.selected_recipe["id"]))
        self.selected_recipe = None
        self.status_label.set_text(f"Deleted recipe: {title}")
        self.reload_recipes()

    def _update_recipe_breakdown(self) -> None:
        self.recipe_breakdown.set_command(
            self.recipe_template_entry.get_text(),
            scope=self.recipe_scope_combo.get_active_id() or "user",
        )

    def _use_recipe(self, force_preview: bool = False) -> None:
        template = self.recipe_template_entry.get_text().strip()
        if not template:
            return
        scope = self.recipe_scope_combo.get_active_id() or "user"
        chosen = choose_command_text(self, template, scope=scope, force_preview=force_preview)
        if chosen is None:
            return
        if self.selected_recipe and chosen.is_original:
            self.db.increment_recipe_usage(int(self.selected_recipe["id"]))
        self._dispatch_command_text(chosen.text, chosen.is_risky)


class DeckForCmdApplication(Gtk.Application):
    """Main GTK Application supporting `--popup`, `--explorer`, `--learn`, `--all-commands`, and `--keep-above`."""

    def __init__(self, mode: str = "popup", keep_above: bool = False) -> None:
        super().__init__(
            application_id="org.deckforcmd.DesktopCompanion",
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.initial_mode = mode
        self.initial_keep_above = keep_above
        self.db = CommandDB()
        self._theme_initialized = False
        self._index_started = False

    def _ensure_theme(self) -> None:
        if not self._theme_initialized:
            cfg = load_config()
            apply_theme(bool(cfg.get("dark_mode", True)))
            self._theme_initialized = True

    def save_keep_above(self, enabled: bool) -> None:
        """Remember the Pin Above choice for every window and the next launch."""
        cfg = load_config()
        cfg["keep_above"] = enabled
        save_config(cfg)
        for win in self.get_windows():
            if isinstance(win, (QuickPopupWindow, FullExplorerWindow)):
                win.config["keep_above"] = enabled

    def on_pins_changed(self) -> None:
        """Refresh an open Quick Deck after pinning or unpinning a command."""
        for win in self.get_windows():
            if isinstance(win, QuickPopupWindow):
                win.refresh()

    def set_beginner_mode(self, enabled: bool) -> None:
        """Save the Beginner Mode setting and update every open window."""
        cfg = load_config()
        if cfg["beginner_mode"] == enabled:
            return
        cfg["beginner_mode"] = enabled
        save_config(cfg)
        for win in self.get_windows():
            if isinstance(win, (QuickPopupWindow, FullExplorerWindow)):
                win.on_beginner_mode_changed(enabled)

    def open_window(self, mode: str = "popup", keep_above: bool = False) -> None:
        self._ensure_theme()
        windows = self.get_windows()

        if mode == "popup":
            for w in windows:
                if isinstance(w, QuickPopupWindow):
                    if keep_above:  # opening again must not undo a pin
                        w.set_keep_above_mode(True)
                    w.refresh()
                    w.present()
                    return
            win: Gtk.Window = QuickPopupWindow(self.db, self, keep_above=keep_above)
        else:
            if mode == "explorer":
                page = "learn" if load_config()["beginner_mode"] else "catalog"
            else:
                page = mode  # "learn" or "all"
            for w in windows:
                if isinstance(w, FullExplorerWindow):
                    if keep_above:  # opening again must not undo a pin
                        w.set_keep_above_mode(True)
                    w.switch_page(page)
                    w.present()
                    return
            win = FullExplorerWindow(
                self.db, self, initial_page=page, keep_above=keep_above
            )

        win.show_all()
        win.present()
        self._maybe_background_index(win)

    def _maybe_background_index(self, win: Gtk.Window) -> None:
        if self._index_started:
            return
        existing = self.db.search_commands(limit=1)
        if not existing or needs_apt_sync():
            self._index_started = True
            if hasattr(win, "status_label"):
                win.status_label.set_text("Indexing system commands in background…")

            def on_done(count: int) -> bool:
                for w in self.get_windows():
                    if hasattr(w, "status_label"):
                        w.status_label.set_text(f"Indexed {count} commands.")
                    if isinstance(w, QuickPopupWindow):
                        w.refresh()
                    elif isinstance(w, FullExplorerWindow):
                        w.reload_commands()
                        w.reload_all_commands()
                return False

            _run_index_async(self.db, include_sudo=is_sudo_active(self.db), on_done=on_done)

    def do_activate(self) -> None:
        self.open_window(self.initial_mode, keep_above=self.initial_keep_above)

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        args = command_line.get_arguments()[1:]
        mode = self.initial_mode
        keep_above = self.initial_keep_above

        if "--all-commands" in args:
            mode = "all"
        elif "--learn" in args:
            mode = "learn"
        elif "--explorer" in args:
            mode = "explorer"
        elif "--popup" in args:
            mode = "popup"

        if "--keep-above" in args:
            keep_above = True

        self.open_window(mode, keep_above=keep_above)
        return 0


def launch_ui(
    mode: str = "popup",
    keep_above: bool = False,
    popup_mode: Optional[bool] = None,
) -> int:
    if popup_mode is not None:
        mode = "popup" if popup_mode else "explorer"
    app = DeckForCmdApplication(mode=mode, keep_above=keep_above)
    argv = [f"--{mode if mode != 'all' else 'all-commands'}"]
    if keep_above:
        argv.append("--keep-above")
    return app.run(["deck-for-cmd", *argv])
