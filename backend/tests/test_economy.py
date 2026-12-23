"""Unit, rollback, concurrency, and HTTP integration tests for Economy service and API (M2.2.0)."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.config import ServerConfig
from backend.db import Database
from backend.errors import ConflictError, InsufficientFundsError, NotFoundError, ValidationError
from backend.modules.economy import SQLiteEconomyService
from backend.modules.profiles import SQLiteProfileService
from backend.server import create_server


def _http_request(
    url: str,
    *,
    method: str = "GET",
    payload: object | None = None,
) -> tuple[int, dict | None, dict[str, str]]:
    headers: dict[str, str] = {}
    data: bytes | None = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=5) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            raw = resp.read()
            return resp.status, json.loads(raw.decode("utf-8")) if raw else None, resp_headers
    except HTTPError as err:
        resp_headers = {k.lower(): v for k, v in err.headers.items()}
        raw = err.read()
        err.close()
        return err.code, json.loads(raw.decode("utf-8")) if raw else None, resp_headers


class EconomyServiceUnitTests(unittest.TestCase):
    """Direct unit tests covering transactions, idempotency, rollback, and concurrency."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmpdir.name) / "economy_unit.db")
        self.db = Database(db_path)
        self.db.initialize()
        self.profiles = SQLiteProfileService(self.db)
        self.service = SQLiteEconomyService(self.db)
        self.player = self.profiles.create_profile("Banker")

    def tearDown(self) -> None:
        self.db.close()
        self.tmpdir.cleanup()

    def test_credit_debit_idempotency_and_insufficient_funds(self) -> None:
        tx1 = self.service.credit(
            self.player.player_id,
            "credits",
            amount=100,
            reason="initial_grant",
            idempotency_key="tx-key-1",
        )
        self.assertEqual(tx1.balance_after, 100)

        # Idempotent replay returns exact original transaction without double-crediting.
        replay, created = self.service.apply_transaction_with_status(
            self.player.player_id,
            "credits",
            delta=100,
            reason="initial_grant",
            idempotency_key="tx-key-1",
        )
        self.assertFalse(created)
        self.assertEqual(replay, tx1)

        # Reusing key with different parameters raises ConflictError.
        with self.assertRaises(ConflictError):
            self.service.credit(
                self.player.player_id,
                "credits",
                amount=50,
                reason="initial_grant",
                idempotency_key="tx-key-1",
            )

        # Debit succeeds.
        tx2 = self.service.debit(
            self.player.player_id,
            "credits",
            amount=40,
            reason="test_purchase",
            idempotency_key="tx-key-2",
        )
        self.assertEqual(tx2.balance_after, 60)

        # Over-debit rejected with InsufficientFundsError; wallet & ledger unchanged.
        with self.assertRaises(InsufficientFundsError):
            self.service.debit(
                self.player.player_id,
                "credits",
                amount=61,
                reason="too_expensive",
            )

        wallets = self.service.list_wallets(self.player.player_id)
        self.assertEqual(len(wallets), 1)
        self.assertEqual(wallets[0].balance, 60)
        ledger = self.service.list_ledger(self.player.player_id, currency_code="credits")
        self.assertEqual(ledger, [tx2, tx1])

    def test_transaction_rolls_back_wallet_on_ledger_failure(self) -> None:
        # Install a temporary trigger that forces ledger insert to abort.
        with self.db.connect() as conn:
            conn.execute(
                """
                CREATE TRIGGER fail_ledger_insert
                BEFORE INSERT ON economy_ledger
                BEGIN
                    SELECT RAISE(ABORT, 'simulated ledger failure');
                END;
                """
            )

        with self.assertRaises(sqlite3.IntegrityError):
            self.service.credit(
                self.player.player_id,
                "credits",
                amount=500,
                reason="should_rollback",
            )

        # Wallet must NOT have been created/credited.
        self.assertEqual(self.service.list_wallets(self.player.player_id), [])
        self.assertEqual(self.service.list_ledger(self.player.player_id), [])

    def test_concurrent_debits_prevent_negative_balance(self) -> None:
        self.service.credit(self.player.player_id, "credits", amount=100, reason="seed")

        successes = 0
        failures = 0
        lock = threading.Lock()
        barrier = threading.Barrier(5)

        def debit_worker(idx: int) -> None:
            nonlocal successes, failures
            barrier.wait()
            try:
                self.service.debit(
                    self.player.player_id,
                    "credits",
                    amount=30,
                    reason="concurrent_spend",
                    idempotency_key=f"conc-{idx}",
                )
                with lock:
                    successes += 1
            except InsufficientFundsError:
                with lock:
                    failures += 1

        threads = [threading.Thread(target=debit_worker, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(successes, 3)
        self.assertEqual(failures, 2)
        wallets = self.service.list_wallets(self.player.player_id)
        self.assertEqual(wallets[0].balance, 10)
        self.assertEqual(len(self.service.list_ledger(self.player.player_id)), 4)

    def test_validation_and_missing_profile(self) -> None:
        with self.assertRaises(NotFoundError):
            self.service.list_wallets("missing-player")
        with self.assertRaises(NotFoundError):
            self.service.credit("missing-player", "credits", amount=10, reason="seed")

        for bad_delta in (0, True, "10"):
            with self.assertRaises(ValidationError):
                self.service.apply_transaction(
                    self.player.player_id,
                    "credits",
                    delta=bad_delta,  # type: ignore[arg-type]
                    reason="bad",
                )
        with self.assertRaises(ValidationError):
            self.service.credit(self.player.player_id, "credits", amount=0, reason="bad")
        with self.assertRaises(ValidationError):
            self.service.debit(self.player.player_id, "credits", amount=-5, reason="bad")
        with self.assertRaises(ValidationError):
            self.service.apply_transaction(self.player.player_id, "bad currency", delta=10, reason="bad")
        with self.assertRaises(ValidationError):
            self.service.apply_transaction(self.player.player_id, "credits", delta=10, reason="   ")


class EconomyHTTPIntegrationTests(unittest.TestCase):
    """HTTP integration tests for wallets, transactions, and ledger endpoints."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmpdir.name) / "economy_http.db")
        self.server = create_server(ServerConfig(host="127.0.0.1", port=0, db_path=db_path))
        host, port = self.server.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        _, profile, _ = _http_request(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            payload={"display_name": "Treasurer"},
        )
        assert profile is not None
        self.player_id = profile["player_id"]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.server.database.close()
        self.tmpdir.cleanup()

    def test_economy_http_lifecycle(self) -> None:
        wallets_url = f"{self.base_url}/api/v1/profiles/{self.player_id}/wallets"
        tx_url = f"{wallets_url}/credits/transactions"
        ledger_url = f"{self.base_url}/api/v1/profiles/{self.player_id}/economy/ledger"

        # Credit -> 201 Created.
        status, tx1, _ = _http_request(
            tx_url,
            method="POST",
            payload={"delta": 200, "reason": "reward", "idempotency_key": "http-tx-1"},
        )
        self.assertEqual(status, 201)
        assert tx1 is not None
        self.assertEqual(tx1["balance_after"], 200)

        # Duplicate idempotent replay -> 200 OK with same transaction_id.
        status, replay, _ = _http_request(
            tx_url,
            method="POST",
            payload={"delta": 200, "reason": "reward", "idempotency_key": "http-tx-1"},
        )
        self.assertEqual(status, 200)
        assert replay is not None
        self.assertEqual(replay["transaction_id"], tx1["transaction_id"])

        # Mismatched idempotency key reuse -> 409 Conflict.
        status, err, _ = _http_request(
            tx_url,
            method="POST",
            payload={"delta": 100, "reason": "reward", "idempotency_key": "http-tx-1"},
        )
        self.assertEqual(status, 409)
        assert err is not None
        self.assertEqual(err["error"]["code"], "conflict")

        # Insufficient balance debit -> 422 Unprocessable Entity.
        status, err, _ = _http_request(
            tx_url,
            method="POST",
            payload={"delta": -250, "reason": "spend"},
        )
        self.assertEqual(status, 422)
        assert err is not None
        self.assertEqual(err["error"]["code"], "insufficient_funds")

        # Valid debit -> 201 Created.
        status, tx2, _ = _http_request(
            tx_url,
            method="POST",
            payload={"delta": -50, "reason": "spend"},
        )
        self.assertEqual(status, 201)
        assert tx2 is not None
        self.assertEqual(tx2["balance_after"], 150)

        # Check wallets & filtered ledger.
        status, wallets, _ = _http_request(wallets_url)
        self.assertEqual(status, 200)
        assert wallets is not None
        self.assertEqual(len(wallets["wallets"]), 1)
        self.assertEqual(wallets["wallets"][0]["balance"], 150)

        status, ledger, _ = _http_request(f"{ledger_url}?currency_code=credits&limit=5")
        self.assertEqual(status, 200)
        assert ledger is not None
        self.assertEqual(ledger["entries"], [tx2, tx1])

        # Unsupported methods -> 405 with Allow header.
        status, _, headers = _http_request(tx_url, method="GET")
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("allow"), "POST")

        status, _, headers = _http_request(wallets_url, method="DELETE")
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("allow"), "GET")


if __name__ == "__main__":
    unittest.main()
