"""Tests for versioned, checksummed SQLite schema migrations."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from backend import BASELINE_SCHEMA_VERSION, SCHEMA_VERSION
from backend.db import Database


class SchemaMigrationTests(unittest.TestCase):
    def test_fresh_database_applies_baseline_and_pending_migrations(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Database(str(Path(tmpdir) / "fresh.db"))
            db.initialize()
            self.assertEqual(db.check_health(), SCHEMA_VERSION)
            with db.connect() as conn:
                index = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='index' "
                    "AND name='idx_economy_ledger_player_currency_time'"
                ).fetchone()
                history = conn.execute(
                    "SELECT version, checksum FROM schema_migration_checksums"
                ).fetchall()
            self.assertIsNotNone(index)
            self.assertEqual([row["version"] for row in history], ["2.1.0", "2.2.0", "2.3.0"])
            self.assertEqual(len(history[0]["checksum"]), 64)
            db.close()

    def test_existing_baseline_database_upgrades_without_losing_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = str(Path(tmpdir) / "legacy.db")
            db = Database(path)
            with db.connect() as conn:
                conn.executescript(db.schema_file.read_text(encoding="utf-8"))
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (BASELINE_SCHEMA_VERSION, "2026-01-01T00:00:00Z"),
                )
                conn.execute(
                    """
                    INSERT INTO player_profiles (player_id, display_name, created_at, updated_at)
                    VALUES ('legacy-player', 'Legacy', '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
                    """
                )
            db.initialize()
            with db.connect() as conn:
                profile = conn.execute(
                    "SELECT display_name FROM player_profiles WHERE player_id='legacy-player'"
                ).fetchone()
            self.assertEqual(profile["display_name"], "Legacy")
            self.assertEqual(db.check_health(), SCHEMA_VERSION)
            db.close()

    def test_repeated_initialize_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Database(str(Path(tmpdir) / "repeat.db"))
            db.initialize()
            db.initialize()
            with db.connect() as conn:
                count = conn.execute(
                    "SELECT COUNT(*) FROM schema_migrations WHERE version='2.3.0'"
                ).fetchone()[0]
            self.assertEqual(count, 1)
            db.close()

    def test_unknown_future_version_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Database(str(Path(tmpdir) / "future.db"))
            with db.connect() as conn:
                conn.executescript(db.schema_file.read_text(encoding="utf-8"))
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) "
                    "VALUES (?, '2026-01-01T00:00:00Z')",
                    (BASELINE_SCHEMA_VERSION,),
                )
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) "
                    "VALUES ('9.0.0', '2026-01-02T00:00:00Z')"
                )
            with self.assertRaisesRegex(RuntimeError, "unknown to this backend"):
                db.initialize()
            db.close()

    def test_modified_applied_migration_checksum_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Database(str(Path(tmpdir) / "checksum.db"))
            db.initialize()
            with db.connect() as conn:
                conn.execute(
                    "UPDATE schema_migration_checksums SET checksum=? WHERE version='2.1.0'",
                    ("0" * 64,),
                )
            with self.assertRaisesRegex(RuntimeError, "checksum"):
                db.initialize()
            db.close()


if __name__ == "__main__":
    unittest.main()
