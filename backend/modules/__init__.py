"""Domain module contracts for the offline-capable backend (M2.0.0)."""

from .economy import EconomyService, LedgerEntry, WalletBalance
from .game_config import ConfigEntry, GameConfigService
from .inventory import InventoryItem, InventoryService, ItemDefinition
from .profiles import PlayerProfile, ProfileService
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
    "WalletBalance",
]
