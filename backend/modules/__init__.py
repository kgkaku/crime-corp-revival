"""Domain module contracts and SQLite implementations (M2.1.0)."""

from .economy import EconomyService, LedgerEntry, WalletBalance
from .game_config import ConfigEntry, GameConfigService, SQLiteGameConfigService
from .inventory import InventoryItem, InventoryService, ItemDefinition
from .profiles import PlayerProfile, ProfileService, SQLiteProfileService
from .progression import ProgressionEvent, ProgressionService, ProgressionState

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
    "SQLiteGameConfigService",
    "SQLiteProfileService",
    "WalletBalance",
]
