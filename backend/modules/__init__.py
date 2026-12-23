"""Domain module contracts and SQLite implementations (M2.2.0)."""

from .economy import EconomyService, LedgerEntry, SQLiteEconomyService, WalletBalance
from .game_config import ConfigEntry, GameConfigService, SQLiteGameConfigService
from .inventory import InventoryItem, InventoryService, ItemDefinition, SQLiteInventoryService
from .profiles import PlayerProfile, ProfileService, SQLiteProfileService
from .progression import ProgressionEvent, ProgressionService, ProgressionState, SQLiteProgressionService
from .session_checkpoints import SessionCheckpoint, SessionCheckpointService, SQLiteSessionCheckpointService
from .missions import MissionState, MissionStateService, SQLiteMissionStateService

DOMAIN_MODULES = (
    "profiles",
    "progression",
    "inventory",
    "economy",
    "game_config",
)

__all__ = [
    "DOMAIN_MODULES",
    "ConfigEntry",
    "EconomyService",
    "GameConfigService",
    "InventoryItem",
    "InventoryService",
    "ItemDefinition",
    "LedgerEntry",
    "PlayerProfile",
    "ProfileService",
    "ProgressionEvent",
    "ProgressionService",
    "ProgressionState",
    "SQLiteEconomyService",
    "SQLiteGameConfigService",
    "SQLiteInventoryService",
    "SQLiteProfileService",
    "SQLiteProgressionService",
    "SessionCheckpoint",
    "SessionCheckpointService",
    "SQLiteSessionCheckpointService",
    "MissionState",
    "MissionStateService",
    "SQLiteMissionStateService",
    "WalletBalance",
]
