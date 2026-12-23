"""Small standard-library HTTP client for the local Crime Corp Revival API."""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


class APIError(Exception):
    """An HTTP/API error returned by the local backend."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class ConnectionError(Exception):
    """The local backend could not be reached."""


class CrimeCorpClient:
    """Synchronous JSON client. Uses only Python's standard library."""

    def __init__(self, base_url: str = "http://127.0.0.1:8000", timeout: float = 5.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    @staticmethod
    def _key(value: str) -> str:
        return quote(value, safe="")

    def _request(
        self, method: str, path: str, payload: dict[str, Any] | None = None,
        query: dict[str, str | int] | None = None,
    ) -> Any:
        url = self.base_url + path
        if query:
            url += "?" + urlencode(query)
        data = None if payload is None else json.dumps(payload, allow_nan=False).encode("utf-8")
        headers = {"Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(url, data=data, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8")) if raw else None
        except HTTPError as exc:
            try:
                raw = exc.read()
                body = json.loads(raw.decode("utf-8")) if raw else {}
            finally:
                exc.close()
            error = body.get("error", {}) if isinstance(body, dict) else {}
            raise APIError(exc.code, str(error.get("code", "http_error")),
                           str(error.get("message", "Backend request failed."))) from None
        except (URLError, TimeoutError, OSError) as exc:
            raise ConnectionError(f"Could not reach local backend at {self.base_url}: {exc}") from exc

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    def create_profile(self, display_name: str, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"display_name": display_name}
        if metadata is not None:
            body["metadata"] = metadata
        return self._request("POST", "/api/v1/profiles", body)

    def list_profiles(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/profiles")

    def get_profile(self, player_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/profiles/{self._key(player_id)}")

    def update_profile(self, player_id: str, **changes: Any) -> dict[str, Any]:
        return self._request("PATCH", f"/api/v1/profiles/{self._key(player_id)}", changes)

    def delete_profile(self, player_id: str) -> None:
        self._request("DELETE", f"/api/v1/profiles/{self._key(player_id)}")

    def get_config(self, config_key: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/config/{self._key(config_key)}")

    def list_config(self, namespace: str | None = None) -> dict[str, Any]:
        query = {"namespace": namespace} if namespace is not None else None
        return self._request("GET", "/api/v1/config", query=query)

    def put_config(self, config_key: str, namespace: str, value: Any,
                   description: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"namespace": namespace, "value": value}
        if description is not None:
            body["description"] = description
        return self._request("PUT", f"/api/v1/config/{self._key(config_key)}", body)

    def get_progression(self, player_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/profiles/{self._key(player_id)}/progression")

    def update_progression(self, player_id: str, *, expected_version: int, level: int,
                           experience: int, current_stage: str | None = None,
                           state: dict[str, Any] | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"expected_version": expected_version, "level": level,
                                "experience": experience}
        if current_stage is not None:
            body["current_stage"] = current_stage
        if state is not None:
            body["state"] = state
        return self._request("PUT", f"/api/v1/profiles/{self._key(player_id)}/progression", body)

    def record_progression_event(self, player_id: str, event_type: str,
                                 reference_id: str | None = None,
                                 payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"event_type": event_type}
        if reference_id is not None:
            body["reference_id"] = reference_id
        if payload is not None:
            body["payload"] = payload
        return self._request("POST", f"/api/v1/profiles/{self._key(player_id)}/progression/events", body)

    def list_progression_events(self, player_id: str, limit: int = 50) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/profiles/{self._key(player_id)}/progression/events",
                             query={"limit": limit})

    def list_items(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/items")

    def get_item(self, item_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/items/{self._key(item_id)}")

    def put_item(self, item_id: str, category: str, *, max_stack: int = 1,
                 is_consumable: bool = False,
                 attributes: dict[str, Any] | None = None) -> dict[str, Any]:
        body = {"category": category, "max_stack": max_stack,
                "is_consumable": is_consumable, "attributes": attributes or {}}
        return self._request("PUT", f"/api/v1/items/{self._key(item_id)}", body)

    def list_inventory(self, player_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/profiles/{self._key(player_id)}/inventory")

    def adjust_inventory(self, player_id: str, item_id: str, delta: int,
                         instance_data: dict[str, Any] | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"item_id": item_id, "delta": delta}
        if instance_data is not None:
            body["instance_data"] = instance_data
        return self._request("POST", f"/api/v1/profiles/{self._key(player_id)}/inventory/adjust", body)

    def set_inventory_quantity(self, player_id: str, item_id: str, quantity: int,
                               instance_data: dict[str, Any] | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"quantity": quantity}
        if instance_data is not None:
            body["instance_data"] = instance_data
        return self._request("PUT", f"/api/v1/profiles/{self._key(player_id)}/inventory/{self._key(item_id)}", body)

    def list_wallets(self, player_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/profiles/{self._key(player_id)}/wallets")

    def transact(self, player_id: str, currency_code: str, delta: int, reason: str,
                 idempotency_key: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"delta": delta, "reason": reason}
        if idempotency_key is not None:
            body["idempotency_key"] = idempotency_key
        return self._request("POST",
            f"/api/v1/profiles/{self._key(player_id)}/wallets/{self._key(currency_code)}/transactions",
            body)

    def list_ledger(self, player_id: str, currency_code: str | None = None,
                    limit: int = 50) -> dict[str, Any]:
        query: dict[str, str | int] = {"limit": limit}
        if currency_code is not None:
            query["currency_code"] = currency_code
        return self._request("GET", f"/api/v1/profiles/{self._key(player_id)}/economy/ledger",
                             query=query)
