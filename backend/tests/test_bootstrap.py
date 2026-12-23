"""HTTP integration tests for the offline player bootstrap endpoint."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.config import ServerConfig
from backend.server import create_server


def request_json(url: str, method: str = "GET", payload: dict | None = None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with urlopen(request, timeout=5) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except HTTPError as error:
        raw = error.read()
        return error.code, json.loads(raw) if raw else None


class OfflineBootstrapHTTPTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmpdir.name) / "bootstrap.db")
        self.server = create_server(ServerConfig(host="127.0.0.1", port=0, db_path=db_path))
        host, port = self.server.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        status, profile = request_json(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            payload={"display_name": "OfflinePlayer"},
        )
        self.assertEqual(status, 201)
        self.player_id = profile["player_id"]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.server.database.close()
        self.tmpdir.cleanup()

    def test_bootstrap_returns_one_consistent_startup_shape(self) -> None:
        status, payload = request_json(
            f"{self.base_url}/api/v1/profiles/{self.player_id}/bootstrap"
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["player"]["player_id"], self.player_id)
        self.assertEqual(payload["player"]["display_name"], "OfflinePlayer")
        self.assertIsNone(payload["progression"])
        self.assertEqual(payload["inventory"], [])
        self.assertEqual(payload["wallets"], [])
        self.assertEqual(payload["config"], [])
        self.assertEqual(payload["missions"], [])
        self.assertIsNone(payload["session_checkpoint"])
        self.assertIn("snapshot_at", payload)


    def test_bootstrap_includes_saved_mission_and_session_state(self) -> None:
        base = f"{self.base_url}/api/v1/profiles/{self.player_id}"
        status, checkpoint = request_json(
            f"{base}/session-checkpoint",
            method="PUT",
            payload={"expected_version": 0, "checkpoint": {"scene": "district-02"}},
        )
        self.assertEqual(status, 201)
        status, mission = request_json(
            f"{base}/missions/district-02",
            method="PUT",
            payload={
                "expected_version": 0,
                "status": "active",
                "state": {"objectives": {"reach_exit": False}},
            },
        )
        self.assertEqual(status, 201)

        status, payload = request_json(f"{base}/bootstrap")
        self.assertEqual(status, 200)
        self.assertEqual(payload["session_checkpoint"], checkpoint)
        self.assertEqual(payload["missions"], [mission])

    def test_bootstrap_returns_not_found_for_unknown_player(self) -> None:
        status, payload = request_json(
            f"{self.base_url}/api/v1/profiles/missing-player/bootstrap"
        )
        self.assertEqual(status, 404)
        self.assertEqual(payload["error"]["code"], "not_found")

    def test_bootstrap_rejects_unsupported_method(self) -> None:
        status, payload = request_json(
            f"{self.base_url}/api/v1/profiles/{self.player_id}/bootstrap",
            method="POST",
            payload={},
        )
        self.assertEqual(status, 405)
        self.assertEqual(payload["error"]["code"], "method_not_allowed")


if __name__ == "__main__":
    unittest.main()
