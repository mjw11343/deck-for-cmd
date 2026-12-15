"""Local user configuration management for deck-for-cmd (~/.config/deck-for-cmd/config.json)."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional


DEFAULT_CONFIG_DIR = Path.home() / ".config" / "deck-for-cmd"
DEFAULT_CONFIG_PATH = DEFAULT_CONFIG_DIR / "config.json"

DEFAULT_CONFIG: Dict[str, Any] = {
    "sudo_ttl_seconds": 300,
    "type_to_terminal": False,
    "max_doc_lookups": 350,
    "popup_width": 620,
    "popup_height": 540,
    "dark_mode": True,
    "keep_above": False,
    "beginner_mode": True,
}


LEGACY_NAME = "cmddeck"  # app name before 0.2.0


def migrate_legacy_data(home: Optional[Path] = None) -> None:
    """Copy settings, pins, notes and recipes saved under the app's old name.

    Runs once: existing data under the new name is never overwritten.
    """
    home = home or Path.home()
    name = DEFAULT_CONFIG_DIR.name

    old_cfg = home / ".config" / LEGACY_NAME / "config.json"
    new_cfg = home / ".config" / name / "config.json"
    old_db = home / ".local" / "share" / LEGACY_NAME / f"{LEGACY_NAME}.db"
    new_db = home / ".local" / "share" / name / f"{name}.db"
    try:
        if old_cfg.is_file() and not new_cfg.exists():
            _ensure_secure_config_dir(new_cfg)
            shutil.copy2(old_cfg, new_cfg)
        if old_db.is_file() and not new_db.exists():
            _ensure_secure_config_dir(new_db)
            # backup() also includes changes still in SQLite's write-ahead log.
            # Copy to a temporary name so a failure cannot leave a partial DB.
            partial = new_db.with_suffix(".partial")
            source = sqlite3.connect(old_db)
            target = sqlite3.connect(partial)
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
            partial.chmod(0o600)
            partial.replace(new_db)
    except (OSError, sqlite3.Error):
        pass  # Start fresh rather than refuse to open.


def _ensure_secure_config_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass


def load_config(config_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load user config from ~/.config/deck-for-cmd/config.json, creating defaults if absent."""
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    cfg = dict(DEFAULT_CONFIG)

    if not path.exists():
        save_config(cfg, path)
        return cfg

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            for key, default_val in DEFAULT_CONFIG.items():
                if key in raw and isinstance(raw[key], type(default_val)):
                    cfg[key] = raw[key]
    except (OSError, json.JSONDecodeError, ValueError):
        pass

    return cfg


def save_config(config: Dict[str, Any], config_path: Optional[Path] = None) -> None:
    """Persist user config with strict 0700 dir / 0600 file permissions."""
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    _ensure_secure_config_dir(path)

    merged = dict(DEFAULT_CONFIG)
    for key in DEFAULT_CONFIG:
        if key in config:
            merged[key] = config[key]

    path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
