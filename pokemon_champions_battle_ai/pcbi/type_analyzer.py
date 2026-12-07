"""Type matchup analysis (type_analyzer)."""
from __future__ import annotations

from typing import Iterable, Optional

from .gamedata import GameData

TYPE_JA = {
    "Normal": "ノーマル", "Fire": "ほのお", "Water": "みず", "Electric": "でんき", "Grass": "くさ", "Ice": "こおり",
    "Fighting": "かくとう", "Poison": "どく", "Ground": "じめん", "Flying": "ひこう", "Psychic": "エスパー",
    "Bug": "むし", "Rock": "いわ", "Ghost": "ゴースト", "Dragon": "ドラゴン", "Dark": "あく", "Steel": "はがね",
    "Fairy": "フェアリー",
}

# Abilities that change how a Pokémon takes damage from a type (for *profiles* only;
# exact damage always goes through damage_calculator).
ABILITY_TYPE_MODS = {
    "levitate": {"Ground": 0.0}, "eelevate": {"Ground": 0.0}, "flashfire": {"Fire": 0.0},
    "waterabsorb": {"Water": 0.0}, "stormdrain": {"Water": 0.0}, "dryskin": {"Water": 0.0, "Fire": 1.25},
    "voltabsorb": {"Electric": 0.0}, "lightningrod": {"Electric": 0.0}, "motordrive": {"Electric": 0.0},
    "sapsipper": {"Grass": 0.0}, "eartheater": {"Ground": 0.0}, "thickfat": {"Fire": 0.5, "Ice": 0.5},
    "heatproof": {"Fire": 0.5}, "waterbubble": {"Fire": 0.5}, "purifyingsalt": {"Ghost": 0.5},
    "fluffy": {"Fire": 2.0},
}
FILTER_LIKE = {"filter", "solidrock", "prismarmor"}


def ja(t: str) -> str:
    return TYPE_JA.get(t, t)


def effectiveness(gd: GameData, atk_type: str, def_types: Iterable[str]) -> float:
    return gd.effectiveness(atk_type, def_types)


def defensive_profile(gd: GameData, types: Iterable[str], ability: Optional[str] = None) -> dict[str, float]:
    types = tuple(types)
    prof = {}
    for t in gd.types:
        m = gd.effectiveness(t, types)
        if ability in ABILITY_TYPE_MODS and t in ABILITY_TYPE_MODS[ability]:
            mod = ABILITY_TYPE_MODS[ability][t]
            m = 0.0 if mod == 0 else m * mod
        if ability in FILTER_LIKE and m > 1:
            m *= 0.75
        if ability == "wonderguard" and m <= 1:
            m = 0.0
        prof[t] = m
    return prof


def weaknesses(gd: GameData, types, ability=None) -> dict[str, float]:
    return {t: m for t, m in defensive_profile(gd, types, ability).items() if m > 1}


def resistances(gd: GameData, types, ability=None) -> dict[str, float]:
    return {t: m for t, m in defensive_profile(gd, types, ability).items() if m < 1}


def best_effectiveness(gd: GameData, attack_types: Iterable[str], def_types: Iterable[str]) -> float:
    vals = [gd.effectiveness(t, def_types) for t in attack_types]
    return max(vals) if vals else 0.0


def coverage(gd: GameData, attack_types: Iterable[str]) -> dict[str, float]:
    """Best multiplier this set of attacking types achieves against every single and dual type."""
    attack_types = list(attack_types)
    out = {}
    combos = [(t,) for t in gd.types] + [(a, b) for i, a in enumerate(gd.types) for b in gd.types[i + 1:]]
    for c in combos:
        out["/".join(c)] = best_effectiveness(gd, attack_types, c)
    return out


def team_defense_matrix(gd: GameData, members: list[tuple[str, tuple, Optional[str]]]) -> dict[str, dict[str, float]]:
    """{attacking type: {member name: multiplier}} for a team (name, types, ability)."""
    return {t: {name: defensive_profile(gd, types, ab)[t] for name, types, ab in members} for t in gd.types}


def team_type_summary(gd: GameData, members: list[tuple[str, tuple, Optional[str]]]) -> list[dict]:
    """Per attacking type: number of weak / resisting / immune members and flags."""
    rows = []
    for t, per in team_defense_matrix(gd, members).items():
        weak = [n for n, m in per.items() if m > 1]
        quad = [n for n, m in per.items() if m >= 4]
        resist = [n for n, m in per.items() if 0 < m < 1]
        immune = [n for n, m in per.items() if m == 0]
        rows.append({"type": t, "type_ja": ja(t), "weak": len(weak), "quad": len(quad), "resist": len(resist),
                     "immune": len(immune), "weak_members": weak, "resist_members": resist + immune,
                     "unanswered": len(weak) >= 2 and not resist and not immune})
    return rows
