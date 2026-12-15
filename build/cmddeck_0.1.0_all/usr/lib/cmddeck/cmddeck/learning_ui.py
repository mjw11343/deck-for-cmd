"""GTK 3 widgets for cmddeck's beginner teaching features.

Nothing in this module runs a command: it explains text and returns the text
the user chose, leaving clipboard handling to the calling window.
"""

from __future__ import annotations

from typing import Optional

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

from .learning import (
    GLOSSARY_ITEMS,
    GOTCHA_TIPS,
    explain_command_tokens,
    get_gotcha_tips,
    get_impact_and_safe_alternative,
    get_print_only_command,
)


RESPONSE_COPY_SAFE = 1
RESPONSE_COPY_PRINT_ONLY = 2


LEARNING_DARK_CSS = """
button.pill { font-family: monospace; padding: 2px 9px; border-radius: 12px; min-height: 0; }
button.pill-command { color: #7dd3fc; border-color: #0369a1; }
button.pill-sudo { color: #fbbf24; border-color: #b45309; }
button.pill-flag { color: #c4b5fd; border-color: #6d28d9; }
button.pill-placeholder { color: #86efac; border-color: #15803d; }
button.pill-operator { color: #f9a8d4; border-color: #be185d; }
button.pill:checked { background-color: #2563eb; border-color: #60a5fa; color: #ffffff; }
.impact { border-radius: 8px; padding: 8px 10px; border: 1px solid #334155; background-color: #1e293b; }
.impact-caution { background-color: #2e1d05; border-color: #b45309; }
.impact-danger { background-color: #350c0c; border-color: #dc2626; }
.essential-tag { color: #4ade80; font-size: 0.85em; }
"""

LEARNING_LIGHT_CSS = """
button.pill { font-family: monospace; padding: 2px 9px; border-radius: 12px; min-height: 0; }
button.pill-command { color: #0369a1; border-color: #7dd3fc; }
button.pill-sudo { color: #92400e; border-color: #f59e0b; }
button.pill-flag { color: #6d28d9; border-color: #c4b5fd; }
button.pill-placeholder { color: #166534; border-color: #86efac; }
button.pill-operator { color: #9d174d; border-color: #f9a8d4; }
button.pill:checked { background-color: #2563eb; border-color: #1d4ed8; color: #ffffff; }
.impact { border-radius: 8px; padding: 8px 10px; border: 1px solid #cbd5e1; background-color: #f1f5f9; }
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

        tips = get_gotcha_tips(text)
        self.gotcha_label.set_text("Common mistake: " + "\n".join(tips) if tips else "")
        self.gotcha_label.set_visible(bool(tips))
        self.gotcha_label.set_no_show_all(not tips)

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
                "cmddeck only copies text. Nothing runs until you paste it in a terminal.",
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
