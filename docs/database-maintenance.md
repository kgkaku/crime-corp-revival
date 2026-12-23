# Database Maintenance (M2.4.0)

The maintenance helpers use only Python's standard library and SQLite's online backup API.

## Integrity check

```python
from backend.maintenance import integrity_check

result = integrity_check("backend/data/crime_corp_local.db")
if result != ["ok"]:
    raise RuntimeError(f"Database integrity problem: {result}")
```

## Create a consistent backup

```python
from backend.maintenance import create_backup

create_backup(
    "backend/data/crime_corp_local.db",
    "backend/backups/crime_corp_local.db",
)
```

SQLite's `Connection.backup()` API produces a consistent snapshot, including when the source uses WAL mode. Keep backup files outside version control and in a private local directory.

## Restore

```python
from backend.maintenance import restore_backup

# Stop the backend and close its database before restoring.
restore_backup(
    "backend/backups/crime_corp_local.db",
    "backend/data/crime_corp_local.db",
)
```

Restore validates the source and staged copy before atomically replacing the destination. The backend must be stopped first. Keep a separate copy of important data before a restore.

## Tests

```bash
python -m unittest backend.tests.test_maintenance -v
python -m unittest discover -s backend/tests -v
```

These helpers are local maintenance primitives, not HTTP endpoints. They do not expose database files over the network.
