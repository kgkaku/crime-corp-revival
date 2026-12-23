using System;

namespace CrimeCorp.Client
{
    [Serializable]
    public sealed class CreateProfileRequest
    {
        public string display_name;
    }

    [Serializable]
    public sealed class UpdateProgressionRequest
    {
        public int expected_version;
        public int level;
        public long experience;
        public string current_stage;
    }

    [Serializable]
    public sealed class WalletTransactionRequest
    {
        public long delta;
        public string reason;
        public string idempotency_key;
    }

    [Serializable]
    public sealed class HealthResponse
    {
        public string status;
        public string service;
        public string version;
        public string api_version;
        public string schema_version;
        public DatabaseHealth database;
        public float uptime_seconds;
        public string timestamp;
    }

    [Serializable]
    public sealed class DatabaseHealth
    {
        public string status;
    }

    [Serializable]
    public sealed class PlayerProfileResponse
    {
        public string player_id;
        public string display_name;
        public string created_at;
        public string updated_at;
        public string last_seen_at;
    }

    [Serializable]
    public sealed class ApiErrorResponse
    {
        public ApiErrorDetail error;
    }

    [Serializable]
    public sealed class ApiErrorDetail
    {
        public string code;
        public string message;
    }

    [Serializable]
    public sealed class ProfileListResponse
    {
        public PlayerProfileResponse[] profiles;
    }

    [Serializable]
    public sealed class ProgressionStateResponse
    {
        public string player_id;
        public int level;
        public long experience;
        public string current_stage;
        public int version;
        public string updated_at;
    }

    [Serializable]
    public sealed class ProgressionEventResponse
    {
        public string event_id;
        public string player_id;
        public string event_type;
        public string reference_id;
        public string created_at;
    }

    [Serializable]
    public sealed class ProgressionEventListResponse
    {
        public ProgressionEventResponse[] events;
    }

    [Serializable]
    public sealed class ItemDefinitionResponse
    {
        public string item_id;
        public string category;
        public int max_stack;
        public bool is_consumable;
        public string created_at;
        public string updated_at;
    }

    [Serializable]
    public sealed class ItemDefinitionListResponse
    {
        public ItemDefinitionResponse[] items;
    }

    [Serializable]
    public sealed class InventoryItemResponse
    {
        public string player_id;
        public string item_id;
        public int quantity;
        public string updated_at;
    }

    [Serializable]
    public sealed class InventoryListResponse
    {
        public InventoryItemResponse[] items;
    }

    [Serializable]
    public sealed class WalletBalanceResponse
    {
        public string player_id;
        public string currency_code;
        public long balance;
        public string updated_at;
    }

    [Serializable]
    public sealed class WalletListResponse
    {
        public WalletBalanceResponse[] wallets;
    }

    [Serializable]
    public sealed class LedgerEntryResponse
    {
        public string transaction_id;
        public string player_id;
        public string currency_code;
        public long delta;
        public long balance_after;
        public string reason;
        public string idempotency_key;
        public string created_at;
    }

    [Serializable]
    public sealed class LedgerListResponse
    {
        public LedgerEntryResponse[] entries;
    }

    [Serializable]
    public sealed class ContentPackCatalogResponse
    {
        public ContentPackSummaryResponse[] packs;
    }

    [Serializable]
    public sealed class ContentPackSummaryResponse
    {
        public string pack_id;
        public string version;
        public string title;
        public int asset_count;
        public string manifest_hash;
    }

    [Serializable]
    public sealed class ContentPackManifestResponse
    {
        public string pack_id;
        public string version;
        public string title;
        public ContentAssetManifestEntry[] assets;
        public string manifest_hash;
    }

    [Serializable]
    public sealed class ContentAssetManifestEntry
    {
        public string path;
        public string sha256;
        public long size;
        public string content_type;
    }

    [Serializable]
    public sealed class ConfigEntryResponse
    {
        public string config_key;
        public string @namespace;
        public string description;
        public int version;
        public string created_at;
        public string updated_at;
    }

    [Serializable]
    public sealed class ConfigEntryListResponse
    {
        public ConfigEntryResponse[] entries;
    }
}
