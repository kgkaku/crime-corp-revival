# Crime Corp Revival

Preservation research and an **offline-capable, independent local game service architecture** targeting compatibility with the goals of Crime Corp Revival (reference game: *Crime Corp* v0.9.1, Unity 2020.3.20f1, IL2CPP, ARM64).

> **Current Milestone:** `M2.1.0` — Functional Player Profile and Game Configuration APIs (with SQLite persistence, input validation, consistent JSON error responses, and automated unit + HTTP integration tests).

---

## Preservation & Independence Rules

- Do **not** commit original APKs, XAPKs, OBBs, native libraries, or extracted game assets.
- Do **not** modify or patch the original APK (`com.shorigames.crimecorp` v0.9.1).
- Do **not** assume or emulate undocumented original-server endpoints.
- All backend services, schemas, and contracts in this repository are independently authored and client-agnostic.

---

## Repository Documentation

### Backend Service (`M2.0.0` – `M2.1.0`)

- [Architecture & Diagrams](docs/architecture.md) — Mermaid system/ER diagrams, module boundaries, and Python/SQLite stack rationale.
- [API Specification (`v1`)](docs/api-specification.md) — Client-agnostic HTTP/JSON contracts (`GET /health`, `/api/v1/profiles*`, and `/api/v1/config*` implemented; remaining modules planned).
- [SQLite Schema](backend/schema.sql) — Normalized schema covering `profiles`, `progression`, `inventory`, `economy`, `game_config`, and `schema_migrations`.

### Phase 1 Research & Planning Docs

- [Project Overview](docs/project-overview.md)
- [Technical Inventory](docs/technical-inventory.md)
- [Development Roadmap](docs/development-roadmap.md)
- [Research Findings](research/findings.md)
- [Unity Analysis](docs/unity-analysis) *(existing M1 doc; missing `.md` extension)*
- [Offline Feasibility](docs/offline-feasibility.md.) *(existing M1 doc; trailing dot in filename)*

---

## Project Layout

```text
backend/
├── __init__.py             # Service, API, and schema version constants
├── config.py               # CCR_* environment variable configuration
├── db.py                   # SQLite adapter (foreign keys, WAL, schema bootstrap)
├── errors.py               # Shared domain errors mapped to HTTP status codes
├── schema.sql              # Normalized SQLite schema
├── server.py               # ThreadingHTTPServer (/health, /api/v1/profiles, /api/v1/config)
├── modules/                # Domain models, contracts & SQLite services
│   ├── profiles.py         # SQLiteProfileService (implemented)
│   ├── game_config.py      # SQLiteGameConfigService (implemented)
│   ├── progression.py      # Contract (planned)
│   ├── inventory.py        # Contract (planned)
│   └── economy.py          # Contract (planned)
└── tests/
    ├── test_health.py      # Schema, constraints, config & /health tests
    ├── test_profiles.py    # Profile service unit + HTTP integration tests
    └── test_game_config.py # Config service unit + HTTP integration tests
```

---

## Setup

**Requirements:** Python **3.12+** (includes SQLite 3.x with JSON support). **No third-party packages or `pip install` needed.**

Verify your runtime:

```bash
python3 --version
python3 -c "import sqlite3; print(sqlite3.sqlite_version)"
```

---

## Running the Backend Server

Start the local server (creates and initializes the SQLite database automatically):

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

Example running with an in-memory database on port `8080`:

```bash
CCR_PORT=8080 CCR_DB_PATH=:memory: python3 -m backend.server
```

---

## Testing Instructions

### 1. Run Automated Unit & HTTP Integration Tests

```bash
python3 -m unittest discover -s backend/tests -v
```

Currently runs **17 tests** verifying:
- Idempotent SQLite schema initialization (all 9 tables created), foreign keys, non-negative balance checks, zero-delta ledger rejection, unique idempotency keys, JSON validity checks, and cascade deletes.
- `CCR_*` environment configuration parsing and validation.
- `GET /health` (`200 OK` / `503 degraded`), `404` for unimplemented routes, and `405` with `Allow` headers.
- Player Profile CRUD (`POST`, `GET`, `PATCH`, `DELETE /api/v1/profiles*`), input validation, error envelopes (`400`/`404`/`405`/`415`), and foreign-key cascade deletion of dependent records.
- Game Configuration CRUD (`GET`, `PUT /api/v1/config*`), `?namespace=` filtering, atomic version increments, strict JSON validation (rejecting `NaN`/`Infinity`, oversized values, key mismatch, invalid namespaces), and error envelopes.

### 2. Manual Smoke Test (`curl`)

With the server running on `http://127.0.0.1:8000`:

```bash
# Health check (200 OK)
curl -i http://127.0.0.1:8000/health

# Create a player profile (201 Created)
curl -i -X POST http://127.0.0.1:8000/api/v1/profiles \
  -H 'Content-Type: application/json' \
  -d '{"display_name":"PlayerOne","metadata":{}}'

# List player profiles (200 OK)
curl -i http://127.0.0.1:8000/api/v1/profiles

# Create or update a config entry (201 Created on v1, 200 OK on v2+)
curl -i -X PUT http://127.0.0.1:8000/api/v1/config/core.sample_flag \
  -H 'Content-Type: application/json' \
  -d '{"namespace":"core","value":true,"description":"Sample local flag."}'

# List config entries filtered by namespace (200 OK)
curl -i 'http://127.0.0.1:8000/api/v1/config?namespace=core'

# Unimplemented M2.2+ route (404 Not Found)
curl -i http://127.0.0.1:8000/api/v1/items
```

---

## Next Steps (`M2.2+`)

1. Implement SQLite services and `/api/v1/*` routes for `progression`, `inventory`, and `economy` (atomic ledger & optimistic concurrency).
2. Add a versioned schema migration runner beyond baseline `2.0.0`.
3. Clean up the two M1 doc filename typos (`docs/unity-analysis` and `docs/offline-feasibility.md.`).