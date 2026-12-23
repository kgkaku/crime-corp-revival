# Python Client Library (M2.3.0)

`backend.client.CrimeCorpClient` is a synchronous HTTP/JSON client for the local backend. It uses only the Python standard library and does not require external internet access when the backend is running on the same device.

## Quick start

Start the backend in one terminal:

```bash
python3 -m backend.server
```

Use the client from another process:

```python
from backend.client import CrimeCorpClient

client = CrimeCorpClient("http://127.0.0.1:8000")
print(client.health())

profile = client.create_profile("PlayerOne")
player_id = profile["player_id"]

client.update_progression(
    player_id,
    expected_version=0,
    level=1,
    experience=0,
)

client.put_item("sample_token", "sample", max_stack=10)
client.adjust_inventory(player_id, "sample_token", 2)
client.transact(player_id, "credits", 100, "test_grant", "grant-001")
```

## Available methods

- Health: `health`
- Profiles: `create_profile`, `list_profiles`, `get_profile`, `update_profile`, `delete_profile`
- Configuration: `get_config`, `list_config`, `put_config`
- Progression: `get_progression`, `update_progression`, `record_progression_event`, `list_progression_events`
- Items and inventory: `list_items`, `get_item`, `put_item`, `list_inventory`, `adjust_inventory`, `set_inventory_quantity`
- Economy: `list_wallets`, `transact`, `list_ledger`

## Error handling

- `APIError` exposes the HTTP `status`, backend error `code`, and human-readable `message`.
- `ConnectionError` indicates that the local backend could not be reached.

## Local-only operation

The default address is `127.0.0.1`. The client sends requests only to the configured base URL. It does not call external services. The SQLite database remains owned by the backend and persists across backend restarts when a file-backed database path is used.

## Tests

Run all tests, including client HTTP integration and persistence checks:

```bash
python3 -m unittest discover -s backend/tests -v
```

The integration test creates a temporary SQLite database, exercises all existing service domains through the HTTP client, restarts the server against the same database file, and verifies stored state.
