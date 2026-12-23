# Schema Migrations (M2.5.0)

The backend upgrades SQLite databases through ordered, versioned migrations.

## Startup behavior

1. A new database receives the unchanged 2.0.0 baseline from backend/schema.sql.
2. Existing databases keep their data and are not rebuilt from the baseline file.
3. Pending migrations are applied in numeric version order, each inside a write transaction.
4. The applied version and SHA-256 checksum are recorded together.
5. Startup stops with a clear error if a database contains an unknown future version, a missing or out-of-order migration, or a checksum mismatch.

## Current migration

- 2.1.0: adds a composite lookup index for economy ledger queries by player and currency.

## Adding a migration

Add a new immutable Migration entry to backend/migrations.py with:
- a new dotted numeric version greater than all existing versions;
- a stable descriptive name;
- one SQLite SQL statement.

Do not edit an already-applied migration. Add a new version instead. Keep each migration statement transactional and compatible with the supported SQLite version.

## Validation

```bash
python -m unittest backend.tests.test_migrations -v
python -m unittest discover -s backend/tests -v
```
