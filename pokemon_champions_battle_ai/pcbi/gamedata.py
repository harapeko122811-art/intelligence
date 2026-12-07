"""In-memory, read-only view of the game database (loaded once from SQLite).

The ``*_database`` modules expose query helpers on top of this object.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from . import config
from .data_manager import connect, jload, to_id


@dataclass(frozen=True)
class Species:
    id: str
    num: int
    name_en: str
    name_ja: str | None
    base_species: str
    forme: str | None
    types: tuple[str, ...]
    base_stats: dict
    abilities: dict
    weightkg: float
    is_mega: bool
    battle_only: bool
    required_item: str | None
    mega_formes: tuple[str, ...]
    tags: tuple[str, ...]

    @property
    def name(self) -> str:
        return self.name_ja or self.name_en

    @property
    def bst(self) -> int:
        return sum(self.base_stats.values())

    def ability_list(self) -> list[str]:
        return [to_id(a) for k, a in sorted(self.abilities.items())]


@dataclass(frozen=True)
class Move:
    id: str
    num: int
    name_en: str
    name_ja: str | None
    type: str
    category: str
    power: int
    accuracy: int | None
    pp: int | None
    max_pp: int | None
    priority: int
    target: str
    contact: bool
    multihit: object
    flags: dict
    secondary: dict | None
    self_effect: dict | None
    boosts: dict | None
    status: str | None
    drain: list | None
    recoil: list | None
    heal: list | None
    crit_ratio: int | None
    extra: dict
    handlers: tuple[str, ...]
    champions_changed: tuple[str, ...]
    desc_en: str | None
    short_desc_en: str | None
    is_legal: bool

    @property
    def name(self) -> str:
        return self.name_ja or self.name_en

    @property
    def is_damaging(self) -> bool:
        return self.category != "Status"

    def flag(self, f: str) -> bool:
        return bool(self.flags.get(f))


@dataclass(frozen=True)
class Item:
    id: str
    num: int
    name_en: str
    name_ja: str | None
    mega_stone: dict | None
    is_berry: bool
    is_choice: bool
    fling_power: int | None
    handlers: tuple[str, ...]
    champions_changed: tuple[str, ...]
    desc_en: str | None
    short_desc_en: str | None
    is_legal: bool

    @property
    def name(self) -> str:
        return self.name_ja or self.name_en


@dataclass(frozen=True)
class Ability:
    id: str
    num: int
    name_en: str
    name_ja: str | None
    rating: float | None
    flags: dict
    handlers: tuple[str, ...]
    champions_changed: tuple[str, ...]
    desc_en: str | None
    short_desc_en: str | None

    @property
    def name(self) -> str:
        return self.name_ja or self.name_en


@dataclass
class GameData:
    species: dict[str, Species]
    moves: dict[str, Move]
    items: dict[str, Item]
    abilities: dict[str, Ability]
    natures: dict[str, dict]
    type_chart: dict[tuple[str, str], float]
    learnsets: dict[str, frozenset[str]]
    types: tuple[str, ...]
    db_path: Path = field(default=config.DB_PATH)

    # ------------- lookups by any name -------------
    def _index(self, table: dict) -> dict[str, str]:
        idx = {}
        for k, v in table.items():
            idx[k] = k
            idx[to_id(v.name_en)] = k
            if getattr(v, "name_ja", None):
                idx[v.name_ja] = k
        return idx

    def __post_init__(self):
        self._species_idx = self._index(self.species)
        self._move_idx = self._index(self.moves)
        self._item_idx = self._index(self.items)
        self._ability_idx = self._index(self.abilities)

    def resolve(self, kind: str, name: str | None) -> str | None:
        """Resolve an English/Japanese name or id to an id. Returns None if unknown."""
        if not name:
            return None
        idx = {"species": self._species_idx, "move": self._move_idx, "item": self._item_idx,
               "ability": self._ability_idx}[kind]
        name = name.strip()
        return idx.get(name) or idx.get(to_id(name)) or idx.get(name.replace(" ", ""))

    def get_species(self, name: str) -> Species:
        sid = self.resolve("species", name)
        if sid is None:
            raise KeyError(f"unknown species {name!r}")
        return self.species[sid]

    def get_move(self, name: str) -> Move:
        mid = self.resolve("move", name)
        if mid is None:
            raise KeyError(f"unknown move {name!r}")
        return self.moves[mid]

    def get_item(self, name: str | None) -> Item | None:
        if not name:
            return None
        iid = self.resolve("item", name)
        if iid is None:
            raise KeyError(f"unknown item {name!r}")
        return self.items[iid]

    def get_ability(self, name: str | None) -> Ability | None:
        if not name:
            return None
        aid = self.resolve("ability", name)
        if aid is None:
            raise KeyError(f"unknown ability {name!r}")
        return self.abilities[aid]

    def effectiveness(self, atk_type: str, def_types: Iterable[str]) -> float:
        m = 1.0
        for t in def_types:
            m *= self.type_chart.get((atk_type, t), 1.0)
        return m

    def learnset(self, species_id: str) -> frozenset[str]:
        s = self.species[species_id]
        if species_id in self.learnsets:
            return self.learnsets[species_id]
        return self.learnsets.get(s.base_species, frozenset())


def _t(v) -> tuple:
    return tuple(v or ())


def load(db_path: Path | str | None = None) -> GameData:
    conn = connect(db_path)
    try:
        return _load(conn, Path(db_path or config.DB_PATH))
    finally:
        conn.close()


def _load(conn: sqlite3.Connection, db_path: Path) -> GameData:
    species = {}
    for r in conn.execute("SELECT * FROM species"):
        species[r["id"]] = Species(
            r["id"], r["num"], r["name_en"], r["name_ja"], r["base_species"], r["forme"],
            tuple(jload(r["types"])), {k: r[k] for k in config.STAT_KEYS}, jload(r["abilities"], {}),
            r["weightkg"] or 0.0, bool(r["is_mega"]), bool(r["battle_only"]), r["required_item"],
            _t(jload(r["mega_formes"])), _t(jload(r["tags"])))
    moves = {}
    for r in conn.execute("SELECT * FROM moves"):
        moves[r["id"]] = Move(
            r["id"], r["num"], r["name_en"], r["name_ja"], r["type"], r["category"], r["power"] or 0,
            r["accuracy"], r["pp"], r["max_pp"], r["priority"], r["target"], bool(r["contact"]),
            jload(r["multihit"]), jload(r["flags"], {}), jload(r["secondary"]), jload(r["self_effect"]),
            jload(r["boosts"]), r["status"], jload(r["drain"]), jload(r["recoil"]), jload(r["heal"]),
            r["crit_ratio"], jload(r["extra"], {}), _t(jload(r["handlers"])), _t(jload(r["champions_changed"])),
            r["desc_en"], r["short_desc_en"], bool(r["is_legal"]))
    items = {}
    for r in conn.execute("SELECT * FROM items"):
        items[r["id"]] = Item(
            r["id"], r["num"], r["name_en"], r["name_ja"], jload(r["mega_stone"]), bool(r["is_berry"]),
            bool(r["is_choice"]), r["fling_power"], _t(jload(r["handlers"])), _t(jload(r["champions_changed"])),
            r["desc_en"], r["short_desc_en"], bool(r["is_legal"]))
    abilities = {}
    for r in conn.execute("SELECT * FROM abilities"):
        abilities[r["id"]] = Ability(
            r["id"], r["num"], r["name_en"], r["name_ja"], r["rating"], jload(r["flags"], {}),
            _t(jload(r["handlers"])), _t(jload(r["champions_changed"])), r["desc_en"], r["short_desc_en"])
    natures = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM natures")}
    tc = {(r["attacking"], r["defending"]): r["multiplier"] for r in conn.execute("SELECT * FROM type_chart")}
    ls: dict[str, set] = {}
    for r in conn.execute("SELECT species_id, move_id FROM learnsets"):
        ls.setdefault(r[0], set()).add(r[1])
    types = tuple(sorted({a for a, _ in tc}))
    return GameData(species, moves, items, abilities, natures, tc,
                    {k: frozenset(v) for k, v in ls.items()}, types, db_path)


@lru_cache(maxsize=4)
def get(db_path: str | None = None) -> GameData:
    """Cached loader used by the application."""
    return load(db_path)
