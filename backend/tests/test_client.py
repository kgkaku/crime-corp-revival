"""End-to-end tests for the M2.3.0 HTTP client, including SQLite persistence."""

from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path

from backend.client import APIError, CrimeCorpClient
from backend.config import ServerConfig
from backend.server import create_server


class ClientIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "client-integration.db")
        self._start_server()
        host, port = self.server.server_address[:2]
        self.client = CrimeCorpClient(f"http://{host}:{port}")

    def _start_server(self) -> None:
        self.server = create_server(
            ServerConfig(host="127.0.0.1", port=0, db_path=self.db_path)
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def _stop_server(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()
        self.server.database.close()

    def tearDown(self) -> None:
        self._stop_server()
        self.tmpdir.cleanup()

    def test_health_and_full_gameplay_service_lifecycle(self) -> None:
        self.assertEqual(self.client.health()["status"], "ok")

        profile = self.client.create_profile("IntegrationPlayer", {"test": True})
        player_id = profile["player_id"]
        self.assertEqual(self.client.get_profile(player_id)["display_name"], "IntegrationPlayer")
        self.assertEqual(len(self.client.list_profiles()["profiles"]), 1)

        progression = self.client.update_progression(
            player_id, expected_version=0, level=1, experience=0
        )
        self.assertEqual(progression["version"], 1)
        progression = self.client.update_progression(
            player_id, expected_version=1, level=2, experience=125,
            current_stage="integration-stage",
        )
        self.assertEqual(progression["level"], 2)
        event = self.client.record_progression_event(
            player_id, "integration.checkpoint", payload={"checkpoint": 1}
        )
        self.assertTrue(event["event_id"])
        self.assertEqual(len(self.client.list_progression_events(player_id)["events"]), 1)

        item = self.client.put_item("integration_token", "test", max_stack=10)
        self.assertEqual(item["item_id"], "integration_token")
        inventory_item = self.client.adjust_inventory(player_id, "integration_token", 3)
        self.assertEqual(inventory_item["quantity"], 3)
        self.assertEqual(self.client.list_inventory(player_id)["items"][0]["quantity"], 3)

        transaction = self.client.transact(
            player_id, "test_credits", 100, "integration_grant", "integration-key-1"
        )
        self.assertEqual(transaction["balance_after"], 100)
        replay = self.client.transact(
            player_id, "test_credits", 100, "integration_grant", "integration-key-1"
        )
        self.assertEqual(replay["transaction_id"], transaction["transaction_id"])
        self.assertEqual(self.client.list_wallets(player_id)["wallets"][0]["balance"], 100)
        self.assertEqual(len(self.client.list_ledger(player_id)["entries"]), 1)

        config = self.client.put_config("integration.enabled", "test", True)
        self.assertTrue(config["value"])
        self.assertTrue(self.client.get_config("integration.enabled")["value"])

        # Stop and recreate the HTTP server against the same SQLite file.
        self._stop_server()
        self._start_server()
        host, port = self.server.server_address[:2]
        self.client = CrimeCorpClient(f"http://{host}:{port}")

        self.assertEqual(self.client.get_profile(player_id)["display_name"], "IntegrationPlayer")
        self.assertEqual(self.client.get_progression(player_id)["experience"], 125)
        self.assertEqual(self.client.list_inventory(player_id)["items"][0]["quantity"], 3)
        self.assertEqual(self.client.list_wallets(player_id)["wallets"][0]["balance"], 100)
        self.assertTrue(self.client.get_config("integration.enabled")["value"])

    def test_api_errors_are_exposed_as_typed_exceptions(self) -> None:
        with self.assertRaises(APIError) as caught:
            self.client.get_profile("missing-player")
        self.assertEqual(caught.exception.status, 404)
        self.assertEqual(caught.exception.code, "not_found")


if __name__ == "__main__":
    unittest.main()
