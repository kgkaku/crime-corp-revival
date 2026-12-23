"""Verified, filesystem-backed offline content pack delivery."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from .errors import BackendError, NotFoundError, ValidationError
from http import HTTPStatus

PACK_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")
VERSION_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
MAX_MANIFEST_BYTES = 256 * 1024
MAX_ASSET_BYTES = 32 * 1024 * 1024


@dataclass(frozen=True)
class ContentAsset:
    path: str
    sha256: str
    size: int
    content_type: str


@dataclass(frozen=True)
class ContentPack:
    pack_id: str
    version: str
    title: str
    assets: tuple[ContentAsset, ...]
    manifest_hash: str
    manifest: dict[str, Any]

    def summary(self) -> dict[str, Any]:
        return {
            "pack_id": self.pack_id,
            "version": self.version,
            "title": self.title,
            "asset_count": len(self.assets),
            "manifest_hash": self.manifest_hash,
        }


class ContentPackStore:
    """Read-only content store. A manifest is the allowlist for every served asset."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).expanduser().resolve()

    @staticmethod
    def _validate_pack_id(pack_id: str) -> str:
        if not isinstance(pack_id, str) or not PACK_ID_PATTERN.fullmatch(pack_id):
            raise ValidationError("pack_id must be a valid 1-64 character identifier.")
        return pack_id

    @staticmethod
    def _validate_asset_path(asset_path: str) -> str:
        if not isinstance(asset_path, str) or not asset_path or "\\" in asset_path:
            raise ValidationError("Asset path must be a non-empty relative POSIX path.")
        path = PurePosixPath(asset_path)
        if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
            raise ValidationError("Asset path must not contain traversal segments.")
        normalized = path.as_posix()
        if normalized != asset_path or len(normalized) > 512 or any(ord(c) < 32 or ord(c) == 127 for c in normalized):
            raise ValidationError("Asset path must be a normalized relative POSIX path.")
        return normalized

    def _pack_directory(self, pack_id: str) -> Path:
        clean_id = self._validate_pack_id(pack_id)
        directory = (self.root / clean_id).resolve()
        try:
            directory.relative_to(self.root)
        except ValueError as exc:
            raise NotFoundError(f"Content pack '{clean_id}' was not found.") from exc
        if not directory.is_dir():
            raise NotFoundError(f"Content pack '{clean_id}' was not found.")
        return directory

    def _load_pack(self, pack_id: str) -> ContentPack:
        directory = self._pack_directory(pack_id)
        manifest_path = directory / "manifest.json"
        try:
            manifest_real = manifest_path.resolve(strict=True)
            manifest_real.relative_to(directory)
            raw = manifest_real.read_bytes()
        except (OSError, ValueError) as exc:
            raise NotFoundError(f"Manifest for content pack '{pack_id}' was not found.") from exc
        if len(raw) > MAX_MANIFEST_BYTES:
            raise BackendError(
                "Content pack manifest exceeds the allowed size.",
                code="content_manifest_too_large",
                status=HTTPStatus.SERVICE_UNAVAILABLE,
            )
        try:
            manifest = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BackendError(
                f"Manifest for content pack '{pack_id}' is invalid JSON.",
                code="invalid_content_manifest",
                status=HTTPStatus.SERVICE_UNAVAILABLE,
            ) from exc
        if not isinstance(manifest, dict):
            raise BackendError("Content manifest must be a JSON object.", code="invalid_content_manifest",
                                status=HTTPStatus.SERVICE_UNAVAILABLE)
        required = {"pack_id", "version", "title", "assets"}
        if set(manifest) != required:
            raise BackendError("Content manifest fields are invalid.", code="invalid_content_manifest",
                                status=HTTPStatus.SERVICE_UNAVAILABLE)
        if manifest["pack_id"] != pack_id:
            raise BackendError("Content manifest pack_id does not match its directory.",
                                code="invalid_content_manifest", status=HTTPStatus.SERVICE_UNAVAILABLE)
        version, title, assets_raw = manifest["version"], manifest["title"], manifest["assets"]
        if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
            raise BackendError("Content manifest version is invalid.", code="invalid_content_manifest",
                                status=HTTPStatus.SERVICE_UNAVAILABLE)
        if (not isinstance(title, str) or not title.strip() or len(title) > 128
                or any(ord(c) < 32 or ord(c) == 127 for c in title)):
            raise BackendError("Content manifest title is invalid.", code="invalid_content_manifest",
                                status=HTTPStatus.SERVICE_UNAVAILABLE)
        if not isinstance(assets_raw, list) or len(assets_raw) > 2048:
            raise BackendError("Content manifest assets must be an array of at most 2048 entries.",
                                code="invalid_content_manifest", status=HTTPStatus.SERVICE_UNAVAILABLE)

        assets: list[ContentAsset] = []
        seen: set[str] = set()
        for entry in assets_raw:
            if not isinstance(entry, dict) or set(entry) - {"path", "sha256", "size", "content_type"}:
                raise BackendError("Content asset entry is invalid.", code="invalid_content_manifest",
                                    status=HTTPStatus.SERVICE_UNAVAILABLE)
            try:
                asset_path = self._validate_asset_path(entry.get("path"))
            except ValidationError as exc:
                raise BackendError(exc.message, code="invalid_content_manifest",
                                    status=HTTPStatus.SERVICE_UNAVAILABLE) from exc
            digest, size = entry.get("sha256"), entry.get("size")
            content_type = entry.get("content_type")
            if (asset_path in seen or not isinstance(digest, str)
                    or not SHA256_PATTERN.fullmatch(digest)
                    or isinstance(size, bool) or not isinstance(size, int)
                    or size < 0 or size > MAX_ASSET_BYTES
                    or not isinstance(content_type, str) or not content_type
                    or len(content_type) > 128 or any(ord(c) < 32 for c in content_type)):
                raise BackendError("Content asset metadata is invalid.",
                                    code="invalid_content_manifest", status=HTTPStatus.SERVICE_UNAVAILABLE)
            seen.add(asset_path)
            assets.append(ContentAsset(asset_path, digest, size, content_type))

        return ContentPack(
            pack_id=pack_id,
            version=version,
            title=title,
            assets=tuple(assets),
            manifest_hash=hashlib.sha256(raw).hexdigest(),
            manifest=manifest,
        )

    def list_packs(self) -> list[dict[str, Any]]:
        if not self.root.exists():
            return []
        summaries: list[dict[str, Any]] = []
        for child in sorted(self.root.iterdir(), key=lambda item: item.name):
            if child.is_dir() and PACK_ID_PATTERN.fullmatch(child.name):
                summaries.append(self._load_pack(child.name).summary())
        return summaries

    def get_manifest(self, pack_id: str) -> tuple[dict[str, Any], str]:
        pack = self._load_pack(pack_id)
        payload = dict(pack.manifest)
        payload["manifest_hash"] = pack.manifest_hash
        return payload, pack.manifest_hash

    def read_asset(self, pack_id: str, version: str, asset_path: str) -> tuple[bytes, ContentAsset]:
        clean_path = self._validate_asset_path(asset_path)
        pack = self._load_pack(pack_id)
        if version != pack.version:
            raise NotFoundError(f"Content pack '{pack_id}' version '{version}' was not found.")
        asset = next((item for item in pack.assets if item.path == clean_path), None)
        if asset is None:
            raise NotFoundError(f"Asset '{clean_path}' is not listed in content pack '{pack_id}'.")
        directory = self._pack_directory(pack_id)
        target = directory.joinpath(*PurePosixPath(clean_path).parts)
        try:
            resolved = target.resolve(strict=True)
            resolved.relative_to(directory)
            if not resolved.is_file():
                raise OSError("Asset is not a regular file.")
            data = resolved.read_bytes()
        except (OSError, ValueError) as exc:
            raise NotFoundError(f"Asset '{clean_path}' was not found.") from exc
        if len(data) != asset.size or hashlib.sha256(data).hexdigest() != asset.sha256:
            raise BackendError(
                f"Asset '{clean_path}' failed integrity verification.",
                code="content_integrity_error",
                status=HTTPStatus.SERVICE_UNAVAILABLE,
            )
        return data, asset
