"""Read every flag of a command from its manual page.

Only `man` (and bash's `help` for built-ins) is ever run. The command itself is
not, because some programs ignore `--help` and start doing their job instead.
"""

from __future__ import annotations

import os
import re
import subprocess
from functools import lru_cache
from typing import List, NamedTuple, Optional, Tuple


class FlagEntry(NamedTuple):
    names: Tuple[str, ...]  # every spelling, e.g. ("-a", "--all")
    header: str  # as written in the manual, e.g. "-n, --lines=NUM"
    text: str  # full description


# Pages that document options another page only refers to.
_RELATED_PAGES = {"apt": ("apt-get",)}
_SKIPPED_SECTIONS = ("EXAMPLE", "SEE ALSO", "SYNOPSIS", "HISTORY", "BUGS", "AUTHOR")
_SAFE_NAME_RE = re.compile(r"[A-Za-z0-9_\[][\w.+\[-]*\Z")
_FLAG_NAME_RE = re.compile(r"(?<![\w\-\]])-{1,2}[A-Za-z0-9?@#][\w-]*")
_FLAG_LINE_RE = re.compile(r"\s+\[?-{1,2}[A-Za-z0-9?@#\[]")


def _run(argv: List[str]) -> str:
    env = {**os.environ, "MANWIDTH": "100", "LC_ALL": "C.UTF-8", "MANPAGER": "cat", "PAGER": "cat"}
    env.pop("MANOPT", None)
    try:
        proc = subprocess.run(
            argv, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            errors="replace", timeout=15, env=env, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if proc.returncode != 0:
        return ""
    # Drop bold/underline markup in case man keeps it.
    return re.sub(r"\x1b\[[0-9;]*m|.\x08", "", proc.stdout)


def _man(page: str) -> str:
    return _run(["man", "--no-hyphenation", "--no-justification", "-S", "1:8:6", "--", page])


def _bash_help(name: str) -> str:
    return _run(["bash", "-c", 'help -- "$1"', "bash", name])


def parse_flags(page: str) -> List[FlagEntry]:
    """Extract flag descriptions from a rendered manual page."""
    entries: List[FlagEntry] = []
    header, header_indent = "", 0
    body: List[str] = []
    skipping = False
    can_start = True  # wrapped prose can also begin a line with "-x"

    def finish() -> None:
        nonlocal header, body
        if header:
            names = tuple(dict.fromkeys(_FLAG_NAME_RE.findall(header)))
            paragraphs = re.split(r"\n\s*\n", "\n".join(body).strip())
            text = "\n\n".join(" ".join(p.split()) for p in paragraphs if p.strip())
            if names:
                entries.append(FlagEntry(names, header, text))
        header, body = "", []

    for line in page.expandtabs().splitlines():
        starts_here = can_start or bool(header)
        is_heading = re.match(r" {0,4}[^\s-]", line) is not None  # sections and subsections
        can_start = not line.strip() or line.rstrip().endswith(":") or is_heading
        if not line.strip():
            if header:
                body.append("")
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 0:
            finish()
            skipping = line.strip().upper().startswith(_SKIPPED_SECTIONS)
            continue
        if skipping:
            continue

        # A deeper "-x" line belongs to the description being read.
        if starts_here and _FLAG_LINE_RE.match(line) and (not header or indent <= header_indent):
            stacked = header if header and not any(body) and indent == header_indent else ""
            if not stacked:
                finish()
            # "-a, --all    description" puts both on one line.
            first, *rest = re.split(r"\s{2,}", line.strip(), maxsplit=1)
            # A long flag can leave room for only one space: "--acls Enable ACLs".
            tight = re.match(r"(-{1,2}[\w-]+) ([A-Z][a-z]+ .*)", first)
            if tight and not rest:
                first, rest = tight[1], [tight[2]]
            header = f"{stacked}, {first}" if stacked else first
            header_indent, body = indent, rest
        elif header and indent > header_indent:
            body.append(line)
        else:
            finish()
    finish()

    merged: List[FlagEntry] = []
    seen = set()
    for entry in entries:
        if (entry.names, entry.text) not in seen:
            seen.add((entry.names, entry.text))
            merged.append(entry)
    return merged


@lru_cache(maxsize=64)
def get_all_flags(command: str, subcommand: Optional[str] = None) -> Tuple[str, Tuple[FlagEntry, ...]]:
    """Return (manual page name, flags). The name is "" when there is no manual.

    With a subcommand, `git commit` prefers the page `git-commit`.
    """
    if not _SAFE_NAME_RE.match(command):
        return "", ()
    if subcommand and _SAFE_NAME_RE.match(subcommand):
        name = f"{command}-{subcommand}"
        entries = parse_flags(_man(name))
        if entries:
            return name, tuple(entries)

    page = _man(command)
    if not page:
        page = _bash_help(command)
    if not page:
        return "", ()
    entries = parse_flags(page)
    for related in _RELATED_PAGES.get(command, ()):
        known = {n for e in entries for n in e.names}
        entries += [e for e in parse_flags(_man(related)) if not known.intersection(e.names)]
    return command, tuple(entries)
