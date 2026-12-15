"""Unit tests for the beginner teaching helpers."""

from __future__ import annotations

import subprocess
import unittest

from deck_for_cmd import learning
from deck_for_cmd.indexer import DESTRUCTIVE_COMMANDS
from deck_for_cmd.learning import (
    ESSENTIAL_COMMANDS,
    EXAMPLE_COMMANDS,
    STARTER_PACKS,
    explain_command_tokens,
    get_gotcha_tips,
    get_impact_and_safe_alternative as impact,
    get_print_only_command,
    get_value_hint,
    is_beginner_friendly_command,
    search_starters,
)


def pills(text: str) -> list:
    return [(p["token"], p["kind"]) for p in explain_command_tokens(text)]


def meanings(text: str) -> dict:
    return {p["token"]: p["meaning"] for p in explain_command_tokens(text)}


def safe(text: str, **kw: object) -> str:
    result = impact(text, **kw)
    assert result is not None, text
    return result["safe_command"]


class TestContent(unittest.TestCase):
    def test_essentials_are_a_short_fully_documented_list(self) -> None:
        self.assertTrue(40 <= len(ESSENTIAL_COMMANDS) <= 60, len(ESSENTIAL_COMMANDS))
        self.assertEqual(ESSENTIAL_COMMANDS, set(EXAMPLE_COMMANDS))
        self.assertEqual(ESSENTIAL_COMMANDS - set(learning.COMMAND_SUMMARIES), set())

    def test_every_shipped_flag_has_a_specific_meaning(self) -> None:
        shipped = list(EXAMPLE_COMMANDS.values())
        shipped += [i["template"] for pack in STARTER_PACKS for i in pack["items"]]
        for text in shipped:
            for p in explain_command_tokens(text):
                with self.subTest(command=text, token=p["token"]):
                    self.assertNotIn("see 'man", p["meaning"])
                    self.assertNotIn("check 'man", p["meaning"])
                    self.assertNotIn("The program to run", p["meaning"])

    def test_search_starters(self) -> None:
        self.assertEqual(search_starters("why is my disk full?")[0]["template"], "df -h")
        self.assertEqual(
            len(search_starters("")), sum(len(p["items"]) for p in STARTER_PACKS)
        )
        self.assertEqual(search_starters("zzz-nothing"), [])


class TestBeginnerFilter(unittest.TestCase):
    def test_hides_internals_but_keeps_the_users_own(self) -> None:
        friendly = is_beginner_friendly_command
        self.assertTrue(friendly({"name": "ls", "scope": "user"}))
        self.assertFalse(friendly({"name": "dh_install", "scope": "user"}))
        self.assertFalse(friendly({"name": "pvck", "scope": "sudo"}))
        self.assertTrue(friendly({"name": "dh_install", "scope": "user", "pinned": 1}))
        self.assertTrue(friendly({"name": "pvck", "scope": "sudo", "use_count": 2}))
        self.assertTrue(friendly({"name": "ll", "scope": "alias"}))


class TestBreakdown(unittest.TestCase):
    def test_bundled_flags_become_separate_pills(self) -> None:
        self.assertEqual(
            pills("tar -xzvf <file>"),
            [("tar", "command"), ("-x", "flag"), ("-z", "flag"), ("-v", "flag"),
             ("-f", "flag"), ("<file>", "placeholder")],
        )
        self.assertEqual(pills("tar xzf a.tgz")[1:4], [("-x", "flag"), ("-z", "flag"), ("-f", "flag")])

    def test_word_style_options_are_not_split(self) -> None:
        self.assertEqual(pills("ip -brief addr")[1], ("-brief", "flag"))
        self.assertEqual(pills("find . -iname '*.log'")[2], ("-iname", "flag"))

    def test_flag_values_and_quotes(self) -> None:
        m = meanings("journalctl -u <service_name> -n 50")
        self.assertIn("Value for -u", m["<service_name>"])
        self.assertIn("Value for -n", m["50"])
        self.assertIn(("'*<filename>*'", "placeholder"), pills("find . -iname '*<filename>*'"))

    def test_commands_after_pipes_sudo_and_exec(self) -> None:
        p = pills("sudo -u bob du -s x/* | sort -h")
        self.assertEqual(p[0], ("sudo", "sudo"))
        self.assertIn(("du", "command"), p)
        self.assertIn(("|", "operator"), p)
        self.assertIn(("sort", "command"), p)
        m = meanings("find . -type f -exec ls -lh {} +")
        self.assertIn("List directory", m["ls"])
        self.assertIn("Ends -exec", m["+"])
        self.assertIn("once per file", meanings(r"find . -exec ls {} \;")[r"\;"])

    def test_redirects_versus_placeholders(self) -> None:
        self.assertEqual(
            pills("cat < in.txt 2>&1 > <out>"),
            [("cat", "command"), ("<", "operator"), ("in.txt", "arg"), ("2>&1", "operator"),
             (">", "operator"), ("<out>", "placeholder")],
        )

    def test_malformed_input_does_not_crash(self) -> None:
        for text in ("", "   ", "echo 'unclosed", "|", "sudo", "&& ls", "ls >", "-", "a=b"):
            with self.subTest(text=text):
                explain_command_tokens(text)
                impact(text)
                get_gotcha_tips(text)


class TestImpact(unittest.TestCase):
    def test_every_caution_command_has_its_own_warning(self) -> None:
        for name in DESTRUCTIVE_COMMANDS:
            with self.subTest(name=name):
                result = impact(f"{name} something other")
                self.assertIsNotNone(result)
                self.assertIn(result["level"], ("caution", "danger"))

    def test_safe_versions_keep_every_target_and_its_quotes(self) -> None:
        self.assertEqual(safe("rm -rf a 'b c'"), "ls -la -- a 'b c'")
        self.assertEqual(safe('mv "my file" new'), 'ls -ld -- "my file" new')
        self.assertEqual(safe("chmod 644 a b"), "ls -ld -- a b")
        self.assertEqual(safe("chmod -x run.sh"), "ls -ld -- run.sh")
        self.assertEqual(safe("chmod -R 755 site"), "ls -ld -- site")
        self.assertEqual(safe("rm -- -odd"), "ls -la -- -odd")

    def test_safe_versions_per_command(self) -> None:
        for text, expected in {
            "rsync -a src/ dst/": "rsync --dry-run -v -a src/ dst/",
            "kill -9 1234": "ps -o pid,user,args -p 1234",
            "pkill -f my-app": "pgrep -a -f my-app",
            "sudo iptables -F": "sudo iptables -L -n -v",
            "sudo apt install vim": "apt -s install vim",
            "sudo systemctl restart ssh": "systemctl status ssh --no-pager",
            "find . -name '*.tmp' -delete": "find . -name '*.tmp'",
            "find . -type f -exec rm {} +": "find . -type f",
            "ls *.log | xargs rm": "ls *.log",
            "curl -fsSL https://x.test/i.sh | sh": "curl -fsSL https://x.test/i.sh | less",
            "echo hi > notes.txt": "ls -l -- notes.txt",
        }.items():
            with self.subTest(text=text):
                self.assertEqual(safe(text), expected)

    def test_later_commands_in_a_chain_are_checked(self) -> None:
        self.assertEqual(
            safe("systemctl daemon-reload && systemctl restart <service_name>"),
            "systemctl status <service_name> --no-pager",
        )
        result = impact("cd /tmp && rm -rf build")
        self.assertEqual(result["level"], "danger")

    def test_read_only_uses_are_not_flagged(self) -> None:
        for text in (
            "ls -la", "ufw status verbose", "iptables -L", "apt list --upgradable",
            "apt -s install vim", "rsync -avn a b", "mv -i a b", "fdisk -l",
            "systemctl status ssh", "ls 2>/dev/null", "find . -type f -exec ls -lh {} +",
        ):
            with self.subTest(text=text):
                self.assertIsNone(impact(text))

    def test_sudo_and_catalog_flags(self) -> None:
        self.assertEqual(impact("sudo apt update")["level"], "info")
        self.assertEqual(impact("ufw status", scope="sudo")["level"], "info")
        self.assertIn("root", impact("sudo rm x")["impact"])
        self.assertEqual(impact("my-alias", flagged=True)["level"], "caution")

    def test_safe_version_never_runs_a_substitution(self) -> None:
        self.assertEqual(safe("rm $(cat list)"), "echo 'rm $(cat list)'")
        self.assertTrue(safe("cp a b && ls | xargs rm").startswith("echo "))

    def test_print_only_really_only_prints(self) -> None:
        self.assertEqual(get_print_only_command("rm *.log"), "echo rm *.log")
        for text in ("touch $(echo bad)", "rm a; rm b", "ls > f", "it's | x", "x `id`"):
            with self.subTest(text=text):
                out = subprocess.run(
                    ["sh", "-c", get_print_only_command(text)],
                    capture_output=True, text=True, check=True,
                ).stdout
                self.assertEqual(out.rstrip("\n"), text)


class TestTips(unittest.TestCase):
    def test_gotchas_follow_sudo_and_pipes(self) -> None:
        self.assertEqual(len(get_gotcha_tips("sudo rm x | grep y | grep z")), 2)
        self.assertEqual(get_gotcha_tips("pwd"), [])

    def test_space_hint_only_when_unquoted(self) -> None:
        self.assertIsNotNone(get_value_hint("ls <dir>", "dir", "My Files"))
        self.assertIsNone(get_value_hint("ls <dir>", "dir", "'My Files'"))
        self.assertIsNone(get_value_hint("grep '<text>' f", "text", "two words"))
        self.assertIsNone(get_value_hint("ls <dir>", "dir", "Docs"))


if __name__ == "__main__":
    unittest.main()
