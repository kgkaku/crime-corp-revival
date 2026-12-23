"""Unit and HTTP integration tests for Game Configuration service and API (M2.1.0)."""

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
from backend.errors import ValidationError
from backend.modules.game_config import MAX_VALUE_BYTES, SQLiteGameConfigService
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


class GameConfigServiceUnitTests(unittest.TestCase):
    """Direct unit tests for SQLiteGameConfigService."""

    def setUp(self) -> None:
        self.db = Database(":memory:")
        self.db.initialize()
        self.service = SQLiteGameConfigService(self.db)

    def tearDown(self) -> None:
        self.db.close()

    def test_put_get_list_and_version_increment(self) -> None:
        first = self.service.put_entry(
            "core.max_profiles",
            namespace="core",
            value=5,
            description="Max local profiles.",
        )
        self.assertEqual(first.version, 1)
        self.assertEqual(first.value, 5)
        self.assertEqual(first.description, "Max local profiles.")

        second = self.service.put_entry(
            "core.max_profiles",
            namespace="core",
            value=10,
            description=None,
        )
        self.assertEqual(second.version, 2)
        self.assertEqual(second.value, 10)
        self.assertIsNone(second.description)

        flag = self.service.put_entry(
            "ui.compact_mode",
            namespace="ui",
            value=False,
        )
        self.assertEqual(flag.version, 1)
        self.assertIs(flag.value, False)

        # Falsy/null JSON values are supported.
        null_entry = self.service.put_entry("core.banner", namespace="core", value=None)
        self.assertIsNone(null_entry.value)
        self.assertEqual(self.service.get_entry("core.banner"), null_entry)

        all_entries = self.service.list_entries()
        self.assertEqual([e.config_key for e in all_entries], ["core.banner", "core.max_profiles", "ui.compact_mode"])
        ui_entries = self.service.list_entries(namespace="ui")
        self.assertEqual([e.config_key for e in ui_entries], ["ui.compact_mode"])
        self.assertIsNone(self.service.get_entry("missing.key"))

    def test_validation_rejects_bad_inputs(self) -> None:
        for bad_key in ("", ".leading", "has space", "a/b", "k" * 129):
            with self.assertRaises(ValidationError):
                self.service.put_entry(bad_key, namespace="core", value=1)

        for bad_ns in ("", "bad.ns", "bad/ns", "n" * 65):
            with self.assertRaises(ValidationError):
                self.service.put_entry("core.valid", namespace=bad_ns, value=1)

        with self.assertRaises(ValidationError):
            self.service.put_entry("core.nan", namespace="core", value=float("nan"))

        with self.assertRaises(ValidationError):
            self.service.put_entry("core.big", namespace="core", value="x" * (MAX_VALUE_BYTES + 1))

        with self.assertRaises(ValidationError):
            self.service.put_entry("core.desc", namespace="core", value=1, description="bad\x00desc")

        with self.assertRaises(ValidationError):
            self.service.put_entry("core.desc_long", namespace="core", value=1, description="d" * 501)


class GameConfigHTTPIntegrationTests(unittest.TestCase):
    """End-to-end HTTP tests for /api/v1/config."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = str(Path(self.tmpdir.name) / "config_test.db")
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

    def test_put_get_list_and_namespace_filter(self) -> None:
        # Initially empty.
        status, body, _ = _http_request(f"{self.base_url}/api/v1/config")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"entries": []})

        # Create entry (201, version 1).
        status, created, _ = _http_request(
            f"{self.base_url}/api/v1/config/core.test_limit",
            method="PUT",
            payload={
                "namespace": "core",
                "value": 3,
                "description": "Test limit value.",
            },
        )
        self.assertEqual(status, 201)
        assert created is not None
        self.assertEqual(created["config_key"], "core.test_limit")
        self.assertEqual(created["version"], 1)
        self.assertEqual(created["value"], 3)

        # Update entry (200, version 2).
        status, updated, _ = _http_request(
            f"{self.base_url}/api/v1/config/core.test_limit",
            method="PUT",
            payload={
                "config_key": "core.test_limit",
                "namespace": "core",
                "value": {"enabled": True, "count": 0},
            },
        )
        self.assertEqual(status, 200)
        assert updated is not None
        self.assertEqual(updated["version"], 2)
        self.assertEqual(updated["value"], {"enabled": True, "count": 0})
        self.assertIsNone(updated["description"])

        # Add entry in another namespace with falsy JSON value.
        status, second, _ = _http_request(
            f"{self.base_url}/api/v1/config/ui.sound_enabled",
            method="PUT",
            payload={"namespace": "ui", "value": False},
        )
        self.assertEqual(status, 201)
        assert second is not None
        self.assertIs(second["value"], False)

        # Retrieve single key.
        status, fetched, _ = _http_request(f"{self.base_url}/api/v1/config/core.test_limit")
        self.assertEqual(status, 200)
        self.assertEqual(fetched, updated)

        # Filter by namespace.
        status, filtered, _ = _http_request(f"{self.base_url}/api/v1/config?namespace=ui")
        self.assertEqual(status, 200)
        self.assertEqual(filtered, {"entries": [second]})

        # Missing key returns 404.
        status, err, _ = _http_request(f"{self.base_url}/api/v1/config/core.missing")
        self.assertEqual(status, 404)
        assert err is not None
        self.assertEqual(err["error"]["code"], "not_found")

    def test_validation_errors_and_methods(self) -> None:
        # Missing required fields.
        for payload in ({"namespace": "core"}, {"value": 1}, {"namespace": "core", "value": 1, "extra": True}):
            status, body, _ = _http_request(
                f"{self.base_url}/api/v1/config/core.bad",
                method="PUT",
                payload=payload,
            )
            self.assertEqual(status, 400)
            assert body is not None
            self.assertEqual(body["error"]["code"], "invalid_request")

        # Body config_key mismatch with path key.
        status, body, _ = _http_request(
            f"{self.base_url}/api/v1/config/core.path_key",
            method="PUT",
            payload={"config_key": "core.other_key", "namespace": "core", "value": 1},
        )
        self.assertEqual(status, 400)
        assert body is not None
        self.assertEqual(body["error"]["code"], "invalid_request")

        # Non-standard JSON NaN constant rejected.
        status, body, _ = _http_request(
            f"{self.base_url}/api/v1/config/core.nan",
            method="PUT",
            raw_body=b'{"namespace":"core","value":NaN}',
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 400)
        assert body is not None
        self.assertEqual(body["error"]["code"], "invalid_request")

        # Unknown and duplicate query parameters rejected.
        status, body, _ = _http_request(f"{self.base_url}/api/v1/config?foo=bar")
        self.assertEqual(status, 400)
        assert body is not None
        self.assertEqual(body["error"]["code"], "invalid_request")

        status, body, _ = _http_request(f"{self.base_url}/api/v1/config?namespace=a&namespace=b")
        self.assertEqual(status, 400)
        assert body is not None
        self.assertEqual(body["error"]["code"], "invalid_request")

        # Unsupported methods return 405 with Allow header.
        status, _, headers = _http_request(
            f"{self.base_url}/api/v1/config",
            method="POST",
            payload={"namespace": "core", "value": 1},
        )
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("allow"), "GET")

        status, _, headers = _http_request(
            f"{self.base_url}/api/v1/config/core.key",
            method="DELETE",
        )
        self.assertEqual(status, 405)
        self.assertEqual(headers.get("allow"), "GET, PUT")


if __name__ == "__main__":
    unittest.main()
