"""Tests for the rename migration, shortcut handling and app-search entry."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from deck_for_cmd.config import migrate_legacy_data
from deck_for_cmd.db import CommandDB
from deck_for_cmd.desktop_setup import parse_accelerator


ROOT = Path(__file__).resolve().parent.parent

SETTINGS_SCRIPT = """
from deck_for_cmd import desktop_setup as d
shell, media = d._settings("org.gnome.shell"), d._settings(d.MEDIA_KEYS)
if shell is None or media is None:
    print("SKIP"); raise SystemExit
shell.set_strv("enabled-extensions", ["other@x", d.LEGACY_UUID])
old = d._settings(d.CUSTOM_KEY, d.LEGACY_SHORTCUT_PATH)
old.set_string("binding", "<Super><Shift>space")
media.set_strv("custom-keybindings", ["/keep/", d.LEGACY_SHORTCUT_PATH])
d.main(["--post-install"])
assert shell.get_strv("enabled-extensions") == ["other@x", d.EXTENSION_UUID]
assert media.get_strv("custom-keybindings") == ["/keep/", d.SHORTCUT_PATH]
new = d._settings(d.CUSTOM_KEY, d.SHORTCUT_PATH)
assert new.get_string("binding") == d.DEFAULT_SHORTCUT, "clashing key was kept"
assert d.main(["--shortcut", "<Shift><Super>space"]) == 1
d.main(["--remove"])
assert shell.get_strv("enabled-extensions") == ["other@x"]
assert media.get_strv("custom-keybindings") == ["/keep/"]
print("OK")
"""


class TestDesktop(unittest.TestCase):
    def test_accelerators_compare_equal(self) -> None:
        self.assertEqual(parse_accelerator("<Shift><Super>D"), parse_accelerator("<Super><Shift>d"))
        self.assertNotEqual(parse_accelerator("<Super>d"), parse_accelerator("<Super><Shift>d"))

    def test_gnome_settings_round_trip(self) -> None:
        # The in-memory backend keeps this away from the real desktop settings.
        env = {**os.environ, "GSETTINGS_BACKEND": "memory", "PYTHONPATH": str(ROOT)}
        out = subprocess.run(
            [sys.executable, "-c", SETTINGS_SCRIPT], env=env, capture_output=True, text=True
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        if "SKIP" in out.stdout:
            self.skipTest("GNOME schemas not installed")

    def test_old_data_is_copied_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            old = home / ".local/share/cmddeck/cmddeck.db"
            CommandDB(old).set_pinned("tar", True)
            (home / ".config/cmddeck").mkdir(parents=True)
            (home / ".config/cmddeck/config.json").write_text("{}")
            migrate_legacy_data(home)
            new = CommandDB(home / ".local/share/deck-for-cmd/deck-for-cmd.db")
            self.assertEqual([c["name"] for c in new.get_pinned_commands()], ["tar"])
            self.assertTrue((home / ".config/deck-for-cmd/config.json").exists())

            new.set_pinned("tar", False)
            migrate_legacy_data(home)
            self.assertEqual(new.get_pinned_commands(), [])
            self.assertTrue(old.exists())

    def test_app_search_for_cmd_ranks_terminal_first(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            apps = Path(tmp) / "applications"
            apps.mkdir()
            entry = (ROOT / "packaging/deck-for-cmd.desktop").read_text(encoding="utf-8")
            entry = entry.replace("/usr/lib/deck-for-cmd/launcher", str(ROOT / "packaging/launcher"))
            (apps / "deck.desktop").write_text(entry, encoding="utf-8")
            (apps / "term.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=Terminal\nExec=/bin/sh\nKeywords=cmd;\n"
            )
            env = {**os.environ, "XDG_DATA_DIRS": tmp, "XDG_DATA_HOME": f"{tmp}/none"}
            code = "from gi.repository import Gio\nfor q in ('cmd', 'deck'): print(Gio.DesktopAppInfo.search(q)[0])"
            out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
            self.assertEqual(out.stdout.splitlines(), ["['term.desktop']", "['deck.desktop']"], out.stderr)


if __name__ == "__main__":
    unittest.main()
