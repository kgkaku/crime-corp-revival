"""SQLite database adapter and versioned schema bootstrapper."""

from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from . import BASELINE_SCHEMA_VERSION
from .migrations import apply_migrations

SCHEMA_FILE = Path(__file__).resolve().parent / "schema.sql"


def utc_now_iso() -> str:
    """Return the current UTC timestamp formatted as ISO-8601."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Database:
    """Lightweight SQLite wrapper enforcing foreign keys and WAL mode on disk."""

    def __init__(self, db_path: str, schema_file: Path = SCHEMA_FILE) -> None:
        self.db_path = db_path
        self.schema_file = schema_file
        self._is_memory = db_path == ":memory:"
        self._lock = threading.Lock()
        self._memory_conn: sqlite3.Connection | None = None

        if not self._is_memory:
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    def _configure_connection(self, conn: sqlite3.Connection) -> sqlite3.Connection:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        if not self._is_memory:
            conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    @contextmanager
    def connect(self, *, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        """Yield a configured SQLite connection inside a safe transaction context."""
        if self._is_memory:
            with self._lock:
                if self._memory_conn is None:
                    self._memory_conn = self._configure_connection(
                        sqlite3.connect(":memory:", check_same_thread=False)
                    )
                if immediate:
                    self._memory_conn.execute("BEGIN IMMEDIATE;")
                try:
                    yield self._memory_conn
                    self._memory_conn.commit()
                except Exception:
                    self._memory_conn.rollback()
                    raise
            return

        conn = self._configure_connection(sqlite3.connect(self.db_path, timeout=5.0))
        try:
            if immediate:
                conn.execute("BEGIN IMMEDIATE;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        """Create a new baseline database, then apply pending versioned migrations."""
        schema_sql = self.schema_file.read_text(encoding="utf-8")
        with self.connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
            ).fetchone()
            if exists is None:
                conn.executescript(schema_sql)
                # executescript() commits implicitly, so restore connection settings.
                conn.execute("PRAGMA foreign_keys = ON;")
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (BASELINE_SCHEMA_VERSION, utc_now_iso()),
                )

        with self.connect(immediate=True) as conn:
            apply_migrations(conn, baseline_version=BASELINE_SCHEMA_VERSION)

    def check_health(self) -> str | None:
        """Verify database connectivity and return the latest applied schema version."""
        with self.connect() as conn:
            conn.execute("SELECT 1").fetchone()
            row = conn.execute(
                """
                SELECT version
                FROM schema_migrations
                ORDER BY applied_at DESC, version DESC
                LIMIT 1
                """
            ).fetchone()
            return str(row["version"]) if row else None

    def list_tables(self) -> list[str]:
        """Return user-created table names sorted alphabetically."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
                ORDER BY name
                """
            ).fetchall()
            return [str(row["name"]) for row in rows]

    def close(self) -> None:
        """Close the shared in-memory connection if one is open."""
        if self._memory_conn is not None:
            with self._lock:
                self._memory_conn.close()
                self._memory_conn = None
