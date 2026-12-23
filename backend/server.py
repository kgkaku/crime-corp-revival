"""Runnable HTTP server exposing /health, /api/v1/profiles, and /api/v1/config (M2.1.0)."""

from __future__ import annotations

import json
import sqlite3
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import API_VERSION, SERVICE_NAME, SERVICE_VERSION
from .config import ServerConfig
from .db import Database, utc_now_iso
from .errors import BackendError, NotFoundError, ValidationError
from .modules import SQLiteGameConfigService, SQLiteProfileService

MAX_REQUEST_BODY_BYTES = 65_536


class BackendHTTPServer(ThreadingHTTPServer):
    """Threading HTTP server holding shared database and service instances."""

    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        database: Database,
        profile_service: SQLiteProfileService | None = None,
        config_service: SQLiteGameConfigService | None = None,
    ) -> None:
        self.database = database
        self.profile_service = profile_service or SQLiteProfileService(database)
        self.config_service = config_service or SQLiteGameConfigService(database)
        self.started_monotonic = time.monotonic()
        super().__init__(server_address, BackendRequestHandler)


class BackendRequestHandler(BaseHTTPRequestHandler):
    """JSON HTTP router with consistent validation and error responses."""

    server: BackendHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        """Keep request logging quiet; tests and CLI control output directly."""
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

    def _send_no_content(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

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

    def _reject_method(self, allowed: tuple[str, ...]) -> None:
        allow_header = ", ".join(allowed)
        self._send_error(
            HTTPStatus.METHOD_NOT_ALLOWED,
            "method_not_allowed",
            f"Method '{self.command}' is not allowed on '{self._normalized_path()}'.",
            extra_headers={"Allow": allow_header},
        )

    def _normalized_path(self) -> str:
        raw_path = urlparse(self.path).path
        if raw_path != "/" and raw_path.endswith("/"):
            raw_path = raw_path.rstrip("/")
        return raw_path or "/"

    def _query_params(self) -> dict[str, list[str]]:
        return parse_qs(urlparse(self.path).query, keep_blank_values=True)

    def _read_json_object(self) -> dict[str, Any]:
        content_type = self.headers.get("Content-Type")
        if content_type is not None:
            media_type = content_type.split(";", 1)[0].strip().lower()
            if media_type != "application/json":
                raise BackendError(
                    "Content-Type must be 'application/json'.",
                    code="unsupported_media_type",
                    status=HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                )

        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise ValidationError("Content-Length header is required for JSON requests.")
        try:
            content_length = int(raw_length)
        except ValueError as exc:
            raise ValidationError("Content-Length must be a valid integer.") from exc
        if content_length < 0:
            raise ValidationError("Content-Length must be non-negative.")
        if content_length > MAX_REQUEST_BODY_BYTES:
            raise BackendError(
                f"Request body must not exceed {MAX_REQUEST_BODY_BYTES} bytes.",
                code="payload_too_large",
                status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            )
        if content_length == 0:
            raise ValidationError("Request body must be a non-empty JSON object.")

        raw_bytes = self.rfile.read(content_length)
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError("Request body must be valid UTF-8.") from exc

        def _reject_constant(token: str) -> Any:
            raise ValidationError(f"Invalid JSON numeric constant: {token}.")

        try:
            payload = json.loads(text, parse_constant=_reject_constant)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"Malformed JSON body: {exc.msg}.") from exc

        if not isinstance(payload, dict):
            raise ValidationError("Request body must be a JSON object.")
        return payload

    def _validate_allowed_keys(self, payload: dict[str, Any], allowed: set[str]) -> None:
        unknown = sorted(set(payload.keys()) - allowed)
        if unknown:
            raise ValidationError(f"Unknown field(s): {', '.join(unknown)}.")

    # ------------------------------------------------------------------
    # Route handlers
    # ------------------------------------------------------------------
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

    def _handle_profiles_collection(self) -> None:
        if self.command == "GET":
            profiles = self.server.profile_service.list_profiles()
            self._send_json(HTTPStatus.OK, {"profiles": [p.to_dict() for p in profiles]})
            return
        if self.command == "POST":
            body = self._read_json_object()
            self._validate_allowed_keys(body, {"display_name", "metadata"})
            if "display_name" not in body:
                raise ValidationError("Field 'display_name' is required.")
            metadata = body["metadata"] if "metadata" in body else None
            if "metadata" in body and metadata is None:
                raise ValidationError("Field 'metadata' must be a JSON object.")
            profile = self.server.profile_service.create_profile(
                display_name=body["display_name"],
                metadata=metadata,
            )
            self._send_json(HTTPStatus.CREATED, profile.to_dict())
            return
        self._reject_method(("GET", "POST"))

    def _handle_profile_item(self, player_id: str) -> None:
        if self.command == "GET":
            profile = self.server.profile_service.get_profile(player_id)
            if profile is None:
                raise NotFoundError(f"Player profile '{player_id}' was not found.")
            self._send_json(HTTPStatus.OK, profile.to_dict())
            return
        if self.command == "PATCH":
            body = self._read_json_object()
            self._validate_allowed_keys(body, {"display_name", "metadata"})
            if not body:
                raise ValidationError("At least one of 'display_name' or 'metadata' must be provided.")
            if "display_name" in body and body["display_name"] is None:
                raise ValidationError("Field 'display_name' must be a string.")
            if "metadata" in body and body["metadata"] is None:
                raise ValidationError("Field 'metadata' must be a JSON object.")
            profile = self.server.profile_service.update_profile(
                player_id,
                display_name=body["display_name"] if "display_name" in body else None,
                metadata=body["metadata"] if "metadata" in body else None,
            )
            self._send_json(HTTPStatus.OK, profile.to_dict())
            return
        if self.command == "DELETE":
            deleted = self.server.profile_service.delete_profile(player_id)
            if not deleted:
                raise NotFoundError(f"Player profile '{player_id}' was not found.")
            self._send_no_content()
            return
        self._reject_method(("DELETE", "GET", "PATCH"))

    def _handle_config_collection(self) -> None:
        if self.command != "GET":
            self._reject_method(("GET",))
            return
        params = self._query_params()
        unknown_params = sorted(set(params.keys()) - {"namespace"})
        if unknown_params:
            raise ValidationError(f"Unknown query parameter(s): {', '.join(unknown_params)}.")
        namespace: str | None = None
        if "namespace" in params:
            values = params["namespace"]
            if len(values) != 1:
                raise ValidationError("Query parameter 'namespace' must be provided at most once.")
            namespace = values[0]
        entries = self.server.config_service.list_entries(namespace=namespace)
        self._send_json(HTTPStatus.OK, {"entries": [e.to_dict() for e in entries]})

    def _handle_config_item(self, config_key: str) -> None:
        if self.command == "GET":
            entry = self.server.config_service.get_entry(config_key)
            if entry is None:
                raise NotFoundError(f"Configuration key '{config_key}' was not found.")
            self._send_json(HTTPStatus.OK, entry.to_dict())
            return
        if self.command == "PUT":
            body = self._read_json_object()
            self._validate_allowed_keys(body, {"config_key", "namespace", "value", "description"})
            if "config_key" in body and body["config_key"] != config_key:
                raise ValidationError("Field 'config_key' must match the URL path key.")
            if "namespace" not in body:
                raise ValidationError("Field 'namespace' is required.")
            if "value" not in body:
                raise ValidationError("Field 'value' is required.")
            entry = self.server.config_service.put_entry(
                config_key,
                namespace=body["namespace"],
                value=body["value"],
                description=body["description"] if "description" in body else None,
            )
            status = HTTPStatus.CREATED if entry.version == 1 else HTTPStatus.OK
            self._send_json(status, entry.to_dict())
            return
        self._reject_method(("GET", "PUT"))

    # ------------------------------------------------------------------
    # Dispatcher
    # ------------------------------------------------------------------
    def _dispatch(self) -> None:
        path = self._normalized_path()
        try:
            if path == "/health":
                if self.command != "GET":
                    self._reject_method(("GET",))
                    return
                self._handle_health()
                return

            if path == "/api/v1/profiles":
                self._handle_profiles_collection()
                return

            if path.startswith("/api/v1/profiles/"):
                remainder = path[len("/api/v1/profiles/") :]
                if "/" not in remainder:
                    player_id = unquote(remainder)
                    self._handle_profile_item(player_id)
                    return

            if path == "/api/v1/config":
                self._handle_config_collection()
                return

            if path.startswith("/api/v1/config/"):
                remainder = path[len("/api/v1/config/") :]
                if "/" not in remainder:
                    config_key = unquote(remainder)
                    self._handle_config_item(config_key)
                    return

            self._send_error(
                HTTPStatus.NOT_FOUND,
                "not_found",
                f"Route '{path}' is not implemented in {SERVICE_VERSION}.",
            )
        except BackendError as exc:
            self._send_error(exc.status, exc.code, exc.message)
        except sqlite3.Error:
            self._send_error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "A database error occurred.",
            )
        except Exception:
            self._send_error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "An unexpected server error occurred.",
            )

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch()

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch()

    def do_PUT(self) -> None:  # noqa: N802
        self._dispatch()

    def do_PATCH(self) -> None:  # noqa: N802
        self._dispatch()

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch()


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
