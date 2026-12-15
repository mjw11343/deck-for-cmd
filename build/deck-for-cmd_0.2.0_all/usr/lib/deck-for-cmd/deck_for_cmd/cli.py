"""CLI entry point for `deck-for-cmd`."""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from typing import List, Optional

from . import __version__
from .config import DEFAULT_CONFIG_PATH, load_config, migrate_legacy_data
from .db import CommandDB
from .indexer import scan_system_commands
from .normalizer import normalize_command_structure, record_safe_usage
from .sudo_auth import is_sudo_active, lock_sudo_mode, remaining_sudo_seconds, unlock_sudo_mode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="deck-for-cmd",
        description="Native Debian desktop command companion with structure-only history and sudo mode.",
    )
    parser.add_argument("--version", action="version", version=f"deck-for-cmd {__version__}")

    group = parser.add_mutually_exclusive_group()
    group.add_argument("--popup", action="store_true", help="Open Quick Deck pop-up (default)")
    group.add_argument("--explorer", action="store_true", help="Open Search & Recipes Explorer window")
    group.add_argument("--learn", action="store_true", help="Open the beginner 'I want to…' page")
    group.add_argument("--all-commands", action="store_true", help="Open All Commands directory view")
    group.add_argument("--index", action="store_true", help="Refresh system command index")
    group.add_argument("--search", metavar="QUERY", help="Search commands in terminal")
    group.add_argument("--pin", metavar="CMD", help="Pin a command to the Quick Deck")
    group.add_argument("--unpin", metavar="CMD", help="Unpin a command from the Quick Deck")
    group.add_argument("--recipes", action="store_true", help="List saved recipes")
    group.add_argument(
        "--add-recipe",
        nargs=2,
        metavar=("TITLE", "TEMPLATE"),
        help="Add a saved recipe",
    )
    group.add_argument("--delete-recipe", metavar="ID", type=int, help="Delete a recipe by ID")
    group.add_argument("--record", metavar="LINE", help="Record structure-only usage from shell hook")
    group.add_argument("--normalize", metavar="LINE", help="Preview stripped command structure")
    group.add_argument("--sudo-unlock", action="store_true", help="Unlock sudo mode for 5 minutes")
    group.add_argument("--sudo-lock", action="store_true", help="Lock sudo mode immediately")
    group.add_argument("--pause-history", action="store_true", help="Pause usage recording")
    group.add_argument("--resume-history", action="store_true", help="Resume usage recording")
    group.add_argument("--config", action="store_true", help="Print local config path and settings")

    parser.add_argument(
        "--keep-above",
        action="store_true",
        help="Keep Quick Deck window pinned above other windows",
    )
    parser.add_argument("--sudo-scan", action="store_true", help="Include /sbin paths during --index")
    parser.add_argument(
        "--scope",
        choices=("user", "sudo"),
        default="user",
        help="Scope for --add-recipe (default: user)",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    migrate_legacy_data()
    db = CommandDB()

    if args.config:
        cfg = load_config()
        print(f"Config path: {DEFAULT_CONFIG_PATH}")
        print(json.dumps(cfg, indent=2))
        return 0

    if args.normalize is not None:
        norm = normalize_command_structure(args.normalize)
        print(norm or "<redacted>")
        return 0

    if args.record is not None:
        record_safe_usage(args.record, db)
        return 0

    if args.index:
        include_sudo = args.sudo_scan or is_sudo_active(db)
        count = scan_system_commands(db=db, include_sudo_paths=include_sudo, enrich_docs=True)
        print(f"Indexed {count} commands.")
        return 0

    if args.pin:
        db.set_pinned(args.pin, True)
        print(f"Pinned: {args.pin}")
        return 0

    if args.unpin:
        db.set_pinned(args.unpin, False)
        print(f"Unpinned: {args.unpin}")
        return 0

    if args.recipes:
        items = db.get_recipes(include_sudo=is_sudo_active(db), limit=100)
        for r in items:
            print(f"[{r['id']}] ({r['scope']}) {r['title']}: {r['template']}")
        return 0

    if args.add_recipe:
        title, template = args.add_recipe
        rid = db.add_recipe(title=title, template=template, scope=args.scope)
        print(f"Added recipe [{rid}] ({args.scope}): {title}")
        return 0

    if args.delete_recipe is not None:
        db.delete_recipe(args.delete_recipe)
        print(f"Deleted recipe [{args.delete_recipe}].")
        return 0

    if args.pause_history:
        db.set_history_paused(True)
        print("History recording paused.")
        return 0

    if args.resume_history:
        db.set_history_paused(False)
        print("History recording resumed.")
        return 0

    if args.sudo_lock:
        lock_sudo_mode(db)
        print("sudo mode locked.")
        return 0

    if args.sudo_unlock:
        ok = unlock_sudo_mode(
            db,
            password_prompt_fn=lambda prompt: getpass.getpass(prompt + " "),
        )
        if ok:
            rem = remaining_sudo_seconds(db)
            print(f"sudo mode unlocked ({rem}s remaining).")
            return 0
        print("Failed to unlock sudo mode.", file=sys.stderr)
        return 1

    if args.search is not None:
        results = db.search_commands(
            query=args.search, include_sudo=is_sudo_active(db), limit=25
        )
        for item in results:
            summary = item.get("man_summary") or item.get("tldr_summary") or ""
            first_line = summary.splitlines()[0] if summary else ""
            print(f"{item['name']:20s} [{item['scope']:7s}] {first_line}")
        return 0

    # Default GUI launch (--popup, --learn, --explorer, or --all-commands)
    from .ui_app import launch_ui

    if args.all_commands:
        mode = "all"
    elif args.learn:
        mode = "learn"
    elif args.explorer:
        mode = "explorer"
    else:
        mode = "popup"

    return launch_ui(mode=mode, keep_above=args.keep_above)


if __name__ == "__main__":
    raise SystemExit(main())
