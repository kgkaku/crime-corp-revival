"""Runtime configuration loaded from environment variables with safe local defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_DB_PATH = str(Path(__file__).resolve().parent / "data" / "crime_corp_local.db")
DEFAULT_CONTENT_DIR = str(Path(__file__).resolve().parent.parent / "content" / "packs")


@dataclass(frozen=True)
class ServerConfig:
    """Configuration values for the local HTTP backend."""

    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    db_path: str = DEFAULT_DB_PATH
    content_dir: str = DEFAULT_CONTENT_DIR

    @classmethod
    def from_env(cls) -> ServerConfig:
        """Build configuration from CCR_* environment variables."""
        host = os.getenv("CCR_HOST", DEFAULT_HOST).strip() or DEFAULT_HOST
        raw_port = os.getenv("CCR_PORT", str(DEFAULT_PORT)).strip()
        try:
            port = int(raw_port)
        except ValueError as exc:
            raise ValueError(f"Invalid CCR_PORT value: {raw_port!r}") from exc
        if not (0 <= port <= 65535):
            raise ValueError(f"CCR_PORT must be between 0 and 65535, got {port}")
        db_path = os.getenv("CCR_DB_PATH", DEFAULT_DB_PATH).strip() or DEFAULT_DB_PATH
        content_dir = os.getenv("CCR_CONTENT_DIR", DEFAULT_CONTENT_DIR).strip() or DEFAULT_CONTENT_DIR
        return cls(host=host, port=port, db_path=db_path, content_dir=content_dir)
