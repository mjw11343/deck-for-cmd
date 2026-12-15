"""Comprehensive unit tests for deck-for-cmd config, db, indexer, normalizer, and sudo_auth."""

from __future__ import annotations

import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from deck_for_cmd.config import load_config, save_config
from deck_for_cmd.db import CommandDB
from deck_for_cmd.indexer import (
    _find_cached_tldr_markdown,
    parse_shell_aliases,
    scan_system_commands,
)
from deck_for_cmd.normalizer import normalize_command_structure, record_safe_usage
from deck_for_cmd.sudo_auth import is_sudo_active, lock_sudo_mode, unlock_sudo_mode


class TestConfig(unittest.TestCase):
    def test_load_and_save_permissions_and_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "cfg" / "config.json"
            cfg = load_config(cfg_path)
            self.assertEqual(cfg["sudo_ttl_seconds"], 300)
            self.assertFalse(cfg["type_to_terminal"])
            self.assertTrue(cfg_path.exists())
            self.assertEqual(stat.S_IMODE(cfg_path.parent.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(cfg_path.stat().st_mode), 0o600)

            cfg["type_to_terminal"] = True
            save_config(cfg, cfg_path)
            reloaded = load_config(cfg_path)
            self.assertTrue(reloaded["type_to_terminal"])

    def test_corrupt_json_falls_back_to_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "config.json"
            cfg_path.write_text("{not valid json", encoding="utf-8")
            cfg = load_config(cfg_path)
            self.assertEqual(cfg["sudo_ttl_seconds"], 300)


class TestDBExtended(unittest.TestCase):
    def test_prune_scopes_and_recipe_crud(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = CommandDB(Path(tmpdir) / "deck_for_cmd.db")
            db.upsert_commands(
                [
                    {"name": "oldcmd", "scope": "user"},
                    {"name": "keepcmd", "scope": "user"},
                    {"name": "ufw", "scope": "sudo"},
                ]
            )
            # Re-scan user scope without oldcmd; sudo scope must remain untouched
            db.upsert_commands(
                [{"name": "keepcmd", "scope": "user"}],
                prune_scopes=["user"],
            )
            self.assertIsNone(db.get_command("oldcmd"))
            self.assertIsNotNone(db.get_command("keepcmd"))
            self.assertIsNotNone(db.get_command("ufw"))

            # Sudo gating on search
            self.assertEqual(
                [c["name"] for c in db.search_commands(query="ufw", include_sudo=False)],
                [],
            )
            self.assertEqual(
                [c["name"] for c in db.search_commands(query="ufw", include_sudo=True)],
                ["ufw"],
            )

            # Recipe CRUD
            rid = db.add_recipe("Test Recipe", "echo <msg>", scope="user")
            rec = db.get_recipe(rid)
            self.assertIsNotNone(rec)
            self.assertEqual(rec["title"], "Test Recipe")

            db.update_recipe(rid, "Updated Recipe", "printf %s <msg>", scope="sudo")
            rec2 = db.get_recipe(rid)
            self.assertEqual(rec2["title"], "Updated Recipe")
            self.assertEqual(rec2["scope"], "sudo")

            db.increment_recipe_usage(rid)
            self.assertEqual(db.get_recipe(rid)["use_count"], 1)

            db.delete_recipe(rid)
            self.assertIsNone(db.get_recipe(rid))


class TestIndexerAndNormalizer(unittest.TestCase):
    def test_scan_system_commands_path_and_pruning(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            bin_dir = tmp / "bin"
            sbin_dir = tmp / "sbin"
            bin_dir.mkdir()
            sbin_dir.mkdir()

            for name in ("hello", "rm"):
                p = bin_dir / name
                p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                p.chmod(0o755)

            sudo_p = sbin_dir / "sysadmin_tool"
            sudo_p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            sudo_p.chmod(0o755)

            db = CommandDB(tmp / "deck_for_cmd.db")
            with mock.patch.dict(os.environ, {"PATH": str(bin_dir), "HOME": str(tmp)}), \
                 mock.patch("deck_for_cmd.indexer.SUDO_DIRS", (str(sbin_dir),)), \
                 mock.patch("deck_for_cmd.indexer.lookup_dpkg_owners_batch", return_value={}), \
                 mock.patch("deck_for_cmd.indexer.get_shell_builtins", return_value=["cd"]), \
                 mock.patch("deck_for_cmd.indexer.parse_shell_aliases", return_value={"ll": "ls -la"}):
                count = scan_system_commands(db=db, include_sudo_paths=False, enrich_docs=False)
                self.assertEqual(count, 4)
                self.assertIsNotNone(db.get_command("hello"))
                self.assertEqual(db.get_command("rm")["is_destructive"], 1)
                self.assertIsNone(db.get_command("sysadmin_tool"))

                # Scan with sudo paths included
                count_sudo = scan_system_commands(db=db, include_sudo_paths=True, enrich_docs=False)
                self.assertEqual(count_sudo, 5)
                self.assertEqual(db.get_command("sysadmin_tool")["scope"], "sudo")

                # Remove hello and verify pruning cleans it up
                (bin_dir / "hello").unlink()
                scan_system_commands(db=db, include_sudo_paths=True, enrich_docs=False)
                self.assertIsNone(db.get_command("hello"))

    def test_cached_tldr_and_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            tldr_dir = tmp / ".cache" / "tealdeer" / "tldr-pages" / "pages" / "common"
            tldr_dir.mkdir(parents=True)
            (tldr_dir / "tar.md").write_text("# tar\n> Archiving utility.\n- Create archive:\n`tar -czf a.tar.gz dir`\n", encoding="utf-8")
            (tmp / ".bashrc").write_text(
                "alias ll='ls -la'\nalias gs=\"git status\"\nalias -g G='| grep'\n",
                encoding="utf-8",
            )
            with mock.patch("pathlib.Path.home", return_value=tmp):
                summary = _find_cached_tldr_markdown("tar")
                self.assertIn("Archiving utility", summary)
                aliases = parse_shell_aliases("/bin/bash")
                self.assertEqual(aliases["ll"], "ls -la")
                self.assertEqual(aliases["gs"], "git status")
                self.assertEqual(aliases["G"], "| grep")

    def test_record_usage_basename_and_pem_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = CommandDB(Path(tmpdir) / "deck_for_cmd.db")
            self.assertIsNone(normalize_command_structure("echo -----BEGIN PRIVATE KEY-----"))
            pat = record_safe_usage("/usr/bin/tar -xzvf archive.tar.gz", db)
            self.assertEqual(pat, "/usr/bin/tar -xzvf <arg>")
            structures = db.get_most_used_structures()
            self.assertEqual(structures[0]["name"], "tar")


class TestSudoAuth(unittest.TestCase):
    def test_pkexec_cancel_does_not_reprompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = CommandDB(Path(tmpdir) / "deck_for_cmd.db")
            prompt_called = False

            def prompt_fn(_msg: str) -> str:
                nonlocal prompt_called
                prompt_called = True
                return "secret"

            fake_proc = mock.Mock(returncode=126)
            with mock.patch.dict(os.environ, {"DISPLAY": ":0"}), \
                 mock.patch("shutil.which", return_value="/usr/bin/pkexec"), \
                 mock.patch("subprocess.run", return_value=fake_proc):
                ok = unlock_sudo_mode(db, password_prompt_fn=prompt_fn, ttl_seconds=120)
                self.assertFalse(ok)
                self.assertFalse(prompt_called)
                self.assertFalse(is_sudo_active(db))

    def test_fallback_password_prompt_and_ttl_expiry(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = CommandDB(Path(tmpdir) / "deck_for_cmd.db")
            fake_sudo = mock.Mock(returncode=0)

            with mock.patch.dict(os.environ, {}, clear=True), \
                 mock.patch("shutil.which", return_value="/usr/bin/sudo"), \
                 mock.patch("subprocess.run", return_value=fake_sudo), \
                 mock.patch("deck_for_cmd.sudo_auth.scan_system_commands", return_value=5):
                ok = unlock_sudo_mode(
                    db,
                    password_prompt_fn=lambda _m: "transient-pw",
                    ttl_seconds=60,
                )
                self.assertTrue(ok)
                self.assertTrue(is_sudo_active(db))

            # Expired TTL resets to locked
            db.set_sudo_unlocked_until(int(time.time()) - 10)
            self.assertFalse(is_sudo_active(db))

            # Explicit lock
            db.set_sudo_unlocked_until(int(time.time()) + 60)
            with mock.patch("shutil.which", return_value=None):
                lock_sudo_mode(db)
            self.assertFalse(is_sudo_active(db))


class TestAllCommandsAndCLI(unittest.TestCase):
    def test_unlimited_search_returns_all_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = CommandDB(Path(tmpdir) / "deck_for_cmd.db")
            records = [{"name": f"cmd_{i:04d}", "scope": "user"} for i in range(350)]
            db.upsert_commands(records)
            self.assertEqual(db.count_commands(), 350)
            self.assertEqual(len(db.search_commands(limit=200)), 200)
            self.assertEqual(len(db.search_commands(limit=None)), 350)

    def test_dark_mode_config_and_cli_flags(self) -> None:
        from deck_for_cmd.cli import build_parser

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = load_config(Path(tmpdir) / "config.json")
            self.assertTrue(cfg["dark_mode"])
            self.assertFalse(cfg["keep_above"])
            self.assertTrue(cfg["beginner_mode"])

        parser = build_parser()
        args = parser.parse_args(["--all-commands", "--keep-above"])
        self.assertTrue(args.all_commands)
        self.assertTrue(args.keep_above)
        self.assertTrue(parser.parse_args(["--learn"]).learn)


if __name__ == "__main__":
    unittest.main()
