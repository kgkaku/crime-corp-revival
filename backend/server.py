"""Minimal runnable HTTP server exposing GET /health (M2.0.0)."""

from __future__ import annotations

import json
import sqlite3
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from . import API_VERSION, SERVICE_NAME, SERVICE_VERSION
from .config import ServerConfig
from .db import Database, utc_now_iso


class BackendHTTPServer(ThreadingHTTPServer):
    """Threading HTTP server holding shared backend state."""

    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], database: Database) -> None:
        self.database = database
        self.started_monotonic = time.monotonic()
        super().__init__(server_address, BackendRequestHandler)


class BackendRequestHandler(BaseHTTPRequestHandler):
    """Minimal JSON router for the local offline backend."""

    server: BackendHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        """Keep request logging quiet/concise; override in CLI entrypoint if desired."""
        return

    def _send_json(
        self,
        status: HTTPStatus,
        payload: dict[str, Any],
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_error(
        self,
        status: HTTPStatus,
        code: str,
        message: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self._send_json(
            status,
            {"error": {"code": code, "message": message}},
            extra_headers=extra_headers,
        )

    def _handle_health(self) -> None:
        uptime_seconds = round(time.monotonic() - self.server.started_monotonic, 3)
        timestamp = utc_now_iso()
        try:
            schema_version = self.server.database.check_health()
        except sqlite3.Error:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {
                    "status": "degraded",
                    "service": SERVICE_NAME,
                    "version": SERVICE_VERSION,
                    "api_version": API_VERSION,
                    "schema_version": None,
                    "database": {
                        "status": "error",
                        "message": "Database connectivity check failed.",
                    },
                    "uptime_seconds": uptime_seconds,
                    "timestamp": timestamp,
                },
            )
            return

        self._send_json(
            HTTPStatus.OK,
            {
                "status": "ok",
                "service": SERVICE_NAME,
                "version": SERVICE_VERSION,
                "api_version": API_VERSION,
                "schema_version": schema_version,
                "database": {"status": "ok"},
                "uptime_seconds": uptime_seconds,
                "timestamp": timestamp,
            },
        )

    def _route_path(self) -> str:
        parsed = urlparse(self.path)
        return parsed.path.rstrip("/") or "/"

    def do_GET(self) -> None:  # noqa: N802 (stdlib method name)
        path = self._route_path()
        if path == "/health":
            self._handle_health()
            return
        self._send_error(
            HTTPStatus.NOT_FOUND,
            "not_found",
            f"Route '{path}' is not implemented in {SERVICE_VERSION}.",
        )

    def do_POST(self) -> None:  # noqa: N802
        self._unsupported_method()

    def do_PUT(self) -> None:  # noqa: N802
        self._unsupported_method()

    def do_PATCH(self) -> None:  # noqa: N802
        self._unsupported_method()

    def do_DELETE(self) -> None:  # noqa: N802
        self._unsupported_method()

    def _unsupported_method(self) -> None:
        path = self._route_path()
        if path == "/health":
            self._send_error(
                HTTPStatus.METHOD_NOT_ALLOWED,
                "method_not_allowed",
                f"Method '{self.command}' is not allowed on '/health'.",
                extra_headers={"Allow": "GET"},
            )
            return
        self._send_error(
            HTTPStatus.NOT_FOUND,
            "not_found",
            f"Route '{path}' is not implemented in {SERVICE_VERSION}.",
        )


def create_server(config: ServerConfig) -> BackendHTTPServer:
    """Initialize SQLite schema and return a configured HTTP server."""
    database = Database(config.db_path)
    database.initialize()
    return BackendHTTPServer((config.host, config.port), database)


def main() -> None:
    """CLI entrypoint for running the local backend server."""
    config = ServerConfig.from_env()
    server = create_server(config)
    host, port = server.server_address[:2]
    print(f"{SERVICE_NAME} v{SERVICE_VERSION} listening on http://{host}:{port}")
    print(f"SQLite database: {config.db_path}")
    print(f"Health check:    http://{host}:{port}/health")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        server.server_close()
        server.database.close()


if __name__ == "__main__":
    main()
