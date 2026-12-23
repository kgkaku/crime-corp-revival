"""Unit and HTTP integration tests for Player Progression service and API (M2.2.0)."""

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
from backend.modules.profiles import SQLiteProfileService
from backend.modules.progression import SQLiteProgressionService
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


class ProgressionServiceUnitTests(unittest.TestCase):
    """Direct unit tests for SQLiteProgressionService."""

    def setUp(self) -> None:
        self.db = Database(":memory:")
        self.db.initialize()
        self.profiles = SQLiteProfileService(self.db)
        self.service = SQLiteProgressionService(self.db)
        self.player = self.profiles.create_profile("Runner")

    def tearDown(self) -> None:
        self.db.close()

    def test_initialize_update_conflict_and_events(self) -> None:
        self.assertIsNone(self.service.get_progression(self.player.player_id))

        # Cannot initialize with non-zero expected_version.
        with self.assertRaises(ConflictError):
            self.service.update_progression(
                self.player.player_id,
                expected_version=1,
                level=1,
                experience=0,
            )

        v1 = self.service.update_progression(
            self.player.player_id,
            expected_version=0,
            level=1,
            experience=25,
            current_stage="stage-01",
            state={"flag": True},
        )
        self.assertEqual(v1.version, 1)
        self.assertEqual(v1.level, 1)
        self.assertEqual(v1.experience, 25)
        self.assertEqual(self.service.get_progression(self.player.player_id), v1)

        v2 = self.service.update_progression(
            self.player.player_id,
            expected_version=1,
            level=2,
            experience=150,
            current_stage="stage-02",
        )
        self.assertEqual(v2.version, 2)
        self.assertEqual(v2.level, 2)
        self.assertEqual(v2.experience, 150)

        # Stale expected_version fails with ConflictError.
        with self.assertRaises(ConflictError):
            self.service.update_progression(
                self.player.player_id,
                expected_version=1,
                level=3,
                experience=300,
            )

        e1 = self.service.record_event(
            self.player.player_id,
            event_type="stage_complete",
            reference_id="stage-01",
            payload={"score": 100},
        )
        e2 = self.service.record_event(
            self.player.player_id,
            event_type="level_up",
            reference_id="lvl-2",
        )
        events = self.service.list_events(self.player.player_id)
        self.assertEqual(events, [e2, e1])
        self.assertEqual(self.service.list_events(self.player.player_id, limit=1), [e2])

    def test_validation_and_missing_profile(self) -> None:
        with self.assertRaises(NotFoundError):
            self.service.get_progression("missing-player")
        with self.assertRaises(NotFoundError):
            self.service.record_event("missing-player", event_type="test_event")

        for bad_level in (0, -5, True, "2"):
            with self.assertRaises(ValidationError):
                self.service.update_progression(
                    self.player.player_id,
                    expected_version=0,
                    level=bad_level,  # type: ignore[arg-type]
                    experience=0,
                )

        for bad_exp in (-1, False, 12.5):
            with self.assertRaises(ValidationError):
                self.service.update_progression(
                    self.player.player_id,
                    expected_version=0,
                    level=1,
                    experience=bad_exp,  # type: ignore[arg-type]
                )

        with self.assertRaises(ValidationError):
            self.service.record_event(self.player.player_id, event_type="invalid event")
        with self.assertRaises(ValidationError):
            self.service.list_events(self.player.player_id, limit=0)


class ProgressionHTTPIntegrationTests(unittest.TestCase):
    """HTTP integration tests including optimistic concurrency contention."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmpdir.name) / "progression_test.db")
        self.server = create_server(ServerConfig(host="127.0.0.1", port=0, db_path=db_path))
        host, port = self.server.server_address[:2]
        self.base_url = f"http://{host}:{port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

        _, profile, _ = _http_request(
            f"{self.base_url}/api/v1/profiles",
            method="POST",
            payload={"display_name": "Hero"},
        )
        assert profile is not None
        self.player_id = profile["player_id"]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.server.database.close()
        self.tmpdir.cleanup()

    def test_progression_lifecycle_and_errors(self) -> None:
        prog_url = f"{self.base_url}/api/v1/profiles/{self.player_id}/progression"
        events_url = f"{prog_url}/events"

        # Not initialized yet -> 404.
        status, err, _ = _http_request(prog_url)
        self.assertEqual(status, 404)
        assert err is not None
        self.assertEqual(err["error"]["code"], "not_found")

        # Initialize v1 -> 201 Created.
        status, v1, _ = _http_request(
            prog_url,
            method="PUT",
            payload={"expected_version": 0, "level": 1, "experience": 10, "current_stage": "intro"},
        )
        self.assertEqual(status, 201)
        assert v1 is not None
        self.assertEqual(v1["version"], 1)

        # Concurrent update with expected_version=1 -> exactly one 200 and one 409.
        results: list[int] = []
        lock = threading.Lock()
        barrier = threading.Barrier(2)

        def worker(lvl: int) -> None:
            barrier.wait()
            code, _, _ = _http_request(
                prog_url,
                method="PUT",
                payload={"expected_version": 1, "level": lvl, "experience": lvl * 50},
            )
            with lock:
                results.append(code)

        t1 = threading.Thread(target=worker, args=(2,))
        t2 = threading.Thread(target=worker, args=(3,))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        self.assertEqual(sorted(results), [200, 409])

        # Record & list event.
        status, evt, _ = _http_request(
            events_url,
            method="POST",
            payload={"event_type": "milestone", "reference_id": "m-1", "payload": {"ok": True}},
        )
        self.assertEqual(status, 201)
        assert evt is not None

        status, listed, _ = _http_request(f"{events_url}?limit=10")
        self.assertEqual(status, 200)
        assert listed is not None
        self.assertEqual(listed["events"], [evt])

        # Bad level & bad limit -> 400.
        status, _, _ = _http_request(
            prog_url,
            method="PUT",
            payload={"expected_version": 2, "level": 0, "experience": 10},
        )
        self.assertEqual(status, 400)

        status, _, _ = _http_request(f"{events_url}?limit=abc")
        self.assertEqual(status, 400)

        # Unsupported method -> 405.
        status, _, headers = _http_request(prog_url, method="DELETE")
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("allow"), "GET, PUT")


if __name__ == "__main__":
    unittest.main()
