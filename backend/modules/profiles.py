"""Player profile domain model and service contract (owned table: player_profiles)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class PlayerProfile:
    """Local player identity record."""

    player_id: str
    display_name: str
    created_at: str
    updated_at: str
    last_seen_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class ProfileService(Protocol):
    """Contract for player profile operations (implementation planned for M2.1+)."""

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
