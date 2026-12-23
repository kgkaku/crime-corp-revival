"""Unit and HTTP integration tests for Inventory service and API (M2.2.0)."""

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
from backend.errors import ConflictError, NotFoundError, ValidationError
from backend.modules.inventory import ItemDefinition, SQLiteInventoryService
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


class InventoryServiceUnitTests(unittest.TestCase):
    """Direct unit tests for SQLiteInventoryService."""

    def setUp(self) -> None:
        self.db = Database(":memory:")
        self.db.initialize()
        self.profiles = SQLiteProfileService(self.db)
        self.service = SQLiteInventoryService(self.db)
        self.player = self.profiles.create_profile("Collector")

    def tearDown(self) -> None:
        self.db.close()

    def test_definitions_and_inventory_operations(self) -> None:
        defn = self.service.upsert_definition(
            ItemDefinition(
                item_id="sample_token",
                category="generic",
                max_stack=5,
                is_consumable=True,
                attributes={"tier": 1},
            )
        )
        self.assertEqual(self.service.list_definitions(), [defn])
        self.assertEqual(self.service.get_definition("sample_token"), defn)

        # Add items.
        added = self.service.adjust_quantity(self.player.player_id, "sample_token", 3)
        self.assertEqual(added.quantity, 3)

        # Cannot lower max_stack below currently owned quantity.
        with self.assertRaises(ConflictError):
            self.service.upsert_definition(
                ItemDefinition(item_id="sample_token", category="generic", max_stack=2)
            )

        # Cannot exceed max_stack.
        with self.assertRaises(ConflictError) as ctx:
            self.service.adjust_quantity(self.player.player_id, "sample_token", 3)
        self.assertEqual(ctx.exception.code, "stack_limit_exceeded")

        # Update explicit quantity.
        updated = self.service.set_quantity(
            self.player.player_id,
            "sample_token",
            4,
            instance_data={"note": "updated"},
        )
        self.assertEqual(updated.quantity, 4)
        self.assertEqual(updated.instance_data, {"note": "updated"})

        # Cannot go negative.
        with self.assertRaises(ConflictError) as ctx:
            self.service.adjust_quantity(self.player.player_id, "sample_token", -5)
        self.assertEqual(ctx.exception.code, "insufficient_quantity")

        # Removing exact remaining quantity clears the row cleanly.
        emptied = self.service.adjust_quantity(self.player.player_id, "sample_token", -4)
        self.assertEqual(emptied.quantity, 0)
        self.assertEqual(self.service.list_inventory(self.player.player_id), [])

    def test_invalid_references_and_inputs(self) -> None:
        with self.assertRaises(NotFoundError):
            self.service.adjust_quantity(self.player.player_id, "unknown_item", 1)
        with self.assertRaises(NotFoundError):
            self.service.set_quantity(self.player.player_id, "unknown_item", 1)
        with self.assertRaises(NotFoundError):
            self.service.list_inventory("missing-player")

        with self.assertRaises(ValidationError):
            self.service.adjust_quantity(self.player.player_id, "sample_token", 0)
        with self.assertRaises(ValidationError):
            self.service.set_quantity(self.player.player_id, "sample_token", -1)
        with self.assertRaises(ValidationError):
            self.service.set_quantity(self.player.player_id, "sample_token", True)  # type: ignore[arg-type]


class InventoryHTTPIntegrationTests(unittest.TestCase):
    """HTTP integration tests for /api/v1/items and /api/v1/profiles/{id}/inventory."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmpdir.name) / "inventory_test.db")
        self.server = create_server(ServerConfig(host="127.0.0.1", port=0, db_path=db_path))
        host, port = self.server.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        _, profile, _ = _http_request(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            payload={"display_name": "Quartermaster"},
        )
        assert profile is not None
        self.player_id = profile["player_id"]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.server.database.close()
        self.tmpdir.cleanup()

    def test_inventory_http_lifecycle(self) -> None:
        item_url = f"{self.base_url}/api/v1/items/test_crate"
        inv_url = f"{self.base_url}/api/v1/profiles/{self.player_id}/inventory"

        # Register definition -> 201 Created.
        status, defn, _ = _http_request(
            item_url,
            method="PUT",
            payload={"category": "test", "max_stack": 10, "is_consumable": False},
        )
        self.assertEqual(status, 201)
        assert defn is not None
        self.assertEqual(defn["item_id"], "test_crate")

        # Update definition -> 200 OK.
        status, defn2, _ = _http_request(
            item_url,
            method="PUT",
            payload={"item_id": "test_crate", "category": "test", "max_stack": 5},
        )
        self.assertEqual(status, 200)
        assert defn2 is not None
        self.assertEqual(defn2["max_stack"], 5)

        # List definitions.
        status, items_list, _ = _http_request(f"{self.base_url}/api/v1/items")
        self.assertEqual(status, 200)
        self.assertEqual(items_list, {"items": [defn2]})

        # Add via /adjust.
        status, added, _ = _http_request(
            f"{inv_url}/adjust",
            method="POST",
            payload={"item_id": "test_crate", "delta": 2},
        )
        self.assertEqual(status, 200)
        assert added is not None
        self.assertEqual(added["quantity"], 2)

        # Set explicit quantity via PUT.
        status, set_item, _ = _http_request(
            f"{inv_url}/test_crate",
            method="PUT",
            payload={"quantity": 5},
        )
        self.assertEqual(status, 200)
        assert set_item is not None
        self.assertEqual(set_item["quantity"], 5)

        # Exceeding max_stack -> 409 stack_limit_exceeded.
        status, err, _ = _http_request(
            f"{inv_url}/adjust",
            method="POST",
            payload={"item_id": "test_crate", "delta": 1},
        )
        self.assertEqual(status, 409)
        assert err is not None
        self.assertEqual(err["error"]["code"], "stack_limit_exceeded")

        # Unknown item reference -> 404.
        status, err, _ = _http_request(
            f"{inv_url}/adjust",
            method="POST",
            payload={"item_id": "does_not_exist", "delta": 1},
        )
        self.assertEqual(status, 404)

        # Remove to zero -> row removed from GET /inventory.
        status, emptied, _ = _http_request(f"{inv_url}/test_crate", method="PUT", payload={"quantity": 0})
        self.assertEqual(status, 200)
        assert emptied is not None
        self.assertEqual(emptied["quantity"], 0)

        status, inv, _ = _http_request(inv_url)
        self.assertEqual(status, 200)
        self.assertEqual(inv, {"items": []})

        # Unsupported methods -> 405 with Allow header.
        status, _, headers = _http_request(f"{inv_url}/adjust", method="PUT", payload={"item_id": "test_crate", "delta": 1})
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("allow"), "POST")

        status, _, headers = _http_request(f"{inv_url}/test_crate", method="GET")
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("allow"), "PUT")


if __name__ == "__main__":
    unittest.main()
