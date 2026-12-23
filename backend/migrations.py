"""Versioned SQLite schema migrations for the local backend."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
import sqlite3


@dataclass(frozen=True)
class Migration:
    """One deterministic, single-statement schema migration."""

    version: str
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode("utf-8")).hexdigest()


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version="2.1.0",
        name="add_economy_ledger_currency_lookup_index",
        sql=(
            "CREATE INDEX IF NOT EXISTS idx_economy_ledger_player_currency_time "
            "ON economy_ledger (player_id, currency_code, created_at)"
        ),
    ),
    Migration(
        version="2.2.0",
        name="add_player_session_checkpoints",
        sql=(
            "CREATE TABLE IF NOT EXISTS player_session_checkpoints ("
            "player_id TEXT PRIMARY KEY, "
            "checkpoint_json TEXT NOT NULL CHECK (json_valid(checkpoint_json)), "
            "version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1), "
            "updated_at TEXT NOT NULL, "
            "FOREIGN KEY (player_id) REFERENCES player_profiles (player_id) ON DELETE CASCADE"
            ")"
        ),
    ),
    Migration(
        version="2.3.0",
        name="add_player_mission_states",
        sql=(
            "CREATE TABLE IF NOT EXISTS player_mission_states ("
            "player_id TEXT NOT NULL, "
            "mission_id TEXT NOT NULL CHECK (length(mission_id) BETWEEN 1 AND 128), "
            "status TEXT NOT NULL CHECK (status IN ('locked', 'available', 'active', 'completed', 'failed')), "
            "state_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(state_json)), "
            "version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1), "
            "updated_at TEXT NOT NULL, "
            "PRIMARY KEY (player_id, mission_id), "
            "FOREIGN KEY (player_id) REFERENCES player_profiles (player_id) ON DELETE CASCADE"
            ")"
        ),
    ),
    Migration(
        version="2.4.0",
        name="add_immutable_content_packs",
        sql=(
            "CREATE TABLE IF NOT EXISTS content_packs ("
            "pack_id TEXT NOT NULL, "
            "version TEXT NOT NULL, "
            "manifest_json TEXT NOT NULL CHECK (json_valid(manifest_json)), "
            "sha256 TEXT NOT NULL CHECK (length(sha256) = 64), "
            "created_at TEXT NOT NULL, "
            "PRIMARY KEY (pack_id, version)"
            ")"
        ),
    ),
)

 
def version_key(version: str) -> tuple[int, ...]:
    """Convert a dotted numeric version to a sortable tuple."""
    if not re.fullmatch(r"\d+(?:\.\d+)*", version):
        raise ValueError(f"Invalid schema version: {version!r}")
    return tuple(int(part) for part in version.split("."))


def apply_migrations(
    conn: sqlite3.Connection,
    *,
    baseline_version: str,
    migrations: tuple[Migration, ...] = MIGRATIONS,
) -> str:
    """Apply pending migrations atomically and return the latest schema version."""
    ordered = tuple(sorted(migrations, key=lambda item: version_key(item.version)))
    versions = [item.version for item in ordered]
    if len(versions) != len(set(versions)) or baseline_version in versions:
        raise ValueError("Migration versions must be unique and cannot repeat the baseline.")
    if any(version_key(item.version) <= version_key(baseline_version) for item in ordered):
        raise ValueError("Every migration must be newer than the baseline.")

    baseline = conn.execute(
        "SELECT 1 FROM schema_migrations WHERE version = ?", (baseline_version,)
    ).fetchone()
    if baseline is None:
        raise RuntimeError(
            f"Database is missing baseline schema version {baseline_version}."
        )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migration_checksums (
            version     TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            checksum    TEXT NOT NULL,
            applied_at  TEXT NOT NULL
        )
        """
    )

    known = {baseline_version, *versions}
    applied_rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    applied = {str(row["version"]) for row in applied_rows}
    unknown = sorted(applied - known, key=version_key)
    if unknown:
        raise RuntimeError(
            "Database contains schema version(s) unknown to this backend: "
            + ", ".join(unknown)
        )

    checksum_rows = conn.execute(
        "SELECT version, checksum FROM schema_migration_checksums"
    ).fetchall()
    stored_checksums = {
        str(row["version"]): str(row["checksum"]) for row in checksum_rows
    }
    migration_by_version = {item.version: item for item in ordered}

    for version, checksum in stored_checksums.items():
        migration = migration_by_version.get(version)
        if migration is None or migration.checksum != checksum:
            raise RuntimeError(
                f"Applied migration {version} does not match its recorded checksum."
            )

    for migration in ordered:
        if migration.version in applied:
            if stored_checksums.get(migration.version) != migration.checksum:
                raise RuntimeError(
                    f"Applied migration {migration.version} is missing or has an invalid checksum."
                )
            continue

        earlier = [
            item.version for item in ordered
            if version_key(item.version) < version_key(migration.version)
        ]
        missing = [version for version in earlier if version not in applied]
        if missing:
            raise RuntimeError(
                "Cannot apply migrations out of order; missing: " + ", ".join(missing)
            )

        conn.execute(migration.sql)
        conn.execute(
            "INSERT INTO schema_migrations (version, applied_at) "
            "VALUES (?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))",
            (migration.version,),
        )
        conn.execute(
            """
            INSERT INTO schema_migration_checksums (version, name, checksum, applied_at)
            VALUES (?, ?, ?, strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
            """,
            (migration.version, migration.name, migration.checksum),
        )
        applied.add(migration.version)

    return ordered[-1].version if ordered else baseline_version
