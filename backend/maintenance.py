"""Safe SQLite backup, integrity verification, and restore helpers."""

from __future__ import annotations

import os
import sqlite3
import tempfile
from pathlib import Path


class DatabaseMaintenanceError(RuntimeError):
    """Raised when a maintenance operation cannot be completed safely."""


def integrity_check(db_path: str | Path) -> list[str]:
    """Return SQLite integrity_check messages; ['ok'] means healthy."""
    path = Path(db_path)
    if not path.is_file():
        raise DatabaseMaintenanceError(f"Database does not exist: {path}")
    try:
        with sqlite3.connect(path) as conn:
            rows = conn.execute("PRAGMA integrity_check").fetchall()
        return [str(row[0]) for row in rows]
    except sqlite3.Error as exc:
        raise DatabaseMaintenanceError("Could not check database integrity.") from exc


def create_backup(source_path: str | Path, backup_path: str | Path) -> Path:
    """Create a transactionally consistent SQLite backup using Connection.backup."""
    source = Path(source_path)
    target = Path(backup_path)
    if not source.is_file():
        raise DatabaseMaintenanceError(f"Source database does not exist: {source}")
    if source.resolve() == target.resolve():
        raise DatabaseMaintenanceError("Backup destination must differ from source.")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    try:
        if temporary.exists():
            temporary.unlink()
        with sqlite3.connect(source) as src, sqlite3.connect(temporary) as dst:
            src.backup(dst)
            result = [str(row[0]) for row in dst.execute("PRAGMA integrity_check")]
            if result != ["ok"]:
                raise DatabaseMaintenanceError("Backup failed integrity validation.")
        os.replace(temporary, target)
        return target
    except (sqlite3.Error, OSError) as exc:
        if temporary.exists():
            temporary.unlink()
        if isinstance(exc, DatabaseMaintenanceError):
            raise
        raise DatabaseMaintenanceError("Could not create database backup.") from exc


def restore_backup(backup_path: str | Path, destination_path: str | Path) -> Path:
    """Validate a backup, stage a SQLite copy, then atomically replace destination.

    The destination database must be closed by its application before restore.
    """
    source = Path(backup_path)
    target = Path(destination_path)
    if not source.is_file():
        raise DatabaseMaintenanceError(f"Backup does not exist: {source}")
    if source.resolve() == target.resolve():
        raise DatabaseMaintenanceError("Restore source and destination must differ.")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, staged_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".restore", dir=target.parent)
    os.close(fd)
    staged = Path(staged_name)
    try:
        with sqlite3.connect(source) as src:
            check = [str(row[0]) for row in src.execute("PRAGMA integrity_check")]
            if check != ["ok"]:
                raise DatabaseMaintenanceError("Backup failed integrity validation.")
            with sqlite3.connect(staged) as dst:
                src.backup(dst)
                staged_check = [str(row[0]) for row in dst.execute("PRAGMA integrity_check")]
                if staged_check != ["ok"]:
                    raise DatabaseMaintenanceError("Staged restore failed integrity validation.")
        os.replace(staged, target)
        return target
    except (sqlite3.Error, OSError) as exc:
        if isinstance(exc, DatabaseMaintenanceError):
            raise
        raise DatabaseMaintenanceError("Could not restore database backup.") from exc
    finally:
        if staged.exists():
            staged.unlink()
