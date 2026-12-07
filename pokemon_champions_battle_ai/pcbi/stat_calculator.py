"""Pokémon Champions stat calculation (stat_calculator).

Champions replaces EVs/IVs with **Stat Points (SP)**:

* every Pokémon is calculated at Level 50 with fixed IVs (equivalent to 31);
* up to 66 SP in total, at most 32 SP in one stat;
* 1 SP adds exactly 1 point to the Level-50 stat.

Formulas (Showdown ``data/mods/champions/scripts.ts`` statModify and
``@smogon/calc`` ``calcStatChampions`` — identical):

    HP    = base + SP + 75                       (base 1 / Shedinja -> 1)
    other = floor((base + SP + 20) * nature)     nature = 1.1 / 1.0 / 0.9
            implemented as floor(floor(x * 110) / 100) (16-bit truncation in-game)

These equal the classic Level-50 formula with IV 31 and EV = 4 + 8*(SP-1)
(the "first SP costs 4 EVs, each further SP 8 EVs" conversion used by HOME).
"""
from __future__ import annotations

from dataclasses import dataclass

from .config import STAT_KEYS

SP_TOTAL_MAX = 66
SP_STAT_MAX = 32
LEVEL = 50

NATURES: dict[str, tuple[str | None, str | None]] = {
    "hardy": (None, None), "lonely": ("atk", "def"), "brave": ("atk", "spe"), "adamant": ("atk", "spa"),
    "naughty": ("atk", "spd"), "bold": ("def", "atk"), "docile": (None, None), "relaxed": ("def", "spe"),
    "impish": ("def", "spa"), "lax": ("def", "spd"), "timid": ("spe", "atk"), "hasty": ("spe", "def"),
    "serious": (None, None), "jolly": ("spe", "spa"), "naive": ("spe", "spd"), "modest": ("spa", "atk"),
    "mild": ("spa", "def"), "quiet": ("spa", "spe"), "bashful": (None, None), "rash": ("spa", "spd"),
    "calm": ("spd", "atk"), "gentle": ("spd", "def"), "sassy": ("spd", "spe"), "careful": ("spd", "spa"),
    "quirky": (None, None),
}


class SPError(ValueError):
    pass


def nature_multiplier(nature: str | None, stat: str) -> float:
    plus, minus = NATURES.get((nature or "serious").lower(), (None, None))
    if plus == stat and minus != stat:
        return 1.1
    if minus == stat and plus != stat:
        return 0.9
    return 1.0


def normalize_sp(sp: dict | None) -> dict[str, int]:
    sp = sp or {}
    return {k: int(sp.get(k, 0) or 0) for k in STAT_KEYS}


def validate_sp(sp: dict | None) -> dict[str, int]:
    """Validate an SP spread against the Champions limits; raises SPError."""
    s = normalize_sp(sp)
    bad = [k for k, v in s.items() if v < 0 or v > SP_STAT_MAX]
    if bad:
        raise SPError(f"SP must be between 0 and {SP_STAT_MAX} per stat: {bad}")
    total = sum(s.values())
    if total > SP_TOTAL_MAX:
        raise SPError(f"total SP {total} exceeds {SP_TOTAL_MAX}")
    return s


def calc_stat(stat: str, base: int, sp: int = 0, nature: str | None = None) -> int:
    if stat == "hp":
        return 1 if base == 1 else base + sp + 75
    raw = base + sp + 20
    m = nature_multiplier(nature, stat)
    if m == 1.1:
        return (raw * 110) // 100
    if m == 0.9:
        return (raw * 90) // 100
    return raw


def calc_stats(base_stats: dict, sp: dict | None = None, nature: str | None = None,
               validate: bool = True) -> dict[str, int]:
    s = validate_sp(sp) if validate else normalize_sp(sp)
    return {k: calc_stat(k, base_stats[k], s[k], nature) for k in STAT_KEYS}


# --------------------------------------------------------------------------------------
# Stat stages
# --------------------------------------------------------------------------------------
def stage_multiplier(stage: int) -> tuple[int, int]:
    stage = max(-6, min(6, stage))
    return (2 + stage, 2) if stage >= 0 else (2, 2 - stage)


def apply_stage(stat: int, stage: int) -> int:
    num, den = stage_multiplier(stage)
    return (stat * num) // den


# --------------------------------------------------------------------------------------
# Verification helpers
# --------------------------------------------------------------------------------------
@dataclass
class StatCheck:
    stat: str
    expected: int
    observed: int | None
    ok: bool | None
    possible_sp: list[int]


def infer_sp(stat: str, base: int, observed: int, nature: str | None) -> list[int]:
    """All SP values (0..32) that produce ``observed`` for this stat."""
    return [sp for sp in range(SP_STAT_MAX + 1) if calc_stat(stat, base, sp, nature) == observed]


def verify_against_game(base_stats: dict, sp: dict, nature: str | None, observed: dict) -> list[StatCheck]:
    """Compare calculated stats with stats read from the game screen.

    ``observed`` may contain a subset of stats. Mismatches indicate either an input
    error (wrong SP / nature) or a specification difference that must be investigated.
    """
    calc = calc_stats(base_stats, sp, nature, validate=False)
    out = []
    for k in STAT_KEYS:
        obs = observed.get(k)
        ok = None if obs is None else obs == calc[k]
        out.append(StatCheck(k, calc[k], obs, ok,
                             infer_sp(k, base_stats[k], obs, nature) if obs is not None else []))
    return out


def speed_tiers(base_speed: int) -> dict[str, int]:
    """Common speed benchmarks for a base speed at Lv50."""
    return {
        "最速(+S 32)": calc_stat("spe", base_speed, 32, "jolly"),
        "準速(S 32)": calc_stat("spe", base_speed, 32, None),
        "無振り(S 0)": calc_stat("spe", base_speed, 0, None),
        "最遅(-S 0)": calc_stat("spe", base_speed, 0, "brave"),
    }


def sp_to_ev(sp: int) -> int:
    """Equivalent EVs for reference (HOME conversion): 0 -> 0, n -> 4 + 8(n-1)."""
    return 0 if sp <= 0 else 4 + 8 * (sp - 1)


def ev_to_sp(ev: int) -> int:
    """HOME transfer rule: first SP costs 4 EVs, each further SP 8 EVs (clamped to 32)."""
    if ev < 4:
        return 0
    return min(SP_STAT_MAX, 1 + (ev - 4) // 8)
