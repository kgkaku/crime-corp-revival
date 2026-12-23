"""Player profile domain model, contract, and SQLite service (table: player_profiles)."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..db import Database, utc_now_iso
from ..errors import ConflictError, NotFoundError, ValidationError

MAX_DISPLAY_NAME_LENGTH = 64
MAX_METADATA_BYTES = 16_384
PLAYER_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def validate_player_id(player_id: str) -> str:
    """Validate and return a safe player_id path/query identifier."""
    if not isinstance(player_id, str) or not PLAYER_ID_PATTERN.fullmatch(player_id):
        raise ValidationError(
            "player_id must be 1-128 characters using letters, digits, '.', '_', or '-'."
        )
    return player_id


def validate_display_name(display_name: Any) -> str:
    """Validate and trim a player display_name."""
    if not isinstance(display_name, str):
        raise ValidationError("display_name must be a string.")
    if _has_control_chars(display_name):
        raise ValidationError("display_name must not contain control characters.")
    trimmed = display_name.strip()
    if not trimmed:
        raise ValidationError("display_name must not be empty.")
    if len(trimmed) > MAX_DISPLAY_NAME_LENGTH:
        raise ValidationError(
            f"display_name must be at most {MAX_DISPLAY_NAME_LENGTH} characters."
        )
    return trimmed


def validate_metadata(metadata: Any) -> dict[str, Any]:
    """Validate that profile metadata is a JSON-serializable object within size limits."""
    if not isinstance(metadata, dict):
        raise ValidationError("metadata must be a JSON object.")
    try:
        encoded = json.dumps(metadata, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValidationError("metadata must contain only valid JSON values.") from exc
    if len(encoded) > MAX_METADATA_BYTES:
        raise ValidationError(f"metadata must not exceed {MAX_METADATA_BYTES} bytes.")
    return metadata


@dataclass(frozen=True)
class PlayerProfile:
    """Local player identity record."""

    player_id: str
    display_name: str
    created_at: str
    updated_at: str
    last_seen_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the profile to the API v1 JSON shape."""
        return {
            "player_id": self.player_id,
            "display_name": self.display_name,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_seen_at": self.last_seen_at,
            "metadata": self.metadata,
        }


class ProfileService(Protocol):
    """Contract for player profile operations."""

    def create_profile(self, display_name: str, metadata: dict[str, Any] | None = None) -> PlayerProfile: ...

    def list_profiles(self) -> list[PlayerProfile]: ...

    def get_profile(self, player_id: str) -> PlayerProfile | None: ...

    def update_profile(
        self,
        player_id: str,
        *,
        display_name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> PlayerProfile: ...

    def delete_profile(self, player_id: str) -> bool: ...


def _row_to_profile(row: sqlite3.Row) -> PlayerProfile:
    return PlayerProfile(
        player_id=str(row["player_id"]),
        display_name=str(row["display_name"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        last_seen_at=str(row["last_seen_at"]) if row["last_seen_at"] is not None else None,
        metadata=json.loads(str(row["metadata_json"])),
    )


class SQLiteProfileService:
    """SQLite-backed implementation of ProfileService."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def create_profile(self, display_name: str, metadata: dict[str, Any] | None = None) -> PlayerProfile:
        clean_name = validate_display_name(display_name)
        clean_metadata = {} if metadata is None else validate_metadata(metadata)
        metadata_json = json.dumps(clean_metadata, allow_nan=False, separators=(",", ":"))
        player_id = str(uuid.uuid4())
        now = utc_now_iso()

        try:
            with self._db.connect() as conn:
                conn.execute(
                    """
                    INSERT INTO player_profiles
                        (player_id, display_name, created_at, updated_at, last_seen_at, metadata_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (player_id, clean_name, now, now, None, metadata_json),
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("Profile could not be created due to a database constraint conflict.") from exc

        return PlayerProfile(
            player_id=player_id,
            display_name=clean_name,
            created_at=now,
            updated_at=now,
            last_seen_at=None,
            metadata=clean_metadata,
        )

    def list_profiles(self) -> list[PlayerProfile]:
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT player_id, display_name, created_at, updated_at, last_seen_at, metadata_json
                FROM player_profiles
                ORDER BY created_at ASC, player_id ASC
                """
            ).fetchall()
        return [_row_to_profile(row) for row in rows]

    def get_profile(self, player_id: str) -> PlayerProfile | None:
        clean_id = validate_player_id(player_id)
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT player_id, display_name, created_at, updated_at, last_seen_at, metadata_json
                FROM player_profiles
                WHERE player_id = ?
                """,
                (clean_id,),
            ).fetchone()
        return _row_to_profile(row) if row is not None else None

    def update_profile(
        self,
        player_id: str,
        *,
        display_name: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> PlayerProfile:
        clean_id = validate_player_id(player_id)
        if display_name is None and metadata is None:
            raise ValidationError("At least one of 'display_name' or 'metadata' must be provided.")

        new_name = validate_display_name(display_name) if display_name is not None else None
        new_metadata = validate_metadata(metadata) if metadata is not None else None
        now = utc_now_iso()

        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT player_id, display_name, created_at, updated_at, last_seen_at, metadata_json
                FROM player_profiles
                WHERE player_id = ?
                """,
                (clean_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Player profile '{clean_id}' was not found.")

            final_name = new_name if new_name is not None else str(row["display_name"])
            final_metadata_json = (
                json.dumps(new_metadata, allow_nan=False, separators=(",", ":"))
                if new_metadata is not None
                else str(row["metadata_json"])
            )

            conn.execute(
                """
                UPDATE player_profiles
                SET display_name = ?, metadata_json = ?, updated_at = ?
                WHERE player_id = ?
                """,
                (final_name, final_metadata_json, now, clean_id),
            )
            updated = conn.execute(
                """
                SELECT player_id, display_name, created_at, updated_at, last_seen_at, metadata_json
                FROM player_profiles
                WHERE player_id = ?
                """,
                (clean_id,),
            ).fetchone()

        return _row_to_profile(updated)

    def delete_profile(self, player_id: str) -> bool:
        clean_id = validate_player_id(player_id)
        # Foreign keys are enabled per connection in Database.connect(), so child rows
        # in progression, inventory, wallets, and economy_ledger cascade automatically.
        with self._db.connect() as conn:
            cursor = conn.execute(
                "DELETE FROM player_profiles WHERE player_id = ?",
                (clean_id,),
            )
            return cursor.rowcount > 0
