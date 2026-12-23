# Complete Unity API Client Coverage (M2.8.0)

The Unity client now exposes the remaining API v1 operations in addition to the initial health/profile/progression/inventory/wallet methods.

## Added operations

| Method | API operation |
| --- | --- |
| `ListProfiles` | List local profiles |
| `CreateProfileJson` | Create a profile with optional metadata |
| `PatchProfileJson` | Update profile fields |
| `DeleteProfile` | Delete a profile |
| `ListProgressionEvents` | List events with a bounded limit |
| `RecordProgressionEventJson` | Append a progression event |
| `ListItemDefinitions` | List project-authored item definitions |
| `GetItemDefinition` | Read one item definition |
| `PutItemDefinitionJson` | Create or update an item definition |
| `AdjustInventoryJson` | Adjust an inventory stack |
| `SetInventoryItemJson` | Set an inventory quantity |
| `ListConfig` | List config entries, optionally filtered by namespace |
| `GetConfig` | Read one config entry |
| `PutConfigJson` | Create or update a config entry |
| `ListLedger` | Read economy ledger entries with optional currency filter |

## Raw JSON methods

Some API fields are arbitrary JSON objects or values, such as profile metadata, progression event payloads, item attributes, and game configuration values. Unity's built-in `JsonUtility` does not support arbitrary JSON values. For those endpoints, the SDK accepts a caller-supplied JSON object string and transmits it unchanged.

Raw JSON methods check that the body is non-empty and has object delimiters. This is a lightweight shape check, not a full JSON parser. The caller must supply syntactically valid JSON and use only fields documented in [API Specification v1](api-specification.md).

## Pagination

Progression event and economy ledger list methods accept limits from 1 through 200 and reject values outside that range before making a request.

## Response handling

Every operation continues to return the same `ApiResult` callback type. Callers should check `IsSuccess` before parsing `Body`. A 204 profile-delete response has an empty body and should not be passed to `JsonUtility.FromJson`.

## Tests

The Unity EditMode suite now also checks:
- rejection of raw request bodies that are not JSON objects by shape;
- rejection of list limits outside 1..200.

These tests require Unity Editor and the Unity Test Framework. They are not executed by the repository's Python GitHub Actions workflow.
