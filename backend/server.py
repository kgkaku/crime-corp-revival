"""Runnable HTTP server exposing /health and all core /api/v1/ gameplay services (M2.2.0)."""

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
from .content import ContentPackStore
from .db import Database, utc_now_iso
from .errors import BackendError, NotFoundError, ValidationError
from .modules import (
    ItemDefinition,
    SQLiteEconomyService,
    SQLiteGameConfigService,
    SQLiteInventoryService,
    SQLiteProfileService,
    SQLiteProgressionService,
    SQLiteSessionCheckpointService,
    SQLiteMissionStateService,
)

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
        progression_service: SQLiteProgressionService | None = None,
        inventory_service: SQLiteInventoryService | None = None,
        economy_service: SQLiteEconomyService | None = None,
        content_store: ContentPackStore | None = None,
    ) -> None:
        self.database = database
        self.profile_service = profile_service or SQLiteProfileService(database)
        self.config_service = config_service or SQLiteGameConfigService(database)
        self.progression_service = progression_service or SQLiteProgressionService(database)
        self.inventory_service = inventory_service or SQLiteInventoryService(database)
        self.economy_service = economy_service or SQLiteEconomyService(database)
        self.session_checkpoint_service = SQLiteSessionCheckpointService(database)
        self.mission_state_service = SQLiteMissionStateService(database)
        self.content_store = content_store or ContentPackStore("content/packs")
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

    def _query_params(self, allowed: set[str]) -> dict[str, str]:
        parsed = parse_qs(urlparse(self.path).query, keep_blank_values=True)
        unknown = sorted(set(parsed.keys()) - allowed)
        if unknown:
            raise ValidationError(f"Unknown query parameter(s): {', '.join(unknown)}.")
        result: dict[str, str] = {}
        for key, values in parsed.items():
            if len(values) != 1:
                raise ValidationError(f"Query parameter '{key}' must be provided at most once.")
            result[key] = values[0]
        return result

    def _parse_limit(self, params: dict[str, str], default: int = 50) -> int:
        if "limit" not in params:
            return default
        raw = params["limit"]
        try:
            return int(raw)
        except ValueError as exc:
            raise ValidationError("Query parameter 'limit' must be an integer.") from exc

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
    # Health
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

    # ------------------------------------------------------------------
    # Offline Bootstrap
    # ------------------------------------------------------------------
    def _handle_player_bootstrap(self, player_id: str) -> None:
        """Return one local snapshot for a compatible client's startup."""
        if self.command != "GET":
            self._reject_method(("GET",))
            return

        profile = self.server.profile_service.get_profile(player_id)
        if profile is None:
            raise NotFoundError(f"Player profile '{player_id}' was not found.")

        progression = self.server.progression_service.get_progression(player_id)
        inventory = self.server.inventory_service.list_inventory(player_id)
        wallets = self.server.economy_service.list_wallets(player_id)
        config_entries = self.server.config_service.list_entries()
        missions = self.server.mission_state_service.list_missions(player_id)
        session_checkpoint = self.server.session_checkpoint_service.get_checkpoint(player_id)

        self._send_json(
            HTTPStatus.OK,
            {
                "player": profile.to_dict(),
                "progression": progression.to_dict() if progression is not None else None,
                "inventory": [item.to_dict() for item in inventory],
                "wallets": [wallet.to_dict() for wallet in wallets],
                "config": [entry.to_dict() for entry in config_entries],
                "missions": [mission.to_dict() for mission in missions],
                "session_checkpoint": session_checkpoint.to_dict() if session_checkpoint is not None else None,
                "snapshot_at": utc_now_iso(),
            },
        )

    # ------------------------------------------------------------------
    # Persistent Session Checkpoints
    # ------------------------------------------------------------------
    def _handle_session_checkpoint(self, player_id: str) -> None:
        if self.command == "GET":
            checkpoint = self.server.session_checkpoint_service.get_checkpoint(player_id)
            if checkpoint is None:
                raise NotFoundError(f"Session checkpoint for player '{player_id}' was not found.")
            self._send_json(HTTPStatus.OK, checkpoint.to_dict())
            return
        if self.command == "PUT":
            body = self._read_json_object()
            self._validate_allowed_keys(body, {"expected_version", "checkpoint"})
            for field in ("expected_version", "checkpoint"):
                if field not in body:
                    raise ValidationError(f"Field '{field}' is required.")
            saved = self.server.session_checkpoint_service.save_checkpoint(
                player_id,
                expected_version=body["expected_version"],
                checkpoint=body["checkpoint"],
            )
            status = HTTPStatus.CREATED if saved.version == 1 else HTTPStatus.OK
            self._send_json(status, saved.to_dict())
            return
        self._reject_method(("GET", "PUT"))

    # ------------------------------------------------------------------
    # Mission State
    # ------------------------------------------------------------------
    def _handle_missions_collection(self, player_id: str) -> None:
        if self.command != "GET":
            self._reject_method(("GET",))
            return
        missions = self.server.mission_state_service.list_missions(player_id)
        self._send_json(HTTPStatus.OK, {"missions": [item.to_dict() for item in missions]})

    def _handle_mission_item(self, player_id: str, mission_id: str) -> None:
        if self.command == "GET":
            mission = self.server.mission_state_service.get_mission(player_id, mission_id)
            if mission is None:
                raise NotFoundError(f"Mission state '{mission_id}' was not found.")
            self._send_json(HTTPStatus.OK, mission.to_dict())
            return
        if self.command == "PUT":
            body = self._read_json_object()
            self._validate_allowed_keys(body, {"expected_version", "status", "state"})
            for field in ("expected_version", "status", "state"):
                if field not in body:
                    raise ValidationError(f"Field '{field}' is required.")
            saved = self.server.mission_state_service.save_mission(
                player_id,
                mission_id,
                expected_version=body["expected_version"],
                status=body["status"],
                state=body["state"],
            )
            status = HTTPStatus.CREATED if saved.version == 1 else HTTPStatus.OK
            self._send_json(status, saved.to_dict())
            return
        self._reject_method(("GET", "PUT"))

    # ------------------------------------------------------------------
    # Player Profiles
    # ------------------------------------------------------------------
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

    # ------------------------------------------------------------------
    # Progression
    # ------------------------------------------------------------------
    def _handle_progression(self, player_id: str) -> None:
        if self.command == "GET":
            state = self.server.progression_service.get_progression(player_id)
            if state is None:
                raise NotFoundError(f"Progression record for player '{player_id}' was not found.")
            self._send_json(HTTPStatus.OK, state.to_dict())
            return
        if self.command == "PUT":
            body = self._read_json_object()
            self._validate_allowed_keys(
                body,
                {"expected_version", "level", "experience", "current_stage", "state"},
            )
            for field in ("expected_version", "level", "experience"):
                if field not in body:
                    raise ValidationError(f"Field '{field}' is required.")
            if "state" in body and body["state"] is None:
                raise ValidationError("Field 'state' must be a JSON object.")
            updated = self.server.progression_service.update_progression(
                player_id,
                expected_version=body["expected_version"],
                level=body["level"],
                experience=body["experience"],
                current_stage=body["current_stage"] if "current_stage" in body else None,
                state=body["state"] if "state" in body else None,
            )
            status = HTTPStatus.CREATED if updated.version == 1 else HTTPStatus.OK
            self._send_json(status, updated.to_dict())
            return
        self._reject_method(("GET", "PUT"))

    def _handle_progression_events(self, player_id: str) -> None:
        if self.command == "GET":
            params = self._query_params({"limit"})
            limit = self._parse_limit(params)
            events = self.server.progression_service.list_events(player_id, limit=limit)
            self._send_json(HTTPStatus.OK, {"events": [e.to_dict() for e in events]})
            return
        if self.command == "POST":
            body = self._read_json_object()
            self._validate_allowed_keys(body, {"event_type", "reference_id", "payload"})
            if "event_type" not in body:
                raise ValidationError("Field 'event_type' is required.")
            if "payload" in body and body["payload"] is None:
                raise ValidationError("Field 'payload' must be a JSON object.")
            event = self.server.progression_service.record_event(
                player_id,
                event_type=body["event_type"],
                reference_id=body["reference_id"] if "reference_id" in body else None,
                payload=body["payload"] if "payload" in body else None,
            )
            self._send_json(HTTPStatus.CREATED, event.to_dict())
            return
        self._reject_method(("GET", "POST"))

    # ------------------------------------------------------------------
    # Inventory & Item Definitions
    # ------------------------------------------------------------------
    def _handle_items_collection(self) -> None:
        if self.command != "GET":
            self._reject_method(("GET",))
            return
        items = self.server.inventory_service.list_definitions()
        self._send_json(HTTPStatus.OK, {"items": [item.to_dict() for item in items]})

    def _handle_item_definition(self, item_id: str) -> None:
        if self.command == "GET":
            item = self.server.inventory_service.get_definition(item_id)
            if item is None:
                raise NotFoundError(f"Item definition '{item_id}' was not found.")
            self._send_json(HTTPStatus.OK, item.to_dict())
            return
        if self.command == "PUT":
            body = self._read_json_object()
            self._validate_allowed_keys(
                body,
                {"item_id", "category", "max_stack", "is_consumable", "attributes"},
            )
            if "item_id" in body and body["item_id"] != item_id:
                raise ValidationError("Field 'item_id' must match the URL path key.")
            if "category" not in body:
                raise ValidationError("Field 'category' is required.")
            if "attributes" in body and body["attributes"] is None:
                raise ValidationError("Field 'attributes' must be a JSON object.")
            definition = ItemDefinition(
                item_id=item_id,
                category=body["category"],
                max_stack=body["max_stack"] if "max_stack" in body else 1,
                is_consumable=body["is_consumable"] if "is_consumable" in body else False,
                attributes=body["attributes"] if "attributes" in body else {},
            )
            stored, created = self.server.inventory_service.upsert_definition_with_status(definition)
            status = HTTPStatus.CREATED if created else HTTPStatus.OK
            self._send_json(status, stored.to_dict())
            return
        self._reject_method(("GET", "PUT"))

    def _handle_inventory_collection(self, player_id: str) -> None:
        if self.command != "GET":
            self._reject_method(("GET",))
            return
        items = self.server.inventory_service.list_inventory(player_id)
        self._send_json(HTTPStatus.OK, {"items": [item.to_dict() for item in items]})

    def _handle_inventory_adjust(self, player_id: str) -> None:
        if self.command != "POST":
            self._reject_method(("POST",))
            return
        body = self._read_json_object()
        self._validate_allowed_keys(body, {"item_id", "delta", "instance_data"})
        if "item_id" not in body:
            raise ValidationError("Field 'item_id' is required.")
        if "delta" not in body:
            raise ValidationError("Field 'delta' is required.")
        if "instance_data" in body and body["instance_data"] is None:
            raise ValidationError("Field 'instance_data' must be a JSON object.")
        item = self.server.inventory_service.adjust_quantity(
            player_id,
            body["item_id"],
            body["delta"],
            instance_data=body["instance_data"] if "instance_data" in body else None,
        )
        self._send_json(HTTPStatus.OK, item.to_dict())

    def _handle_inventory_item(self, player_id: str, item_id: str) -> None:
        if self.command != "PUT":
            self._reject_method(("PUT",))
            return
        body = self._read_json_object()
        self._validate_allowed_keys(body, {"item_id", "quantity", "instance_data"})
        if "item_id" in body and body["item_id"] != item_id:
            raise ValidationError("Field 'item_id' must match the URL path key.")
        if "quantity" not in body:
            raise ValidationError("Field 'quantity' is required.")
        if "instance_data" in body and body["instance_data"] is None:
            raise ValidationError("Field 'instance_data' must be a JSON object.")
        item = self.server.inventory_service.set_quantity(
            player_id,
            item_id,
            body["quantity"],
            instance_data=body["instance_data"] if "instance_data" in body else None,
        )
        self._send_json(HTTPStatus.OK, item.to_dict())

    # ------------------------------------------------------------------
    # Virtual Economy
    # ------------------------------------------------------------------
    def _handle_wallets(self, player_id: str) -> None:
        if self.command != "GET":
            self._reject_method(("GET",))
            return
        wallets = self.server.economy_service.list_wallets(player_id)
        self._send_json(HTTPStatus.OK, {"wallets": [w.to_dict() for w in wallets]})

    def _handle_wallet_transaction(self, player_id: str, currency_code: str) -> None:
        if self.command != "POST":
            self._reject_method(("POST",))
            return
        body = self._read_json_object()
        self._validate_allowed_keys(body, {"delta", "reason", "idempotency_key"})
        if "delta" not in body:
            raise ValidationError("Field 'delta' is required.")
        if "reason" not in body:
            raise ValidationError("Field 'reason' is required.")
        entry, created = self.server.economy_service.apply_transaction_with_status(
            player_id,
            currency_code,
            delta=body["delta"],
            reason=body["reason"],
            idempotency_key=body["idempotency_key"] if "idempotency_key" in body else None,
        )
        status = HTTPStatus.CREATED if created else HTTPStatus.OK
        self._send_json(status, entry.to_dict())

    def _handle_economy_ledger(self, player_id: str) -> None:
        if self.command != "GET":
            self._reject_method(("GET",))
            return
        params = self._query_params({"currency_code", "limit"})
        limit = self._parse_limit(params)
        entries = self.server.economy_service.list_ledger(
            player_id,
            currency_code=params.get("currency_code"),
            limit=limit,
        )
        self._send_json(HTTPStatus.OK, {"entries": [e.to_dict() for e in entries]})

    # ------------------------------------------------------------------
    # Offline Content Packs
    # ------------------------------------------------------------------
    def _handle_content_catalog(self) -> None:
        if self.command != "GET":
            self._reject_method(("GET",))
            return
        self._query_params(set())
        self._send_json(HTTPStatus.OK, {"packs": self.server.content_store.list_packs()})

    def _handle_content_manifest(self, pack_id: str) -> None:
        if self.command != "GET":
            self._reject_method(("GET",))
            return
        self._query_params(set())
        manifest, digest = self.server.content_store.get_manifest(pack_id)
        self._send_json(
            HTTPStatus.OK,
            manifest,
            extra_headers={"ETag": '"' + digest + '"'},
        )

    def _handle_content_asset(self, pack_id: str, version: str, asset_path: str) -> None:
        if self.command != "GET":
            self._reject_method(("GET",))
            return
        self._query_params(set())
        data, asset = self.server.content_store.read_asset(pack_id, version, asset_path)
        etag = '"' + asset.sha256 + '"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(HTTPStatus.NOT_MODIFIED)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
            self.end_headers()
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", asset.content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("ETag", etag)
        self.send_header("X-Content-SHA256", asset.sha256)
        self.send_header("Cache-Control", "public, max-age=31536000, immutable")
        self.end_headers()
        self.wfile.write(data)

    # ------------------------------------------------------------------
    # Game Configuration
    # ------------------------------------------------------------------
    def _handle_config_collection(self) -> None:
        if self.command != "GET":
            self._reject_method(("GET",))
            return
        params = self._query_params({"namespace"})
        entries = self.server.config_service.list_entries(namespace=params.get("namespace"))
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
        segments = [seg for seg in path.split("/") if seg]
        try:
            if segments == ["health"]:
                if self.command != "GET":
                    self._reject_method(("GET",))
                    return
                self._handle_health()
                return

            if len(segments) >= 3 and segments[:2] == ["api", "v1"]:
                resource = segments[2]

                if resource == "profiles":
                    if len(segments) == 3:
                        self._handle_profiles_collection()
                        return
                    player_id = unquote(segments[3])
                    if len(segments) == 4:
                        self._handle_profile_item(player_id)
                        return
                    if len(segments) == 5 and segments[4] == "bootstrap":
                        self._handle_player_bootstrap(player_id)
                        return
                    if len(segments) == 5 and segments[4] == "session-checkpoint":
                        self._handle_session_checkpoint(player_id)
                        return
                    sub = segments[4]
                    if sub == "missions":
                        if len(segments) == 5:
                            self._handle_missions_collection(player_id)
                            return
                        if len(segments) == 6:
                            self._handle_mission_item(player_id, unquote(segments[5]))
                            return
                    elif sub == "progression":
                        if len(segments) == 5:
                            self._handle_progression(player_id)
                            return
                        if len(segments) == 6 and segments[5] == "events":
                            self._handle_progression_events(player_id)
                            return
                    elif sub == "inventory":
                        if len(segments) == 5:
                            self._handle_inventory_collection(player_id)
                            return
                        if len(segments) == 6:
                            if segments[5] == "adjust":
                                self._handle_inventory_adjust(player_id)
                            else:
                                self._handle_inventory_item(player_id, unquote(segments[5]))
                            return
                    elif sub == "wallets":
                        if len(segments) == 5:
                            self._handle_wallets(player_id)
                            return
                        if len(segments) == 7 and segments[6] == "transactions":
                            self._handle_wallet_transaction(player_id, unquote(segments[5]))
                            return
                    elif sub == "economy" and len(segments) == 6 and segments[5] == "ledger":
                        self._handle_economy_ledger(player_id)
                        return

                elif resource == "items":
                    if len(segments) == 3:
                        self._handle_items_collection()
                        return
                    if len(segments) == 4:
                        self._handle_item_definition(unquote(segments[3]))
                        return

                elif resource == "content":
                    if len(segments) == 4 and segments[3] == "catalog":
                        self._handle_content_catalog()
                        return
                    if len(segments) == 6 and segments[3] == "packs" and segments[5] == "manifest":
                        self._handle_content_manifest(unquote(segments[4]))
                        return
                    if (len(segments) >= 9 and segments[3] == "packs"
                            and segments[5] == "versions" and segments[7] == "assets"):
                        asset_path = "/".join(unquote(part) for part in segments[8:])
                        self._handle_content_asset(
                            unquote(segments[4]), unquote(segments[6]), asset_path
                        )
                        return

                elif resource == "config":
                    if len(segments) == 3:
                        self._handle_config_collection()
                        return
                    if len(segments) == 4:
                        self._handle_config_item(unquote(segments[3]))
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
    return BackendHTTPServer(
        (config.host, config.port), database,
        content_store=ContentPackStore(config.content_dir),
    )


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
