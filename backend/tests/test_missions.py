"""HTTP integration tests for persistent mission state."""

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


class MissionStateHTTPTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "missions.db")
        self.server = create_server(ServerConfig(host="127.0.0.1", port=0, db_path=self.db_path))
        host, port = self.server.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        status, profile = request_json(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            payload={"display_name": "MissionPlayer"},
        )
        self.assertEqual(status, 201)
        self.player_id = profile["player_id"]
        self.collection_url = f"{self.base_url}/api/v1/profiles/{self.player_id}/missions"
        self.mission_url = f"{self.collection_url}/district-01"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.server.database.close()
        self.tmpdir.cleanup()

    def test_create_update_and_list_mission_state(self) -> None:
        status, created = request_json(
            self.mission_url,
            method="PUT",
            payload={
                "expected_version": 0,
                "status": "active",
                "state": {"objectives": {"reach_gate": True, "clear_area": False}},
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["version"], 1)
        self.assertEqual(created["status"], "active")

        status, listed = request_json(self.collection_url)
        self.assertEqual(status, 200)
        self.assertEqual(len(listed["missions"]), 1)
        self.assertEqual(listed["missions"][0], created)

        status, updated = request_json(
            self.mission_url,
            method="PUT",
            payload={
                "expected_version": 1,
                "status": "completed",
                "state": {"objectives": {"reach_gate": True, "clear_area": True}},
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["version"], 2)
        self.assertEqual(updated["status"], "completed")

    def test_stale_version_and_invalid_status_are_rejected(self) -> None:
        request_json(
            self.mission_url,
            method="PUT",
            payload={"expected_version": 0, "status": "active", "state": {}},
        )
        status, conflict = request_json(
            self.mission_url,
            method="PUT",
            payload={"expected_version": 0, "status": "failed", "state": {}},
        )
        self.assertEqual(status, 409)
        self.assertEqual(conflict["error"]["code"], "conflict")

        status, invalid = request_json(
            self.mission_url,
            method="PUT",
            payload={"expected_version": 1, "status": "unknown", "state": {}},
        )
        self.assertEqual(status, 400)
        self.assertEqual(invalid["error"]["code"], "invalid_request")

    def test_mission_state_survives_server_restart(self) -> None:
        expected = {"objectives": {"find_key": True}}
        request_json(
            self.mission_url,
            method="PUT",
            payload={"expected_version": 0, "status": "active", "state": expected},
        )
        self.server.shutdown()
        self.server.server_close()
        self.server.database.close()

        self.server = create_server(ServerConfig(host="127.0.0.1", port=0, db_path=self.db_path))
        host, port = self.server.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        self.collection_url = f"{self.base_url}/api/v1/profiles/{self.player_id}/missions"
        self.mission_url = f"{self.collection_url}/district-01"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        status, restored = request_json(self.mission_url)
        self.assertEqual(status, 200)
        self.assertEqual(restored["state"], expected)
        self.assertEqual(restored["status"], "active")


if __name__ == "__main__":
    unittest.main()
