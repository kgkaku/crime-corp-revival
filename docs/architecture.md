# Local Backend Architecture (`M2.0.0`)

This document defines the foundation for an **offline-capable, independent local game service architecture** for Crime Corp Revival.

> **Independence & Preservation Boundary**
>
> - This architecture does **not** patch `com.shorigames.crimecorp` v0.9.1 (Unity 2020.3.20f1, IL2CPP, ARM64), bypass runtime protections, or emulate undocumented original-server endpoints.
> - No proprietary APKs, XAPKs, or extracted game assets are stored in or required by this backend.
> - Integration with any game client happens solely through the clean, versioned contracts defined in [api-specification.md](api-specification.md), suitable for an independently developed client or a future officially authorized integration layer.

---

## 1. High-Level Architecture Diagram

```mermaid
flowchart TD
    Client["Independent Game Client / Test Harness (Unity, Android, or CLI)"]
    HTTP["HTTP/JSON Transport Layer (Python stdlib ThreadingHTTPServer)"]
    Router["Request Router & Health Controller"]

    subgraph Modules["Domain Modules (backend/modules/)"]
        Profiles["Profiles"]
        Progression["Progression"]
        Inventory["Inventory"]
        Economy["Economy"]
        GameConfig["Game Configuration"]
    end

    DBLayer["Database Adapter (backend/db.py - sqlite3, FK + WAL)"]
    SQLite[("Local SQLite Database (crime_corp_local.db)")]

    Client -->|"HTTP / JSON (localhost:8000)"| HTTP
    HTTP --> Router
    Router -->|"GET /health"| DBLayer
    Router -.->|"Planned M2.1+ /api/v1/*"| Profiles
    Router -.->|"Planned M2.1+ /api/v1/*"| Progression
    Router -.->|"Planned M2.1+ /api/v1/*"| Inventory
    Router -.->|"Planned M2.1+ /api/v1/*"| Economy
    Router -.->|"Planned M2.1+ /api/v1/*"| GameConfig

    Profiles --> DBLayer
    Progression --> DBLayer
    Inventory --> DBLayer
    Economy --> DBLayer
    GameConfig --> DBLayer

    DBLayer --> SQLite
```

*Solid arrows represent paths implemented and runnable in `M2.0.0`. Dashed arrows represent domain module boundaries defined in `M2.0.0` for implementation in `M2.1+`.*

---

## 2. Technology Selection & Rationale

| Choice | Selected Option | Why Selected |
| --- | --- | --- |
| Runtime | **Python 3.12 (standard library only)** | Zero third-party dependencies (`pip install` unnecessary). Preinstalled in cloud dev environments and lightweight on Android via Termux if ever run locally on-device. |
| HTTP Server | **`http.server.ThreadingHTTPServer`** | Built-in, concurrent request handling for local/single-player workloads, tiny memory footprint, easy to test in-process on an ephemeral port (`port=0`). |
| Database | **SQLite (`sqlite3` stdlib)** | Single-file, serverless, ACID-compliant persistence with zero daemon setup. Ideal for offline-first local saves, portable backups, and easy schema inspection. |
| Serialization | **JSON (`json` stdlib)** | Human-readable, natively supported by Unity/Android clients and CLI tools (`curl`, Python). |
| Testing | **`unittest` (stdlib)** | Zero extra test framework dependencies; runs cleanly via `python3 -m unittest`. |

**Why not heavier stacks (FastAPI/Django/Postgres/Node/Go)?**

- External frameworks and database servers add install size, dependency churn, and setup complexity that conflict with the project constraints (Android-only workflow, limited device storage, minimal dependencies, fast cloud verification).
- Domain logic and HTTP routing are kept cleanly decoupled so the transport or database layer can be swapped later without redesigning the contracts or schema.

---

## 3. Domain Modules

Each module under `backend/modules/` owns a single cohesive responsibility and maps directly to tables in [schema.sql](../backend/schema.sql):

| Module | File | Primary Responsibility | Owned Tables |
| --- | --- | --- | --- |
| **Player Profiles** | `backend/modules/profiles.py` | Create, read, update, and record presence for local player identities. | `player_profiles` |
| **Progression** | `backend/modules/progression.py` | Track player level, XP, active stage, opaque JSON state with optimistic concurrency (`version`), and append-only milestone/activity events. | `player_progression`, `player_progression_events` |
| **Inventory** | `backend/modules/inventory.py` | Manage project-authored item definitions and per-player item stacks/instances without assuming original game item IDs. | `item_definitions`, `player_inventory` |
| **Economy** | `backend/modules/economy.py` | Track currency wallets with non-negative balance invariants and an immutable, idempotent transaction ledger. | `player_wallets`, `economy_ledger` |
| **Game Configuration** | `backend/modules/game_config.py` | Store versioned, namespaced runtime configuration entries decoupled from client builds. | `game_config` |

---

## 4. Database Entity-Relationship Overview

```mermaid
erDiagram
    player_profiles ||--o| player_progression : has
    player_profiles ||--o{ player_progression_events : records
    player_profiles ||--o{ player_inventory : owns
    item_definitions ||--o{ player_inventory : defines
    player_profiles ||--o{ player_wallets : holds
    player_profiles ||--o{ economy_ledger : logs

    schema_migrations {
        TEXT version PK
        TEXT applied_at
    }
    player_profiles {
        TEXT player_id PK
        TEXT display_name
        TEXT created_at
        TEXT updated_at
        TEXT last_seen_at
        TEXT metadata_json
    }
    player_progression {
        TEXT player_id PK,FK
        INTEGER level
        INTEGER experience
        TEXT current_stage
        TEXT state_json
        INTEGER version
        TEXT updated_at
    }
    player_progression_events {
        TEXT event_id PK
        TEXT player_id FK
        TEXT event_type
        TEXT reference_id
        TEXT payload_json
        TEXT created_at
    }
    item_definitions {
        TEXT item_id PK
        TEXT category
        INTEGER max_stack
        INTEGER is_consumable
        TEXT attributes_json
        TEXT updated_at
    }
    player_inventory {
        TEXT player_id PK,FK
        TEXT item_id PK,FK
        INTEGER quantity
        TEXT instance_data_json
        TEXT updated_at
    }
    player_wallets {
        TEXT player_id PK,FK
        TEXT currency_code PK
        INTEGER balance
        TEXT updated_at
    }
    economy_ledger {
        TEXT transaction_id PK
        TEXT player_id FK
        TEXT currency_code
        INTEGER delta
        INTEGER balance_after
        TEXT reason
        TEXT idempotency_key UK
        TEXT created_at
    }
    game_config {
        TEXT config_key PK
        TEXT namespace
        TEXT value_json
        INTEGER version
        TEXT description
        TEXT updated_at
    }
```

### Key Integrity Guarantees

- `PRAGMA foreign_keys = ON` enforced on every connection.
- `PRAGMA journal_mode = WAL` enabled for file-backed databases to improve crash resilience and concurrent reads.
- `CHECK` constraints prevent negative currency balances, negative item quantities, levels below `1`, zero-delta ledger entries, and invalid JSON payloads (`json_valid(...)`).
- `idempotency_key` (`UNIQUE`) on `economy_ledger` enables safe client retries without double-charging or double-granting.
- `version` on `player_progression` enables optimistic concurrency checks so stale writes cannot silently overwrite newer saves.

---

## 5. Runtime Configuration

Configured through environment variables (with safe local defaults):

| Variable | Default | Description |
| --- | --- | --- |
| `CCR_HOST` | `127.0.0.1` | Bind address (loopback by default for local safety). |
| `CCR_PORT` | `8000` | TCP port (`0` selects an ephemeral port in tests). |
| `CCR_DB_PATH` | `backend/data/crime_corp_local.db` | SQLite database file path (or `:memory:` for ephemeral runs). |

---

## 6. Milestone Scope (`M2.0.0` vs. Future)

- **Included in `M2.0.0`:**
  - Architecture design & diagram.
  - Complete SQLite schema (`backend/schema.sql`) and bootstrapper (`backend/db.py`).
  - Domain module models & interfaces (`backend/modules/`).
  - API v1 contract specification ([api-specification.md](api-specification.md)).
  - Minimal runnable HTTP server (`backend/server.py`) exposing `GET /health`.
  - Automated `unittest` suite (`backend/tests/test_health.py`).
  - Setup and testing documentation (`README.md`).
- **Deferred to `M2.1+`:**
  - Concrete SQLite CRUD handlers for `/api/v1/profiles`, `/progression`, `/inventory`, `/economy`, and `/config`.
  - Versioned migration runner beyond initial baseline `2.0.0`.
  - Client SDK wrapper (e.g., C# / Unity `UnityWebRequest`) once an authorized or independent client exists.
  - Any game-specific content, balancing rules, or assets.
