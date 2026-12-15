"""GTK 3 Quick Pop-Up & Full Explorer UI for cmddeck."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from .config import load_config, save_config
from .db import CommandDB
from .indexer import is_destructive_command, scan_system_commands
from .normalizer import record_safe_usage
from .sudo_auth import (
    is_sudo_active,
    lock_sudo_mode,
    remaining_sudo_seconds,
    unlock_sudo_mode,
)


PLACEHOLDER_RE = re.compile(r"<([a-zA-Z0-9_-]+)>")
APT_STAMP_PATH = Path("/var/lib/cmddeck/last_apt_refresh")
LOCAL_STAMP_PATH = Path.home() / ".local" / "share" / "cmddeck" / "last_sync"


def copy_to_clipboard(text: str) -> None:
    """Copy text to desktop clipboard and persist via Wayland/X11 helper when available."""
    display = Gdk.Display.get_default()
    if display:
        clipboard = Gtk.Clipboard.get_default(display)
        clipboard.set_text(text, -1)
        clipboard.store()

    # Persist clipboard beyond window close on Wayland / minimal X11 sessions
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
        super().__init__(title="Fill Command Placeholders", transient_for=parent, flags=0)
        self.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Use Command", Gtk.ResponseType.OK
        )
        self.set_default_size(460, 220)
        self.template = template
        self.entries: Dict[str, Gtk.Entry] = {}

        box = self.get_content_area()
        box.set_spacing(8)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(12)

        if warning_text:
            warn_lbl = Gtk.Label()
            warn_lbl.set_markup(
                f"<span foreground='#dc2626'><b>Warning:</b> {GLib.markup_escape_text(warning_text)}</span>"
            )
            warn_lbl.set_xalign(0)
            warn_lbl.set_line_wrap(True)
            box.add(warn_lbl)

        preview = Gtk.Label(label=f"Template: {template}")
        preview.set_xalign(0)
        preview.set_line_wrap(True)
        box.add(preview)

        seen: List[str] = []
        for match in PLACEHOLDER_RE.finditer(template):
            key = match.group(1)
            if key not in seen:
                seen.append(key)

        grid = Gtk.Grid(column_spacing=10, row_spacing=8)
        for row_idx, key in enumerate(seen):
            lbl = Gtk.Label(label=f"<{key}>:")
            lbl.set_xalign(1)
            entry = Gtk.Entry()
            entry.set_hexpand(True)
            entry.set_activates_default(True)
            grid.attach(lbl, 0, row_idx, 1, 1)
            grid.attach(entry, 1, row_idx, 1, 1)
            self.entries[key] = entry

        box.add(grid)
        self.set_default_response(Gtk.ResponseType.OK)
        self.show_all()

    def build_command(self) -> str:
        result = self.template
        for key, entry in self.entries.items():
            val = entry.get_text().strip()
            if val:
                result = result.replace(f"<{key}>", val)
        return result


class PasswordPromptDialog(Gtk.Dialog):
    """Transient password prompt dialog; entry buffer is cleared on close."""

    def __init__(self, parent: Gtk.Window, message: str) -> None:
        super().__init__(title="Unlock sudo Mode", transient_for=parent, flags=0)
        self.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL, "Unlock (5 min)", Gtk.ResponseType.OK
        )
        self.set_default_size(360, 140)

        box = self.get_content_area()
        box.set_spacing(8)
        box.set_margin_top(12)
        box.set_margin_bottom(12)
        box.set_margin_start(12)
        box.set_margin_end(12)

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
    """Fast keyboard-triggered pop-up for pinned, frequent, and recipe commands."""

    def __init__(self, db: CommandDB, app: Gtk.Application) -> None:
        super().__init__(application=app, title="cmddeck — Quick Deck")
        self.db = db
        self.app_ref = app
        self.config = load_config()
        self.set_default_size(
            int(self.config.get("popup_width", 580)),
            int(self.config.get("popup_height", 520)),
        )
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_type_hint(Gdk.WindowTypeHint.DIALOG)

        self.connect("key-press-event", self._on_key_press)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.set_margin_top(10)
        root.set_margin_bottom(10)
        root.set_margin_start(12)
        root.set_margin_end(12)
        self.add(root)

        # Top control bar
        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Filter pinned, frequent, or recipes… (Enter to select)")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", lambda _: self.refresh())
        self.search_entry.connect("activate", self._on_search_activate)
        self.search_entry.connect("key-press-event", self._on_search_key_press)
        top_bar.pack_start(self.search_entry, True, True, 0)

        self.sudo_btn = Gtk.Button()
        self.sudo_btn.connect("clicked", self._on_toggle_sudo)
        top_bar.pack_start(self.sudo_btn, False, False, 0)

        explorer_btn = Gtk.Button(label="Full Explorer")
        explorer_btn.connect("clicked", self._on_open_explorer)
        top_bar.pack_start(explorer_btn, False, False, 0)

        root.pack_start(top_bar, False, False, 0)

        # Scrollable list
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.connect("row-activated", self._on_row_activated)
        scrolled.add(self.listbox)
        root.pack_start(scrolled, True, True, 0)

        # Footer status + toggles
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status_label = Gtk.Label(label="Select a command to copy (Esc to close)")
        self.status_label.set_xalign(0)
        self.status_label.set_hexpand(True)
        self.status_label.set_ellipsize(3)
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

        self.refresh()
        GLib.timeout_add_seconds(5, self._tick_sudo_badge)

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
        if is_sudo_active(self.db):
            rem = remaining_sudo_seconds(self.db)
            mins, secs = divmod(rem, 60)
            self.sudo_btn.set_label(f"Lock sudo ({mins}:{secs:02d})")
        else:
            self.sudo_btn.set_label("Unlock sudo")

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
                "sudo mode unlocked." if ok else "sudo unlock cancelled or failed."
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
        win = FullExplorerWindow(self.db, self.app_ref)
        win.show_all()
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
        row.add(lbl)
        self.listbox.add(row)

    def _add_item_row(self, item: Dict[str, Any], kind: str) -> None:
        row = Gtk.ListBoxRow()
        row.item_data = item  # type: ignore[attr-defined]
        row.item_kind = kind  # type: ignore[attr-defined]

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_margin_top(4)
        box.set_margin_bottom(4)
        box.set_margin_start(6)
        box.set_margin_end(6)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        if kind == "recipe":
            title_text = item["title"]
            cmd_text = item["template"]
        else:
            title_text = item["name"]
            cmd_text = (
                item.get("custom_template")
                or item.get("example_structure")
                or item["name"]
            )

        title_lbl = Gtk.Label()
        title_lbl.set_markup(f"<b>{GLib.markup_escape_text(title_text)}</b>")
        title_lbl.set_xalign(0)
        top.pack_start(title_lbl, False, False, 0)

        scope = item.get("scope", "user")
        if scope == "sudo":
            badge = Gtk.Label()
            badge.set_markup("<span foreground='#d97706'>[sudo]</span>")
            top.pack_start(badge, False, False, 0)

        if item.get("is_destructive") or is_destructive_command(cmd_text):
            warn = Gtk.Label()
            warn.set_markup("<span foreground='#dc2626'>[!]</span>")
            top.pack_start(warn, False, False, 0)

        box.pack_start(top, False, False, 0)

        sub = Gtk.Label(label=cmd_text)
        sub.set_xalign(0)
        sub.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
        box.pack_start(sub, False, False, 0)

        row.add(box)
        self.listbox.add(row)

    def refresh(self) -> None:
        self._update_sudo_button()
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
            self._add_section_header("Frequently Used Structures")
            for item in top_used:
                self._add_item_row(item, "command")

        if not (pinned or recipes or top_used):
            self._add_section_header("No matches yet — open Full Explorer to browse & pin commands")

        self.listbox.show_all()

    def _on_row_activated(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        item = getattr(row, "item_data", None)
        kind = getattr(row, "item_kind", None)
        if not item:
            return

        if kind == "recipe":
            text_to_use = item["template"]
        else:
            text_to_use = (
                item.get("custom_template")
                or item.get("example_structure")
                or item["name"]
            )

        is_risky = bool(item.get("is_destructive")) or is_destructive_command(text_to_use)
        is_sudo = item.get("scope") == "sudo"
        warn_parts = []
        if is_sudo:
            warn_parts.append("Requires sudo privileges")
        if is_risky:
            warn_parts.append("Potentially destructive command")
        warning_text = " — ".join(warn_parts) if warn_parts else None

        if PLACEHOLDER_RE.search(text_to_use):
            dlg = PlaceholderDialog(self, text_to_use, warning_text=warning_text)
            resp = dlg.run()
            if resp != Gtk.ResponseType.OK:
                dlg.destroy()
                return
            text_to_use = dlg.build_command()
            dlg.destroy()

        copy_to_clipboard(text_to_use)
        if kind == "recipe":
            self.db.increment_recipe_usage(int(item["id"]))
        else:
            record_safe_usage(text_to_use, self.db)

        if self.type_check.get_active():
            self.hide()

            def _do_type() -> bool:
                optional_type_into_active_terminal(text_to_use)
                self.close()
                return False

            GLib.timeout_add(160, _do_type)
            return

        prefix = "[!] " if is_risky else ""
        self.status_label.set_text(f"{prefix}Copied: {text_to_use}")
        GLib.timeout_add(350, self.close)


class FullExplorerWindow(Gtk.Window):
    """Full searchable catalog with tldr/man docs, pins, notes, templates, recipes, and sudo toggle."""

    def __init__(self, db: CommandDB, app: Gtk.Application) -> None:
        super().__init__(application=app, title="cmddeck — Command Catalog & Explorer")
        self.db = db
        self.app_ref = app
        self.config = load_config()
        self.selected_command: Optional[Dict[str, Any]] = None
        self.selected_recipe: Optional[Dict[str, Any]] = None
        self.set_default_size(980, 640)
        self.set_position(Gtk.WindowPosition.CENTER)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        outer.set_margin_top(10)
        outer.set_margin_bottom(10)
        outer.set_margin_start(12)
        outer.set_margin_end(12)
        self.add(outer)

        # Header controls & Stack switcher
        header_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(150)

        switcher = Gtk.StackSwitcher()
        switcher.set_stack(self.stack)
        header_bar.pack_start(switcher, False, False, 0)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        header_bar.pack_start(spacer, True, True, 0)

        quick_btn = Gtk.Button(label="Quick Deck")
        quick_btn.connect("clicked", self._on_open_quick_deck)
        header_bar.pack_start(quick_btn, False, False, 0)

        self.sudo_btn = Gtk.Button()
        self.sudo_btn.connect("clicked", self._on_toggle_sudo)
        header_bar.pack_start(self.sudo_btn, False, False, 0)

        self.reindex_btn = Gtk.Button(label="Re-index")
        self.reindex_btn.connect("clicked", self._on_reindex)
        header_bar.pack_start(self.reindex_btn, False, False, 0)

        outer.pack_start(header_bar, False, False, 0)

        # Page 1: Command Catalog
        catalog_page = self._build_catalog_page()
        self.stack.add_titled(catalog_page, "catalog", "Command Catalog")

        # Page 2: Recipes Manager
        recipes_page = self._build_recipes_page()
        self.stack.add_titled(recipes_page, "recipes", "Saved Recipes")

        outer.pack_start(self.stack, True, True, 0)

        # Shared Footer
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status_label = Gtk.Label(label="")
        self.status_label.set_xalign(0)
        self.status_label.set_hexpand(True)
        self.status_label.set_ellipsize(3)
        footer.pack_start(self.status_label, True, True, 0)

        self.type_check = Gtk.CheckButton(label="Type to terminal")
        self.type_check.set_active(bool(self.config.get("type_to_terminal", False)))
        self.type_check.connect("toggled", self._on_toggle_type_mode)
        footer.pack_end(self.type_check, False, False, 0)

        self.pause_check = Gtk.CheckButton(label="Pause history")
        self.pause_check.set_active(self.db.is_history_paused())
        self.pause_check.connect("toggled", self._on_toggle_pause)
        footer.pack_end(self.pause_check, False, False, 0)

        outer.pack_start(footer, False, False, 0)

        self._updating_ui = False
        self.reload_commands()
        self.reload_recipes()
        GLib.timeout_add_seconds(5, self._tick_sudo_badge)

    def _build_catalog_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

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
        page.pack_start(toolbar, False, False, 0)

        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(340)

        left_scroll = Gtk.ScrolledWindow()
        left_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.cmd_listbox = Gtk.ListBox()
        self.cmd_listbox.connect("row-selected", self._on_command_selected)
        left_scroll.add(self.cmd_listbox)
        paned.pack1(left_scroll, resize=True, shrink=False)

        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right_box.set_margin_start(12)

        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.detail_title = Gtk.Label()
        self.detail_title.set_xalign(0)
        self.detail_title.set_hexpand(True)
        header_row.pack_start(self.detail_title, True, True, 0)

        self.pin_toggle = Gtk.ToggleButton(label="Pin to Quick Deck")
        self.pin_toggle.connect("toggled", self._on_pin_toggled)
        header_row.pack_start(self.pin_toggle, False, False, 0)

        copy_btn = Gtk.Button(label="Copy / Use Command")
        copy_btn.connect("clicked", self._on_copy_selected)
        header_row.pack_start(copy_btn, False, False, 0)
        right_box.pack_start(header_row, False, False, 0)

        self.meta_label = Gtk.Label(label="Select a command from the catalog.")
        self.meta_label.set_xalign(0)
        self.meta_label.set_line_wrap(True)
        right_box.pack_start(self.meta_label, False, False, 0)

        doc_scroll = Gtk.ScrolledWindow()
        doc_scroll.set_min_content_height(180)
        self.doc_view = Gtk.TextView()
        self.doc_view.set_editable(False)
        self.doc_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        doc_scroll.add(self.doc_view)
        right_box.pack_start(doc_scroll, True, True, 0)

        tmpl_lbl = Gtk.Label(label="Custom Template (use <placeholder> tokens):")
        tmpl_lbl.set_xalign(0)
        right_box.pack_start(tmpl_lbl, False, False, 0)

        self.template_entry = Gtk.Entry()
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

        paned.pack2(right_box, resize=True, shrink=False)
        page.pack_start(paned, True, True, 0)
        return page

    def _build_recipes_page(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(340)

        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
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
        right_box.set_margin_start(12)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = Gtk.Label()
        lbl.set_markup("<big><b>Recipe Editor</b></big>")
        lbl.set_xalign(0)
        lbl.set_hexpand(True)
        top_row.pack_start(lbl, True, True, 0)

        new_btn = Gtk.Button(label="New Recipe")
        new_btn.connect("clicked", self._on_new_recipe)
        top_row.pack_start(new_btn, False, False, 0)

        use_btn = Gtk.Button(label="Copy / Use Recipe")
        use_btn.connect("clicked", self._on_use_recipe)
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
        right_box.pack_start(self.recipe_template_entry, False, False, 0)

        scope_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        scope_lbl = Gtk.Label(label="Scope:")
        scope_row.pack_start(scope_lbl, False, False, 0)
        self.recipe_scope_combo = Gtk.ComboBoxText()
        self.recipe_scope_combo.append("user", "user")
        self.recipe_scope_combo.append("sudo", "sudo")
        self.recipe_scope_combo.set_active(0)
        scope_row.pack_start(self.recipe_scope_combo, False, False, 0)
        right_box.pack_start(scope_row, False, False, 0)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        save_btn = Gtk.Button(label="Save Recipe")
        save_btn.connect("clicked", self._on_save_recipe)
        btn_row.pack_start(save_btn, False, False, 0)

        self.delete_recipe_btn = Gtk.Button(label="Delete Recipe")
        self.delete_recipe_btn.connect("clicked", self._on_delete_recipe)
        btn_row.pack_start(self.delete_recipe_btn, False, False, 0)
        right_box.pack_start(btn_row, False, False, 0)

        paned.pack2(right_box, resize=True, shrink=False)
        return paned

    def _tick_sudo_badge(self) -> bool:
        if not self.get_visible():
            return False
        self._update_sudo_button()
        return True

    def _update_sudo_button(self) -> None:
        if is_sudo_active(self.db):
            rem = remaining_sudo_seconds(self.db)
            mins, secs = divmod(rem, 60)
            self.sudo_btn.set_label(f"Lock sudo ({mins}:{secs:02d})")
        else:
            self.sudo_btn.set_label("Unlock sudo")

    def _prompt_password(self, message: str) -> Optional[str]:
        dlg = PasswordPromptDialog(self, message)
        resp = dlg.run()
        pw = dlg.get_password_and_clear() if resp == Gtk.ResponseType.OK else None
        dlg.destroy()
        return pw

    def _on_open_quick_deck(self, _btn: Gtk.Button) -> None:
        win = QuickPopupWindow(self.db, self.app_ref)
        win.show_all()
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
                "sudo mode unlocked." if ok else "sudo unlock cancelled or failed."
            )
        self.reload_commands()
        self.reload_recipes()

    def _on_reindex(self, _btn: Gtk.Button) -> None:
        self.reindex_btn.set_sensitive(False)
        self.status_label.set_text("Indexing system commands…")

        def done(count: int) -> bool:
            self.reindex_btn.set_sensitive(True)
            self.status_label.set_text(f"Indexed {count} commands.")
            self.reload_commands()
            return False

        _run_index_async(self.db, include_sudo=is_sudo_active(self.db), on_done=done)

    def reload_commands(self) -> None:
        sudo_active = is_sudo_active(self.db)
        self._update_sudo_button()

        for child in self.cmd_listbox.get_children():
            self.cmd_listbox.remove(child)

        rows = self.db.search_commands(
            query=self.search_entry.get_text(),
            include_sudo=sudo_active,
            scope_filter=self.scope_combo.get_active_id(),
            limit=300,
        )

        for item in rows:
            row = Gtk.ListBoxRow()
            row.cmd_data = item  # type: ignore[attr-defined]
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            box.set_margin_top(4)
            box.set_margin_bottom(4)
            box.set_margin_start(6)
            box.set_margin_end(6)

            pin_mark = "* " if item.get("pinned") else ""
            lbl = Gtk.Label(label=f"{pin_mark}{item['name']}")
            lbl.set_xalign(0)
            lbl.set_hexpand(True)
            row.name_label = lbl  # type: ignore[attr-defined]
            box.pack_start(lbl, True, True, 0)

            scope_lbl = Gtk.Label(label=item["scope"])
            box.pack_end(scope_lbl, False, False, 0)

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
                badges.append("<span foreground='#d97706'> [sudo]</span>")
            if item.get("is_destructive"):
                badges.append("<span foreground='#dc2626'> [DESTRUCTIVE]</span>")
            self.detail_title.set_markup(
                f"<big><b>{GLib.markup_escape_text(item['name'])}</b></big>{''.join(badges)}"
            )
            pkg = item.get("package_name") or "unknown"
            bpath = item.get("binary_path") or "shell"
            self.meta_label.set_text(
                f"Scope: {item['scope']}  |  Package: {pkg}  |  Path: {bpath}  |  Uses: {item.get('use_count', 0)}"
            )
            self.pin_toggle.set_active(bool(item.get("pinned")))
            self.template_entry.set_text(item.get("custom_template") or "")
            self.note_entry.set_text(item.get("user_note") or "")

            doc_parts = []
            if item.get("tldr_summary"):
                doc_parts.append("=== tldr ===\n" + item["tldr_summary"])
            if item.get("man_summary"):
                doc_parts.append("=== Summary ===\n" + item["man_summary"])
            if item.get("example_structure"):
                doc_parts.append("=== Learned Structure ===\n" + item["example_structure"])
            if not doc_parts:
                doc_parts.append("No tldr or whatis summary cached yet. Click Re-index or install tealdeer.")
            self.doc_view.get_buffer().set_text("\n\n".join(doc_parts))
        finally:
            self._updating_ui = False

    def _on_pin_toggled(self, btn: Gtk.ToggleButton) -> None:
        if self._updating_ui or not self.selected_command:
            return
        name = self.selected_command["name"]
        pinned = btn.get_active()
        self.db.set_pinned(name, pinned)
        self.selected_command["pinned"] = 1 if pinned else 0
        row = self.cmd_listbox.get_selected_row()
        if row is not None and hasattr(row, "name_label"):
            pin_mark = "* " if pinned else ""
            row.name_label.set_text(f"{pin_mark}{name}")  # type: ignore[attr-defined]
        self.status_label.set_text(f"{'Pinned' if pinned else 'Unpinned'} {name}.")

    def _on_save_metadata(self, _btn: Gtk.Button) -> None:
        if not self.selected_command:
            return
        name = self.selected_command["name"]
        note = self.note_entry.get_text()
        tmpl = self.template_entry.get_text()
        self.db.update_user_metadata(name, user_note=note, custom_template=tmpl)
        self.selected_command["user_note"] = note
        self.selected_command["custom_template"] = tmpl.strip() or None
        self.status_label.set_text(f"Saved metadata for {name}.")

    def _dispatch_command_text(self, text_to_use: str, is_risky: bool) -> None:
        copy_to_clipboard(text_to_use)
        if self.type_check.get_active():
            if optional_type_into_active_terminal(text_to_use):
                self.status_label.set_text(f"Copied & typed: {text_to_use}")
                return
            self.status_label.set_text(
                f"Copied: {text_to_use} (install wtype/xdotool to auto-type)"
            )
            return
        prefix = "[!] " if is_risky else ""
        self.status_label.set_text(f"{prefix}Copied: {text_to_use}")

    def _on_copy_selected(self, _btn: Gtk.Button) -> None:
        if not self.selected_command:
            return
        item = self.selected_command
        text_to_use = (
            item.get("custom_template")
            or item.get("example_structure")
            or item["name"]
        )
        is_risky = bool(item.get("is_destructive")) or is_destructive_command(text_to_use)
        warn_parts = []
        if item.get("scope") == "sudo":
            warn_parts.append("Requires sudo privileges")
        if is_risky:
            warn_parts.append("Potentially destructive command")
        warning_text = " — ".join(warn_parts) if warn_parts else None

        if PLACEHOLDER_RE.search(text_to_use):
            dlg = PlaceholderDialog(self, text_to_use, warning_text=warning_text)
            resp = dlg.run()
            if resp != Gtk.ResponseType.OK:
                dlg.destroy()
                return
            text_to_use = dlg.build_command()
            dlg.destroy()

        record_safe_usage(text_to_use, self.db)
        self._dispatch_command_text(text_to_use, is_risky)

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
                badge.set_markup("<span foreground='#d97706'>[sudo]</span>")
                top.pack_end(badge, False, False, 0)

            box.pack_start(top, False, False, 0)
            sub = Gtk.Label(label=r["template"])
            sub.set_xalign(0)
            sub.set_ellipsize(3)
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

    def _on_use_recipe(self, _btn: Gtk.Button) -> None:
        template = self.recipe_template_entry.get_text().strip()
        if not template:
            return
        scope = self.recipe_scope_combo.get_active_id() or "user"
        is_risky = is_destructive_command(template)
        warn_parts = []
        if scope == "sudo":
            warn_parts.append("Requires sudo privileges")
        if is_risky:
            warn_parts.append("Potentially destructive command")
        warning_text = " — ".join(warn_parts) if warn_parts else None

        text_to_use = template
        if PLACEHOLDER_RE.search(text_to_use):
            dlg = PlaceholderDialog(self, text_to_use, warning_text=warning_text)
            resp = dlg.run()
            if resp != Gtk.ResponseType.OK:
                dlg.destroy()
                return
            text_to_use = dlg.build_command()
            dlg.destroy()

        if self.selected_recipe:
            self.db.increment_recipe_usage(int(self.selected_recipe["id"]))
        self._dispatch_command_text(text_to_use, is_risky)


class CmdDeckApplication(Gtk.Application):
    """Main GTK Application supporting `--popup` and `--explorer` modes."""

    def __init__(self, popup_mode: bool = True) -> None:
        super().__init__(application_id="org.cmddeck.DesktopCompanion")
        self.popup_mode = popup_mode
        self.db = CommandDB()

    def do_activate(self) -> None:
        if self.popup_mode:
            win: Gtk.Window = QuickPopupWindow(self.db, self)
        else:
            win = FullExplorerWindow(self.db, self)
        win.show_all()

        # Auto-index asynchronously on first launch or after apt DPkg::Post-Invoke stamp update
        existing = self.db.search_commands(limit=1)
        if not existing or needs_apt_sync():
            if hasattr(win, "status_label"):
                win.status_label.set_text("Indexing system commands in background…")

            def on_done(count: int) -> bool:
                if hasattr(win, "status_label"):
                    win.status_label.set_text(f"Indexed {count} commands.")
                if isinstance(win, QuickPopupWindow):
                    win.refresh()
                elif isinstance(win, FullExplorerWindow):
                    win.reload_commands()
                return False

            _run_index_async(self.db, include_sudo=is_sudo_active(self.db), on_done=on_done)


def launch_ui(popup_mode: bool = True) -> int:
    app = CmdDeckApplication(popup_mode=popup_mode)
    return app.run(None)
