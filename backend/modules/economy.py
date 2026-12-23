"""Economy domain models, contract, and SQLite service (tables: player_wallets, economy_ledger)."""

from __future__ import annotations

import re
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any, Protocol

from ..db import Database, utc_now_iso
from ..errors import ConflictError, InsufficientFundsError, NotFoundError, ValidationError
from .profiles import validate_player_id

CURRENCY_CODE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
MAX_DELTA = 1_000_000_000_000
MAX_REASON_LENGTH = 128
MAX_IDEMPOTENCY_KEY_LENGTH = 128
MAX_LIST_LIMIT = 200


def _has_control_chars(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _require_strict_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field_name} must be an integer.")
    return value


def validate_currency_code(currency_code: Any) -> str:
    """Validate currency code identifier."""
    if not isinstance(currency_code, str) or not CURRENCY_CODE_PATTERN.fullmatch(currency_code):
        raise ValidationError(
            "currency_code must be 1-32 characters starting with alphanumeric and containing only letters, digits, '.', '_', or '-'."
        )
    return currency_code


def validate_delta(delta: Any) -> int:
    """Validate non-zero transaction delta."""
    val = _require_strict_int(delta, "delta")
    if val == 0 or abs(val) > MAX_DELTA:
        raise ValidationError(f"delta must be a non-zero integer within [-{MAX_DELTA}, {MAX_DELTA}].")
    return val


def validate_reason(reason: Any) -> str:
    """Validate transaction reason string."""
    if not isinstance(reason, str):
        raise ValidationError("reason must be a string.")
    if _has_control_chars(reason):
        raise ValidationError("reason must not contain control characters.")
    trimmed = reason.strip()
    if not trimmed:
        raise ValidationError("reason must not be empty.")
    if len(trimmed) > MAX_REASON_LENGTH:
        raise ValidationError(f"reason must be at most {MAX_REASON_LENGTH} characters.")
    return trimmed


def validate_idempotency_key(idempotency_key: Any) -> str | None:
    """Validate optional idempotency key."""
    if idempotency_key is None:
        return None
    if not isinstance(idempotency_key, str):
        raise ValidationError("idempotency_key must be a string or null.")
    if _has_control_chars(idempotency_key):
        raise ValidationError("idempotency_key must not contain control characters.")
    trimmed = idempotency_key.strip()
    if not trimmed:
        raise ValidationError("idempotency_key must not be empty when provided.")
    if len(trimmed) > MAX_IDEMPOTENCY_KEY_LENGTH:
        raise ValidationError(f"idempotency_key must be at most {MAX_IDEMPOTENCY_KEY_LENGTH} characters.")
    return trimmed


def validate_limit(limit: Any) -> int:
    """Validate ledger list limit."""
    val = _require_strict_int(limit, "limit")
    if val < 1 or val > MAX_LIST_LIMIT:
        raise ValidationError(f"limit must be between 1 and {MAX_LIST_LIMIT}.")
    return val


@dataclass(frozen=True)
class WalletBalance:
    """Current non-negative balance for a single player currency."""

    player_id: str
    currency_code: str
    balance: int
    updated_at: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize wallet balance to the API v1 JSON shape."""
        return {
            "player_id": self.player_id,
            "currency_code": self.currency_code,
            "balance": self.balance,
            "updated_at": self.updated_at,
        }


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

    def to_dict(self) -> dict[str, Any]:
        """Serialize ledger entry to the API v1 JSON shape."""
        return {
            "transaction_id": self.transaction_id,
            "player_id": self.player_id,
            "currency_code": self.currency_code,
            "delta": self.delta,
            "balance_after": self.balance_after,
            "reason": self.reason,
            "idempotency_key": self.idempotency_key,
            "created_at": self.created_at,
        }


class EconomyService(Protocol):
    """Contract for economy operations."""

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


def _row_to_wallet(row: sqlite3.Row) -> WalletBalance:
    return WalletBalance(
        player_id=str(row["player_id"]),
        currency_code=str(row["currency_code"]),
        balance=int(row["balance"]),
        updated_at=str(row["updated_at"]),
    )


def _row_to_ledger(row: sqlite3.Row) -> LedgerEntry:
    return LedgerEntry(
        transaction_id=str(row["transaction_id"]),
        player_id=str(row["player_id"]),
        currency_code=str(row["currency_code"]),
        delta=int(row["delta"]),
        balance_after=int(row["balance_after"]),
        reason=str(row["reason"]),
        idempotency_key=str(row["idempotency_key"]) if row["idempotency_key"] is not None else None,
        created_at=str(row["created_at"]),
    )


def _ensure_profile_exists(conn: sqlite3.Connection, player_id: str) -> None:
    if conn.execute("SELECT 1 FROM player_profiles WHERE player_id = ?", (player_id,)).fetchone() is None:
        raise NotFoundError(f"Player profile '{player_id}' was not found.")


class SQLiteEconomyService:
    """SQLite-backed atomic wallet and immutable ledger service."""

    def __init__(self, database: Database) -> None:
        self._db = database

    def list_wallets(self, player_id: str) -> list[WalletBalance]:
        clean_player_id = validate_player_id(player_id)
        with self._db.connect() as conn:
            _ensure_profile_exists(conn, clean_player_id)
            rows = conn.execute(
                """
                SELECT player_id, currency_code, balance, updated_at
                FROM player_wallets
                WHERE player_id = ?
                ORDER BY currency_code ASC
                """,
                (clean_player_id,),
            ).fetchall()
        return [_row_to_wallet(row) for row in rows]

    def apply_transaction_with_status(
        self,
        player_id: str,
        currency_code: str,
        *,
        delta: int,
        reason: str,
        idempotency_key: str | None = None,
    ) -> tuple[LedgerEntry, bool]:
        """Atomically credit/debit a wallet and record a ledger entry.

        Returns (entry, created), where created=False indicates a safe idempotent replay.
        """
        clean_player_id = validate_player_id(player_id)
        clean_currency = validate_currency_code(currency_code)
        clean_delta = validate_delta(delta)
        clean_reason = validate_reason(reason)
        clean_key = validate_idempotency_key(idempotency_key)
        now = utc_now_iso()

        with self._db.connect(immediate=True) as conn:
            _ensure_profile_exists(conn, clean_player_id)

            if clean_key is not None:
                existing_tx = conn.execute(
                    """
                    SELECT transaction_id, player_id, currency_code, delta, balance_after, reason, idempotency_key, created_at
                    FROM economy_ledger
                    WHERE idempotency_key = ?
                    """,
                    (clean_key,),
                ).fetchone()
                if existing_tx is not None:
                    entry = _row_to_ledger(existing_tx)
                    if (
                        entry.player_id == clean_player_id
                        and entry.currency_code == clean_currency
                        and entry.delta == clean_delta
                        and entry.reason == clean_reason
                    ):
                        return entry, False
                    raise ConflictError(
                        "idempotency_key was already used with different transaction parameters."
                    )

            wallet_row = conn.execute(
                """
                SELECT balance
                FROM player_wallets
                WHERE player_id = ? AND currency_code = ?
                """,
                (clean_player_id, clean_currency),
            ).fetchone()
            current_balance = int(wallet_row["balance"]) if wallet_row is not None else 0
            new_balance = current_balance + clean_delta
            if new_balance < 0:
                raise InsufficientFundsError(
                    f"Insufficient balance for '{clean_currency}': have {current_balance}, delta {clean_delta}."
                )

            conn.execute(
                """
                INSERT INTO player_wallets (player_id, currency_code, balance, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (player_id, currency_code) DO UPDATE SET
                    balance = excluded.balance,
                    updated_at = excluded.updated_at
                """,
                (clean_player_id, clean_currency, new_balance, now),
            )

            tx_id = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO economy_ledger
                    (transaction_id, player_id, currency_code, delta, balance_after, reason, idempotency_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (tx_id, clean_player_id, clean_currency, clean_delta, new_balance, clean_reason, clean_key, now),
            )

        return (
            LedgerEntry(
                transaction_id=tx_id,
                player_id=clean_player_id,
                currency_code=clean_currency,
                delta=clean_delta,
                balance_after=new_balance,
                reason=clean_reason,
                idempotency_key=clean_key,
                created_at=now,
            ),
            True,
        )

    def apply_transaction(
        self,
        player_id: str,
        currency_code: str,
        *,
        delta: int,
        reason: str,
        idempotency_key: str | None = None,
    ) -> LedgerEntry:
        entry, _ = self.apply_transaction_with_status(
            player_id,
            currency_code,
            delta=delta,
            reason=reason,
            idempotency_key=idempotency_key,
        )
        return entry

    def credit(
        self,
        player_id: str,
        currency_code: str,
        *,
        amount: int,
        reason: str,
        idempotency_key: str | None = None,
    ) -> LedgerEntry:
        """Credit a strictly positive amount to a player wallet."""
        val = _require_strict_int(amount, "amount")
        if val <= 0:
            raise ValidationError("amount must be a positive integer.")
        return self.apply_transaction(
            player_id,
            currency_code,
            delta=val,
            reason=reason,
            idempotency_key=idempotency_key,
        )

    def debit(
        self,
        player_id: str,
        currency_code: str,
        *,
        amount: int,
        reason: str,
        idempotency_key: str | None = None,
    ) -> LedgerEntry:
        """Debit a strictly positive amount from a player wallet."""
        val = _require_strict_int(amount, "amount")
        if val <= 0:
            raise ValidationError("amount must be a positive integer.")
        return self.apply_transaction(
            player_id,
            currency_code,
            delta=-val,
            reason=reason,
            idempotency_key=idempotency_key,
        )

    def list_ledger(
        self,
        player_id: str,
        *,
        currency_code: str | None = None,
        limit: int = 50,
    ) -> list[LedgerEntry]:
        clean_player_id = validate_player_id(player_id)
        clean_limit = validate_limit(limit)
        with self._db.connect() as conn:
            _ensure_profile_exists(conn, clean_player_id)
            if currency_code is not None:
                clean_currency = validate_currency_code(currency_code)
                rows = conn.execute(
                    """
                    SELECT transaction_id, player_id, currency_code, delta, balance_after, reason, idempotency_key, created_at
                    FROM economy_ledger
                    WHERE player_id = ? AND currency_code = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (clean_player_id, clean_currency, clean_limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT transaction_id, player_id, currency_code, delta, balance_after, reason, idempotency_key, created_at
                    FROM economy_ledger
                    WHERE player_id = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (clean_player_id, clean_limit),
                ).fetchall()
        return [_row_to_ledger(row) for row in rows]
