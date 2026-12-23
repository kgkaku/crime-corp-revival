-- Crime Corp Revival - Local Offline Backend Schema (M2.0.0)
-- Engine: SQLite 3.x (requires JSON1 support, built into SQLite >= 3.38 / Python 3.12).
-- Note: Enable `PRAGMA foreign_keys = ON;` on every database connection.
-- This schema is generic and independent of any undocumented original-client interfaces.

-- ---------------------------------------------------------------------------
-- Metadata / Migrations
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS schema_migrations (
    version     TEXT PRIMARY KEY,
    applied_at  TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- Player Profiles
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS player_profiles (
    player_id      TEXT PRIMARY KEY,
    display_name   TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    last_seen_at   TEXT,
    metadata_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))
);

-- ---------------------------------------------------------------------------
-- Progression
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS player_progression (
    player_id      TEXT PRIMARY KEY,
    level          INTEGER NOT NULL DEFAULT 1 CHECK (level >= 1),
    experience     INTEGER NOT NULL DEFAULT 0 CHECK (experience >= 0),
    current_stage  TEXT,
    state_json     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(state_json)),
    version        INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    updated_at     TEXT NOT NULL,
    FOREIGN KEY (player_id) REFERENCES player_profiles (player_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS player_progression_events (
    event_id      TEXT PRIMARY KEY,
    player_id     TEXT NOT NULL,
    event_type    TEXT NOT NULL CHECK (length(trim(event_type)) > 0),
    reference_id  TEXT,
    payload_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload_json)),
    created_at    TEXT NOT NULL,
    FOREIGN KEY (player_id) REFERENCES player_profiles (player_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_progression_events_player_time
    ON player_progression_events (player_id, created_at);

-- ---------------------------------------------------------------------------
-- Inventory
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS item_definitions (
    item_id          TEXT PRIMARY KEY,
    category         TEXT NOT NULL CHECK (length(trim(category)) > 0),
    max_stack        INTEGER NOT NULL DEFAULT 1 CHECK (max_stack >= 1),
    is_consumable    INTEGER NOT NULL DEFAULT 0 CHECK (is_consumable IN (0, 1)),
    attributes_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(attributes_json)),
    updated_at       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS player_inventory (
    player_id           TEXT NOT NULL,
    item_id             TEXT NOT NULL,
    quantity            INTEGER NOT NULL CHECK (quantity >= 0),
    instance_data_json  TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(instance_data_json)),
    updated_at          TEXT NOT NULL,
    PRIMARY KEY (player_id, item_id),
    FOREIGN KEY (player_id) REFERENCES player_profiles (player_id) ON DELETE CASCADE,
    FOREIGN KEY (item_id) REFERENCES item_definitions (item_id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_inventory_player
    ON player_inventory (player_id);

-- ---------------------------------------------------------------------------
-- Economy
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS player_wallets (
    player_id      TEXT NOT NULL,
    currency_code  TEXT NOT NULL CHECK (length(trim(currency_code)) > 0),
    balance        INTEGER NOT NULL DEFAULT 0 CHECK (balance >= 0),
    updated_at     TEXT NOT NULL,
    PRIMARY KEY (player_id, currency_code),
    FOREIGN KEY (player_id) REFERENCES player_profiles (player_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS economy_ledger (
    transaction_id   TEXT PRIMARY KEY,
    player_id        TEXT NOT NULL,
    currency_code    TEXT NOT NULL CHECK (length(trim(currency_code)) > 0),
    delta            INTEGER NOT NULL CHECK (delta != 0),
    balance_after    INTEGER NOT NULL CHECK (balance_after >= 0),
    reason           TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    idempotency_key  TEXT UNIQUE,
    created_at       TEXT NOT NULL,
    FOREIGN KEY (player_id) REFERENCES player_profiles (player_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_economy_ledger_player_time
    ON economy_ledger (player_id, created_at);

-- ---------------------------------------------------------------------------
-- Game Configuration
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS game_config (
    config_key   TEXT PRIMARY KEY,
    namespace    TEXT NOT NULL DEFAULT 'core' CHECK (length(trim(namespace)) > 0),
    value_json   TEXT NOT NULL CHECK (json_valid(value_json)),
    version      INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    description  TEXT,
    updated_at   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_game_config_namespace
    ON game_config (namespace);
