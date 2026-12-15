"""System command discovery and tldr/whatis enrichment for deck-for-cmd."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .config import load_config, migrate_legacy_data
from .db import CommandDB


SUDO_DIRS = ("/sbin", "/usr/sbin", "/usr/local/sbin")

DESTRUCTIVE_COMMANDS = {
    "rm",
    "dd",
    "mkfs",
    "mkfs.ext4",
    "mkfs.btrfs",
    "mkfs.vfat",
    "mkfs.xfs",
    "fdisk",
    "parted",
    "gdisk",
    "wipefs",
    "shred",
    "chmod",
    "chown",
    "shutdown",
    "reboot",
    "poweroff",
    "halt",
    "kill",
    "killall",
    "pkill",
    "iptables",
    "nft",
    "ufw",
    "lvremove",
    "vgremove",
    "pvremove",
}

BASH_BUILTINS = (
    "alias",
    "bg",
    "bind",
    "builtin",
    "cd",
    "command",
    "declare",
    "dirs",
    "disown",
    "echo",
    "enable",
    "eval",
    "exec",
    "exit",
    "export",
    "fg",
    "getopts",
    "hash",
    "history",
    "jobs",
    "kill",
    "let",
    "local",
    "popd",
    "printf",
    "pushd",
    "pwd",
    "read",
    "readonly",
    "return",
    "set",
    "shift",
    "shopt",
    "source",
    "suspend",
    "test",
    "times",
    "trap",
    "type",
    "typeset",
    "ulimit",
    "umask",
    "unalias",
    "unset",
    "wait",
)


def is_destructive_command(name_or_target: str) -> bool:
    tokens = name_or_target.strip().split()
    if not tokens:
        return False
    base = os.path.basename(tokens[0])
    if base == "sudo" and len(tokens) > 1:
        base = os.path.basename(tokens[1])
    if base in DESTRUCTIVE_COMMANDS or base.startswith("mkfs."):
        return True
    if "rm -rf" in name_or_target or "dd if=" in name_or_target:
        return True
    return False


def _run_quiet(cmd: List[str], timeout: float = 2.0) -> Tuple[bool, str]:
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode == 0, proc.stdout
    except (OSError, subprocess.TimeoutExpired):
        return False, ""


def lookup_dpkg_owners_batch(paths: List[str]) -> Dict[str, str]:
    """Batch-resolve binary paths to Debian packages via `dpkg -S` for speed."""
    owners: Dict[str, str] = {}
    if not paths or not shutil.which("dpkg"):
        return owners

    chunk_size = 200
    for i in range(0, len(paths), chunk_size):
        chunk = paths[i : i + chunk_size]
        _, stdout = _run_quiet(["dpkg", "-S", *chunk], timeout=8.0)
        for line in stdout.splitlines():
            if ":" not in line:
                continue
            pkg_part, path_part = line.split(":", 1)
            pkg_name = pkg_part.split(",")[0].strip()
            resolved_path = path_part.strip()
            owners[resolved_path] = pkg_name
    return owners


def _extract_tldr_short(raw_output: str, max_lines: int = 8) -> str:
    lines = [ln.rstrip() for ln in raw_output.splitlines() if ln.strip()]
    return "\n".join(lines[:max_lines])


WHATIS_LINE_RE = re.compile(r"^(\S+)\s+\(([^)]+)\)\s+-\s+(.*)$")


def _find_cached_tldr_markdown(cmd_name: str) -> Optional[str]:
    """Read local tealdeer/tldr markdown cache directly without network calls."""
    home = Path.home()
    candidates = [
        home / ".cache" / "tealdeer" / "tldr-pages" / "pages",
        home / ".local" / "share" / "tealdeer" / "tldr-pages" / "pages",
        home / ".cache" / "tldr" / "pages",
        Path("/usr/share/tldr/pages"),
    ]
    for root in candidates:
        if not root.is_dir():
            continue
        for platform in ("linux", "common"):
            md_path = root / platform / f"{cmd_name}.md"
            if md_path.is_file():
                try:
                    text = md_path.read_text(encoding="utf-8", errors="ignore")
                    return _extract_tldr_short(text, max_lines=8)
                except OSError:
                    continue
    return None


def fetch_tldr_short(cmd_name: str, allow_cli: bool = True) -> Optional[str]:
    cached = _find_cached_tldr_markdown(cmd_name)
    if cached:
        return cached
    if not allow_cli or not shutil.which("tldr"):
        return None
    ok, stdout = _run_quiet(["tldr", "--offline", cmd_name], timeout=1.5)
    if not ok or not stdout.strip():
        ok, stdout = _run_quiet(["tldr", cmd_name], timeout=1.5)
    if ok and stdout.strip():
        return _extract_tldr_short(stdout, max_lines=8)
    return None


def fetch_whatis_short(cmd_name: str) -> Optional[str]:
    if not shutil.which("whatis"):
        return None
    ok, stdout = _run_quiet(["whatis", cmd_name], timeout=1.0)
    if ok and stdout.strip():
        first_line = stdout.splitlines()[0].strip()
        if " - " in first_line:
            return first_line.split(" - ", 1)[1].strip()
        return first_line
    return None


def fetch_whatis_batch() -> Dict[str, str]:
    """Load all system whatis summaries in a single call, preferring sections 1/8."""
    summaries: Dict[str, str] = {}
    priorities: Dict[str, int] = {}
    if not shutil.which("whatis"):
        return summaries

    try:
        proc = subprocess.run(
            ["whatis", "-w", "*"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5.0,
            check=False,
        )
        stdout = proc.stdout
    except (OSError, subprocess.TimeoutExpired):
        return summaries

    for line in stdout.splitlines():
        m = WHATIS_LINE_RE.match(line.strip())
        if not m:
            continue
        name, section, desc = m.group(1), m.group(2), m.group(3).strip()
        if not desc:
            continue
        # Prefer user/admin command sections (1, 8) over config/library sections (5, 3, etc.)
        prio = 2 if section.startswith("1") else (1 if section.startswith("8") else 0)
        if name not in summaries or prio > priorities[name]:
            summaries[name] = desc
            priorities[name] = prio
    return summaries


def get_shell_builtins(shell_path: str) -> List[str]:
    shell_name = os.path.basename(shell_path or "bash")
    if shell_name in ("bash", "sh"):
        ok, stdout = _run_quiet([shell_path, "-c", "compgen -b"], timeout=1.5)
        if ok and stdout.strip():
            return sorted(set(stdout.splitlines()))
    elif shell_name == "zsh":
        ok, stdout = _run_quiet([shell_path, "-c", "print -l ${(k)builtins}"], timeout=1.5)
        if ok and stdout.strip():
            return sorted(set(stdout.splitlines()))
    return list(BASH_BUILTINS)


def parse_shell_aliases(shell_path: str) -> Dict[str, str]:
    aliases: Dict[str, str] = {}
    rc_candidates = [
        Path.home() / ".bash_aliases",
        Path.home() / ".bashrc",
        Path.home() / ".zshrc",
    ]
    for rc_file in rc_candidates:
        if not rc_file.is_file():
            continue
        try:
            for line in rc_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                stripped = line.strip()
                if not stripped.startswith("alias "):
                    continue
                body = stripped[len("alias ") :].strip()
                # Handle zsh flags like `alias -g ...` or `alias -s ...`
                if body.startswith("-") and " " in body:
                    body = body.split(" ", 1)[1].strip()
                if "=" not in body:
                    continue
                name, target = body.split("=", 1)
                name = name.strip()
                target = target.strip()
                if len(target) >= 2 and target[0] == target[-1] and target[0] in ("'", '"'):
                    target = target[1:-1]
                if name and target:
                    aliases[name] = target
        except OSError:
            continue
    return aliases


def scan_system_commands(
    db: Optional[CommandDB] = None,
    include_sudo_paths: bool = False,
    enrich_docs: bool = True,
    max_doc_lookups: Optional[int] = None,
) -> int:
    """Scan PATH (and sbin when requested), builtins, and aliases into SQLite."""
    db = db or CommandDB()
    if max_doc_lookups is None:
        max_doc_lookups = int(load_config().get("max_doc_lookups", 350))
    now_ts = int(time.time())

    env_path = os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")
    user_dirs = [d for d in env_path.split(":") if d]
    sudo_dirs = list(SUDO_DIRS) if include_sudo_paths else []

    seen_dirs: List[str] = []
    for d in user_dirs + sudo_dirs:
        if d not in seen_dirs:
            seen_dirs.append(d)

    user_dir_set = set(user_dirs)
    sudo_dir_set = set(sudo_dirs)

    discovered: Dict[str, Dict] = {}
    binary_paths: List[str] = []

    for directory in seen_dirs:
        if not os.path.isdir(directory):
            continue
        try:
            entries = sorted(os.listdir(directory))
        except OSError:
            continue
        for entry in entries:
            if entry in discovered:
                continue
            full_path = os.path.join(directory, entry)
            if os.path.isfile(full_path) and os.access(full_path, os.X_OK):
                is_sudo_only = (directory in sudo_dir_set) and (directory not in user_dir_set)
                discovered[entry] = {
                    "name": entry,
                    "scope": "sudo" if is_sudo_only else "user",
                    "binary_path": full_path,
                    "package_name": None,
                    "tldr_summary": None,
                    "man_summary": None,
                    "is_destructive": is_destructive_command(entry),
                    "last_indexed": now_ts,
                }
                binary_paths.append(full_path)

    pkg_map = lookup_dpkg_owners_batch(binary_paths)
    for item in discovered.values():
        bpath = item.get("binary_path")
        if bpath and bpath in pkg_map:
            item["package_name"] = pkg_map[bpath]

    shell_path = os.environ.get("SHELL", "/bin/bash")
    for builtin_name in get_shell_builtins(shell_path):
        if builtin_name not in discovered:
            discovered[builtin_name] = {
                "name": builtin_name,
                "scope": "builtin",
                "binary_path": None,
                "package_name": "shell-builtin",
                "tldr_summary": None,
                "man_summary": f"Shell builtin ({os.path.basename(shell_path)})",
                "is_destructive": is_destructive_command(builtin_name),
                "last_indexed": now_ts,
            }

    for alias_name, alias_target in parse_shell_aliases(shell_path).items():
        discovered[alias_name] = {
            "name": alias_name,
            "scope": "alias",
            "binary_path": None,
            "package_name": "shell-alias",
            "tldr_summary": None,
            "man_summary": f"Alias for: {alias_target}",
            "is_destructive": is_destructive_command(alias_target),
            "last_indexed": now_ts,
        }

    if enrich_docs:
        cached_docs = db.get_command_doc_cache()
        whatis_map = fetch_whatis_batch()
        has_tldr_cli = bool(shutil.which("tldr"))
        cli_lookups = 0

        for cmd in discovered.values():
            name = cmd["name"]
            prev_tldr, prev_man = cached_docs.get(name, (None, None))
            cmd["tldr_summary"] = prev_tldr or _find_cached_tldr_markdown(name)
            cmd["man_summary"] = cmd["man_summary"] or prev_man or whatis_map.get(name)

            if not cmd["tldr_summary"] and has_tldr_cli and cli_lookups < max_doc_lookups:
                cmd["tldr_summary"] = fetch_tldr_short(name, allow_cli=True)
                cli_lookups += 1

    records = list(discovered.values())
    prune_scopes = ["user", "builtin", "alias"]
    if include_sudo_paths:
        prune_scopes.append("sudo")
    db.upsert_commands(records, prune_scopes=prune_scopes)
    return len(records)


def main(argv: Optional[List[str]] = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    quiet = "--quiet" in args
    sudo_scan = "--sudo-scan" in args
    no_docs = "--no-docs" in args

    # When invoked by root via apt DPkg::Post-Invoke hook, skip per-user DB writes
    # unless explicitly running --sudo-scan, and write a system stamp for user sessions.
    if os.geteuid() == 0 and not sudo_scan:
        stamp_dir = Path("/var/lib/deck-for-cmd")
        try:
            stamp_dir.mkdir(parents=True, exist_ok=True)
            (stamp_dir / "last_apt_refresh").write_text(str(int(time.time())), encoding="utf-8")
        except OSError:
            pass
        return 0

    migrate_legacy_data()
    db = CommandDB()
    count = scan_system_commands(
        db=db,
        include_sudo_paths=sudo_scan,
        enrich_docs=not no_docs,
    )
    if not quiet:
        print(f"deck-for-cmd: indexed {count} commands.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
