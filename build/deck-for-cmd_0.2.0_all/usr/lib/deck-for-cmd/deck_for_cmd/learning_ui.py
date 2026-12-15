"""GTK 3 widgets for deck-for-cmd's beginner teaching features.

Nothing in this module runs a command: it explains text and returns the text
the user chose, leaving clipboard handling to the calling window.
"""

from __future__ import annotations

import threading
from typing import List, Optional

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from .learning import (
    GLOSSARY_ITEMS,
    GOTCHA_TIPS,
    FlagInfo,
    FlagTarget,
    build_flag_list,
    explain_command_tokens,
    get_flag_targets,
    get_gotcha_tips,
    get_impact_and_safe_alternative,
    get_print_only_command,
)
from .manpages import get_all_flags


RESPONSE_COPY_SAFE = 1
RESPONSE_COPY_PRINT_ONLY = 2


LEARNING_DARK_CSS = """
check:checked { background-color: #7c3aed; background-image: none; border-color: #a78bfa; color: #ffffff; }
selection, entry selection, label selection { background-color: #7c3aed; color: #ffffff; }
entry:focus { border-color: #a78bfa; border-image: none; box-shadow: inset 0 0 0 1px #a78bfa; }
button.pill { font-family: monospace; padding: 2px 9px; border-radius: 12px; min-height: 0; }
button.pill-command { color: #c4b5fd; border-color: #6d28d9; }
button.pill-sudo { color: #fbbf24; border-color: #b45309; }
button.pill-flag { color: #f0abfc; border-color: #a21caf; }
button.pill-placeholder { color: #86efac; border-color: #15803d; }
button.pill-operator { color: #fda4af; border-color: #be123c; }
button.pill:checked { background-color: #7c3aed; border-color: #a78bfa; color: #ffffff; }
.impact { border-radius: 8px; padding: 8px 10px; border: 1px solid #43345f; background-color: #241a3b; }
.impact-caution { background-color: #2e1d05; border-color: #b45309; }
.impact-danger { background-color: #350c0c; border-color: #dc2626; }
.essential-tag { color: #4ade80; font-size: 0.85em; }
"""

LEARNING_LIGHT_CSS = """
check:checked { background-color: #7c3aed; background-image: none; border-color: #7c3aed; color: #ffffff; }
selection, entry selection, label selection { background-color: #7c3aed; color: #ffffff; }
entry:focus { border-color: #7c3aed; border-image: none; box-shadow: inset 0 0 0 1px #7c3aed; }
button.pill { font-family: monospace; padding: 2px 9px; border-radius: 12px; min-height: 0; }
button.pill-command { color: #6d28d9; border-color: #c4b5fd; }
button.pill-sudo { color: #92400e; border-color: #f59e0b; }
button.pill-flag { color: #a21caf; border-color: #f0abfc; }
button.pill-placeholder { color: #166534; border-color: #86efac; }
button.pill-operator { color: #be123c; border-color: #fda4af; }
button.pill:checked { background-color: #7c3aed; border-color: #6d28d9; color: #ffffff; }
.impact { border-radius: 8px; padding: 8px 10px; border: 1px solid #d6cee8; background-color: #f4f0fb; }
.impact-caution { background-color: #fffbeb; border-color: #f59e0b; }
.impact-danger { background-color: #fef2f2; border-color: #ef4444; }
.essential-tag { color: #15803d; font-size: 0.85em; }
"""


def _wrapped_label(text: str = "", css_class: Optional[str] = None) -> Gtk.Label:
    lbl = Gtk.Label(label=text)
    lbl.set_xalign(0)
    lbl.set_line_wrap(True)
    lbl.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    # A small natural width lets labels wrap instead of widening the window.
    lbl.set_max_width_chars(40)
    if css_class:
        lbl.get_style_context().add_class(css_class)
    return lbl


def _clear(container: Gtk.Container) -> None:
    for child in container.get_children():
        child.destroy()


class CommandBreakdown(Gtk.Box):
    """Explains one command: impact warning, clickable pills, common mistakes."""

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._selecting = False

        self.impact_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.pack_start(self.impact_box, False, False, 0)

        self.pill_flow = Gtk.FlowBox()
        self.pill_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.pill_flow.set_homogeneous(False)
        self.pill_flow.set_max_children_per_line(30)
        self.pill_flow.set_column_spacing(2)
        self.pill_flow.set_row_spacing(2)
        self.pack_start(self.pill_flow, False, False, 0)

        self.meaning_label = _wrapped_label()
        self.meaning_label.set_selectable(False)
        self.pack_start(self.meaning_label, False, False, 0)

        self.all_flags_btn = Gtk.Button()
        self.all_flags_btn.set_halign(Gtk.Align.START)
        self.all_flags_btn.set_no_show_all(True)
        self.all_flags_btn.connect("clicked", self._on_all_flags)
        self.pack_start(self.all_flags_btn, False, False, 0)
        self._targets: List[FlagTarget] = []

        self.gotcha_label = _wrapped_label(css_class="muted-label")
        self.pack_start(self.gotcha_label, False, False, 0)

    def set_command(self, text: str, scope: str = "user", flagged: bool = False) -> None:
        self._show_impact(text, scope, flagged)

        _clear(self.pill_flow)
        self.meaning_label.set_text("")
        first: Optional[Gtk.ToggleButton] = None
        for pill in explain_command_tokens(text):
            btn = Gtk.ToggleButton(label=pill["token"])
            btn.set_halign(Gtk.Align.START)
            btn.set_tooltip_text(pill["meaning"])
            ctx = btn.get_style_context()
            ctx.add_class("pill")
            ctx.add_class(f"pill-{pill['kind']}")
            btn.connect("toggled", self._on_pill_toggled, pill["token"], pill["meaning"])
            self.pill_flow.add(btn)
            first = first or btn
        if first:
            first.set_active(True)
        self.pill_flow.show_all()

        self._targets = get_flag_targets(text)
        names = ", ".join(t.command for t in self._targets)
        self.all_flags_btn.set_label(f"All flags for {names}…")
        self.all_flags_btn.set_visible(bool(self._targets))

        tips = get_gotcha_tips(text)
        self.gotcha_label.set_text("Common mistake: " + "\n".join(tips) if tips else "")
        self.gotcha_label.set_visible(bool(tips))
        self.gotcha_label.set_no_show_all(not tips)

    def _on_all_flags(self, _btn: Gtk.Button) -> None:
        dlg = AllFlagsDialog(self.get_toplevel(), self._targets)
        dlg.run()
        dlg.destroy()

    def _show_impact(self, text: str, scope: str, flagged: bool) -> None:
        _clear(self.impact_box)
        ctx = self.impact_box.get_style_context()
        for name in ("impact", "impact-caution", "impact-danger"):
            ctx.remove_class(name)

        found = get_impact_and_safe_alternative(text, scope=scope, flagged=flagged)
        self.impact_box.set_visible(bool(found))
        self.impact_box.set_no_show_all(not found)
        if not found:
            return

        ctx.add_class("impact")
        ctx.add_class(f"impact-{found['level']}")
        heading = _wrapped_label()
        heading.set_markup(
            f"<b>Before you run this:</b> {GLib.markup_escape_text(found['impact'])}"
        )
        self.impact_box.pack_start(heading, False, False, 0)
        safe = _wrapped_label()
        safe.set_selectable(True)
        safe.set_can_focus(False)
        safe.set_markup(
            f"{GLib.markup_escape_text(found['safe_label'])}: "
            f"<tt>{GLib.markup_escape_text(found['safe_command'])}</tt>"
        )
        self.impact_box.pack_start(safe, False, False, 0)
        self.impact_box.show_all()

    def _on_pill_toggled(self, btn: Gtk.ToggleButton, token: str, meaning: str) -> None:
        if self._selecting:
            return
        # Behave like radio buttons: exactly one pill is selected.
        self._selecting = True
        try:
            for child in self.pill_flow.get_children():
                other = child.get_child()
                other.set_active(other is btn)
        finally:
            self._selecting = False
        self.meaning_label.set_markup(
            f"<tt><b>{GLib.markup_escape_text(token)}</b></tt>  {GLib.markup_escape_text(meaning)}"
        )


class AllFlagsDialog(Gtk.Dialog):
    """Searchable list of every flag, with the manual's full text on click."""

    _GROUP_TITLES = {
        "used": "Used in this command",
        "everyday": "Everyday flags",
        "more": "All other flags",
    }

    def __init__(self, parent: Gtk.Window, targets: List[FlagTarget]) -> None:
        super().__init__(title="All Flags", transient_for=parent, modal=True)
        self.set_default_size(680, 560)
        self.add_button("Close", Gtk.ResponseType.CLOSE)
        self._targets = targets
        self._closed = False
        self._open_details: Optional[Gtk.Label] = None
        self._source = ""
        self.connect("destroy", self._on_destroy)

        box = self.get_content_area()
        box.set_spacing(8)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(14)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.command_combo = Gtk.ComboBoxText()
        for target in targets:
            self.command_combo.append_text(target.command)
        if len(targets) > 1:
            bar.pack_start(self.command_combo, False, False, 0)
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text("Search flags by name or what they do…")
        self.search_entry.connect("search-changed", lambda _: self._refilter())
        bar.pack_start(self.search_entry, True, True, 0)
        box.pack_start(bar, False, False, 0)

        self.count_label = _wrapped_label(css_class="muted-label")
        box.pack_start(self.count_label, False, False, 0)

        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.listbox.set_filter_func(self._row_matches)
        self.listbox.set_header_func(self._set_row_header)
        self.listbox.connect("row-activated", self._on_row_activated)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.listbox)
        box.pack_start(scroll, True, True, 0)

        self.show_all()
        self.command_combo.connect("changed", lambda _: self._load())
        self.command_combo.set_active(0)

    def _on_destroy(self, _widget: Gtk.Widget) -> None:
        self._closed = True

    def _load(self) -> None:
        """Read the manual in the background so a large page cannot freeze the UI."""
        target = self._targets[self.command_combo.get_active()]
        _clear(self.listbox)
        self._open_details = None
        self.count_label.set_text(f"Reading the manual for {target.command}…")

        def worker() -> None:
            page, manual = get_all_flags(target.command, target.subcommand)
            GLib.idle_add(self._show_flags, target, page, build_flag_list(target, manual))

        threading.Thread(target=worker, daemon=True).start()

    def _show_flags(self, target: FlagTarget, page: str, infos: List[FlagInfo]) -> bool:
        if self._closed or target is not self._targets[self.command_combo.get_active()]:
            return False
        self._source = f"From the '{page}' manual." if page else (
            f"The manual for {target.command} is not installed, so this list may be incomplete."
        )
        for info in infos:
            row = Gtk.ListBoxRow()
            row.info = info  # type: ignore[attr-defined]
            row.haystack = f"{info.header} {info.summary} {info.details}".lower()  # type: ignore[attr-defined]
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            for side in ("top", "bottom", "start", "end"):
                getattr(content, f"set_margin_{side}")(4)
            content.pack_start(_wrapped_label(info.header, css_class="cmd-mono"), False, False, 0)
            content.pack_start(_wrapped_label(info.summary), False, False, 0)
            if info.details and info.details.rstrip(".") != info.summary.rstrip("."):
                row.set_tooltip_text("Click to show or hide the full description")
                details = _wrapped_label(info.details, css_class="muted-label")
                details.set_no_show_all(True)
                content.pack_start(details, False, False, 0)
                row.details = details  # type: ignore[attr-defined]
            else:
                row.set_activatable(False)
            row.add(content)
            self.listbox.add(row)
        self.listbox.show_all()
        self._refilter()
        return False

    def _words(self) -> List[str]:
        return self.search_entry.get_text().lower().split()

    def _row_matches(self, row: Gtk.ListBoxRow) -> bool:
        return all(word in row.haystack for word in self._words())

    def _set_row_header(self, row: Gtk.ListBoxRow, before: Optional[Gtk.ListBoxRow]) -> None:
        if before is not None and before.info.group == row.info.group:
            row.set_header(None)
            return
        title = _wrapped_label(self._GROUP_TITLES[row.info.group], css_class="section-header")
        title.set_margin_start(10)
        title.set_margin_top(8)
        title.show()
        row.set_header(title)

    def _refilter(self) -> None:
        self.listbox.invalidate_filter()
        self.listbox.invalidate_headers()
        rows = self.listbox.get_children()
        shown = sum(self._row_matches(r) for r in rows)
        if rows:
            count = f"{shown} of {len(rows)} flags." if self._words() else f"{len(rows)} flags."
            self.count_label.set_text(f"{count} {self._source} Click a flag for the full description.")
        elif self._source:
            self.count_label.set_text("This command has no flags listed. " + self._source)

    def _on_row_activated(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        details = getattr(row, "details", None)
        if details is None:
            return
        opening = not details.get_visible()
        if self._open_details is not None:
            self._open_details.hide()
        details.set_visible(opening)
        self._open_details = details if opening else None


class SafePreviewDialog(Gtk.Dialog):
    """Explains a command before it is copied, and offers safer versions.

    Responses: OK (copy as is), RESPONSE_COPY_SAFE, RESPONSE_COPY_PRINT_ONLY,
    or CANCEL. `chosen_text()` maps a response to the text to copy.
    """

    def __init__(
        self, parent: Gtk.Window, command: str, scope: str = "user", flagged: bool = False
    ) -> None:
        super().__init__(title="Safe Preview", transient_for=parent, modal=True)
        self.set_default_size(600, 340)
        self.command = command
        self.print_only = get_print_only_command(command)
        found = get_impact_and_safe_alternative(command, scope=scope, flagged=flagged)
        self.safe_command = found["safe_command"] if found else None

        self.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.add_button("Copy Print-Only", RESPONSE_COPY_PRINT_ONLY)
        if self.safe_command and self.safe_command != self.print_only:
            self.add_button("Copy Safe Version", RESPONSE_COPY_SAFE)
        copy_btn = self.add_button("Copy Command", Gtk.ResponseType.OK)
        if found and found["level"] == "danger":
            copy_btn.get_style_context().add_class("danger-btn")
        elif found and found["level"] == "caution":
            copy_btn.get_style_context().add_class("warning-btn")
        else:
            copy_btn.get_style_context().add_class("accent-btn")
        # Enter must not copy a risky command by reflex.
        self.set_default_response(Gtk.ResponseType.CANCEL if found else Gtk.ResponseType.OK)

        box = self.get_content_area()
        box.set_spacing(10)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(14)

        cmd_lbl = _wrapped_label(command, css_class="cmd-mono")
        cmd_lbl.set_selectable(True)
        cmd_lbl.set_can_focus(False)
        box.pack_start(cmd_lbl, False, False, 0)

        breakdown = CommandBreakdown()
        breakdown.set_command(command, scope=scope, flagged=flagged)
        box.pack_start(breakdown, False, False, 0)

        print_lbl = _wrapped_label()
        print_lbl.set_markup(
            "Print-only version, shows the command without running it: "
            f"<tt>{GLib.markup_escape_text(self.print_only)}</tt>"
        )
        box.pack_start(print_lbl, False, False, 0)
        box.pack_end(
            _wrapped_label(
                "deck-for-cmd only copies text. Nothing runs until you paste it in a terminal.",
                css_class="muted-label",
            ),
            False, False, 0,
        )
        self.show_all()

    def chosen_text(self, response: int) -> Optional[str]:
        if response == Gtk.ResponseType.OK:
            return self.command
        if response == RESPONSE_COPY_SAFE:
            return self.safe_command
        if response == RESPONSE_COPY_PRINT_ONLY:
            return self.print_only
        return None


def _tip_expander(title: str, body: str) -> Gtk.Expander:
    expander = Gtk.Expander(label=title)
    lbl = _wrapped_label(body, css_class="muted-label")
    lbl.set_margin_start(18)
    lbl.set_margin_top(4)
    lbl.set_margin_bottom(4)
    expander.add(lbl)
    return expander


def build_glossary() -> Gtk.Widget:
    """Return collapsible tips on Linux concepts and common mistakes."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    for title, tips in (
        ("Linux basics", [(g["term"], g["summary"]) for g in GLOSSARY_ITEMS]),
        ("Common mistakes", sorted(GOTCHA_TIPS.items())),
    ):
        header = _wrapped_label(title, css_class="section-header")
        header.set_margin_top(6)
        box.pack_start(header, False, False, 0)
        for term, body in tips:
            box.pack_start(_tip_expander(term, body), False, False, 0)
    return box
