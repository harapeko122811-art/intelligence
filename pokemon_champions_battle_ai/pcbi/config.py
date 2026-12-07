"""Paths and global constants."""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
SHOWDOWN_DIR = RAW_DIR / "showdown"
USAGE_DIR = RAW_DIR / "usage"
DB_PATH = Path(os.environ.get("PCBI_DB", DATA_DIR / "pcbi.sqlite"))
HISTORY_DB_PATH = Path(os.environ.get("PCBI_HISTORY_DB", DATA_DIR / "battle_history.sqlite"))

STAT_KEYS = ("hp", "atk", "def", "spa", "spd", "spe")
STAT_LABEL_JA = {"hp": "HP", "atk": "攻撃", "def": "防御", "spa": "特攻", "spd": "特防", "spe": "素早さ"}

# Reliability classes used in data_sources.kind (see DATA_SOURCES.md)
SOURCE_KINDS = {
    "official": 1.0,          # The Pokémon Company / in-game text
    "game_verified": 0.95,    # values verified against the game by the user or by this project
    "community_curated": 0.85,  # maintained, reviewed community data (e.g. Showdown champions mod)
    "community_stats": 0.75,  # community scrapes of in-game statistics
    "unverified": 0.4,
}

# Data older than this (days) is flagged as stale in analyses.
STALE_AFTER_DAYS = 14
