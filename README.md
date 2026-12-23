# Crime Corp Revival

Preservation research and an **offline-capable, independent local game service architecture** targeting compatibility with the goals of Crime Corp Revival (reference game: *Crime Corp* v0.9.1, Unity 2020.3.20f1, IL2CPP, ARM64).

> **Current Milestone:** `M2.0.0` — Local backend foundation (architecture, SQLite schema, API v1 specification, domain module contracts, runnable `/health` prototype, and automated tests).

---

## Preservation & Independence Rules

- Do **not** commit original APKs, XAPKs, OBBs, native libraries, or extracted game assets.
- Do **not** modify or patch the original APK (`com.shorigames.crimecorp` v0.9.1).
- Do **not** assume or emulate undocumented original-server endpoints.
- All backend services, schemas, and contracts in this repository are independently authored and client-agnostic.

---

## Repository Documentation

### Backend Foundation (`M2.0.0`)

- [Architecture & Diagrams](docs/architecture.md) — Mermaid system/ER diagrams, module boundaries, and Python/SQLite stack rationale.
- [API Specification (`v1` Draft)](docs/api-specification.md) — Client-agnostic HTTP/JSON contracts (`GET /health` implemented; `/api/v1/*` planned).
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
├── __init__.py          # Service, API, and schema version constants
├── config.py            # CCR_* environment variable configuration
├── db.py                # SQLite adapter (foreign keys, WAL, schema bootstrap)
├── schema.sql           # Normalized SQLite schema
├── server.py            # Minimal ThreadingHTTPServer exposing GET /health
├── modules/             # Domain models & Protocol contracts
│   ├── profiles.py
│   ├── progression.py
│   ├── inventory.py
│   ├── economy.py
│   └── game_config.py
└── tests/
    └── test_health.py   # Schema, constraint, config, and HTTP endpoint tests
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

## Running the Backend Prototype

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

### 1. Run Automated Unit Tests

```bash
python3 -m unittest discover -s backend/tests -v
```

This verifies:
- Idempotent SQLite schema initialization (all 9 tables created).
- Foreign keys, non-negative balance checks, zero-delta ledger rejection, unique idempotency keys, JSON validity checks, and cascade deletes.
- `CCR_*` environment configuration parsing and validation.
- `GET /health` (`200 OK`), trailing slash handling (`200 OK`), unimplemented route (`404 Not Found`), unsupported method (`405 Method Not Allowed` with `Allow: GET`), and simulated database failure (`503 Service Unavailable`).

### 2. Manual Smoke Test (`curl`)

With the server running on `http://127.0.0.1:8000`:

```bash
# Health check (expected: 200 OK)
curl -i http://127.0.0.1:8000/health

# Planned endpoint not yet implemented in M2.0.0 (expected: 404 Not Found)
curl -i http://127.0.0.1:8000/api/v1/profiles

# Unsupported method on /health (expected: 405 Method Not Allowed, Allow: GET)
curl -i -X POST http://127.0.0.1:8000/health
```

Expected `/health` response:

```json
{
  "status": "ok",
  "service": "crime-corp-revival-backend",
  "version": "2.0.0",
  "api_version": "v1",
  "schema_version": "2.0.0",
  "database": {
    "status": "ok"
  },
  "uptime_seconds": 0.52,
  "timestamp": "2026-12-23T06:38:07Z"
}
```

---

## Next Steps (`M2.1+`)

1. Implement SQLite repository/service classes for `profiles`, `progression`, `inventory`, `economy`, and `game_config`.
2. Wire `/api/v1/*` routes in `backend/server.py` per [API Specification](docs/api-specification.md) with request validation and integration tests.
3. Add a versioned schema migration runner beyond baseline `2.0.0`.
4. Fix the two M1 doc filename typos (`docs/unity-analysis` and `docs/offline-feasibility.md.`).