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


def _nature_class(nature: str | None) -> tuple[str | None, str | None]:
    plus, minus = NATURES.get((nature or "").lower(), (None, None))
    return (None, None) if plus == minus else (plus, minus)


def _class_rep(cls: tuple[str | None, str | None], prefer: str | None = None) -> str:
    """One nature id for a (raised, lowered) pair; neutral natures all behave alike."""
    if prefer and _nature_class(prefer) == cls:
        return prefer.lower()
    if cls == (None, None):
        return "serious"
    return next(n for n, pm in NATURES.items() if pm == cls)


def infer_nature_sp(base_stats: dict, observed: dict | None = None, up: str | None = None,
                    down: str | None = None, neutral: bool = False, nature: str | None = None,
                    sp: dict | None = None) -> dict:
    """Work out the nature (and SP) of a Pokémon from a summary screen.

    Inputs are what was read off the screen, any of which may be missing:
    ``up``/``down`` - the stats marked as raised / lowered (``neutral`` = no marks at all);
    ``nature`` - a nature id from the nature name shown; ``observed`` - the six stat values;
    ``sp`` - the SP numbers. The marks are the claim, the name the fallback; the stat values
    are used to check the claim or, when there is none, to decide it. Natures with the same
    effect on stats count as one (all neutral natures are equal).

    Returns nature (id or None), source ("marks" | "name" | "stats" | None), verified
    (True/False when all six stats were given, else None), name_conflict, stats_natures
    (natures that reproduce the stats), sp (the spread to use), sp_from_stats,
    sp_mismatch (stats where the SP read disagrees with the stat value) and sp_ambiguous
    (stats where several SP values give the same stat and no SP was read).
    """
    marks = (up, down) if up and down and up != down else (None, None) if neutral else None
    named = _nature_class(nature) if nature and nature.lower() in NATURES else None
    out = {"nature": None, "source": None, "verified": None, "name_conflict": bool(marks and named and marks != named),
           "stats_natures": [], "sp": dict(sp) if sp else None, "sp_from_stats": False,
           "sp_mismatch": [], "sp_ambiguous": []}
    claim, out["source"] = (marks, "marks") if marks else (named, "name") if named else (None, None)

    fits = {}
    if observed and all(isinstance(observed.get(k), int) for k in STAT_KEYS):
        classes = []
        for n in NATURES:
            c = _nature_class(n)
            if c not in classes:
                classes.append(c)
        for c in classes:
            rep = _class_rep(c)
            spread, ok, mism, amb = {}, True, [], []
            for k in STAT_KEYS:
                opts = infer_sp(k, base_stats[k], observed[k], rep)
                if not opts:
                    ok = False
                    break
                if sp and sp.get(k) in opts:
                    spread[k] = sp[k]
                else:
                    spread[k] = opts[0]
                    if sp and sp.get(k) is not None:
                        mism.append(k)
                    elif len(opts) > 1:
                        amb.append(k)
            if ok and sum(spread.values()) <= SP_TOTAL_MAX:
                fits[c] = (spread, mism, amb)
        out["stats_natures"] = [_class_rep(c) for c in fits]
        if claim is None and len(fits) == 1:
            claim, out["source"] = next(iter(fits)), "stats"
        out["verified"] = claim in fits if claim is not None else False
        if claim in fits:
            spread, mism, amb = fits[claim]
            out["sp_from_stats"] = not sp or bool(mism)
            out["sp"], out["sp_mismatch"], out["sp_ambiguous"] = spread, mism, amb
    if claim is not None:
        out["nature"] = _class_rep(claim, nature)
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
