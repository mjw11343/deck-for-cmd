"""Password-gated sudo mode with transient handling and short session TTL."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from typing import Callable, Optional

from .config import load_config
from .db import CommandDB
from .indexer import scan_system_commands


SUDO_TTL_SECONDS = 300  # 5-minute default session window


def _get_ttl_seconds(ttl_seconds: Optional[int] = None) -> int:
    if ttl_seconds is not None:
        return max(30, int(ttl_seconds))
    cfg = load_config()
    return max(30, int(cfg.get("sudo_ttl_seconds", SUDO_TTL_SECONDS)))


def is_sudo_active(db: CommandDB) -> bool:
    """Check whether the short-lived sudo session window is currently valid."""
    until = db.get_sudo_unlocked_until()
    if until <= 0:
        return False
    if int(time.time()) > until:
        db.set_sudo_unlocked_until(0)
        return False
    return True


def remaining_sudo_seconds(db: CommandDB) -> int:
    until = db.get_sudo_unlocked_until()
    rem = until - int(time.time())
    return max(0, rem)


def lock_sudo_mode(db: CommandDB) -> None:
    """Immediately lock sudo mode and invalidate cached sudo credentials if present."""
    db.set_sudo_unlocked_until(0)
    if shutil.which("sudo"):
        try:
            subprocess.run(
                ["sudo", "-k"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass


def unlock_sudo_mode(
    db: CommandDB,
    password_prompt_fn: Optional[Callable[[str], Optional[str]]] = None,
    allow_pkexec: bool = True,
    ttl_seconds: Optional[int] = None,
) -> bool:
    """Unlock sudo mode via graphical Polkit (pkexec) or a transient password prompt.

    Passwords are never logged, stored on disk, or retained in memory after validation.
    """
    ttl = _get_ttl_seconds(ttl_seconds)
    has_display = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))

    # Option A: Graphical Polkit prompt (preferred on desktop sessions)
    if allow_pkexec and has_display and shutil.which("pkexec"):
        try:
            proc = subprocess.run(
                ["pkexec", "/usr/bin/true"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30.0,
                check=False,
            )
            if proc.returncode == 0:
                scan_system_commands(db=db, include_sudo_paths=True)
                db.set_sudo_unlocked_until(int(time.time()) + ttl)
                return True
            if proc.returncode == 126:
                # User explicitly cancelled/dismissed Polkit prompt; do not re-prompt.
                return False
        except (OSError, subprocess.TimeoutExpired):
            pass

    # Option B: Transient password prompt piped to `sudo -S -v`
    if password_prompt_fn is None:
        return False

    password: Optional[str] = password_prompt_fn("Enter sudo password for deck-for-cmd:")
    if not password:
        return False

    try:
        proc = subprocess.run(
            ["sudo", "-S", "-k", "-v"],
            input=password + "\n",
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=10.0,
            check=False,
        )
        if proc.returncode == 0:
            scan_system_commands(db=db, include_sudo_paths=True)
            db.set_sudo_unlocked_until(int(time.time()) + ttl)
            return True
        return False
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        password = None
