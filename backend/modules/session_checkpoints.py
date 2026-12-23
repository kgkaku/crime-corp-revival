"""Persistent player session checkpoints for offline resume."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import Any, Protocol

from ..db import Database, utc_now_iso
from ..errors import ConflictError, NotFoundError, ValidationError
from .profiles import validate_player_id

MAX_CHECKPOINT_BYTES = 48_000


def _validate_checkpoint(value: Any) -> str:
    if not isinstance(value, dict):
        raise ValidationError("checkpoint must be a JSON object.")
    try:
        encoded = json.dumps(value, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValidationError("checkpoint must contain only valid JSON values.") from exc
    if len(encoded.encode("utf-8")) > MAX_CHECKPOINT_BYTES:
        raise ValidationError(f"checkpoint must not exceed {MAX_CHECKPOINT_BYTES} bytes.")
    return encoded


def _validate_expected_version(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValidationError("expected_version must be an integer >= 0.")
    return value


@dataclass(frozen=True)
class SessionCheckpoint:
    player_id: str
    checkpoint: dict[str, Any]
    version: int
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "player_id": self.player_id,
            "checkpoint": self.checkpoint,
            "version": self.version,
            "updated_at": self.updated_at,
        }


class SessionCheckpointService(Protocol):
    def get_checkpoint(self, player_id: str) -> SessionCheckpoint | None: ...

    def save_checkpoint(
        self, player_id: str, *, expected_version: int, checkpoint: dict[str, Any]
    ) -> SessionCheckpoint: ...


def _row_to_checkpoint(row: sqlite3.Row) -> SessionCheckpoint:
    return SessionCheckpoint(
        player_id=str(row["player_id"]),
        checkpoint=json.loads(str(row["checkpoint_json"])),
        version=int(row["version"]),
        updated_at=str(row["updated_at"]),
    )


class SQLiteSessionCheckpointService:
    """SQLite-backed checkpoint store with optimistic concurrency control."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def get_checkpoint(self, player_id: str) -> SessionCheckpoint | None:
        clean_id = validate_player_id(player_id)
        with self._db.connect() as conn:
            exists = conn.execute(
                "SELECT 1 FROM player_profiles WHERE player_id = ?", (clean_id,)
            ).fetchone()
            if exists is None:
                raise NotFoundError(f"Player profile '{clean_id}' was not found.")
            row = conn.execute(
                """
                SELECT player_id, checkpoint_json, version, updated_at
                FROM player_session_checkpoints WHERE player_id = ?
                """,
                (clean_id,),
            ).fetchone()
        return _row_to_checkpoint(row) if row is not None else None

    def save_checkpoint(
        self,
        player_id: str,
        *,
        expected_version: int,
        checkpoint: dict[str, Any],
    ) -> SessionCheckpoint:
        clean_id = validate_player_id(player_id)
        expected = _validate_expected_version(expected_version)
        encoded = _validate_checkpoint(checkpoint)
        now = utc_now_iso()

        with self._db.connect(immediate=True) as conn:
            exists = conn.execute(
                "SELECT 1 FROM player_profiles WHERE player_id = ?", (clean_id,)
            ).fetchone()
            if exists is None:
                raise NotFoundError(f"Player profile '{clean_id}' was not found.")

            row = conn.execute(
                "SELECT version FROM player_session_checkpoints WHERE player_id = ?",
                (clean_id,),
            ).fetchone()
            if row is None:
                if expected != 0:
                    raise ConflictError(
                        "Checkpoint does not exist; use expected_version 0 to create it."
                    )
                conn.execute(
                    """
                    INSERT INTO player_session_checkpoints
                        (player_id, checkpoint_json, version, updated_at)
                    VALUES (?, ?, 1, ?)
                    """,
                    (clean_id, encoded, now),
                )
            else:
                current = int(row["version"])
                if current != expected:
                    raise ConflictError(
                        f"Checkpoint version conflict: expected {expected}, current {current}."
                    )
                conn.execute(
                    """
                    UPDATE player_session_checkpoints
                    SET checkpoint_json = ?, version = version + 1, updated_at = ?
                    WHERE player_id = ? AND version = ?
                    """,
                    (encoded, now, clean_id, expected),
                )
            saved = conn.execute(
                """
                SELECT player_id, checkpoint_json, version, updated_at
                FROM player_session_checkpoints WHERE player_id = ?
                """,
                (clean_id,),
            ).fetchone()
        assert saved is not None
        return _row_to_checkpoint(saved)
