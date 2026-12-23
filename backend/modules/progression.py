"""Progression domain models, contract, and SQLite service (tables: player_progression, player_progression_events)."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..db import Database, utc_now_iso
from ..errors import ConflictError, NotFoundError, ValidationError
from .profiles import validate_player_id

MAX_LEVEL = 1_000_000_000
MAX_EXPERIENCE = 1_000_000_000_000
MAX_STAGE_LENGTH = 128
MAX_REFERENCE_ID_LENGTH = 128
MAX_JSON_BYTES = 16_384
MAX_LIST_LIMIT = 200
EVENT_TYPE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _require_strict_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field_name} must be an integer.")
    return value


def _validate_json_dict(value: Any, field_name: str) -> str:
    if not isinstance(value, dict):
        raise ValidationError(f"{field_name} must be a JSON object.")
    try:
        encoded = json.dumps(value, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field_name} must contain only valid JSON values.") from exc
    if len(encoded.encode("utf-8")) > MAX_JSON_BYTES:
        raise ValidationError(f"{field_name} must not exceed {MAX_JSON_BYTES} bytes.")
    return encoded


def validate_level(level: Any) -> int:
    """Validate player level (integer >= 1)."""
    val = _require_strict_int(level, "level")
    if val < 1 or val > MAX_LEVEL:
        raise ValidationError(f"level must be between 1 and {MAX_LEVEL}.")
    return val


def validate_experience(experience: Any) -> int:
    """Validate player experience (integer >= 0)."""
    val = _require_strict_int(experience, "experience")
    if val < 0 or val > MAX_EXPERIENCE:
        raise ValidationError(f"experience must be between 0 and {MAX_EXPERIENCE}.")
    return val


def validate_expected_version(expected_version: Any) -> int:
    """Validate optimistic concurrency version (0 for initial create, >= 1 for updates)."""
    val = _require_strict_int(expected_version, "expected_version")
    if val < 0:
        raise ValidationError("expected_version must be an integer >= 0.")
    return val


def validate_stage(current_stage: Any) -> str | None:
    """Validate optional current stage identifier."""
    if current_stage is None:
        return None
    if not isinstance(current_stage, str):
        raise ValidationError("current_stage must be a string or null.")
    if _has_control_chars(current_stage):
        raise ValidationError("current_stage must not contain control characters.")
    trimmed = current_stage.strip()
    if not trimmed:
        raise ValidationError("current_stage must not be empty when provided.")
    if len(trimmed) > MAX_STAGE_LENGTH:
        raise ValidationError(f"current_stage must be at most {MAX_STAGE_LENGTH} characters.")
    return trimmed


def validate_event_type(event_type: Any) -> str:
    """Validate progression event_type identifier."""
    if not isinstance(event_type, str) or not EVENT_TYPE_PATTERN.fullmatch(event_type):
        raise ValidationError(
            "event_type must be 1-64 characters starting with alphanumeric and containing only letters, digits, '.', '_', ':', or '-'."
        )
    return event_type


def validate_reference_id(reference_id: Any) -> str | None:
    """Validate optional progression event reference_id."""
    if reference_id is None:
        return None
    if not isinstance(reference_id, str):
        raise ValidationError("reference_id must be a string or null.")
    if _has_control_chars(reference_id):
        raise ValidationError("reference_id must not contain control characters.")
    trimmed = reference_id.strip()
    if not trimmed:
        raise ValidationError("reference_id must not be empty when provided.")
    if len(trimmed) > MAX_REFERENCE_ID_LENGTH:
        raise ValidationError(f"reference_id must be at most {MAX_REFERENCE_ID_LENGTH} characters.")
    return trimmed


def validate_limit(limit: Any) -> int:
    """Validate list pagination limit."""
    val = _require_strict_int(limit, "limit")
    if val < 1 or val > MAX_LIST_LIMIT:
        raise ValidationError(f"limit must be between 1 and {MAX_LIST_LIMIT}.")
    return val


@dataclass(frozen=True)
class ProgressionState:
    """Versioned progression snapshot for optimistic concurrency control."""

    player_id: str
    level: int
    experience: int
    current_stage: str | None
    state: dict[str, Any] = field(default_factory=dict)
    version: int = 1
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize progression state to the API v1 JSON shape."""
        return {
            "player_id": self.player_id,
            "level": self.level,
            "experience": self.experience,
            "current_stage": self.current_stage,
            "state": self.state,
            "version": self.version,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class ProgressionEvent:
    """Append-only progression milestone or activity record."""

    event_id: str
    player_id: str
    event_type: str
    reference_id: str | None
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize progression event to the API v1 JSON shape."""
        return {
            "event_id": self.event_id,
            "player_id": self.player_id,
            "event_type": self.event_type,
            "reference_id": self.reference_id,
            "payload": self.payload,
            "created_at": self.created_at,
        }


class ProgressionService(Protocol):
    """Contract for progression operations."""

    def get_progression(self, player_id: str) -> ProgressionState | None: ...

    def update_progression(
        self,
        player_id: str,
        *,
        expected_version: int,
        level: int,
        experience: int,
        current_stage: str | None = None,
        state: dict[str, Any] | None = None,
    ) -> ProgressionState: ...

    def record_event(
        self,
        player_id: str,
        *,
        event_type: str,
        reference_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> ProgressionEvent: ...

    def list_events(self, player_id: str, *, limit: int = 50) -> list[ProgressionEvent]: ...


def _row_to_state(row: sqlite3.Row) -> ProgressionState:
    return ProgressionState(
        player_id=str(row["player_id"]),
        level=int(row["level"]),
        experience=int(row["experience"]),
        current_stage=str(row["current_stage"]) if row["current_stage"] is not None else None,
        state=json.loads(str(row["state_json"])),
        version=int(row["version"]),
        updated_at=str(row["updated_at"]),
    )


def _row_to_event(row: sqlite3.Row) -> ProgressionEvent:
    return ProgressionEvent(
        event_id=str(row["event_id"]),
        player_id=str(row["player_id"]),
        event_type=str(row["event_type"]),
        reference_id=str(row["reference_id"]) if row["reference_id"] is not None else None,
        payload=json.loads(str(row["payload_json"])),
        created_at=str(row["created_at"]),
    )


def _ensure_profile_exists(conn: sqlite3.Connection, player_id: str) -> None:
    exists = conn.execute(
        "SELECT 1 FROM player_profiles WHERE player_id = ?",
        (player_id,),
    ).fetchone()
    if exists is None:
        raise NotFoundError(f"Player profile '{player_id}' was not found.")


class SQLiteProgressionService:
    """SQLite-backed implementation of ProgressionService with optimistic concurrency."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def get_progression(self, player_id: str) -> ProgressionState | None:
        clean_id = validate_player_id(player_id)
        with self._db.connect() as conn:
            _ensure_profile_exists(conn, clean_id)
            row = conn.execute(
                """
                SELECT player_id, level, experience, current_stage, state_json, version, updated_at
                FROM player_progression
                WHERE player_id = ?
                """,
                (clean_id,),
            ).fetchone()
        return _row_to_state(row) if row is not None else None

    def update_progression(
        self,
        player_id: str,
        *,
        expected_version: int,
        level: int,
        experience: int,
        current_stage: str | None = None,
        state: dict[str, Any] | None = None,
    ) -> ProgressionState:
        clean_id = validate_player_id(player_id)
        clean_expected = validate_expected_version(expected_version)
        clean_level = validate_level(level)
        clean_exp = validate_experience(experience)
        clean_stage = validate_stage(current_stage)
        state_json = _validate_json_dict({} if state is None else state, "state")
        now = utc_now_iso()

        with self._db.connect(immediate=True) as conn:
            _ensure_profile_exists(conn, clean_id)
            existing = conn.execute(
                "SELECT version FROM player_progression WHERE player_id = ?",
                (clean_id,),
            ).fetchone()

            if existing is None:
                if clean_expected != 0:
                    raise ConflictError(
                        "Progression record does not exist yet; use expected_version 0 to initialize it."
                    )
                conn.execute(
                    """
                    INSERT INTO player_progression
                        (player_id, level, experience, current_stage, state_json, version, updated_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?)
                    """,
                    (clean_id, clean_level, clean_exp, clean_stage, state_json, now),
                )
            else:
                current_version = int(existing["version"])
                if current_version != clean_expected:
                    raise ConflictError(
                        f"Progression version conflict: expected {clean_expected}, current {current_version}."
                    )
                cursor = conn.execute(
                    """
                    UPDATE player_progression
                    SET level = ?,
                        experience = ?,
                        current_stage = ?,
                        state_json = ?,
                        version = version + 1,
                        updated_at = ?
                    WHERE player_id = ? AND version = ?
                    """,
                    (clean_level, clean_exp, clean_stage, state_json, now, clean_id, clean_expected),
                )
                if cursor.rowcount != 1:
                    raise ConflictError("Progression record was modified concurrently.")

            row = conn.execute(
                """
                SELECT player_id, level, experience, current_stage, state_json, version, updated_at
                FROM player_progression
                WHERE player_id = ?
                """,
                (clean_id,),
            ).fetchone()

        return _row_to_state(row)

    def record_event(
        self,
        player_id: str,
        *,
        event_type: str,
        reference_id: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> ProgressionEvent:
        clean_id = validate_player_id(player_id)
        clean_type = validate_event_type(event_type)
        clean_ref = validate_reference_id(reference_id)
        payload_obj = {} if payload is None else payload
        payload_json = _validate_json_dict(payload_obj, "payload")
        event_id = str(uuid.uuid4())
        now = utc_now_iso()

        with self._db.connect(immediate=True) as conn:
            _ensure_profile_exists(conn, clean_id)
            conn.execute(
                """
                INSERT INTO player_progression_events
                    (event_id, player_id, event_type, reference_id, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (event_id, clean_id, clean_type, clean_ref, payload_json, now),
            )

        return ProgressionEvent(
            event_id=event_id,
            player_id=clean_id,
            event_type=clean_type,
            reference_id=clean_ref,
            payload=payload_obj,
            created_at=now,
        )

    def list_events(self, player_id: str, *, limit: int = 50) -> list[ProgressionEvent]:
        clean_id = validate_player_id(player_id)
        clean_limit = validate_limit(limit)
        with self._db.connect() as conn:
            _ensure_profile_exists(conn, clean_id)
            rows = conn.execute(
                """
                SELECT event_id, player_id, event_type, reference_id, payload_json, created_at
                FROM player_progression_events
                WHERE player_id = ?
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
                """,
                (clean_id, clean_limit),
            ).fetchall()
        return [_row_to_event(row) for row in rows]
