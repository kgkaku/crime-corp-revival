# Typed Unity API Responses (M2.9.0)

The Unity client now includes serializable response DTOs and parsing helpers.

## Parse a successful response

```csharp
client.GetHealth(result =>
{
    HealthResponse health;
    if (!result.TryParse(out health))
    {
        Debug.LogError("Health response could not be parsed. HTTP " + result.StatusCode);
        return;
    }

    Debug.Log("Backend: " + health.status + ", schema " + health.schema_version);
});
```

## Parse a standard API error

```csharp
client.GetProfile("missing-player", result =>
{
    if (result.IsSuccess)
        return;

    ApiErrorResponse error;
    if (result.TryParseError(out error))
        Debug.LogError(error.error.code + ": " + error.error.message);
    else
        Debug.LogError("Transport or non-standard error: " + result.TransportError);
});
```

## Available response DTOs

- `HealthResponse` and `DatabaseHealth`
- `PlayerProfileResponse` and `ProfileListResponse`
- `ProgressionStateResponse`, `ProgressionEventResponse`, and `ProgressionEventListResponse`
- `ItemDefinitionResponse` and `ItemDefinitionListResponse`
- `InventoryItemResponse` and `InventoryListResponse`
- `WalletBalanceResponse` and `WalletListResponse`
- `LedgerEntryResponse` and `LedgerListResponse`
- `ConfigEntryResponse` and `ConfigEntryListResponse`
- `ApiErrorResponse` and `ApiErrorDetail`

## Parsing rules

- `ApiResult.TryParse<T>` returns false for unsuccessful HTTP results, empty bodies (including HTTP 204), or parse failures.
- `ApiResult.TryParseError` reads the standard `{"error":{"code":"...","message":"..."}}` envelope.
- Check `IsSuccess` before parsing a success DTO.
- Keep `Body` available for fields containing arbitrary JSON. Unity `JsonUtility` does not support arbitrary JSON values or dictionaries; configuration `value`, profile metadata, progression state/payload, item attributes, and inventory instance data may need a dedicated parser or raw JSON handling.
- The DTOs expose commonly used scalar fields. The raw response body remains the source of truth for any omitted flexible fields.

## Tests

The Unity EditMode suite covers health DTO parsing, profile-list parsing, standard error parsing, and rejection of empty/unsuccessful success responses. Run the tests in Unity Editor with the Unity Test Framework. The repository's Python CI does not execute Unity tests.
