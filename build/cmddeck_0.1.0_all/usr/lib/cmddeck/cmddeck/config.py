"""Local user configuration management for cmddeck (~/.config/cmddeck/config.json)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional


DEFAULT_CONFIG_DIR = Path.home() / ".config" / "cmddeck"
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


def _ensure_secure_config_dir(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass


def load_config(config_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load user config from ~/.config/cmddeck/config.json, creating defaults if absent."""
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
