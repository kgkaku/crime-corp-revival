"""Automated tests for SQLite schema bootstrap and HTTP /health prototype."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend import API_VERSION, SCHEMA_VERSION, SERVICE_NAME, SERVICE_VERSION
from backend.config import ServerConfig
from backend.db import Database
from backend.modules import DOMAIN_MODULES
from backend.server import create_server

EXPECTED_TABLES = [
    "economy_ledger",
    "game_config",
    "item_definitions",
    "player_inventory",
    "player_mission_states",
    "player_profiles",
    "player_progression",
    "player_progression_events",
    "player_session_checkpoints",
    "player_wallets",
    "schema_migration_checksums",
    "schema_migrations",
]


def _request_json(url: str, method: str = "GET") -> tuple[int, dict, dict[str, str]]:
    req = Request(url, method=method)
    try:
        with urlopen(req, timeout=5) as resp:
            headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, json.loads(resp.read().decode("utf-8")), headers
    except HTTPError as err:
        headers = {k.lower(): v for k, v in err.headers.items()}
        body = json.loads(err.read().decode("utf-8"))
        err.close()
        return err.code, body, headers


class SchemaAndConfigTests(unittest.TestCase):
    """Verify SQLite schema integrity, constraints, and config parsing."""

    def test_domain_modules_declared(self) -> None:
        self.assertEqual(
            DOMAIN_MODULES,
            ("profiles", "progression", "inventory", "economy", "game_config"),
        )

    def test_schema_initializes_idempotently(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = str(Path(tmpdir) / "test.db")
            db = Database(db_path)
            db.initialize()
            db.initialize()  # Idempotent re-run.
            self.assertEqual(db.list_tables(), EXPECTED_TABLES)
            self.assertEqual(db.check_health(), SCHEMA_VERSION)
            db.close()

    def test_schema_enforces_constraints_and_cascades(self) -> None:
        db = Database(":memory:")
        db.initialize()
        now = "2026-12-23T00:00:00Z"

        with db.connect() as conn:
            conn.execute(
                """
                INSERT INTO player_profiles (player_id, display_name, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                ("p-1", "Tester", now, now),
            )
            conn.execute(
                """
                INSERT INTO player_progression (player_id, level, experience, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                ("p-1", 1, 0, now),
            )
            conn.execute(
                """
                INSERT INTO item_definitions (item_id, category, max_stack, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                ("item-a", "misc", 10, now),
            )
            conn.execute(
                """
                INSERT INTO player_inventory (player_id, item_id, quantity, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                ("p-1", "item-a", 2, now),
            )
            conn.execute(
                """
                INSERT INTO player_wallets (player_id, currency_code, balance, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                ("p-1", "credits", 50, now),
            )
            conn.execute(
                """
                INSERT INTO economy_ledger
                    (transaction_id, player_id, currency_code, delta, balance_after, reason, idempotency_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("tx-1", "p-1", "credits", 50, 50, "seed", "idem-1", now),
            )

            # Negative wallet balance rejected.
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "UPDATE player_wallets SET balance = -1 WHERE player_id = 'p-1'"
                )

            # Zero-delta ledger entry rejected.
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO economy_ledger
                        (transaction_id, player_id, currency_code, delta, balance_after, reason, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    ("tx-2", "p-1", "credits", 0, 50, "invalid", now),
                )

            # Duplicate idempotency key rejected.
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO economy_ledger
                        (transaction_id, player_id, currency_code, delta, balance_after, reason, idempotency_key, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    ("tx-3", "p-1", "credits", 10, 60, "dup", "idem-1", now),
                )

            # Invalid JSON rejected.
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO game_config (config_key, namespace, value_json, updated_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    ("bad.json", "core", "{not-json", now),
                )

            # Deleting player cascades progression, inventory, wallets, and ledger.
            conn.execute("DELETE FROM player_profiles WHERE player_id = 'p-1'")
            for table in (
                "player_progression",
                "player_inventory",
                "player_wallets",
                "economy_ledger",
            ):
                count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                self.assertEqual(count, 0, f"Expected cascade delete for {table}")

        db.close()

    def test_config_from_env_validation(self) -> None:
        with patch.dict(os.environ, {"CCR_HOST": "0.0.0.0", "CCR_PORT": "9001", "CCR_DB_PATH": ":memory:"}, clear=False):
            cfg = ServerConfig.from_env()
            self.assertEqual(cfg.host, "0.0.0.0")
            self.assertEqual(cfg.port, 9001)
            self.assertEqual(cfg.db_path, ":memory:")

        with patch.dict(os.environ, {"CCR_PORT": "not-a-number"}, clear=False):
            with self.assertRaises(ValueError):
                ServerConfig.from_env()


class HealthEndpointTests(unittest.TestCase):
    """Verify HTTP server behavior using an ephemeral loopback port."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmpdir.name) / "server_test.db")
        self.server = create_server(ServerConfig(host="127.0.0.1", port=0, db_path=db_path))
        host, port = self.server.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.server.database.close()
        self.tmpdir.cleanup()

    def test_get_health_ok(self) -> None:
        status, body, headers = _request_json(f"{self.base_url}/health")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers.get("content-type", ""))
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["service"], SERVICE_NAME)
        self.assertEqual(body["version"], SERVICE_VERSION)
        self.assertEqual(body["api_version"], API_VERSION)
        self.assertEqual(body["schema_version"], SCHEMA_VERSION)
        self.assertEqual(body["database"]["status"], "ok")
        self.assertIsInstance(body["uptime_seconds"], (int, float))
        self.assertIn("timestamp", body)

    def test_get_health_trailing_slash(self) -> None:
        status, body, _ = _request_json(f"{self.base_url}/health/")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")

    def test_unimplemented_route_returns_404(self) -> None:
        status, body, _ = _request_json(f"{self.base_url}/api/v1/unknown")
        self.assertEqual(status, 404)
        self.assertEqual(body["error"]["code"], "not_found")

    def test_post_health_returns_405_with_allow_header(self) -> None:
        status, body, headers = _request_json(f"{self.base_url}/health", method="POST")
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("allow"), "GET")
        self.assertEqual(body["error"]["code"], "method_not_allowed")

    def test_health_returns_503_on_database_error(self) -> None:
        with patch.object(
            self.server.database,
            "check_health",
            side_effect=sqlite3.OperationalError("simulated failure"),
        ):
            status, body, _ = _request_json(f"{self.base_url}/health")
        self.assertEqual(status, 503)
        self.assertEqual(body["status"], "degraded")
        self.assertEqual(body["database"]["status"], "error")


if __name__ == "__main__":
    unittest.main()
