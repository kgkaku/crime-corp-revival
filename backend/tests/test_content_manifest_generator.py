"""Tests for deterministic offline content manifest generation."""

from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path

from tools.build_content_manifest import build_manifest


class ContentManifestGeneratorTests(unittest.TestCase):
    def test_manifest_contains_sorted_sha256_asset_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "z.json").write_text('{"z":1}', encoding="utf-8")
            (root / "a.bin").write_bytes(b"asset")
            manifest = build_manifest(root, "test-pack", "1.0.0", "Test Pack")

            self.assertEqual(manifest["pack_id"], "test-pack")
            self.assertEqual([item["path"] for item in manifest["assets"]], ["a.bin", "z.json"])
            first = manifest["assets"][0]
            self.assertEqual(first["sha256"], hashlib.sha256(b"asset").hexdigest())
            self.assertEqual(first["size"], 5)
            self.assertEqual(first["content_type"], "application/octet-stream")

    def test_manifest_generator_rejects_invalid_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            with self.assertRaises(ValueError):
                build_manifest(root, "../bad", "1.0.0", "Bad")
            with self.assertRaises(ValueError):
                build_manifest(root, "valid", "../bad", "Bad")

    def test_manifest_generator_rejects_symlink_assets(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir) / "pack"
            root.mkdir()
            target = Path(tmpdir) / "outside.bin"
            target.write_bytes(b"outside")
            try:
                (root / "linked.bin").symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("Symlinks are unavailable on this platform.")
            with self.assertRaises(ValueError):
                build_manifest(root, "valid", "1.0.0", "Valid")


if __name__ == "__main__":
    unittest.main()
