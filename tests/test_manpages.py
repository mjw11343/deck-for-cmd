"""Unit tests for the manual-page flag parser and the merged flag list."""

from __future__ import annotations

import unittest
from unittest import mock

from deck_for_cmd import manpages
from deck_for_cmd.learning import build_flag_list, get_flag_targets
from deck_for_cmd.manpages import parse_flags


PAGE = """\
DEMO(1)

SYNOPSIS
       demo [-z] file

OPTIONS
       -a, --all
              do not ignore entries
              starting with .

              Second paragraph mentions
              -b in passing.

       -n, --lines=NUM   print NUM lines

       -s
       --silent
              say nothing

       Text about links, unless the option
       -follow is given on the line.

   Subheading
       -E     use regex
       --acls Enable POSIX ACLs.
       --no-acls
              Disable ACLs.

EXAMPLES
       -x     not a real flag
"""


class TestParser(unittest.TestCase):
    def test_layouts(self) -> None:
        entries = parse_flags(PAGE)
        self.assertEqual(
            [e.names for e in entries],
            [("-a", "--all"), ("-n", "--lines"), ("-s", "--silent"), ("-E",), ("--acls",), ("--no-acls",)],
        )
        self.assertEqual(
            entries[0].text,
            "do not ignore entries starting with .\n\nSecond paragraph mentions -b in passing.",
        )
        self.assertEqual(entries[1].header, "-n, --lines=NUM")
        self.assertEqual(entries[1].text, "print NUM lines")

    def test_bash_help_layout(self) -> None:
        entries = parse_flags("cd: cd [-L] [dir]\n    Options:\n      -L\tfollow links\n      -P\tdo not\n")
        self.assertEqual([(e.names, e.text) for e in entries], [(("-L",), "follow links"), (("-P",), "do not")])

    def test_unsafe_names_never_reach_man(self) -> None:
        manpages.get_all_flags.cache_clear()
        with mock.patch.object(manpages, "_run") as run:
            for name in ("", "-k", "<command>", "a b", "../x", "$(id)"):
                self.assertEqual(manpages.get_all_flags(name), ("", ()))
            run.assert_not_called()


class TestFlagList(unittest.TestCase):
    def test_targets_cover_every_command(self) -> None:
        targets = get_flag_targets("sudo -u bob du -sh x/* | sort -h")
        self.assertEqual([t.command for t in targets], ["sudo", "du", "sort"])
        self.assertEqual(targets[1].used, {"-s", "-h"})
        self.assertEqual(get_flag_targets("git commit -m x")[0].subcommand, "commit")

    def test_grouping_and_missing_manual(self) -> None:
        target = get_flag_targets("ls -a")[0]
        infos = build_flag_list(target, parse_flags(PAGE))
        self.assertEqual((infos[0].header, infos[0].group), ("-a, --all", "used"))
        self.assertIn("hidden", infos[0].summary)
        self.assertEqual(infos[-1].group, "more")
        self.assertTrue(build_flag_list(target, []))  # still useful without a manual


if __name__ == "__main__":
    unittest.main()
