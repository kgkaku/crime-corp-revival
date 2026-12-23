"""Game configuration domain model, contract, and SQLite service (table: game_config)."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any, Protocol

from ..db import Database, utc_now_iso
from ..errors import ValidationError

CONFIG_KEY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
NAMESPACE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
MAX_VALUE_BYTES = 65_536
MAX_DESCRIPTION_LENGTH = 500


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def validate_config_key(config_key: str) -> str:
    """Validate a config key (letters, digits, '.', '_', '-'; max 128 chars)."""
    if not isinstance(config_key, str) or not CONFIG_KEY_PATTERN.fullmatch(config_key):
        raise ValidationError(
            "config_key must be 1-128 characters starting with alphanumeric and containing only letters, digits, '.', '_', or '-'."
        )
    return config_key


def validate_namespace(namespace: Any) -> str:
    """Validate a config namespace (letters, digits, '_', '-'; max 64 chars)."""
    if not isinstance(namespace, str) or not NAMESPACE_PATTERN.fullmatch(namespace):
        raise ValidationError(
            "namespace must be 1-64 characters starting with alphanumeric and containing only letters, digits, '_', or '-'."
        )
    return namespace


def validate_config_value(value: Any) -> str:
    """Validate that value is valid strict JSON within size bounds and return encoded JSON."""
    try:
        encoded = json.dumps(value, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValidationError("value must be a valid JSON value (no NaN or Infinity).") from exc
    if len(encoded.encode("utf-8")) > MAX_VALUE_BYTES:
        raise ValidationError(f"value must not exceed {MAX_VALUE_BYTES} bytes.")
    return encoded


def validate_description(description: Any) -> str | None:
    """Validate an optional human-readable config description."""
    if description is None:
        return None
    if not isinstance(description, str):
        raise ValidationError("description must be a string or null.")
    if _has_control_chars(description):
        raise ValidationError("description must not contain control characters.")
    trimmed = description.strip()
    if len(trimmed) > MAX_DESCRIPTION_LENGTH:
        raise ValidationError(
            f"description must be at most {MAX_DESCRIPTION_LENGTH} characters."
        )
    return trimmed or None


@dataclass(frozen=True)
class ConfigEntry:
    """Versioned, namespaced runtime configuration entry."""

    config_key: str
    namespace: str
    value: Any
    version: int = 1
    description: str | None = None
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize the configuration entry to the API v1 JSON shape."""
        return {
            "config_key": self.config_key,
            "namespace": self.namespace,
            "value": self.value,
            "version": self.version,
            "description": self.description,
            "updated_at": self.updated_at,
        }


class GameConfigService(Protocol):
    """Contract for configuration operations."""

    def list_entries(self, *, namespace: str | None = None) -> list[ConfigEntry]: ...

    def get_entry(self, config_key: str) -> ConfigEntry | None: ...

    def put_entry(
        self,
        config_key: str,
        *,
        namespace: str,
        value: Any,
        description: str | None = None,
    ) -> ConfigEntry: ...


def _row_to_entry(row: sqlite3.Row) -> ConfigEntry:
    return ConfigEntry(
        config_key=str(row["config_key"]),
        namespace=str(row["namespace"]),
        value=json.loads(str(row["value_json"])),
        version=int(row["version"]),
        description=str(row["description"]) if row["description"] is not None else None,
        updated_at=str(row["updated_at"]),
    )


class SQLiteGameConfigService:
    """SQLite-backed implementation of GameConfigService."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def list_entries(self, *, namespace: str | None = None) -> list[ConfigEntry]:
        if namespace is not None:
            clean_ns = validate_namespace(namespace)
            with self._db.connect() as conn:
                rows = conn.execute(
                    """
                    SELECT config_key, namespace, value_json, version, description, updated_at
                    FROM game_config
                    WHERE namespace = ?
                    ORDER BY config_key ASC
                    """,
                    (clean_ns,),
                ).fetchall()
        else:
            with self._db.connect() as conn:
                rows = conn.execute(
                    """
                    SELECT config_key, namespace, value_json, version, description, updated_at
                    FROM game_config
                    ORDER BY config_key ASC
                    """
                ).fetchall()
        return [_row_to_entry(row) for row in rows]

    def get_entry(self, config_key: str) -> ConfigEntry | None:
        clean_key = validate_config_key(config_key)
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT config_key, namespace, value_json, version, description, updated_at
                FROM game_config
                WHERE config_key = ?
                """,
                (clean_key,),
            ).fetchone()
        return _row_to_entry(row) if row is not None else None

    def put_entry(
        self,
        config_key: str,
        *,
        namespace: str,
        value: Any,
        description: str | None = None,
    ) -> ConfigEntry:
        clean_key = validate_config_key(config_key)
        clean_ns = validate_namespace(namespace)
        value_json = validate_config_value(value)
        clean_desc = validate_description(description)
        now = utc_now_iso()

        with self._db.connect() as conn:
            conn.execute(
                """
                INSERT INTO game_config
                    (config_key, namespace, value_json, version, description, updated_at)
                VALUES (?, ?, ?, 1, ?, ?)
                ON CONFLICT (config_key) DO UPDATE SET
                    namespace = excluded.namespace,
                    value_json = excluded.value_json,
                    version = game_config.version + 1,
                    description = excluded.description,
                    updated_at = excluded.updated_at
                """,
                (clean_key, clean_ns, value_json, clean_desc, now),
            )
            row = conn.execute(
                """
                SELECT config_key, namespace, value_json, version, description, updated_at
                FROM game_config
                WHERE config_key = ?
                """,
                (clean_key,),
            ).fetchone()

        return _row_to_entry(row)
