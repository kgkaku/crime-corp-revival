"""Persistent per-player mission state for offline campaign progress."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any, Protocol

from ..db import Database, utc_now_iso
from ..errors import ConflictError, NotFoundError, ValidationError
from .profiles import validate_player_id

MAX_MISSION_STATE_BYTES = 16_384
MISSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
MISSION_STATUSES = frozenset({"locked", "available", "active", "completed", "failed"})


def validate_mission_id(value: Any) -> str:
    if not isinstance(value, str) or not MISSION_ID_PATTERN.fullmatch(value):
        raise ValidationError("mission_id must be a valid 1-128 character identifier.")
    return value


def validate_mission_status(value: Any) -> str:
    if not isinstance(value, str) or value not in MISSION_STATUSES:
        raise ValidationError(
            "status must be one of: locked, available, active, completed, failed."
        )
    return value


def validate_mission_state(value: Any) -> str:
    if not isinstance(value, dict):
        raise ValidationError("state must be a JSON object.")
    try:
        encoded = json.dumps(value, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValidationError("state must contain only valid JSON values.") from exc
    if len(encoded.encode("utf-8")) > MAX_MISSION_STATE_BYTES:
        raise ValidationError(f"state must not exceed {MAX_MISSION_STATE_BYTES} bytes.")
    return encoded


def validate_expected_version(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValidationError("expected_version must be an integer >= 0.")
    return value


@dataclass(frozen=True)
class MissionState:
    player_id: str
    mission_id: str
    status: str
    state: dict[str, Any]
    version: int
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "player_id": self.player_id,
            "mission_id": self.mission_id,
            "status": self.status,
            "state": self.state,
            "version": self.version,
            "updated_at": self.updated_at,
        }


class MissionStateService(Protocol):
    def list_missions(self, player_id: str) -> list[MissionState]: ...
    def get_mission(self, player_id: str, mission_id: str) -> MissionState | None: ...
    def save_mission(
        self, player_id: str, mission_id: str, *, expected_version: int,
        status: str, state: dict[str, Any],
    ) -> MissionState: ...


def _row_to_mission(row: sqlite3.Row) -> MissionState:
    return MissionState(
        player_id=str(row["player_id"]),
        mission_id=str(row["mission_id"]),
        status=str(row["status"]),
        state=json.loads(str(row["state_json"])),
        version=int(row["version"]),
        updated_at=str(row["updated_at"]),
    )


class SQLiteMissionStateService:
    """SQLite-backed mission state with per-mission optimistic concurrency."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def list_missions(self, player_id: str) -> list[MissionState]:
        clean_id = validate_player_id(player_id)
        with self._db.connect() as conn:
            if conn.execute(
                "SELECT 1 FROM player_profiles WHERE player_id = ?", (clean_id,)
            ).fetchone() is None:
                raise NotFoundError(f"Player profile '{clean_id}' was not found.")
            rows = conn.execute(
                """
                SELECT player_id, mission_id, status, state_json, version, updated_at
                FROM player_mission_states WHERE player_id = ?
                ORDER BY mission_id
                """,
                (clean_id,),
            ).fetchall()
        return [_row_to_mission(row) for row in rows]

    def get_mission(self, player_id: str, mission_id: str) -> MissionState | None:
        clean_id = validate_player_id(player_id)
        clean_mission = validate_mission_id(mission_id)
        with self._db.connect() as conn:
            if conn.execute(
                "SELECT 1 FROM player_profiles WHERE player_id = ?", (clean_id,)
            ).fetchone() is None:
                raise NotFoundError(f"Player profile '{clean_id}' was not found.")
            row = conn.execute(
                """
                SELECT player_id, mission_id, status, state_json, version, updated_at
                FROM player_mission_states WHERE player_id = ? AND mission_id = ?
                """,
                (clean_id, clean_mission),
            ).fetchone()
        return _row_to_mission(row) if row is not None else None

    def save_mission(
        self, player_id: str, mission_id: str, *, expected_version: int,
        status: str, state: dict[str, Any],
    ) -> MissionState:
        clean_id = validate_player_id(player_id)
        clean_mission = validate_mission_id(mission_id)
        expected = validate_expected_version(expected_version)
        clean_status = validate_mission_status(status)
        state_json = validate_mission_state(state)
        now = utc_now_iso()

        with self._db.connect(immediate=True) as conn:
            if conn.execute(
                "SELECT 1 FROM player_profiles WHERE player_id = ?", (clean_id,)
            ).fetchone() is None:
                raise NotFoundError(f"Player profile '{clean_id}' was not found.")
            row = conn.execute(
                "SELECT version FROM player_mission_states "
                "WHERE player_id = ? AND mission_id = ?",
                (clean_id, clean_mission),
            ).fetchone()
            if row is None:
                if expected != 0:
                    raise ConflictError(
                        "Mission state does not exist; use expected_version 0 to create it."
                    )
                conn.execute(
                    """
                    INSERT INTO player_mission_states
                        (player_id, mission_id, status, state_json, version, updated_at)
                    VALUES (?, ?, ?, ?, 1, ?)
                    """,
                    (clean_id, clean_mission, clean_status, state_json, now),
                )
            else:
                current = int(row["version"])
                if current != expected:
                    raise ConflictError(
                        f"Mission state version conflict: expected {expected}, current {current}."
                    )
                conn.execute(
                    """
                    UPDATE player_mission_states
                    SET status = ?, state_json = ?, version = version + 1, updated_at = ?
                    WHERE player_id = ? AND mission_id = ? AND version = ?
                    """,
                    (clean_status, state_json, now, clean_id, clean_mission, expected),
                )
            saved = conn.execute(
                """
                SELECT player_id, mission_id, status, state_json, version, updated_at
                FROM player_mission_states WHERE player_id = ? AND mission_id = ?
                """,
                (clean_id, clean_mission),
            ).fetchone()
        assert saved is not None
        return _row_to_mission(saved)
