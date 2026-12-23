#!/usr/bin/env python3
"""Generate a SHA-256 manifest for a local offline content pack."""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import re
from pathlib import Path, PurePosixPath

MAX_ASSET_BYTES = 32 * 1024 * 1024
MAX_ASSETS = 2048
PACK_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
VERSION_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")


def build_manifest(pack_dir: Path, pack_id: str, version: str, title: str) -> dict:
    if not PACK_ID_PATTERN.fullmatch(pack_id):
        raise ValueError("Invalid pack id.")
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError("Invalid pack version.")
    if not title.strip() or len(title) > 128 or any(ord(char) < 32 for char in title):
        raise ValueError("Invalid pack title.")
    root = pack_dir.resolve()
    if not root.is_dir():
        raise ValueError(f"Pack directory does not exist: {root}")

    manifest_path = root / "manifest.json"
    if manifest_path.is_symlink():
        raise ValueError("manifest.json must not be a symlink.")

    assets = []
    for path in sorted(root.rglob("*")):
        if path.name == "manifest.json":
            continue
        if path.is_symlink():
            raise ValueError(f"Symlinks are not allowed in content packs: {path}")
        if not path.is_file():
            continue
        resolved = path.resolve(strict=True)
        resolved.relative_to(root)
        relative = path.relative_to(root).as_posix()
        posix_path = PurePosixPath(relative)
        if posix_path.is_absolute() or ".." in posix_path.parts or "\\" in relative:
            raise ValueError(f"Unsafe asset path: {relative}")
        size = path.stat().st_size
        if size > MAX_ASSET_BYTES:
            raise ValueError(f"Asset exceeds {MAX_ASSET_BYTES} bytes: {relative}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        assets.append({
            "path": relative,
            "sha256": digest,
            "size": size,
            "content_type": content_type,
        })
        if len(assets) > MAX_ASSETS:
            raise ValueError(f"Pack contains more than {MAX_ASSETS} assets.")

    return {
        "pack_id": pack_id,
        "version": version,
        "title": title,
        "assets": assets,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack-dir", required=True, type=Path)
    parser.add_argument("--pack-id", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--title", required=True)
    args = parser.parse_args()

    manifest = build_manifest(args.pack_dir, args.pack_id, args.version, args.title)
    output = args.pack_dir / "manifest.json"
    output.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {output} with {len(manifest['assets'])} assets.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
