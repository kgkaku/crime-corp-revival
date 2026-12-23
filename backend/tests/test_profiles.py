"""Unit and HTTP integration tests for Player Profile service and API (M2.1.0)."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.config import ServerConfig
from backend.db import Database
from backend.errors import NotFoundError, ValidationError
from backend.modules.profiles import SQLiteProfileService
from backend.server import create_server


def _http_request(
    url: str,
    *,
    method: str = "GET",
    payload: object | None = None,
    raw_body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict | None, dict[str, str]]:
    req_headers = dict(headers or {})
    data: bytes | None = None
    if raw_body is not None:
        data = raw_body
    elif payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")

    req = Request(url, data=data, headers=req_headers, method=method)
    try:
        with urlopen(req, timeout=5) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            body_bytes = resp.read()
            parsed = json.loads(body_bytes.decode("utf-8")) if body_bytes else None
            return resp.status, parsed, resp_headers
    except HTTPError as err:
        resp_headers = {k.lower(): v for k, v in err.headers.items()}
        body_bytes = err.read()
        parsed = json.loads(body_bytes.decode("utf-8")) if body_bytes else None
        err.close()
        return err.code, parsed, resp_headers


def _seed_child_records(db: Database, player_id: str) -> None:
    """Insert dependent records across child tables to verify ON DELETE CASCADE."""
    now = "2026-12-23T06:00:00Z"
    with db.connect() as conn:
        conn.execute(
            """
            INSERT INTO player_progression (player_id, level, experience, updated_at)
            VALUES (?, 2, 100, ?)
            """,
            (player_id, now),
        )
        conn.execute(
            """
            INSERT INTO player_progression_events (event_id, player_id, event_type, created_at)
            VALUES ('evt-1', ?, 'level_up', ?)
            """,
            (player_id, now),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO item_definitions (item_id, category, max_stack, updated_at)
            VALUES ('test_item', 'test', 5, ?)
            """,
            (now,),
        )
        conn.execute(
            """
            INSERT INTO player_inventory (player_id, item_id, quantity, updated_at)
            VALUES (?, 'test_item', 1, ?)
            """,
            (player_id, now),
        )
        conn.execute(
            """
            INSERT INTO player_wallets (player_id, currency_code, balance, updated_at)
            VALUES (?, 'test_coin', 25, ?)
            """,
            (player_id, now),
        )
        conn.execute(
            """
            INSERT INTO economy_ledger
                (transaction_id, player_id, currency_code, delta, balance_after, reason, created_at)
            VALUES ('tx-1', ?, 'test_coin', 25, 25, 'test_seed', ?)
            """,
            (player_id, now),
        )


class ProfileServiceUnitTests(unittest.TestCase):
    """Direct unit tests for SQLiteProfileService."""

    def setUp(self) -> None:
        self.db = Database(":memory:")
        self.db.initialize()
        self.service = SQLiteProfileService(self.db)

    def tearDown(self) -> None:
        self.db.close()

    def test_crud_and_cascade_delete(self) -> None:
        created = self.service.create_profile("  Alice  ", metadata={"slot": 1})
        self.assertEqual(created.display_name, "Alice")
        self.assertEqual(created.metadata, {"slot": 1})
        self.assertIsNone(created.last_seen_at)

        fetched = self.service.get_profile(created.player_id)
        self.assertEqual(fetched, created)
        self.assertEqual(self.service.list_profiles(), [created])

        updated = self.service.update_profile(created.player_id, display_name="Bob")
        self.assertEqual(updated.display_name, "Bob")
        self.assertEqual(updated.metadata, {"slot": 1})

        updated_meta = self.service.update_profile(
            created.player_id,
            metadata={"slot": 2, "tag": "alpha"},
        )
        self.assertEqual(updated_meta.display_name, "Bob")
        self.assertEqual(updated_meta.metadata, {"slot": 2, "tag": "alpha"})

        _seed_child_records(self.db, created.player_id)
        self.assertTrue(self.service.delete_profile(created.player_id))
        self.assertFalse(self.service.delete_profile(created.player_id))
        self.assertIsNone(self.service.get_profile(created.player_id))

        with self.db.connect() as conn:
            for table in (
                "player_progression",
                "player_progression_events",
                "player_inventory",
                "player_wallets",
                "economy_ledger",
            ):
                count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                self.assertEqual(count, 0, f"Expected cascade delete in {table}")

    def test_validation_and_not_found(self) -> None:
        with self.assertRaises(ValidationError):
            self.service.create_profile("   ")
        with self.assertRaises(ValidationError):
            self.service.create_profile("A" * 65)
        with self.assertRaises(ValidationError):
            self.service.create_profile("Bad\nName")
        with self.assertRaises(ValidationError):
            self.service.create_profile("Valid", metadata=["not", "a", "dict"])  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            self.service.create_profile("Valid", metadata={"x": float("nan")})
        with self.assertRaises(ValidationError):
            self.service.update_profile("valid-id")
        with self.assertRaises(ValidationError):
            self.service.get_profile("invalid/id")
        with self.assertRaises(NotFoundError):
            self.service.update_profile("missing-id", display_name="Ghost")


class ProfileHTTPIntegrationTests(unittest.TestCase):
    """End-to-end HTTP tests for /api/v1/profiles."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmpdir.name) / "profiles_test.db")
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

    def test_full_http_lifecycle(self) -> None:
        # Initially empty list.
        status, body, _ = _http_request(f"{self.base_url}/api/v1/profiles")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"profiles": []})

        # Create profile.
        status, created, _ = _http_request(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            payload={"display_name": "TesterOne", "metadata": {"region": "local"}},
        )
        self.assertEqual(status, 201)
        assert created is not None
        player_id = created["player_id"]
        self.assertEqual(created["display_name"], "TesterOne")
        self.assertEqual(created["metadata"], {"region": "local"})
        self.assertIsNone(created["last_seen_at"])

        # Retrieve single & list.
        status, fetched, _ = _http_request(f"{self.base_url}/api/v1/profiles/{player_id}")
        self.assertEqual(status, 200)
        self.assertEqual(fetched, created)

        status, listed, _ = _http_request(f"{self.base_url}/api/v1/profiles")
        self.assertEqual(status, 200)
        self.assertEqual(listed, {"profiles": [created]})

        # Update display_name only (metadata preserved).
        status, updated, _ = _http_request(
            f"{self.base_url}/api/v1/profiles/{player_id}",
            method="PATCH",
            payload={"display_name": "TesterTwo"},
        )
        self.assertEqual(status, 200)
        assert updated is not None
        self.assertEqual(updated["display_name"], "TesterTwo")
        self.assertEqual(updated["metadata"], {"region": "local"})

        # Seed dependent rows and confirm HTTP DELETE cascades cleanly.
        _seed_child_records(self.server.database, player_id)
        status, deleted_body, _ = _http_request(
            f"{self.base_url}/api/v1/profiles/{player_id}",
            method="DELETE",
        )
        self.assertEqual(status, 204)
        self.assertIsNone(deleted_body)

        with self.server.database.connect() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM player_progression").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM economy_ledger").fetchone()[0], 0)

        # Confirm gone.
        status, err, _ = _http_request(f"{self.base_url}/api/v1/profiles/{player_id}")
        self.assertEqual(status, 404)
        assert err is not None
        self.assertEqual(err["error"]["code"], "not_found")

        status, err, _ = _http_request(
            f"{self.base_url}/api/v1/profiles/{player_id}",
            method="DELETE",
        )
        self.assertEqual(status, 404)
        assert err is not None
        self.assertEqual(err["error"]["code"], "not_found")

    def test_validation_errors_and_methods(self) -> None:
        # Missing required display_name.
        status, body, _ = _http_request(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            payload={},
        )
        self.assertEqual(status, 400)
        assert body is not None
        self.assertEqual(body["error"]["code"], "invalid_request")

        # Unknown field rejected.
        status, body, _ = _http_request(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            payload={"display_name": "Valid", "extra": 123},
        )
        self.assertEqual(status, 400)
        assert body is not None
        self.assertEqual(body["error"]["code"], "invalid_request")

        # Malformed JSON body.
        status, body, _ = _http_request(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            raw_body=b"{invalid",
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 400)
        assert body is not None
        self.assertEqual(body["error"]["code"], "invalid_request")

        # Wrong Content-Type.
        status, body, _ = _http_request(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            raw_body=b'{"display_name": "Valid"}',
            headers={"Content-Type": "text/plain"},
        )
        self.assertEqual(status, 415)
        assert body is not None
        self.assertEqual(body["error"]["code"], "unsupported_media_type")

        # Non-object JSON body.
        status, body, _ = _http_request(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            payload=["list"],
        )
        self.assertEqual(status, 400)
        assert body is not None
        self.assertEqual(body["error"]["code"], "invalid_request")

        # Empty PATCH and explicit null rejected.
        _, created, _ = _http_request(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            payload={"display_name": "PatchTarget"},
        )
        assert created is not None
        pid = created["player_id"]

        for bad_patch in ({}, {"display_name": None}, {"metadata": None}, {"unknown": True}):
            status, body, _ = _http_request(
                f"{self.base_url}/api/v1/profiles/{pid}",
                method="PATCH",
                payload=bad_patch,
            )
            self.assertEqual(status, 400)
            assert body is not None
            self.assertEqual(body["error"]["code"], "invalid_request")

        # Unsupported methods return 405 with Allow header.
        status, body, headers = _http_request(
            f"{self.base_url}/api/v1/profiles",
            method="DELETE",
        )
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("allow"), "GET, POST")

        status, body, headers = _http_request(
            f"{self.base_url}/api/v1/profiles/{pid}",
            method="POST",
            payload={"display_name": "Nope"},
        )
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("allow"), "DELETE, GET, PATCH")

        # Encoded slash in ID rejected with 400.
        status, body, _ = _http_request(f"{self.base_url}/api/v1/profiles/bad%2Fid")
        self.assertEqual(status, 400)
        assert body is not None
        self.assertEqual(body["error"]["code"], "invalid_request")

        # Unimplemented nested route returns 404.
        status, body, _ = _http_request(f"{self.base_url}/api/v1/profiles/{pid}/progression")
        self.assertEqual(status, 404)
        assert body is not None
        self.assertEqual(body["error"]["code"], "not_found")


if __name__ == "__main__":
    unittest.main()
