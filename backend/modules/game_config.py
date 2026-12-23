"""Game configuration domain model and service contract (owned table: game_config)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class ConfigEntry:
    """Versioned, namespaced runtime configuration entry."""

    config_key: str
    namespace: str
    value: Any
    version: int = 1
    description: str | None = None
    updated_at: str = ""


class GameConfigService(Protocol):
    """Contract for configuration operations (implementation planned for M2.1+)."""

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
