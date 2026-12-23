"""Inventory domain models, contract, and SQLite service (tables: item_definitions, player_inventory)."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Protocol

from ..db import Database, utc_now_iso
from ..errors import ConflictError, NotFoundError, ValidationError
from .profiles import validate_player_id

ITEM_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
CATEGORY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
MAX_STACK_LIMIT = 1_000_000_000
MAX_JSON_BYTES = 16_384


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


def validate_item_id(item_id: Any) -> str:
    """Validate project-authored item_id."""
    if not isinstance(item_id, str) or not ITEM_ID_PATTERN.fullmatch(item_id):
        raise ValidationError(
            "item_id must be 1-128 characters starting with alphanumeric and containing only letters, digits, '.', '_', or '-'."
        )
    return item_id


def validate_category(category: Any) -> str:
    """Validate item category."""
    if not isinstance(category, str) or not CATEGORY_PATTERN.fullmatch(category):
        raise ValidationError(
            "category must be 1-64 characters starting with alphanumeric and containing only letters, digits, '.', '_', or '-'."
        )
    return category


def validate_max_stack(max_stack: Any) -> int:
    """Validate maximum stack size (>= 1)."""
    val = _require_strict_int(max_stack, "max_stack")
    if val < 1 or val > MAX_STACK_LIMIT:
        raise ValidationError(f"max_stack must be between 1 and {MAX_STACK_LIMIT}.")
    return val


def validate_quantity(quantity: Any) -> int:
    """Validate explicit inventory quantity (>= 0)."""
    val = _require_strict_int(quantity, "quantity")
    if val < 0 or val > MAX_STACK_LIMIT:
        raise ValidationError(f"quantity must be between 0 and {MAX_STACK_LIMIT}.")
    return val


def validate_delta(delta: Any) -> int:
    """Validate non-zero inventory quantity adjustment delta."""
    val = _require_strict_int(delta, "delta")
    if val == 0 or abs(val) > MAX_STACK_LIMIT:
        raise ValidationError(f"delta must be a non-zero integer within [-{MAX_STACK_LIMIT}, {MAX_STACK_LIMIT}].")
    return val


@dataclass(frozen=True)
class ItemDefinition:
    """Project-authored item definition decoupled from original game assets."""

    item_id: str
    category: str
    max_stack: int = 1
    is_consumable: bool = False
    attributes: dict[str, Any] = field(default_factory=dict)
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize item definition to the API v1 JSON shape."""
        return {
            "item_id": self.item_id,
            "category": self.category,
            "max_stack": self.max_stack,
            "is_consumable": self.is_consumable,
            "attributes": self.attributes,
            "updated_at": self.updated_at,
        }


@dataclass(frozen=True)
class InventoryItem:
    """Player-owned stack or item instance."""

    player_id: str
    item_id: str
    quantity: int
    instance_data: dict[str, Any] = field(default_factory=dict)
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize inventory item to the API v1 JSON shape."""
        return {
            "player_id": self.player_id,
            "item_id": self.item_id,
            "quantity": self.quantity,
            "instance_data": self.instance_data,
            "updated_at": self.updated_at,
        }


class InventoryService(Protocol):
    """Contract for inventory operations."""

    def list_definitions(self) -> list[ItemDefinition]: ...

    def upsert_definition(self, definition: ItemDefinition) -> ItemDefinition: ...

    def list_inventory(self, player_id: str) -> list[InventoryItem]: ...

    def adjust_quantity(
        self,
        player_id: str,
        item_id: str,
        delta: int,
        *,
        instance_data: dict[str, Any] | None = None,
    ) -> InventoryItem: ...


def _row_to_definition(row: sqlite3.Row) -> ItemDefinition:
    return ItemDefinition(
        item_id=str(row["item_id"]),
        category=str(row["category"]),
        max_stack=int(row["max_stack"]),
        is_consumable=bool(row["is_consumable"]),
        attributes=json.loads(str(row["attributes_json"])),
        updated_at=str(row["updated_at"]),
    )


def _row_to_item(row: sqlite3.Row) -> InventoryItem:
    return InventoryItem(
        player_id=str(row["player_id"]),
        item_id=str(row["item_id"]),
        quantity=int(row["quantity"]),
        instance_data=json.loads(str(row["instance_data_json"])),
        updated_at=str(row["updated_at"]),
    )


def _ensure_profile_exists(conn: sqlite3.Connection, player_id: str) -> None:
    if conn.execute("SELECT 1 FROM player_profiles WHERE player_id = ?", (player_id,)).fetchone() is None:
        raise NotFoundError(f"Player profile '{player_id}' was not found.")


def _get_item_max_stack(conn: sqlite3.Connection, item_id: str) -> int:
    row = conn.execute(
        "SELECT max_stack FROM item_definitions WHERE item_id = ?",
        (item_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Item definition '{item_id}' was not found.")
    return int(row["max_stack"])


class SQLiteInventoryService:
    """SQLite-backed implementation of InventoryService."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def list_definitions(self) -> list[ItemDefinition]:
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT item_id, category, max_stack, is_consumable, attributes_json, updated_at
                FROM item_definitions
                ORDER BY item_id ASC
                """
            ).fetchall()
        return [_row_to_definition(row) for row in rows]

    def get_definition(self, item_id: str) -> ItemDefinition | None:
        clean_item_id = validate_item_id(item_id)
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT item_id, category, max_stack, is_consumable, attributes_json, updated_at
                FROM item_definitions
                WHERE item_id = ?
                """,
                (clean_item_id,),
            ).fetchone()
        return _row_to_definition(row) if row is not None else None

    def upsert_definition_with_status(self, definition: ItemDefinition) -> tuple[ItemDefinition, bool]:
        """Insert or update an item definition and return (entry, created)."""
        clean_item_id = validate_item_id(definition.item_id)
        clean_category = validate_category(definition.category)
        clean_max_stack = validate_max_stack(definition.max_stack)
        if not isinstance(definition.is_consumable, bool):
            raise ValidationError("is_consumable must be a boolean.")
        attributes_json = _validate_json_dict(definition.attributes, "attributes")
        now = utc_now_iso()

        with self._db.connect(immediate=True) as conn:
            existed = (
                conn.execute(
                    "SELECT 1 FROM item_definitions WHERE item_id = ?",
                    (clean_item_id,),
                ).fetchone()
                is not None
            )
            max_owned = conn.execute(
                "SELECT COALESCE(MAX(quantity), 0) FROM player_inventory WHERE item_id = ?",
                (clean_item_id,),
            ).fetchone()[0]
            if clean_max_stack < int(max_owned):
                raise ConflictError(
                    f"Cannot lower max_stack to {clean_max_stack}; an inventory holds {max_owned}."
                )

            conn.execute(
                """
                INSERT INTO item_definitions
                    (item_id, category, max_stack, is_consumable, attributes_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (item_id) DO UPDATE SET
                    category = excluded.category,
                    max_stack = excluded.max_stack,
                    is_consumable = excluded.is_consumable,
                    attributes_json = excluded.attributes_json,
                    updated_at = excluded.updated_at
                """,
                (
                    clean_item_id,
                    clean_category,
                    clean_max_stack,
                    int(definition.is_consumable),
                    attributes_json,
                    now,
                ),
            )
            row = conn.execute(
                """
                SELECT item_id, category, max_stack, is_consumable, attributes_json, updated_at
                FROM item_definitions
                WHERE item_id = ?
                """,
                (clean_item_id,),
            ).fetchone()

        return _row_to_definition(row), not existed

    def upsert_definition(self, definition: ItemDefinition) -> ItemDefinition:
        stored, _ = self.upsert_definition_with_status(definition)
        return stored

    def list_inventory(self, player_id: str) -> list[InventoryItem]:
        clean_player_id = validate_player_id(player_id)
        with self._db.connect() as conn:
            _ensure_profile_exists(conn, clean_player_id)
            rows = conn.execute(
                """
                SELECT player_id, item_id, quantity, instance_data_json, updated_at
                FROM player_inventory
                WHERE player_id = ?
                ORDER BY item_id ASC
                """,
                (clean_player_id,),
            ).fetchall()
        return [_row_to_item(row) for row in rows]

    def adjust_quantity(
        self,
        player_id: str,
        item_id: str,
        delta: int,
        *,
        instance_data: dict[str, Any] | None = None,
    ) -> InventoryItem:
        clean_player_id = validate_player_id(player_id)
        clean_item_id = validate_item_id(item_id)
        clean_delta = validate_delta(delta)
        instance_json = (
            _validate_json_dict(instance_data, "instance_data")
            if instance_data is not None
            else None
        )
        now = utc_now_iso()

        with self._db.connect(immediate=True) as conn:
            _ensure_profile_exists(conn, clean_player_id)
            max_stack = _get_item_max_stack(conn, clean_item_id)
            existing = conn.execute(
                """
                SELECT quantity, instance_data_json
                FROM player_inventory
                WHERE player_id = ? AND item_id = ?
                """,
                (clean_player_id, clean_item_id),
            ).fetchone()

            current_qty = int(existing["quantity"]) if existing is not None else 0
            current_data_json = str(existing["instance_data_json"]) if existing is not None else "{}"
            new_qty = current_qty + clean_delta

            if new_qty < 0:
                raise ConflictError(
                    f"Insufficient quantity for item '{clean_item_id}': have {current_qty}, delta {clean_delta}.",
                    code="insufficient_quantity",
                )
            if new_qty > max_stack:
                raise ConflictError(
                    f"Quantity {new_qty} exceeds max_stack {max_stack} for item '{clean_item_id}'.",
                    code="stack_limit_exceeded",
                )

            final_data_json = instance_json if instance_json is not None else current_data_json
            if new_qty == 0:
                conn.execute(
                    "DELETE FROM player_inventory WHERE player_id = ? AND item_id = ?",
                    (clean_player_id, clean_item_id),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO player_inventory
                        (player_id, item_id, quantity, instance_data_json, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (player_id, item_id) DO UPDATE SET
                        quantity = excluded.quantity,
                        instance_data_json = excluded.instance_data_json,
                        updated_at = excluded.updated_at
                    """,
                    (clean_player_id, clean_item_id, new_qty, final_data_json, now),
                )

        return InventoryItem(
            player_id=clean_player_id,
            item_id=clean_item_id,
            quantity=new_qty,
            instance_data=json.loads(final_data_json),
            updated_at=now,
        )

    def set_quantity(
        self,
        player_id: str,
        item_id: str,
        quantity: int,
        *,
        instance_data: dict[str, Any] | None = None,
    ) -> InventoryItem:
        """Atomically set an item's explicit quantity (>= 0); removes row when quantity is 0."""
        clean_player_id = validate_player_id(player_id)
        clean_item_id = validate_item_id(item_id)
        clean_qty = validate_quantity(quantity)
        instance_json = (
            _validate_json_dict(instance_data, "instance_data")
            if instance_data is not None
            else None
        )
        now = utc_now_iso()

        with self._db.connect(immediate=True) as conn:
            _ensure_profile_exists(conn, clean_player_id)
            max_stack = _get_item_max_stack(conn, clean_item_id)
            if clean_qty > max_stack:
                raise ConflictError(
                    f"Quantity {clean_qty} exceeds max_stack {max_stack} for item '{clean_item_id}'.",
                    code="stack_limit_exceeded",
                )

            existing = conn.execute(
                """
                SELECT instance_data_json
                FROM player_inventory
                WHERE player_id = ? AND item_id = ?
                """,
                (clean_player_id, clean_item_id),
            ).fetchone()
            final_data_json = (
                instance_json
                if instance_json is not None
                else (str(existing["instance_data_json"]) if existing is not None else "{}")
            )

            if clean_qty == 0:
                conn.execute(
                    "DELETE FROM player_inventory WHERE player_id = ? AND item_id = ?",
                    (clean_player_id, clean_item_id),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO player_inventory
                        (player_id, item_id, quantity, instance_data_json, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT (player_id, item_id) DO UPDATE SET
                        quantity = excluded.quantity,
                        instance_data_json = excluded.instance_data_json,
                        updated_at = excluded.updated_at
                    """,
                    (clean_player_id, clean_item_id, clean_qty, final_data_json, now),
                )

        return InventoryItem(
            player_id=clean_player_id,
            item_id=clean_item_id,
            quantity=clean_qty,
            instance_data=json.loads(final_data_json),
            updated_at=now,
        )
