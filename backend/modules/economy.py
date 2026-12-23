"""Economy domain models and service contract (tables: player_wallets, economy_ledger)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class WalletBalance:
    """Current non-negative balance for a single player currency."""

    player_id: str
    currency_code: str
    balance: int
    updated_at: str


@dataclass(frozen=True)
class LedgerEntry:
    """Immutable currency transaction audit entry."""

    transaction_id: str
    player_id: str
    currency_code: str
    delta: int
    balance_after: int
    reason: str
    idempotency_key: str | None
    created_at: str


class EconomyService(Protocol):
    """Contract for economy operations (implementation planned for M2.1+)."""

    def list_wallets(self, player_id: str) -> list[WalletBalance]: ...

    def apply_transaction(
        self,
        player_id: str,
        currency_code: str,
        *,
        delta: int,
        reason: str,
        idempotency_key: str | None = None,
    ) -> LedgerEntry: ...

    def list_ledger(
        self,
        player_id: str,
        *,
        currency_code: str | None = None,
        limit: int = 50,
    ) -> list[LedgerEntry]: ...
