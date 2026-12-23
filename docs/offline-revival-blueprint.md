# Offline Revival Blueprint for Crime Corp

## Purpose

Use the publicly described community revival of *Power Rangers: Legacy Wars* as an architectural reference for the Crime Corp preservation project. The goal is not to copy its code or game-specific protocol. The goal is to adopt the general offline-first design principles and validate them against Crime Corp v0.9.1.

The reference project's public December 2026 progress post reports an app-local backend, locally bundled assets, offline startup through the lobby, bot opponents for selected modes, and a reimplemented service layer. These are community-reported results, not independently audited implementation details.

Reference: https://www.reddit.com/r/PRLegacyWars/comments/1ymo78t/power_rangers_legacy_wars_saved_from_deletion_a/

## Principles to adapt

1. **Local-first startup.** The revival experience should initialize from local services and local data, not require the retired publisher service to be reachable.
2. **Self-contained data.** Required configuration and assets should be available locally. Remote downloads must not be a hidden prerequisite for offline startup.
3. **Local persistence.** Player state, progression, inventory, and settings should survive app restarts through a local database.
4. **Replace unavailable online-only functions deliberately.** If Crime Corp is shown to depend on multiplayer or other remote-only functions, evaluate a clearly identified solo/local substitute. Do not assume bots are appropriate until the original mode and gameplay rules are verified.
5. **Test airplane-mode behavior.** A successful offline test must cover cold start, reaching the playable state, core gameplay, save/load, and restart, not just a health endpoint.
6. **Keep the design lightweight.** Prefer the existing Python standard-library service and SQLite for development, with minimal runtime dependencies and low memory/storage use.

## Target architecture

```mermaid
flowchart TD
    Launch["Offline-capable launcher / authorized game integration"]
    Client["Crime Corp-compatible client"]
    LocalAPI["Local service API"]
    Services["Profiles / progression / inventory / economy / game state"]
    Assets["Local asset and configuration store"]
    DB[("SQLite local save database")]
    Optional["Optional local simulation for verified online-only modes"]

    Launch --> Client
    Client -->|"loopback only"| LocalAPI
    LocalAPI --> Services
    Services --> DB
    Client --> Assets
    Services -. "only if required and verified" .-> Optional
```

The existing Python backend is the local-service foundation. The Unity C# client in this repository is an integration example for an independent or authorized client. Neither component currently connects to or redirects the original unmodified Crime Corp APK.

## Critical integration boundary

The reference project's app-local backend does not prove that Crime Corp can use the same arrangement. Crime Corp v0.9.1 is an existing Unity IL2CPP Android application, and its server address, startup contract, and remote dependencies are not confirmed.

A local backend running on the phone is not sufficient by itself: a client must have an authorized, supported way to communicate with it. Do not assume undocumented endpoints, patch the original APK, bypass authentication, or claim compatibility without a demonstrated supported integration route.

If no supported integration route exists, keep the original APK as an archival reference and build an independent, clearly separated compatible experience using verified observations and project-authored implementation.

## Adaptation plan

### A. Offline boot and lifecycle

- Define a local startup sequence for an independent or authorized client.
- Start or initialize local services before requesting player state.
- Handle missing/corrupt local data with safe recovery behavior.
- Avoid making optional analytics, advertising, or remote configuration a prerequisite for local play.
- Verify the actual Android process/lifecycle constraints before selecting an embedded service or companion process.

### B. Local data and assets

- Keep player saves in SQLite with the existing backup, integrity-check, and migration support.
- Maintain an explicit manifest for required local configuration and assets in any independently built client.
- Do not add extracted proprietary game assets to this repository.
- Do not invent Crime Corp item IDs, currencies, mission definitions, prices, or progression curves. Add game-specific records only when supported by reliable observations or project-authored design decisions.

### C. Gameplay and unavailable services

- Verify which Crime Corp features are single-player and which require remote services.
- Preserve verified gameplay rules and state transitions.
- Consider local bots or simulated opponents only for a verified mode that cannot otherwise function offline.
- Keep any replacement behavior explicit and documented rather than presenting it as original behavior.

### D. Offline acceptance tests

An offline-capable build is not complete until it passes all applicable checks:

- [ ] Cold start with airplane mode already enabled.
- [ ] Reach the first playable state without contacting the retired service.
- [ ] Load required configuration and assets locally.
- [ ] Complete one verified core gameplay loop.
- [ ] Save state, fully close the app, and reload the same state.
- [ ] Restart the device and confirm local data remains usable.
- [ ] Handle missing optional network services without blocking local play.
- [ ] Run on the target low-end Android device and record memory, storage, startup time, and stability.

## Current repository status

- The Python backend already provides local profiles, progression, inventory, economy, configuration, SQLite persistence, migrations, backup/restore, and automated tests.
- The Unity C# SDK targets this repository's own API and is not integrated into the original APK.
- No Crime Corp original-server protocol, local endpoint configuration, offline boot path, or asset dependency map has been verified.
- Therefore, this document is an architecture plan, not a claim that Crime Corp is already playable offline.

## Next engineering priority

Build a **local runtime and offline boot proof for an independent/authorized client**, while separately recording the evidence needed to determine whether the original v0.9.1 client has any supported local integration path. Do not add generic gameplay prototypes before Crime Corp's actual systems are sufficiently verified.
