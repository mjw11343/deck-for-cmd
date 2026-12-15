"""SQLite storage layer for deck-for-cmd.

Separates system-discovered commands from user-owned data (pins, notes,
templates, recipes, and structure-only usage metrics) so apt/dpkg re-scans
never overwrite user customizations.
"""

from __future__ import annotations

from contextlib import contextmanager
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple


DEFAULT_DATA_DIR = Path.home() / ".local" / "share" / "deck-for-cmd"
DEFAULT_DB_PATH = DEFAULT_DATA_DIR / "deck-for-cmd.db"


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS commands (
    name TEXT PRIMARY KEY,
    scope TEXT NOT NULL DEFAULT 'user',         -- 'user' | 'sudo' | 'builtin' | 'alias'
    binary_path TEXT,
    package_name TEXT,
    tldr_summary TEXT,
    man_summary TEXT,
    is_destructive INTEGER NOT NULL DEFAULT 0,
    last_indexed INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS user_commands (
    command_name TEXT PRIMARY KEY,
    pinned INTEGER NOT NULL DEFAULT 0,
    user_note TEXT NOT NULL DEFAULT '',
    custom_template TEXT,
    example_structure TEXT,
    use_count INTEGER NOT NULL DEFAULT 0,
    last_used INTEGER
);

CREATE TABLE IF NOT EXISTS recipes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    template TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'user',         -- 'user' | 'sudo'
    use_count INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS runtime_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    history_paused INTEGER NOT NULL DEFAULT 0,
    sudo_unlocked_until INTEGER NOT NULL DEFAULT 0
);

INSERT OR IGNORE INTO runtime_state (id, history_paused, sudo_unlocked_until)
VALUES (1, 0, 0);

CREATE INDEX IF NOT EXISTS idx_commands_scope ON commands(scope);
CREATE INDEX IF NOT EXISTS idx_user_commands_pinned ON user_commands(pinned, use_count DESC);
"""


DEFAULT_RECIPES = [
    ("Inspect systemd service logs", "journalctl -u <service_name> -n 50 --no-pager", "user"),
    ("Create compressed tar.gz archive", "tar -czvf <archive_name>.tar.gz <target_dir>", "user"),
    ("Find large files over 100MB", "find <search_dir> -type f -size +100M -exec ls -lh {} +", "user"),
    ("Check listening TCP/UDP ports", "ss -tulnp", "user"),
    ("Reload systemd and restart unit", "systemctl daemon-reload && systemctl restart <service_name>", "sudo"),
    ("Check UFW firewall status", "ufw status verbose", "sudo"),
]


class CommandDB:
    """Thread-safe SQLite wrapper enforcing 0700 directory and 0600 DB permissions."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self._ensure_secure_storage()
        self._init_schema()

    def _ensure_secure_storage(self) -> None:
        parent = self.db_path.parent
        parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(parent, 0o700)
        except OSError:
            pass

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        if self.db_path.exists():
            try:
                os.chmod(self.db_path, 0o600)
            except OSError:
                pass
        return conn

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._tx() as conn:
            conn.executescript(SCHEMA_SQL)
            row = conn.execute("SELECT COUNT(*) AS cnt FROM recipes").fetchone()
            if row and row["cnt"] == 0:
                now_ts = int(time.time())
                conn.executemany(
                    "INSERT INTO recipes (title, template, scope, use_count, created_at) VALUES (?, ?, ?, 0, ?)",
                    [(t, tmpl, sc, now_ts) for t, tmpl, sc in DEFAULT_RECIPES],
                )

    # ---- System Commands ----

    def upsert_commands(
        self,
        records: List[Dict[str, Any]],
        prune_scope: Optional[str] = None,
        prune_scopes: Optional[Iterable[str]] = None,
    ) -> int:
        if not records:
            return 0
        now_ts = int(time.time())
        scopes_to_prune: List[str] = []
        if prune_scope:
            scopes_to_prune.append(prune_scope)
        if prune_scopes:
            for sc in prune_scopes:
                if sc not in scopes_to_prune:
                    scopes_to_prune.append(sc)

        with self._tx() as conn:
            conn.executemany(
                """
                INSERT INTO commands (
                    name, scope, binary_path, package_name,
                    tldr_summary, man_summary, is_destructive, last_indexed
                )
                VALUES (:name, :scope, :binary_path, :package_name,
                        :tldr_summary, :man_summary, :is_destructive, :last_indexed)
                ON CONFLICT(name) DO UPDATE SET
                    scope = excluded.scope,
                    binary_path = excluded.binary_path,
                    package_name = COALESCE(excluded.package_name, commands.package_name),
                    tldr_summary = COALESCE(excluded.tldr_summary, commands.tldr_summary),
                    man_summary = COALESCE(excluded.man_summary, commands.man_summary),
                    is_destructive = excluded.is_destructive,
                    last_indexed = excluded.last_indexed
                """,
                [
                    {
                        "name": r["name"],
                        "scope": r.get("scope", "user"),
                        "binary_path": r.get("binary_path"),
                        "package_name": r.get("package_name"),
                        "tldr_summary": r.get("tldr_summary"),
                        "man_summary": r.get("man_summary"),
                        "is_destructive": 1 if r.get("is_destructive") else 0,
                        "last_indexed": r.get("last_indexed", now_ts),
                    }
                    for r in records
                ],
            )
            for sc in scopes_to_prune:
                names = {r["name"] for r in records if r.get("scope") == sc}
                existing = conn.execute(
                    "SELECT name FROM commands WHERE scope = ?", (sc,)
                ).fetchall()
                stale = [(row["name"],) for row in existing if row["name"] not in names]
                if stale:
                    conn.executemany("DELETE FROM commands WHERE name = ?", stale)
        return len(records)

    def get_command_doc_cache(self) -> Dict[str, Tuple[Optional[str], Optional[str]]]:
        """Return cached (tldr_summary, man_summary) for all indexed commands in one query."""
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT name, tldr_summary, man_summary FROM commands"
            ).fetchall()
            return {r["name"]: (r["tldr_summary"], r["man_summary"]) for r in rows}

    def count_commands(self, include_sudo: bool = False) -> int:
        where = "" if include_sudo else "WHERE scope != 'sudo'"
        with self._tx() as conn:
            row = conn.execute(f"SELECT COUNT(*) AS cnt FROM commands {where}").fetchone()
            return int(row["cnt"]) if row else 0

    def search_commands(
        self,
        query: str = "",
        include_sudo: bool = False,
        scope_filter: Optional[str] = None,
        limit: Optional[int] = 200,
    ) -> List[Dict[str, Any]]:
        clauses = []
        params: List[Any] = []

        if not include_sudo:
            clauses.append("c.scope != 'sudo'")
        if scope_filter and scope_filter != "all":
            clauses.append("c.scope = ?")
            params.append(scope_filter)

        q = query.strip()
        if q:
            clauses.append(
                "(c.name LIKE ? OR c.tldr_summary LIKE ? OR c.man_summary LIKE ? "
                "OR c.package_name LIKE ? OR COALESCE(u.user_note, '') LIKE ?)"
            )
            like = f"%{q}%"
            params.extend([like, like, like, like, like])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        limit_sql = "LIMIT ?" if (limit is not None and limit > 0) else ""
        sql = f"""
            SELECT
                c.name, c.scope, c.binary_path, c.package_name,
                c.tldr_summary, c.man_summary, c.is_destructive, c.last_indexed,
                COALESCE(u.pinned, 0) AS pinned,
                COALESCE(u.user_note, '') AS user_note,
                u.custom_template,
                u.example_structure,
                COALESCE(u.use_count, 0) AS use_count,
                u.last_used
            FROM commands c
            LEFT JOIN user_commands u ON u.command_name = c.name
            {where_sql}
            ORDER BY
                COALESCE(u.pinned, 0) DESC,
                CASE WHEN c.name = ? THEN 0 WHEN c.name LIKE ? THEN 1 ELSE 2 END,
                COALESCE(u.use_count, 0) DESC,
                c.name ASC
            {limit_sql}
        """
        params.extend([q, f"{q}%"])
        if limit is not None and limit > 0:
            params.append(limit)
        with self._tx() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def get_command(self, name: str) -> Optional[Dict[str, Any]]:
        with self._tx() as conn:
            row = conn.execute(
                """
                SELECT
                    c.*,
                    COALESCE(u.pinned, 0) AS pinned,
                    COALESCE(u.user_note, '') AS user_note,
                    u.custom_template,
                    u.example_structure,
                    COALESCE(u.use_count, 0) AS use_count,
                    u.last_used
                FROM commands c
                LEFT JOIN user_commands u ON u.command_name = c.name
                WHERE c.name = ?
                """,
                (name,),
            ).fetchone()
            return dict(row) if row else None

    # ---- User Metadata (Pins, Notes, Templates, Usage) ----

    def set_pinned(self, command_name: str, pinned: bool) -> None:
        with self._tx() as conn:
            conn.execute(
                """
                INSERT INTO user_commands (command_name, pinned)
                VALUES (?, ?)
                ON CONFLICT(command_name) DO UPDATE SET pinned = excluded.pinned
                """,
                (command_name, 1 if pinned else 0),
            )

    def update_user_metadata(
        self,
        command_name: str,
        user_note: Optional[str] = None,
        custom_template: Optional[str] = None,
    ) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO user_commands (command_name) VALUES (?)",
                (command_name,),
            )
            if user_note is not None:
                conn.execute(
                    "UPDATE user_commands SET user_note = ? WHERE command_name = ?",
                    (user_note, command_name),
                )
            if custom_template is not None:
                cleaned = custom_template.strip() or None
                conn.execute(
                    "UPDATE user_commands SET custom_template = ? WHERE command_name = ?",
                    (cleaned, command_name),
                )

    def increment_command_usage(
        self, command_name: str, pattern_example: Optional[str] = None
    ) -> None:
        now_ts = int(time.time())
        with self._tx() as conn:
            conn.execute(
                """
                INSERT INTO user_commands (command_name, example_structure, use_count, last_used)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(command_name) DO UPDATE SET
                    use_count = user_commands.use_count + 1,
                    last_used = excluded.last_used,
                    example_structure = COALESCE(excluded.example_structure, user_commands.example_structure)
                """,
                (command_name, pattern_example, now_ts),
            )

    def get_pinned_commands(self, include_sudo: bool = False) -> List[Dict[str, Any]]:
        sudo_clause = "" if include_sudo else "AND COALESCE(c.scope, 'user') != 'sudo'"
        with self._tx() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    u.command_name AS name,
                    COALESCE(c.scope, 'user') AS scope,
                    c.binary_path,
                    c.package_name,
                    c.tldr_summary,
                    c.man_summary,
                    COALESCE(c.is_destructive, 0) AS is_destructive,
                    u.pinned,
                    u.user_note,
                    u.custom_template,
                    u.example_structure,
                    u.use_count,
                    u.last_used
                FROM user_commands u
                LEFT JOIN commands c ON c.name = u.command_name
                WHERE u.pinned = 1 {sudo_clause}
                ORDER BY u.use_count DESC, u.command_name ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_most_used_structures(
        self, include_sudo: bool = False, limit: int = 8
    ) -> List[Dict[str, Any]]:
        sudo_clause = "" if include_sudo else "AND COALESCE(c.scope, 'user') != 'sudo'"
        with self._tx() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    u.command_name AS name,
                    COALESCE(c.scope, 'user') AS scope,
                    c.tldr_summary,
                    c.man_summary,
                    COALESCE(c.is_destructive, 0) AS is_destructive,
                    u.pinned,
                    u.user_note,
                    u.custom_template,
                    u.example_structure,
                    u.use_count,
                    u.last_used
                FROM user_commands u
                LEFT JOIN commands c ON c.name = u.command_name
                WHERE u.use_count > 0 {sudo_clause}
                ORDER BY u.use_count DESC, u.last_used DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- Recipes ----

    def get_recipes(self, include_sudo: bool = False, limit: int = 50) -> List[Dict[str, Any]]:
        where = "" if include_sudo else "WHERE scope != 'sudo'"
        with self._tx() as conn:
            rows = conn.execute(
                f"""
                SELECT id, title, template, scope, use_count, created_at
                FROM recipes
                {where}
                ORDER BY use_count DESC, id ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def add_recipe(self, title: str, template: str, scope: str = "user") -> int:
        now_ts = int(time.time())
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO recipes (title, template, scope, use_count, created_at) VALUES (?, ?, ?, 0, ?)",
                (title.strip(), template.strip(), scope, now_ts),
            )
            return int(cur.lastrowid)

    def get_recipe(self, recipe_id: int) -> Optional[Dict[str, Any]]:
        with self._tx() as conn:
            row = conn.execute(
                "SELECT id, title, template, scope, use_count, created_at FROM recipes WHERE id = ?",
                (recipe_id,),
            ).fetchone()
            return dict(row) if row else None

    def update_recipe(self, recipe_id: int, title: str, template: str, scope: str = "user") -> None:
        with self._tx() as conn:
            conn.execute(
                "UPDATE recipes SET title = ?, template = ?, scope = ? WHERE id = ?",
                (title.strip(), template.strip(), scope, recipe_id),
            )

    def delete_recipe(self, recipe_id: int) -> None:
        with self._tx() as conn:
            conn.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))

    def increment_recipe_usage(self, recipe_id: int) -> None:
        with self._tx() as conn:
            conn.execute(
                "UPDATE recipes SET use_count = use_count + 1 WHERE id = ?",
                (recipe_id,),
            )

    # ---- Runtime State ----

    def is_history_paused(self) -> bool:
        with self._tx() as conn:
            row = conn.execute("SELECT history_paused FROM runtime_state WHERE id = 1").fetchone()
            return bool(row["history_paused"]) if row else False

    def set_history_paused(self, paused: bool) -> None:
        with self._tx() as conn:
            conn.execute(
                "UPDATE runtime_state SET history_paused = ? WHERE id = 1",
                (1 if paused else 0,),
            )

    def get_sudo_unlocked_until(self) -> int:
        with self._tx() as conn:
            row = conn.execute(
                "SELECT sudo_unlocked_until FROM runtime_state WHERE id = 1"
            ).fetchone()
            return int(row["sudo_unlocked_until"]) if row else 0

    def set_sudo_unlocked_until(self, timestamp: int) -> None:
        with self._tx() as conn:
            conn.execute(
                "UPDATE runtime_state SET sudo_unlocked_until = ? WHERE id = 1",
                (int(timestamp),),
            )
