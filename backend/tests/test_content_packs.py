"""HTTP tests for offline content catalog, manifests, and verified assets."""

from __future__ import annotations

import hashlib
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from backend.config import ServerConfig
from backend.server import create_server


def request(url: str, headers: dict[str, str] | None = None):
    req = Request(url, headers=headers or {}, method="GET")
    try:
        with urlopen(req, timeout=5) as response:
            return response.status, dict(response.headers.items()), response.read()
    except HTTPError as error:
        return error.code, dict(error.headers.items()), error.read()


class OfflineContentPackHTTPTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name) / "packs"
        pack_dir = self.root / "starter-city"
        (pack_dir / "data").mkdir(parents=True)
        self.asset_bytes = b'{"districts":[{"id":"central"}]}'
        (pack_dir / "data" / "world.json").write_bytes(self.asset_bytes)
        manifest = {
            "pack_id": "starter-city",
            "version": "1.0.0",
            "title": "Starter City",
            "assets": [{
                "path": "data/world.json",
                "sha256": hashlib.sha256(self.asset_bytes).hexdigest(),
                "size": len(self.asset_bytes),
                "content_type": "application/json; charset=utf-8",
            }],
        }
        (pack_dir / "manifest.json").write_text(
            json.dumps(manifest, separators=(",", ":")), encoding="utf-8"
        )
        db_path = str(Path(self.tmpdir.name) / "content.db")
        self.server = create_server(ServerConfig(
            host="127.0.0.1", port=0, db_path=db_path, content_dir=str(self.root)
        ))
        host, port = self.server.server_address[:2]
        self.base_url = f"http://{host}:{port}/api/v1/content"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.server.database.close()
        self.tmpdir.cleanup()

    def test_catalog_and_manifest_are_versioned(self) -> None:
        status, _, body = request(f"{self.base_url}/catalog")
        self.assertEqual(status, 200)
        catalog = json.loads(body)
        self.assertEqual(len(catalog["packs"]), 1)
        self.assertEqual(catalog["packs"][0]["pack_id"], "starter-city")
        self.assertEqual(catalog["packs"][0]["asset_count"], 1)

        status, headers, body = request(f"{self.base_url}/packs/starter-city/manifest")
        self.assertEqual(status, 200)
        manifest = json.loads(body)
        self.assertEqual(manifest["pack_id"], "starter-city")
        self.assertEqual(len(manifest["manifest_hash"]), 64)
        self.assertEqual(headers["ETag"], '"' + manifest["manifest_hash"] + '"')

    def test_asset_is_served_with_hash_and_immutable_cache_headers(self) -> None:
        url = f"{self.base_url}/packs/starter-city/versions/1.0.0/assets/data/world.json"
        status, headers, body = request(url)
        expected_hash = hashlib.sha256(self.asset_bytes).hexdigest()
        self.assertEqual(status, 200)
        self.assertEqual(body, self.asset_bytes)
        self.assertEqual(headers["X-Content-SHA256"], expected_hash)
        self.assertEqual(headers["ETag"], '"' + expected_hash + '"')
        self.assertIn("immutable", headers["Cache-Control"])

        status, headers, body = request(url, {"If-None-Match": '"' + expected_hash + '"'})
        self.assertEqual(status, 304)
        self.assertEqual(body, b"")

    def test_unlisted_asset_and_tampered_asset_are_rejected(self) -> None:
        status, _, body = request(
            f"{self.base_url}/packs/starter-city/versions/1.0.0/assets/private.json"
        )
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"]["code"], "not_found")

        asset_path = self.root / "starter-city" / "data" / "world.json"
        asset_path.write_bytes(b"tampered")
        status, _, body = request(
            f"{self.base_url}/packs/starter-city/versions/1.0.0/assets/data/world.json"
        )
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(body)["error"]["code"], "content_integrity_error")

    def test_wrong_pack_version_is_not_found(self) -> None:
        status, _, body = request(
            f"{self.base_url}/packs/starter-city/versions/0.9.0/assets/data/world.json"
        )
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"]["code"], "not_found")

    def test_missing_pack_is_not_found(self) -> None:
        status, _, body = request(f"{self.base_url}/packs/missing/manifest")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"]["code"], "not_found")


if __name__ == "__main__":
    unittest.main()
