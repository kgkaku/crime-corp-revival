# Crime Corp Revival Development Roadmap

## Phase 1: Preservation and technical inventory

- [x] Identify original game package and package components.
- [x] Identify Unity version, IL2CPP, and ARM64 target.
- [ ] Record SHA-256 checksums and archive metadata.
- [x] Document current technical inventory and offline feasibility limits.

## Phase 2: Local backend foundation

- [x] Build lightweight Python standard-library HTTP service.
- [x] Add SQLite profiles, configuration, progression, inventory, and economy services.
- [x] Add database migrations, integrity checks, backup, and restore.
- [x] Add Python client and Unity C# client for this project's own API.
- [x] Add automated backend tests and CI.
- [ ] Validate runtime operation on the target Android phone.

## Phase 3: Offline revival architecture

- [x] Record the Power Rangers: Legacy Wars community revival as an architectural reference.
- [x] Define local-first startup, local persistence, local asset/configuration requirements, and airplane-mode acceptance tests.
- [ ] Determine whether Crime Corp has a supported local integration/configuration route.
- [x] Add a loopback-only Termux launcher for the independent local backend.
- [ ] Validate the Android local-service lifecycle on the target phone.
- [ ] Map required local configuration and asset dependencies from verified evidence.

## Phase 4: Crime Corp behavior verification

- [ ] Document verified v0.9.1 screens, startup transitions, and gameplay loops.
- [ ] Separate confirmed behavior from public-source descriptions and unknowns.
- [ ] Identify which features work locally and which depend on unavailable remote services.
- [ ] Define game-specific data only from reliable observations or clearly documented project-authored decisions.

## Phase 5: Offline runtime and validation

- [ ] Build an offline boot path for an independent or authorized client.
- [ ] Verify local save/load across app restarts.
- [ ] Implement local substitutes only for verified online-only features where needed.
- [ ] Pass cold-start and gameplay tests with airplane mode enabled.
- [ ] Measure memory, storage, startup time, and stability on the target low-end Android phone.

## Project constraints

- Android-only development and testing.
- Low-end phone, limited storage, and minimal dependencies.
- Prefer free tools and standard-library backend components.
- Preserve Crime Corp's verified identity and gameplay as the priority.
- Do not claim original-APK compatibility without a demonstrated supported integration path.
- Do not commit original APKs, extracted proprietary assets, or undocumented service assumptions.

## Current milestone

**M3.0.0: Android local backend launcher.** A Termux-based, loopback-only runtime wrapper is prepared. Phone-side execution and the original client's integration remain unverified.
