# API Specification (`v1` — `M2.1.0`)

Clean, client-agnostic HTTP/JSON contracts between a game client and the local Crime Corp Revival backend.

> **Scope & Independence**
>
> - All endpoints are designed from first principles for offline/local operation.
> - They do **not** mirror or assume undocumented endpoints from `com.shorigames.crimecorp` v0.9.1.
> - `GET /health`, `/api/v1/profiles*`, and `/api/v1/config*` are **implemented in `M2.1.0`**. Progression, Inventory, and Economy endpoints remain planned for `M2.2+` and currently return `404 Not Found`.

---

## 1. Conventions

- **Base URL (default):** `http://127.0.0.1:8000`
- **API Prefix:** `/api/v1` (except unversioned operational `/health`)
- **Content Type:** `application/json; charset=utf-8`
- **Timestamps:** ISO-8601 UTC strings (e.g. `2026-12-23T06:30:00Z`)
- **Identifiers:** String IDs (`player_id`, `event_id`, `transaction_id` as UUIDs; `item_id`, `currency_code`, `config_key` as project-authored keys)
- **Idempotency:** Economy mutations accept an `idempotency_key` string so retried requests return the original result without applying the delta twice.
- **Optimistic Concurrency:** Progression updates accept `expected_version` and return `409 Conflict` on mismatch.

### Standard Error Envelope

All `4xx` / `5xx` responses use a consistent JSON body:

```json
{
  "error": {
    "code": "not_found",
    "message": "Resource not found."
  }
}
```

| HTTP Status | `error.code` | Meaning |
| --- | --- | --- |
| `400` | `invalid_request` | Malformed JSON or failed field validation. |
| `404` | `not_found` | Route or entity does not exist. |
| `405` | `method_not_allowed` | HTTP method not supported for the route. |
| `409` | `conflict` | Optimistic concurrency mismatch or duplicate key conflict. |
| `413` | `payload_too_large` | JSON request body exceeds `65536` bytes. |
| `415` | `unsupported_media_type` | Request `Content-Type` is not `application/json`. |
| `422` | `insufficient_funds` | Wallet balance would drop below `0`. |
| `500` | `internal_error` | Unexpected server error. |
| `503` | `database_unavailable` | Health check failed to query SQLite. |

---

## 2. Implemented Endpoints (`M2.0.0` – `M2.1.0`)

### 2.1 `GET /health`

Checks HTTP liveness and verifies SQLite connectivity with `SELECT 1`.

- **Response `200 OK`:**

```json
{
  "status": "ok",
  "service": "crime-corp-revival-backend",
  "version": "2.1.0",
  "api_version": "v1",
  "schema_version": "2.0.0",
  "database": {
    "status": "ok"
  },
  "uptime_seconds": 1.24,
  "timestamp": "2026-12-23T06:30:00Z"
}
```

- **Response `503 Service Unavailable`:**

```json
{
  "status": "degraded",
  "service": "crime-corp-revival-backend",
  "version": "2.1.0",
  "api_version": "v1",
  "schema_version": null,
  "database": {
    "status": "error",
    "message": "Database connectivity check failed."
  },
  "uptime_seconds": 1.24,
  "timestamp": "2026-12-23T06:30:00Z"
}
```

---

### 2.2 Player Profiles (`M2.1.0`)

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `POST` | `/api/v1/profiles` | Create a local player profile (`201 Created`). | **Implemented** |
| `GET` | `/api/v1/profiles` | List local player profiles (`200 OK`, `{"profiles": [...]}`). | **Implemented** |
| `GET` | `/api/v1/profiles/{player_id}` | Fetch a single profile (`200 OK` / `404`). | **Implemented** |
| `PATCH` | `/api/v1/profiles/{player_id}` | Update `display_name` and/or `metadata` (`200 OK` / `404`). | **Implemented** |
| `DELETE` | `/api/v1/profiles/{player_id}` | Delete a profile and cascade child rows (`204 No Content` / `404`). | **Implemented** |

Validation rules:
- `display_name`: required on `POST`, trimmed non-empty string (`1..64` chars, no control characters).
- `metadata`: optional JSON object (`<= 16384` bytes, no `NaN`/`Infinity`).
- Unknown fields and explicit `null` for `display_name` or `metadata` return `400 invalid_request`.
- Empty `PATCH` body `{}` returns `400 invalid_request`.

**Example `POST /api/v1/profiles` request:**

```json
{
  "display_name": "PlayerOne",
  "metadata": {}
}
```

**Example `201 Created` response:**

```json
{
  "player_id": "2c8d3b9e-4c6f-4d89-9a0b-7a9b2f7c0d11",
  "display_name": "PlayerOne",
  "created_at": "2026-12-23T06:30:00Z",
  "updated_at": "2026-12-23T06:30:00Z",
  "last_seen_at": null,
  "metadata": {}
}
```

---

## 3. Planned Endpoints (`M2.2+`)

---

### 3.2 Progression

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `GET` | `/api/v1/profiles/{player_id}/progression` | Read player level, XP, stage, state, and `version`. | Planned |
| `PUT` | `/api/v1/profiles/{player_id}/progression` | Replace progression state with optimistic concurrency check. | Planned |
| `POST` | `/api/v1/profiles/{player_id}/progression/events` | Append a progression event. | Planned |
| `GET` | `/api/v1/profiles/{player_id}/progression/events` | List progression events (supports `?limit=50`). | Planned |

**Example `PUT /api/v1/profiles/{player_id}/progression` request:**

```json
{
  "expected_version": 1,
  "level": 2,
  "experience": 150,
  "current_stage": "intro-02",
  "state": {}
}
```

Returns `200 OK` with incremented `version` (`2`), or `409 Conflict` if stored version differs from `expected_version`.

---

### 3.3 Inventory

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `GET` | `/api/v1/items` | List project-authored item definitions. | Planned |
| `PUT` | `/api/v1/items/{item_id}` | Register or update a local item definition. | Planned |
| `GET` | `/api/v1/profiles/{player_id}/inventory` | List player inventory entries. | Planned |
| `POST` | `/api/v1/profiles/{player_id}/inventory/adjust` | Atomically add/remove item quantity (`>= 0`). | Planned |

**Example `POST /api/v1/profiles/{player_id}/inventory/adjust` request:**

```json
{
  "item_id": "sample_token",
  "delta": 1,
  "instance_data": {}
}
```

---

### 3.4 Economy

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `GET` | `/api/v1/profiles/{player_id}/wallets` | List currency balances for a player. | Planned |
| `POST` | `/api/v1/profiles/{player_id}/wallets/{currency_code}/transactions` | Atomically apply a non-zero currency delta and record a ledger entry. | Planned |
| `GET` | `/api/v1/profiles/{player_id}/economy/ledger` | List immutable ledger entries (supports `?currency_code=` and `?limit=50`). | Planned |

**Example `POST /api/v1/profiles/{player_id}/wallets/credits/transactions` request:**

```json
{
  "delta": 100,
  "reason": "reward_grant",
  "idempotency_key": "req-0001"
}
```

**Example `201 Created` response:**

```json
{
  "transaction_id": "5f9a6d10-1b2e-4f08-9e1c-0d6c2c3c88ab",
  "player_id": "2c8d3b9e-4c6f-4d89-9a0b-7a9b2f7c0d11",
  "currency_code": "credits",
  "delta": 100,
  "balance_after": 100,
  "reason": "reward_grant",
  "idempotency_key": "req-0001",
  "created_at": "2026-12-23T06:30:00Z"
}
```

---

### 3.5 Game Configuration *(Implemented in `M2.1.0`)*

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `GET` | `/api/v1/config` | List config entries (`200 OK`, `{"entries": [...]}`; optional `?namespace=`). | **Implemented** |
| `GET` | `/api/v1/config/{config_key}` | Read a single versioned config entry (`200 OK` / `404`). | **Implemented** |
| `PUT` | `/api/v1/config/{config_key}` | Create (`201`, `version: 1`) or update (`200`, `version + 1`) a config entry. | **Implemented** |

Validation rules:
- `config_key`: `1..128` chars matching `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$` (if repeated in body, must match URL path).
- `namespace`: required on `PUT`, `1..64` chars matching `^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$`.
- `value`: required on `PUT`, any strict JSON value (`<= 65536` bytes; `null`/`false`/`0` allowed; `NaN`/`Infinity` rejected).
- `description`: optional string (`<= 500` chars, no control characters) or `null`.
- Unknown fields and unknown/duplicate query parameters return `400 invalid_request`.

**Example `GET /api/v1/config/core.max_profiles` response:**

```json
{
  "config_key": "core.max_profiles",
  "namespace": "core",
  "value": 5,
  "version": 1,
  "description": "Maximum local player profiles stored on device.",
  "updated_at": "2026-12-23T06:30:00Z"
}
```
