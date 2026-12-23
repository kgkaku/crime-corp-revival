# API Specification (`v1` — `M2.2.0`)

Clean, client-agnostic HTTP/JSON contracts between a game client and the local Crime Corp Revival backend.

> **Scope & Independence**
>
> - All endpoints are designed from first principles for offline/local operation.
> - They do **not** mirror or assume undocumented endpoints from `com.shorigames.crimecorp` v0.9.1.
> - All five core domains (`profiles`, `game_config`, `progression`, `inventory`, and `economy`) plus `GET /health` are **implemented in `M2.2.0`**.

---

## 1. Conventions

- **Base URL (default):** `http://127.0.0.1:8000`
- **API Prefix:** `/api/v1` (except unversioned operational `/health`)
- **Content Type:** `application/json; charset=utf-8`
- **Timestamps:** ISO-8601 UTC strings (e.g. `2026-12-23T06:30:00Z`)
- **Identifiers:** String IDs (`player_id`, `event_id`, `transaction_id` as UUIDs; `item_id`, `currency_code`, `config_key` as project-authored keys)
- **Idempotency:** Economy mutations accept an `idempotency_key` string; matching retries return `200 OK` with the original ledger entry without applying the delta twice, while reusing the key with different parameters returns `409 conflict`.
- **Optimistic Concurrency:** Progression updates accept `expected_version` (`0` to initialize, `>= 1` to update) and return `409 conflict` on mismatch.
- **Transactions:** Multi-step writes run inside SQLite `BEGIN IMMEDIATE` transactions with `PRAGMA foreign_keys = ON` and `PRAGMA busy_timeout = 5000`.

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
| `400` | `invalid_request` | Malformed JSON, unknown fields/params, or failed field validation. |
| `404` | `not_found` | Route, profile, item definition, config key, or progression row does not exist. |
| `405` | `method_not_allowed` | HTTP method not supported for the route (includes `Allow` header). |
| `409` | `conflict` | Optimistic concurrency mismatch, duplicate/mismatched idempotency key, or constraint conflict. |
| `409` | `insufficient_quantity` | Inventory adjustment would reduce quantity below `0`. |
| `409` | `stack_limit_exceeded` | Inventory quantity would exceed the item's `max_stack`. |
| `413` | `payload_too_large` | JSON request body exceeds `65536` bytes. |
| `415` | `unsupported_media_type` | Request `Content-Type` is not `application/json`. |
| `422` | `insufficient_funds` | Wallet balance would drop below `0`. |
| `500` | `internal_error` | Unexpected server or database error. |
| `503` | `database_unavailable` | Health check failed to query SQLite. |

---

## 2. Operational Endpoint

### `GET /health`

Checks HTTP liveness and verifies SQLite connectivity with `SELECT 1`.

- **Response `200 OK`:**

```json
{
  "status": "ok",
  "service": "crime-corp-revival-backend",
  "version": "2.2.0",
  "api_version": "v1",
  "schema_version": "2.0.0",
  "database": {
    "status": "ok"
  },
  "uptime_seconds": 1.24,
  "timestamp": "2026-12-23T06:30:00Z"
}
```

Returns `503 Service Unavailable` with `"status": "degraded"` if SQLite cannot be queried.

---

## 3. Player Profiles (`M2.1.0`)

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `POST` | `/api/v1/profiles` | Create a local player profile (`201 Created`). | **Implemented** |
| `GET` | `/api/v1/profiles` | List local player profiles (`200 OK`, `{"profiles": [...]}`). | **Implemented** |
| `GET` | `/api/v1/profiles/{player_id}` | Fetch a single profile (`200 OK` / `404`). | **Implemented** |
| `PATCH` | `/api/v1/profiles/{player_id}` | Update `display_name` and/or `metadata` (`200 OK` / `404`). | **Implemented** |
| `DELETE` | `/api/v1/profiles/{player_id}` | Delete a profile and cascade child rows (`204 No Content` / `404`). | **Implemented** |

Validation rules:
- `display_name`: required on `POST`, trimmed non-empty string (`1..64` chars, no control chars).
- `metadata`: optional JSON object (`<= 16384` bytes, no `NaN`/`Infinity`).
- Empty `PATCH` body `{}`, unknown fields, and explicit `null` values return `400 invalid_request`.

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

## 4. Progression (`M2.2.0`)

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `GET` | `/api/v1/profiles/{player_id}/progression` | Read player progression (`200 OK` / `404`). | **Implemented** |
| `PUT` | `/api/v1/profiles/{player_id}/progression` | Create (`201`, `expected_version: 0`) or update (`200`, `expected_version >= 1`). | **Implemented** |
| `POST` | `/api/v1/profiles/{player_id}/progression/events` | Append a progression event (`201 Created`). | **Implemented** |
| `GET` | `/api/v1/profiles/{player_id}/progression/events` | List events (`200 OK`, `{"events": [...]}`; optional `?limit=1..200`). | **Implemented** |

Validation rules:
- `level`: strict integer `1..1000000000`.
- `experience`: strict integer `0..1000000000000`.
- `expected_version`: strict integer `>= 0` (`0` initializes missing record; mismatch returns `409 conflict`).
- `current_stage` / `reference_id`: optional non-empty string (`<= 128` chars, no control chars) or `null`.
- `event_type`: `1..64` chars matching `^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$`.
- `state` / `payload`: optional strict JSON object (`<= 16384` bytes).

**Example `PUT /api/v1/profiles/{player_id}/progression` request:**

```json
{
  "expected_version": 1,
  "level": 2,
  "experience": 150,
  "current_stage": "stage-02",
  "state": {}
}
```

---

## 5. Inventory & Item Definitions (`M2.2.0`)

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `GET` | `/api/v1/items` | List project-authored item definitions (`200 OK`, `{"items": [...]}`). | **Implemented** |
| `GET` | `/api/v1/items/{item_id}` | Fetch a single item definition (`200 OK` / `404`). | **Implemented** |
| `PUT` | `/api/v1/items/{item_id}` | Register (`201`) or update (`200`) an item definition. | **Implemented** |
| `GET` | `/api/v1/profiles/{player_id}/inventory` | List player inventory (`200 OK`, `{"items": [...]}`). | **Implemented** |
| `POST` | `/api/v1/profiles/{player_id}/inventory/adjust` | Atomically add/remove quantity (`200 OK`; non-zero `delta`). | **Implemented** |
| `PUT` | `/api/v1/profiles/{player_id}/inventory/{item_id}` | Explicitly set quantity (`200 OK`; `>= 0`). | **Implemented** |

Notes & validation:
- `item_id` must reference an existing row in `item_definitions` (`404 not_found` otherwise).
- Negative resulting quantities return `409 insufficient_quantity`; exceeding `max_stack` returns `409 stack_limit_exceeded`.
- Setting or adjusting quantity to `0` deletes the row from `player_inventory` while returning `"quantity": 0`.
- Lowering `max_stack` below any player's owned quantity returns `409 conflict`.

**Example `POST /api/v1/profiles/{player_id}/inventory/adjust` request:**

```json
{
  "item_id": "sample_token",
  "delta": 1,
  "instance_data": {}
}
```

---

## 6. Virtual Economy (`M2.2.0`)

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `GET` | `/api/v1/profiles/{player_id}/wallets` | List currency balances (`200 OK`, `{"wallets": [...]}`). | **Implemented** |
| `POST` | `/api/v1/profiles/{player_id}/wallets/{currency_code}/transactions` | Credit (`delta > 0`) or debit (`delta < 0`) atomically with ledger entry (`201` / `200` replay). | **Implemented** |
| `GET` | `/api/v1/profiles/{player_id}/economy/ledger` | List immutable ledger entries (`200 OK`, `{"entries": [...]}`; optional `?currency_code=` and `?limit=1..200`). | **Implemented** |

Notes & validation:
- `currency_code`: `1..32` chars matching `^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$`.
- `delta`: strict non-zero integer within `[-1000000000000, 1000000000000]`.
- `reason`: required non-empty string (`1..128` chars, no control chars).
- `idempotency_key`: optional non-empty string (`1..128` chars, no control chars). Identical replay returns `200 OK` with the original `transaction_id`; mismatched replay returns `409 conflict`.
- Debits exceeding current balance return `422 insufficient_funds` without modifying wallet or ledger.

**Example `POST /api/v1/profiles/{player_id}/wallets/credits/transactions` response (`201 Created`):**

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

## 7. Game Configuration (`M2.1.0`)

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `GET` | `/api/v1/config` | List config entries (`200 OK`, `{"entries": [...]}`; optional `?namespace=`). | **Implemented** |
| `GET` | `/api/v1/config/{config_key}` | Read a single versioned config entry (`200 OK` / `404`). | **Implemented** |
| `PUT` | `/api/v1/config/{config_key}` | Create (`201`, `version: 1`) or update (`200`, `version + 1`) a config entry. | **Implemented** |

Validation rules:
- `config_key`: `1..128` chars matching `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$` (if repeated in body, must match URL path).
- `namespace`: required on `PUT`, `1..64` chars matching `^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$`.
- `value`: required on `PUT`, any strict JSON value (`<= 65536` bytes; `null`/`false`/`0` allowed; `NaN`/`Infinity` rejected).
- `description`: optional string (`<= 500` chars, no control chars) or `null`.
