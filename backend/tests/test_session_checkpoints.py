"""HTTP integration tests for persistent offline session checkpoints."""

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


class SessionCheckpointHTTPTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = str(Path(self.tmpdir.name) / "sessions.db")
        self.server = create_server(ServerConfig(host="127.0.0.1", port=0, db_path=self.db_path))
        host, port = self.server.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        status, profile = request_json(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            payload={"display_name": "CheckpointPlayer"},
        )
        self.assertEqual(status, 201)
        self.player_id = profile["player_id"]
        self.url = f"{self.base_url}/api/v1/profiles/{self.player_id}/session-checkpoint"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.server.database.close()
        self.tmpdir.cleanup()

    def test_checkpoint_create_read_and_update(self) -> None:
        status, missing = request_json(self.url)
        self.assertEqual(status, 404)
        self.assertEqual(missing["error"]["code"], "not_found")

        initial = {
            "scene": "district-01",
            "mission": {"id": "mission-02", "objective_index": 3},
            "player": {"x": 12.5, "y": 4.0, "health": 80},
        }
        status, created = request_json(
            self.url,
            method="PUT",
            payload={"expected_version": 0, "checkpoint": initial},
        )
        self.assertEqual(status, 201)
        self.assertEqual(created["version"], 1)
        self.assertEqual(created["checkpoint"], initial)

        status, restored = request_json(self.url)
        self.assertEqual(status, 200)
        self.assertEqual(restored, created)

        updated_state = {"scene": "district-01", "mission": {"objective_index": 4}}
        status, updated = request_json(
            self.url,
            method="PUT",
            payload={"expected_version": 1, "checkpoint": updated_state},
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["version"], 2)
        self.assertEqual(updated["checkpoint"], updated_state)

    def test_stale_version_and_invalid_checkpoint_are_rejected(self) -> None:
        request_json(
            self.url,
            method="PUT",
            payload={"expected_version": 0, "checkpoint": {"scene": "start"}},
        )
        status, conflict = request_json(
            self.url,
            method="PUT",
            payload={"expected_version": 0, "checkpoint": {"scene": "stale"}},
        )
        self.assertEqual(status, 409)
        self.assertEqual(conflict["error"]["code"], "conflict")

        status, invalid = request_json(
            self.url,
            method="PUT",
            payload={"expected_version": 1, "checkpoint": ["not", "an", "object"]},
        )
        self.assertEqual(status, 400)
        self.assertEqual(invalid["error"]["code"], "validation_error")

    def test_checkpoint_survives_server_restart(self) -> None:
        state = {"scene": "warehouse", "elapsed_seconds": 91}
        request_json(
            self.url,
            method="PUT",
            payload={"expected_version": 0, "checkpoint": state},
        )

        self.server.shutdown()
        self.server.server_close()
        self.server.database.close()

        self.server = create_server(ServerConfig(host="127.0.0.1", port=0, db_path=self.db_path))
        host, port = self.server.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        self.url = f"{self.base_url}/api/v1/profiles/{self.player_id}/session-checkpoint"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        status, restored = request_json(self.url)
        self.assertEqual(status, 200)
        self.assertEqual(restored["checkpoint"], state)
        self.assertEqual(restored["version"], 1)


if __name__ == "__main__":
    unittest.main()
