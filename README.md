# Crime Corp Revival

Preservation research and an **offline-capable, independent local game service architecture** targeting compatibility with the goals of Crime Corp Revival (reference game: *Crime Corp* v0.9.1, Unity 2020.3.20f1, IL2CPP, ARM64).

> **Current Milestone:** `M2.9.0` — Typed Unity response DTOs and safe parsing helpers for API success and error responses. Core backend services from `M2.2.0` remain available covering **Player Profiles**, **Game Configuration**, **Progression**, **Inventory**, and **Virtual Economy** (SQLite `BEGIN IMMEDIATE` transactions, optimistic concurrency, idempotent ledger, consistent JSON error responses, and automated tests).

---

## Preservation & Independence Rules

- Do **not** commit original APKs, XAPKs, OBBs, native libraries, or extracted game assets.
- Do **not** modify or patch the original APK (`com.shorigames.crimecorp` v0.9.1).
- Do **not** assume or emulate undocumented original-server endpoints.
- Do **not** invent original Crime Corp gameplay values or item definitions; all services operate purely on client-supplied or project-authored records.

---

## Repository Documentation

### Backend Service (`M2.0.0` – `M2.2.0`)

- [Architecture & Diagrams](docs/architecture.md) — Mermaid system/ER diagrams, module boundaries, and Python/SQLite stack rationale.
- [API Specification (`v1`)](docs/api-specification.md) — Client-agnostic HTTP/JSON contracts for `/health` and all five `/api/v1/` domains.
- [SQLite Schema](backend/schema.sql) — Normalized schema covering `profiles`, `progression`, `inventory`, `economy`, `game_config`, and `schema_migrations`.

### Phase 1 Research & Planning Docs

- [Project Overview](docs/project-overview.md)
- [Technical Inventory](docs/technical-inventory.md)
- [Development Roadmap](docs/development-roadmap.md)
- [Research Findings](research/findings.md)
- [Gameplay Reference](research/gameplay-reference.md) — public-source feature groups and verification requirements; not an implementation spec.\n- [Offline Revival Blueprint](docs/offline-revival-blueprint.md) — adapts the reported Power Rangers: Legacy Wars community revival architecture to Crime Corp, with explicit integration limits and offline acceptance tests.
- [Unity Analysis](docs/unity-analysis) *(existing M1 doc; missing `.md` extension)*
- [Offline Feasibility](docs/offline-feasibility.md.) *(existing M1 doc; trailing dot in filename)*

---

## Project Layout

```text
backend/
├── __init__.py             # Service, API, and schema version constants
├── config.py               # CCR_* environment variable configuration
├── db.py                   # SQLite adapter and migration bootstrapper
├── migrations.py           # Ordered, checksummed schema migrations
├── errors.py               # Shared domain errors mapped to HTTP status codes
├── schema.sql              # Normalized SQLite schema (unchanged baseline 2.0.0)
├── server.py               # ThreadingHTTPServer (/health + all /api/v1/ domains)
├── modules/                # Domain models, contracts & SQLite implementations
│   ├── profiles.py         # SQLiteProfileService
│   ├── game_config.py      # SQLiteGameConfigService
│   ├── progression.py      # SQLiteProgressionService
│   ├── inventory.py        # SQLiteInventoryService
│   └── economy.py          # SQLiteEconomyService
└── tests/
    ├── test_health.py      # Schema, constraints, config & /health tests
    ├── test_profiles.py    # Profile CRUD, cascade delete & validation tests
    ├── test_game_config.py # Config CRUD, versioning & namespace tests
    ├── test_progression.py # Progression, events & concurrency conflict tests
    ├── test_inventory.py   # Item definitions, adjust/set & stack limit tests
    └── test_economy.py     # Wallet, ledger, idempotency, rollback & concurrency tests
```

---

## Setup

**Requirements:** Python **3.12+** (includes SQLite 3.x with JSON support). **No third-party packages or `pip install` needed.**

```bash
python3 --version
python3 -c "import sqlite3; print(sqlite3.sqlite_version)"
```

---

## Running the Backend Server

```bash
python3 -m backend.server
```

Default URL: `http://127.0.0.1:8000`

### Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `CCR_HOST` | `127.0.0.1` | Bind address (loopback by default). |
| `CCR_PORT` | `8000` | Listening TCP port (`0` selects an ephemeral port). |
| `CCR_DB_PATH` | `backend/data/crime_corp_local.db` | SQLite file path, or `:memory:` for ephemeral runs. |

---

## Testing Instructions

### 1. Run Automated Unit & HTTP Integration Tests

```bash
python3 -m unittest discover -s backend/tests -v
```

Covers:
- Schema idempotency, foreign keys, `CHECK` constraints, `json_valid`, and cascade deletes.
- `GET /health` (`200 OK` / `503 degraded`), `404` for unknown routes, and `405` with `Allow` headers.
- **Profiles:** CRUD lifecycle, validation, cascade deletion across all 5 child tables.
- **Game Config:** versioned upsert, `?namespace=` filtering, strict JSON validation (`NaN`/`Infinity` rejected).
- **Progression:** initialization (`expected_version: 0`), updates, concurrent `409` optimistic locking contention, event logging, invalid level/XP rejection.
- **Inventory:** item definitions, add/remove/set quantities, stack limits, invalid item references (`404`), negative quantity prevention (`409 insufficient_quantity`).
- **Economy:** credits, debits, immutable ledger, `422 insufficient_funds`, idempotent replay (`200`) vs mismatched key (`409`), forced ledger failure **rollback test**, and 5-thread concurrent debit test.

### 2. Manual Smoke Test (`curl`)

```bash
# Health check
curl -i http://127.0.0.1:8000/health

# Create profile
curl -s -X POST http://127.0.0.1:8000/api/v1/profiles \
  -H 'Content-Type: application/json' \
  -d '{"display_name":"PlayerOne"}'

# Replace <ID> with player_id from the response above
# Initialize progression
curl -i -X PUT http://127.0.0.1:8000/api/v1/profiles/<ID>/progression \
  -H 'Content-Type: application/json' \
  -d '{"expected_version":0,"level":1,"experience":0,"current_stage":"start"}'

# Register an item definition and add 2 units to inventory
curl -i -X PUT http://127.0.0.1:8000/api/v1/items/sample_token \
  -H 'Content-Type: application/json' \
  -d '{"category":"sample","max_stack":10}'
curl -i -X POST http://127.0.0.1:8000/api/v1/profiles/<ID>/inventory/adjust \
  -H 'Content-Type: application/json' \
  -d '{"item_id":"sample_token","delta":2}'

# Credit wallet idempotently and inspect ledger
curl -i -X POST http://127.0.0.1:8000/api/v1/profiles/<ID>/wallets/credits/transactions \
  -H 'Content-Type: application/json' \
  -d '{"delta":100,"reason":"test_grant","idempotency_key":"demo-1"}'
curl -i 'http://127.0.0.1:8000/api/v1/profiles/<ID>/economy/ledger?currency_code=credits'
```

---

## Python Client Library (M2.3.0)

- [Python Client Guide](docs/python-client.md) — local HTTP client setup, methods, and error handling.
- `backend/client.py` — synchronous client for profiles, config, progression, inventory, and economy.
- `backend/tests/test_client.py` — end-to-end HTTP lifecycle and SQLite persistence-after-restart tests.

Run the full suite with `python3 -m unittest discover -s backend/tests -v`.

## Database Maintenance (M2.4.0)

- [Database Maintenance Guide](docs/database-maintenance.md) — integrity checks, consistent backups, and validated restore.
- `backend/maintenance.py` — standard-library SQLite maintenance helpers.
- `backend/tests/test_maintenance.py` — backup, restore, corruption rejection, and data-preservation tests.

Run the full suite with `python3 -m unittest discover -s backend/tests -v`.

## Schema Migrations (M2.5.0)

- [Schema Migration Guide](docs/schema-migrations.md) — startup upgrades, checksum validation, and how to add future migrations.
- `backend/migrations.py` — ordered migration registry with SHA-256 checksums.
- `backend/tests/test_migrations.py` — fresh install, legacy upgrade, idempotency, future-version rejection, and checksum tests.

The original `2.0.0` schema remains the baseline. New databases are created from it once, then upgraded through transactional migrations. Existing databases are upgraded without rerunning the baseline schema.

Run the full suite with `python3 -m unittest discover -s backend/tests -v`.

## Unity C# Client (M2.6.0)

- [Unity Client Guide](docs/unity-client.md) — import, coroutine usage, local-only networking, and manual Unity validation.
- `unity/CrimeCorp.Client/Runtime/CrimeCorpApiClient.cs` — loopback-only UnityWebRequest transport and API calls.
- `unity/CrimeCorp.Client/Runtime/ApiModels.cs` — serializable request/response DTOs.

This is an independent client integration, not a modification of the original APK. GitHub Actions validates the Python backend only; a Unity Editor compile and Android runtime smoke test remain manual validation steps.

## Unity Client Tests (M2.7.0)

- [Unity Client Testing Guide](docs/unity-client-testing.md) — EditMode test setup and Android loopback validation.
- `unity/CrimeCorp.Client/CrimeCorp.Client.asmdef` — runtime assembly definition.
- `unity/CrimeCorp.Client/Tests/Editor/` — Editor-only NUnit tests for URL validation, request serialization, and result handling.

The Unity tests require the Unity Test Framework in the Editor. GitHub Actions currently validates the Python backend only; it does not claim to run Unity Editor or Android tests.

## Complete Unity API Coverage (M2.8.0)

- [Unity API Coverage Guide](docs/unity-api-coverage.md) — newly supported endpoints, raw JSON payload requirements, and pagination bounds.
- The Unity client now exposes profile CRUD, progression events, item definitions, inventory writes, game configuration, and economy ledger operations in addition to the original methods.
- Flexible JSON fields are accepted as caller-supplied JSON object strings because Unity `JsonUtility` does not serialize arbitrary JSON values.

## Typed Unity API Responses (M2.9.0)

- [Typed Response Guide](docs/unity-typed-responses.md) — parse success DTOs and standard error envelopes.
- `ApiResult.TryParse<T>` and `TryParseError` provide safe parsing while preserving raw response bodies.
- Response DTOs cover profiles, progression, inventory, item definitions, wallets, ledger entries, configuration metadata, health, and errors.

Unity `JsonUtility` does not support arbitrary JSON values or dictionaries. Flexible fields remain accessible through the raw response body and require a dedicated parser when needed.

## Android Local Runtime (M3.0.0)

- [Termux Runtime Guide](android/termux/README.md) — run, stop, inspect, and restart the local backend on an Android phone.
- `android/termux/crime-corp-server.sh` — loopback-only launcher with a private SQLite data directory and local health check.

This runs the independent backend on the phone. It does not connect or redirect the original Crime Corp APK. A supported client integration remains necessary.

## Next Steps

1. Validate the Termux runtime on the target Android phone.
2. Establish a supported integration route for an independent or authorized client.
3. Verify Crime Corp v0.9.1 behavior and data requirements before adding game-specific services.
