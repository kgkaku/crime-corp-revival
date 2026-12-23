"""Inventory domain models and service contract (tables: item_definitions, player_inventory)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class ItemDefinition:
    """Project-authored item definition decoupled from original game assets."""

    item_id: str
    category: str
    max_stack: int = 1
    is_consumable: bool = False
    attributes: dict[str, Any] = field(default_factory=dict)
    updated_at: str = ""


@dataclass(frozen=True)
class InventoryItem:
    """Player-owned stack or item instance."""

    player_id: str
    item_id: str
    quantity: int
    instance_data: dict[str, Any] = field(default_factory=dict)
    updated_at: str = ""


class InventoryService(Protocol):
    """Contract for inventory operations (implementation planned for M2.1+)."""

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
