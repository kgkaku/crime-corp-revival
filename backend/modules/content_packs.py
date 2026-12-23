"""Immutable, versioned JSON content packs for local-first game startup."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Any, Protocol

from ..db import Database, utc_now_iso
from ..errors import ConflictError, NotFoundError, ValidationError

IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
VERSION = re.compile(r"^[0-9]+(?:\.[0-9]+){0,3}$")
MAX_MANIFEST_BYTES = 48_000


def validate_pack_id(value: Any) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValidationError("pack_id must be a valid 1-64 character identifier.")
    return value


def validate_pack_version(value: Any) -> str:
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        raise ValidationError("version must be a dotted numeric version.")
    return value


def encode_manifest(value: Any) -> tuple[str, str]:
    if not isinstance(value, dict):
        raise ValidationError("manifest must be a JSON object.")
    try:
        encoded = json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise ValidationError("manifest must contain only valid JSON values.") from exc
    if len(encoded.encode("utf-8")) > MAX_MANIFEST_BYTES:
        raise ValidationError(f"manifest must not exceed {MAX_MANIFEST_BYTES} bytes.")
    digest = hashlib.sha256(encoded.encode("utf-8")).hexdigest()
    return encoded, digest


@dataclass(frozen=True)
class ContentPack:
    pack_id: str
    version: str
    manifest: dict[str, Any]
    sha256: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "pack_id": self.pack_id,
            "version": self.version,
            "manifest": self.manifest,
            "sha256": self.sha256,
            "created_at": self.created_at,
        }


class ContentPackService(Protocol):
    def list_packs(self) -> list[ContentPack]: ...
    def get_pack(self, pack_id: str, version: str) -> ContentPack | None: ...
    def publish_pack(self, pack_id: str, version: str, manifest: dict[str, Any]) -> ContentPack: ...


def _from_row(row: sqlite3.Row) -> ContentPack:
    return ContentPack(
        pack_id=str(row["pack_id"]),
        version=str(row["version"]),
        manifest=json.loads(str(row["manifest_json"])),
        sha256=str(row["sha256"]),
        created_at=str(row["created_at"]),
    )


class SQLiteContentPackService:
    """SQLite catalog; published pack versions are immutable."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def list_packs(self) -> list[ContentPack]:
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT pack_id, version, manifest_json, sha256, created_at
                FROM content_packs ORDER BY pack_id, created_at DESC
                """
            ).fetchall()
        return [_from_row(row) for row in rows]

    def get_pack(self, pack_id: str, version: str) -> ContentPack | None:
        clean_id = validate_pack_id(pack_id)
        clean_version = validate_pack_version(version)
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT pack_id, version, manifest_json, sha256, created_at
                FROM content_packs WHERE pack_id = ? AND version = ?
                """,
                (clean_id, clean_version),
            ).fetchone()
        return _from_row(row) if row is not None else None

    def publish_pack(self, pack_id: str, version: str, manifest: dict[str, Any]) -> ContentPack:
        clean_id = validate_pack_id(pack_id)
        clean_version = validate_pack_version(version)
        encoded, digest = encode_manifest(manifest)
        now = utc_now_iso()
        with self._db.connect(immediate=True) as conn:
            existing = conn.execute(
                "SELECT sha256 FROM content_packs WHERE pack_id = ? AND version = ?",
                (clean_id, clean_version),
            ).fetchone()
            if existing is not None:
                if str(existing["sha256"]) != digest:
                    raise ConflictError("Published content pack versions are immutable.")
                row = conn.execute(
                    """
                    SELECT pack_id, version, manifest_json, sha256, created_at
                    FROM content_packs WHERE pack_id = ? AND version = ?
                    """,
                    (clean_id, clean_version),
                ).fetchone()
                return _from_row(row)
            conn.execute(
                """
                INSERT INTO content_packs (pack_id, version, manifest_json, sha256, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (clean_id, clean_version, encoded, digest, now),
            )
            row = conn.execute(
                """
                SELECT pack_id, version, manifest_json, sha256, created_at
                FROM content_packs WHERE pack_id = ? AND version = ?
                """,
                (clean_id, clean_version),
            ).fetchone()
        assert row is not None
        return _from_row(row)
