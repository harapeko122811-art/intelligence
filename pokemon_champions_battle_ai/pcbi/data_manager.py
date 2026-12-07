"""SQLite storage, schema and provenance (data_manager).

Every row of game / statistics data references a ``data_sources`` row that
records where it came from, when it was fetched, which regulation it applies to,
its verification status and a reliability score.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from . import config

SCHEMA = r"""
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS data_sources (
    id INTEGER PRIMARY KEY,
    key TEXT UNIQUE NOT NULL,          -- stable identifier, e.g. 'showdown-champions@<sha>'
    name TEXT NOT NULL,
    url TEXT,
    kind TEXT NOT NULL,                -- official / game_verified / community_curated / community_stats / unverified
    reliability REAL NOT NULL,         -- 0..1
    fetched_at TEXT NOT NULL,          -- when this project fetched it (UTC ISO)
    source_updated_at TEXT,            -- last update time declared by the source
    regulation TEXT,                   -- regulation the data applies to (NULL = all)
    verification TEXT NOT NULL DEFAULT 'unverified',  -- unverified / cross_checked / game_verified
    revision TEXT,                     -- commit sha / version
    notes TEXT
);

CREATE TABLE IF NOT EXISTS species (
    id TEXT PRIMARY KEY,               -- Showdown id, e.g. 'garchompmega'
    num INTEGER,
    name_en TEXT NOT NULL,
    name_ja TEXT,
    base_species TEXT NOT NULL,        -- id of the base species
    forme TEXT,
    types TEXT NOT NULL,               -- JSON list
    hp INTEGER, atk INTEGER, def INTEGER, spa INTEGER, spd INTEGER, spe INTEGER,
    abilities TEXT NOT NULL,           -- JSON {"0":..,"1":..,"H":..}
    weightkg REAL,
    is_mega INTEGER NOT NULL DEFAULT 0,
    battle_only INTEGER NOT NULL DEFAULT 0,  -- in-battle forme (Aegislash-Blade, Castform-Sunny...)
    required_item TEXT,                -- item id needed (mega stone)
    mega_formes TEXT,                  -- JSON list of mega forme ids available to this species
    tags TEXT,                         -- JSON list (Sub-Legendary, ...)
    tier TEXT,                         -- Showdown champions tier (informational only)
    source_id INTEGER REFERENCES data_sources(id)
);

CREATE TABLE IF NOT EXISTS moves (
    id TEXT PRIMARY KEY,
    num INTEGER,
    name_en TEXT NOT NULL,
    name_ja TEXT,
    type TEXT NOT NULL,
    category TEXT NOT NULL,            -- Physical / Special / Status
    power INTEGER,                     -- 0 for status / variable power
    accuracy INTEGER,                  -- NULL = never misses
    pp INTEGER,                        -- base PP in Champions data (after 20 cap)
    max_pp INTEGER,                    -- in-battle PP (Champions calculatePP)
    priority INTEGER NOT NULL DEFAULT 0,
    target TEXT,
    contact INTEGER NOT NULL DEFAULT 0,
    multihit TEXT,                     -- JSON int or [min,max]
    flags TEXT,                        -- JSON
    secondary TEXT,                    -- JSON (chance, status, boosts, volatile)
    self_effect TEXT,                  -- JSON (self boosts etc.)
    boosts TEXT,                       -- JSON stat stage changes applied by status moves
    status TEXT,                       -- status inflicted by status moves
    drain TEXT, recoil TEXT, heal TEXT, -- JSON fractions
    crit_ratio INTEGER,
    extra TEXT,                        -- JSON of other mechanics fields
    handlers TEXT,                     -- JSON list of custom handler names (logic present in Showdown)
    champions_changed TEXT,            -- JSON list of fields changed by the champions mod
    desc_en TEXT, short_desc_en TEXT,
    is_legal INTEGER NOT NULL DEFAULT 0,
    source_id INTEGER REFERENCES data_sources(id)
);

CREATE TABLE IF NOT EXISTS abilities (
    id TEXT PRIMARY KEY,
    num INTEGER,
    name_en TEXT NOT NULL,
    name_ja TEXT,
    rating REAL,
    flags TEXT,
    handlers TEXT,
    champions_changed TEXT,
    desc_en TEXT, short_desc_en TEXT,
    source_id INTEGER REFERENCES data_sources(id)
);

CREATE TABLE IF NOT EXISTS items (
    id TEXT PRIMARY KEY,
    num INTEGER,
    name_en TEXT NOT NULL,
    name_ja TEXT,
    mega_stone TEXT,                   -- JSON {species: mega species}
    is_berry INTEGER NOT NULL DEFAULT 0,
    is_choice INTEGER NOT NULL DEFAULT 0,
    fling_power INTEGER,
    handlers TEXT,
    champions_changed TEXT,
    desc_en TEXT, short_desc_en TEXT,
    is_legal INTEGER NOT NULL DEFAULT 0,
    source_id INTEGER REFERENCES data_sources(id)
);

CREATE TABLE IF NOT EXISTS learnsets (
    species_id TEXT NOT NULL,
    move_id TEXT NOT NULL,
    sources TEXT,
    PRIMARY KEY (species_id, move_id)
);

CREATE TABLE IF NOT EXISTS type_chart (
    attacking TEXT NOT NULL,
    defending TEXT NOT NULL,
    multiplier REAL NOT NULL,
    PRIMARY KEY (attacking, defending)
);

CREATE TABLE IF NOT EXISTS natures (
    id TEXT PRIMARY KEY,
    name_en TEXT NOT NULL,
    name_ja TEXT,
    plus TEXT, minus TEXT
);

CREATE TABLE IF NOT EXISTS regulations (
    id TEXT PRIMARY KEY,               -- e.g. 'M-D'
    name TEXT NOT NULL,
    battle_format TEXT NOT NULL,       -- singles / doubles
    team_size INTEGER NOT NULL,        -- Pokémon registered
    pick_size INTEGER NOT NULL,        -- Pokémon brought into battle
    level INTEGER NOT NULL,
    item_clause INTEGER NOT NULL,      -- 1 = no duplicate items
    species_clause INTEGER NOT NULL,
    mega_per_battle INTEGER NOT NULL,
    starts_at TEXT, ends_at TEXT,
    is_current INTEGER NOT NULL DEFAULT 0,
    rules_json TEXT,                   -- extra rules / ban lists
    notes TEXT,
    source_id INTEGER REFERENCES data_sources(id)
);

CREATE TABLE IF NOT EXISTS regulation_species (
    regulation_id TEXT NOT NULL REFERENCES regulations(id),
    species_id TEXT NOT NULL,
    PRIMARY KEY (regulation_id, species_id)
);

CREATE TABLE IF NOT EXISTS regulation_banned_items (
    regulation_id TEXT NOT NULL REFERENCES regulations(id),
    item_id TEXT NOT NULL,
    PRIMARY KEY (regulation_id, item_id)
);

-- ---------- usage / metagame statistics ----------
CREATE TABLE IF NOT EXISTS usage_snapshots (
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL REFERENCES data_sources(id),
    regulation TEXT,
    season TEXT,
    battle_format TEXT NOT NULL,       -- singles / doubles
    data_kind TEXT NOT NULL,           -- ranked / tournament / showdown_ladder
    stat_kind TEXT NOT NULL,           -- 'rank_only' (in-game ranking: no absolute usage %) / 'usage_pct'
    collected_at TEXT NOT NULL,        -- when the statistics were generated by the source
    population TEXT,                   -- description of the sample if known
    n_battles INTEGER,                 -- NULL if unknown
    method TEXT,
    UNIQUE (source_id, battle_format, collected_at)
);

CREATE TABLE IF NOT EXISTS usage_pokemon (
    snapshot_id INTEGER NOT NULL REFERENCES usage_snapshots(id) ON DELETE CASCADE,
    species_id TEXT NOT NULL,
    rank INTEGER,
    usage_pct REAL,                    -- NULL when the source only provides ranks
    rank_change INTEGER,
    PRIMARY KEY (snapshot_id, species_id)
);

-- generic per-species distribution table: kind in
-- move / item / ability / nature / spread / teammate / ko_target / ko_by / ko_move / ko_by_move
CREATE TABLE IF NOT EXISTS usage_detail (
    snapshot_id INTEGER NOT NULL REFERENCES usage_snapshots(id) ON DELETE CASCADE,
    species_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    key TEXT NOT NULL,                 -- move/item/ability/nature id, species id, or spread "hp-atk-def-spa-spd-spe"
    pct REAL,                          -- share within this species (NULL when only ordering is known)
    ord INTEGER,                       -- order in the source list (1 = top)
    PRIMARY KEY (snapshot_id, species_id, kind, key)
);

CREATE TABLE IF NOT EXISTS unmapped_names (
    source_id INTEGER, kind TEXT, raw TEXT, context TEXT,
    PRIMARY KEY (source_id, kind, raw)
);

CREATE INDEX IF NOT EXISTS idx_usage_detail_kind ON usage_detail(kind, key);
CREATE INDEX IF NOT EXISTS idx_learnsets_move ON learnsets(move_id);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    p = Path(path) if path else config.DB_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def register_source(conn: sqlite3.Connection, key: str, name: str, kind: str, *, url: str | None = None,
                    source_updated_at: str | None = None, regulation: str | None = None,
                    verification: str = "unverified", revision: str | None = None,
                    notes: str | None = None, reliability: float | None = None) -> int:
    """Insert or update a data source and return its id."""
    if kind not in config.SOURCE_KINDS:
        raise ValueError(f"unknown source kind {kind!r}")
    rel = config.SOURCE_KINDS[kind] if reliability is None else reliability
    conn.execute(
        """INSERT INTO data_sources(key,name,url,kind,reliability,fetched_at,source_updated_at,regulation,
                                   verification,revision,notes)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(key) DO UPDATE SET name=excluded.name, url=excluded.url, kind=excluded.kind,
             reliability=excluded.reliability, fetched_at=excluded.fetched_at,
             source_updated_at=excluded.source_updated_at, regulation=excluded.regulation,
             verification=excluded.verification, revision=excluded.revision, notes=excluded.notes""",
        (key, name, url, kind, rel, utcnow(), source_updated_at, regulation, verification, revision, notes),
    )
    return conn.execute("SELECT id FROM data_sources WHERE key=?", (key,)).fetchone()[0]


def jdump(v: Any) -> str | None:
    if v is None:
        return None
    return json.dumps(v, ensure_ascii=False, sort_keys=True)


def jload(v: str | None, default: Any = None) -> Any:
    if v is None:
        return default
    return json.loads(v)


def to_id(name: str) -> str:
    """Showdown-style id: lowercase alphanumerics only."""
    return "".join(ch for ch in name.lower() if ch.isalnum())


def source_freshness(conn: sqlite3.Connection) -> list[dict]:
    """Return every source with its age in days and a stale flag."""
    rows = conn.execute("SELECT * FROM data_sources ORDER BY id").fetchall()
    now = datetime.now(timezone.utc)
    out = []
    for r in rows:
        d = dict(r)
        ref = d.get("source_updated_at") or d["fetched_at"]
        try:
            t = datetime.fromisoformat(ref.replace("Z", "+00:00"))
            if t.tzinfo is None:
                t = t.replace(tzinfo=timezone.utc)
            d["age_days"] = round((now - t).total_seconds() / 86400, 1)
        except (ValueError, AttributeError):
            d["age_days"] = None
        d["stale"] = d["age_days"] is not None and d["age_days"] > config.STALE_AFTER_DAYS
        out.append(d)
    return out
