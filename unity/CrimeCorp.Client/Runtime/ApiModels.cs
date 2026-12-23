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
}
