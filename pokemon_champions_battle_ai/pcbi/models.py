"""Shared domain objects: Pokémon sets, in-battle Pokémon, field state."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

from .config import STAT_KEYS
from .gamedata import GameData, Species
from .stat_calculator import calc_stats, normalize_sp


@dataclass
class PokemonSet:
    """A team member as registered (team builder output / user input)."""
    species: str                       # species id (base forme; mega handled via item)
    ability: Optional[str] = None
    item: Optional[str] = None
    nature: Optional[str] = None
    sp: dict = field(default_factory=dict)
    moves: list = field(default_factory=list)
    role: Optional[str] = None
    note: Optional[str] = None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["sp"] = normalize_sp(self.sp)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "PokemonSet":
        return cls(**{k: d.get(k) for k in ("species", "ability", "item", "nature", "role", "note")},
                   sp=d.get("sp") or {}, moves=list(d.get("moves") or []))

    def mega_species(self, gd: GameData) -> Optional[str]:
        """Mega forme id if the held item is this species' mega stone."""
        if not self.item or self.item not in gd.items:
            return None
        stone = gd.items[self.item].mega_stone or {}
        sp = gd.species[self.species]
        target = stone.get(sp.name_en)
        if target:
            from .data_manager import to_id
            mid = to_id(target)
            return mid if mid in gd.species else None
        return None


@dataclass
class BattleMon:
    """A Pokémon as seen by the damage calculator / battle engine.

    ``stats`` are raw (unboosted) stats. HP fields are absolute values.
    Unknown information is represented by None and must be resolved by the caller
    (e.g. by enumerating candidate sets) – the calculator never guesses.
    """
    species: Species
    stats: dict
    ability: Optional[str] = None
    item: Optional[str] = None
    types: tuple = ()
    boosts: dict = field(default_factory=lambda: {k: 0 for k in ("atk", "def", "spa", "spd", "spe", "accuracy", "evasion")})
    status: Optional[str] = None       # brn par psn tox slp frz
    cur_hp: Optional[int] = None
    level: int = 50
    item_consumed: bool = False
    ability_active: bool = False       # Unburden/Stakeout/Analytic-style toggles
    allies_fainted: int = 0            # Supreme Overlord
    weightkg: Optional[float] = None

    def __post_init__(self):
        if not self.types:
            self.types = tuple(self.species.types)
        if self.cur_hp is None:
            self.cur_hp = self.stats["hp"]
        if self.weightkg is None:
            self.weightkg = self.species.weightkg
        for k in ("atk", "def", "spa", "spd", "spe", "accuracy", "evasion"):
            self.boosts.setdefault(k, 0)

    @property
    def max_hp(self) -> int:
        return self.stats["hp"]

    @property
    def hp_fraction(self) -> float:
        return self.cur_hp / self.max_hp if self.max_hp else 0.0

    def has_ability(self, *names: str) -> bool:
        return self.ability in names

    def has_item(self, *names: str) -> bool:
        return (not self.item_consumed) and self.item in names

    def has_type(self, t: str) -> bool:
        return t in self.types

    @classmethod
    def from_set(cls, gd: GameData, s: PokemonSet, *, mega: bool = False, **kw) -> "BattleMon":
        sid = s.mega_species(gd) if mega else None
        species = gd.species[sid or s.species]
        ability = s.ability
        if sid:  # mega formes have a single fixed ability
            from .data_manager import to_id
            ability = to_id(species.abilities.get("0"))
        stats = calc_stats(species.base_stats, s.sp, s.nature)
        if sid:  # HP never changes on mega evolution (base HP equal); keep from base forme
            base_hp = calc_stats(gd.species[s.species].base_stats, s.sp, s.nature)["hp"]
            stats["hp"] = base_hp
        return cls(species=species, stats=stats, ability=ability, item=s.item, **kw)


@dataclass
class SideState:
    reflect: bool = False
    light_screen: bool = False
    aurora_veil: bool = False
    tailwind: bool = False
    stealth_rock: bool = False
    spikes: int = 0
    toxic_spikes: int = 0
    sticky_web: bool = False
    protecting: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Field:
    weather: Optional[str] = None      # Sun / Rain / Sand / Snow
    terrain: Optional[str] = None      # Electric / Grassy / Psychic / Misty
    trick_room: bool = False
    gravity: bool = False
    attacker_side: SideState = field(default_factory=SideState)
    defender_side: SideState = field(default_factory=SideState)

    def swapped(self) -> "Field":
        return Field(self.weather, self.terrain, self.trick_room, self.gravity,
                     self.defender_side, self.attacker_side)


ALL_STATS = STAT_KEYS
