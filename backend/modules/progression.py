"""Progression domain models and service contract (tables: player_progression, player_progression_events)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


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


@dataclass(frozen=True)
class ProgressionEvent:
    """Append-only progression milestone or activity record."""

    event_id: str
    player_id: str
    event_type: str
    reference_id: str | None
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""


class ProgressionService(Protocol):
    """Contract for progression operations (implementation planned for M2.1+)."""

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
