"""Structure-only command normalizer & secret guard.

Strips positional arguments and flag values into generic placeholders (<arg>)
while preserving the command name and structural flags, and drops any command
matching sensitive patterns or starting with whitespace before touching SQLite.
"""

from __future__ import annotations

import os
import re
import shlex
from typing import List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from .db import CommandDB


SENSITIVE_PATTERNS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "api-key",
    "private_key",
    "private-key",
    "id_rsa",
    "id_ed25519",
    "sudo -s",
    "sudo -i",
    "sudo su",
    "authorization",
    "bearer ",
    "aws_secret",
    "ghp_",
    "glpat-",
    "sk-",
    "xoxb-",
    "xoxp-",
    "-----begin",
)

ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")


def _strip_sudo_prefix(tokens: List[str]) -> List[str]:
    if not tokens:
        return tokens
    if tokens[0] == "sudo":
        idx = 1
        while idx < len(tokens) and tokens[idx].startswith("-"):
            # Skip flags with values like -u root
            if tokens[idx] in ("-u", "-g", "-C", "-p", "-r", "-t") and idx + 1 < len(tokens):
                idx += 2
            else:
                idx += 1
        return tokens[idx:]
    return tokens


def _collapse_repeated_args(structure: str) -> str:
    tokens = structure.split()
    if not tokens:
        return ""
    collapsed: List[str] = []
    for tok in tokens:
        if tok == "<arg>" and collapsed and collapsed[-1] == "<arg>":
            continue
        collapsed.append(tok)
    return " ".join(collapsed)


def normalize_command_structure(raw_line: str) -> Optional[str]:
    """Convert a raw command string into an argument-stripped structural template.

    Returns None if the line is empty, starts with leading space (privacy convention),
    or matches any sensitive credential/token pattern.
    """
    if not raw_line or raw_line.startswith((" ", "\t")):
        return None

    line = raw_line.strip()
    if not line or line.startswith("#"):
        return None

    lower_line = line.lower()
    for pat in SENSITIVE_PATTERNS:
        if pat in lower_line:
            return None

    try:
        tokens = shlex.split(line, comments=False, posix=True)
    except ValueError:
        # Unclosed quotes; split safely on whitespace without storing raw values
        tokens = line.split()

    # Strip leading inline environment assignments (e.g., FOO=bar cmd ...)
    while tokens and ENV_ASSIGN_RE.match(tokens[0]):
        tokens.pop(0)

    tokens = _strip_sudo_prefix(tokens)
    if not tokens:
        return None

    cmd_name = tokens[0]
    # Preserve existing placeholders like <service_name> when normalizing templates
    structure_parts: List[str] = [cmd_name]

    i = 1
    while i < len(tokens):
        tok = tokens[i]
        if tok in ("|", "||", "&&", ";"):
            structure_parts.append(tok)
            if i + 1 < len(tokens):
                i += 1
                structure_parts.append(tokens[i])
        elif tok.startswith("--"):
            flag = tok.split("=", 1)[0]
            structure_parts.append(flag)
            if "=" in tok:
                structure_parts.append("<arg>")
            elif (i + 1) < len(tokens) and not tokens[i + 1].startswith("-"):
                structure_parts.append("<arg>")
                i += 1
        elif tok.startswith("-") and len(tok) > 1:
            structure_parts.append(tok)
            if (i + 1) < len(tokens) and not tokens[i + 1].startswith("-"):
                structure_parts.append("<arg>")
                i += 1
        elif tok.startswith("<") and tok.endswith(">"):
            structure_parts.append(tok)
        else:
            structure_parts.append("<arg>")
        i += 1

    normalized = " ".join(structure_parts)
    return _collapse_repeated_args(normalized)


def record_safe_usage(raw_line: str, db: "CommandDB") -> Optional[str]:
    """Record structure-only usage count if history tracking is not paused."""
    if db.is_history_paused():
        return None
    pattern = normalize_command_structure(raw_line)
    if not pattern:
        return None
    base_cmd = os.path.basename(pattern.split(" ", 1)[0])
    if not base_cmd:
        return None
    db.increment_command_usage(base_cmd, pattern_example=pattern)
    return pattern
