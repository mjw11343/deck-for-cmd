"""Unit tests for deck-for-cmd structure-only normalizer and SQLite store."""

import tempfile
import unittest
from pathlib import Path

from deck_for_cmd.db import CommandDB
from deck_for_cmd.normalizer import normalize_command_structure, record_safe_usage


class TestNormalizerAndDB(unittest.TestCase):
    def test_strips_positional_and_flag_values(self) -> None:
        self.assertEqual(
            normalize_command_structure("tar -xzvf archive.tar.gz -C /tmp/out"),
            "tar -xzvf <arg> -C <arg>",
        )
        self.assertEqual(
            normalize_command_structure("journalctl -u nginx.service -n 50 --no-pager"),
            "journalctl -u <arg> -n <arg> --no-pager",
        )

    def test_collapses_repeated_positional_args(self) -> None:
        self.assertEqual(
            normalize_command_structure("rm -rf /tmp/a /tmp/b /tmp/c"),
            "rm -rf <arg>",
        )

    def test_redacts_secrets_and_leading_space(self) -> None:
        self.assertIsNone(normalize_command_structure(" echo secret"))
        self.assertIsNone(normalize_command_structure("curl -H 'Authorization: Bearer xyz' https://api.example.com"))
        self.assertIsNone(normalize_command_structure("export API_KEY=12345"))

    def test_db_preserves_user_pins_across_reindex(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = CommandDB(Path(tmpdir) / "deck_for_cmd.db")
            db.upsert_commands([{"name": "tar", "scope": "user", "man_summary": "archive utility"}])
            db.set_pinned("tar", True)
            db.update_user_metadata("tar", user_note="Backup helper", custom_template="tar -czvf <out>.tar.gz <dir>")

            # Re-index system command metadata
            db.upsert_commands([{"name": "tar", "scope": "user", "tldr_summary": "tldr tar"}])
            cmd = db.get_command("tar")
            self.assertIsNotNone(cmd)
            self.assertEqual(cmd["pinned"], 1)
            self.assertEqual(cmd["user_note"], "Backup helper")
            self.assertEqual(cmd["tldr_summary"], "tldr tar")

    def test_pause_history_blocks_recording(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = CommandDB(Path(tmpdir) / "deck_for_cmd.db")
            db.set_history_paused(True)
            self.assertIsNone(record_safe_usage("ls -la /home/user", db))
            self.assertEqual(db.get_most_used_structures(), [])


if __name__ == "__main__":
    unittest.main()
