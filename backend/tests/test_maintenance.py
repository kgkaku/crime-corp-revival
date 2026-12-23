"""Tests for database backup, integrity checks, and safe restore."""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend.db import Database
from backend.maintenance import (
    DatabaseMaintenanceError,
    create_backup,
    integrity_check,
    restore_backup,
)


class DatabaseMaintenanceTests(unittest.TestCase):
    def test_backup_and_restore_preserve_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.db"
            backup = root / "backups" / "snapshot.db"
            restored = root / "restored.db"
            db = Database(str(source))
            db.initialize()
            with db.connect() as conn:
                conn.execute(
                    "INSERT INTO player_profiles (player_id, display_name, created_at, updated_at) VALUES (?, ?, ?, ?)",
                    ("player-1", "Before backup", "2026-12-23T00:00:00Z", "2026-12-23T00:00:00Z"),
                )
            db.close()

            create_backup(source, backup)
            self.assertEqual(integrity_check(backup), ["ok"])
            with sqlite3.connect(source) as conn:
                conn.execute("UPDATE player_profiles SET display_name='Changed' WHERE player_id='player-1'")
            restore_backup(backup, restored)
            with sqlite3.connect(restored) as conn:
                name = conn.execute("SELECT display_name FROM player_profiles WHERE player_id='player-1'").fetchone()[0]
            self.assertEqual(name, "Before backup")

    def test_integrity_check_reports_missing_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(DatabaseMaintenanceError):
                integrity_check(Path(tmp) / "missing.db")

    def test_backup_rejects_same_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.db"
            Database(str(source)).initialize()
            with self.assertRaises(DatabaseMaintenanceError):
                create_backup(source, source)

    def test_restore_rejects_corrupt_backup_without_replacing_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "target.db"
            corrupt = root / "corrupt.db"
            with sqlite3.connect(target) as conn:
                conn.execute("CREATE TABLE marker (value TEXT)")
                conn.execute("INSERT INTO marker VALUES ('keep')")
            corrupt.write_bytes(b"not a sqlite database")
            with self.assertRaises(DatabaseMaintenanceError):
                restore_backup(corrupt, target)
            with sqlite3.connect(target) as conn:
                self.assertEqual(conn.execute("SELECT value FROM marker").fetchone()[0], "keep")


if __name__ == "__main__":
    unittest.main()
