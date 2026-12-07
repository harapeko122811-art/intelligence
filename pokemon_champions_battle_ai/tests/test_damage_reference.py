"""Compare pcbi.damage_calculator with @smogon/calc (Champions) reference vectors.

Fixture generation: scripts/gen_reference_cases.py + scripts/gen_reference_vectors.js.
Cases for which the reference implementation raised an error (species newer than the
package version) are skipped and counted.
"""
import json
from pathlib import Path

import pytest

from pcbi import damage_calculator as dc
from pcbi.models import BattleMon, Field, SideState
from pcbi.stat_calculator import calc_stats

FIX = Path(__file__).parent / "fixtures" / "reference_vectors.json"


def _mon(gd, p):
    sp = gd.species[p["species_id"]]
    stats = calc_stats(sp.base_stats, p["sp"], p["nature"])
    boosts = {k: 0 for k in ("atk", "def", "spa", "spd", "spe", "accuracy", "evasion")}
    boosts.update(p.get("boosts") or {})
    return BattleMon(species=sp, stats=stats, ability=p.get("ability_id"), item=p.get("item_id"),
                     boosts=boosts, status=p.get("status"), cur_hp=p["cur_hp"])


# Moves the reference implementation does not model (it returns 0 damage); pcbi implements
# them from the move definition (Endeavor = target HP - user HP).
NOT_MODELLED_BY_REFERENCE = {"endeavor"}


def _cases():
    data = json.loads(FIX.read_text())
    return [c for c in data["cases"] if "expected" in c and c["move_id"] not in NOT_MODELLED_BY_REFERENCE]


def _first_hit(expected):
    d = expected["damage"]
    if isinstance(d, (int, float)):
        return [int(d)] * 16, None
    if d and isinstance(d[0], list):
        return d[0], d[1] if len(d) > 1 else None
    return d, None


CASES = _cases()


def test_fixture_has_enough_cases():
    assert len(CASES) >= 300


@pytest.mark.parametrize("case", CASES, ids=[f"{i}:{c['attacker']['species']}>{c['move']}>{c['defender']['species']}"
                                             for i, c in enumerate(CASES)])
def test_matches_reference(gd, case):
    a = _mon(gd, case["attacker"])
    d = _mon(gd, case["defender"])
    # stats must agree with the reference stat formula
    assert a.stats == {k: case["expected"]["attacker_stats"][k] for k in a.stats}
    assert d.stats == {k: case["expected"]["defender_stats"][k] for k in d.stats}
    s = case["field"]["defender_side"]
    f = Field(weather=case["field"]["weather"], terrain=case["field"]["terrain"],
              defender_side=SideState(reflect=s["reflect"], light_screen=s["light_screen"],
                                      aurora_veil=s["aurora_veil"], stealth_rock=s["stealth_rock"]))
    res = dc.calculate(gd, a, d, case["move_id"], f, dc.MoveContext(is_crit=case["crit"]))
    exp_first, exp_second = _first_hit(case["expected"])
    if all(x == 0 for x in exp_first):
        assert res.immune_reason or all(x == 0 for x in res.rolls), res.rolls
        return
    assert res.rolls == list(exp_first)
    if exp_second is not None and res.hit_rolls:
        assert res.hit_rolls[1] == list(exp_second)
