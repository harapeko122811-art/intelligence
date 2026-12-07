"""Unit tests with hand-verified values for the stat / type / damage engines."""
import math

import pytest

from pcbi import damage_calculator as dc
from pcbi import stat_calculator as st
from pcbi import type_analyzer as ta
from pcbi.models import BattleMon, Field, PokemonSet, SideState


# ------------------------------------------------------------------ stats / SP
def test_stat_formula_matches_level50_iv31_formula():
    # Champions SP formula equals the classic Lv50 formula with IV31 and EV = 4 + 8(SP-1)
    for base in (1 + 5, 45, 80, 100, 130, 150):
        for sp in range(0, 33):
            ev = st.sp_to_ev(sp)
            classic_hp = math.floor((2 * base + 31 + ev // 4) * 50 / 100) + 60
            classic = math.floor((2 * base + 31 + ev // 4) * 50 / 100) + 5
            assert st.calc_stat("hp", base, sp) == classic_hp
            assert st.calc_stat("atk", base, sp) == classic
            assert st.calc_stat("atk", base, sp, "adamant") == math.floor(classic * 1.1)
            assert st.calc_stat("atk", base, sp, "modest") == math.floor(classic * 0.9)


def test_known_stats_garchomp():
    # Garchomp 108/130/95/80/85/102, Jolly, 32 Atk / 32 Spe / 2 HP
    s = st.calc_stats({"hp": 108, "atk": 130, "def": 95, "spa": 80, "spd": 85, "spe": 102},
                      {"hp": 2, "atk": 32, "spe": 32}, "jolly")
    assert s == {"hp": 185, "atk": 182, "def": 115, "spa": 90, "spd": 105, "spe": 169}


def test_shedinja_hp_is_one():
    assert st.calc_stat("hp", 1, 32) == 1


def test_sp_limits():
    st.validate_sp({"hp": 32, "atk": 32, "spe": 2})
    with pytest.raises(st.SPError):
        st.validate_sp({"hp": 33})
    with pytest.raises(st.SPError):
        st.validate_sp({"hp": 32, "atk": 32, "spe": 3})
    with pytest.raises(st.SPError):
        st.validate_sp({"hp": -1})


def test_ev_sp_conversion():
    assert st.ev_to_sp(0) == 0 and st.ev_to_sp(4) == 1 and st.ev_to_sp(12) == 2
    assert st.ev_to_sp(252) == 32 and st.ev_to_sp(508) == 32
    assert st.sp_to_ev(32) == 252


def test_verify_against_game_infers_sp():
    base = {"hp": 108, "atk": 130, "def": 95, "spa": 80, "spd": 85, "spe": 102}
    chk = {c.stat: c for c in st.verify_against_game(base, {"spe": 32}, "jolly", {"spe": 169, "atk": 150})}
    assert chk["spe"].ok is True
    assert chk["atk"].ok is True  # 0 SP Atk, Jolly is neutral on Atk: 130+0+20 = 150
    assert chk["hp"].ok is None


def test_stage_multipliers():
    assert st.apply_stage(100, 1) == 150 and st.apply_stage(100, 2) == 200 and st.apply_stage(100, 6) == 400
    assert st.apply_stage(100, -1) == 66 and st.apply_stage(100, -2) == 50 and st.apply_stage(100, -6) == 25


# ------------------------------------------------------------------ types
def test_type_chart_basics(gd):
    assert gd.effectiveness("Ground", ["Flying"]) == 0
    assert gd.effectiveness("Ice", ["Dragon", "Ground"]) == 4
    assert gd.effectiveness("Fire", ["Water", "Rock"]) == 0.25
    assert gd.effectiveness("Fairy", ["Dragon"]) == 2
    assert gd.effectiveness("Ghost", ["Normal"]) == 0
    assert len(gd.types) == 18


def test_defensive_profile_with_ability(gd):
    p = ta.defensive_profile(gd, ("Steel", "Flying"), None)
    assert p["Fire"] == 2 and p["Electric"] == 2 and p["Ground"] == 0 and p["Poison"] == 0
    p2 = ta.defensive_profile(gd, ("Ghost", "Dragon"), "levitate")
    assert p2["Ground"] == 0


# ------------------------------------------------------------------ damage
def _mon(gd, sid, sp, nature, ability, item=None, **kw):
    return BattleMon.from_set(gd, PokemonSet(sid, ability, item, nature, sp), **kw)


def test_hand_computed_damage(gd):
    """Garchomp (Atk 182) Earthquake vs Primarina (HP 187 / Def 114), no modifiers.

    base = floor(floor(22*100*182/114)/50)+2 = floor(3512/50)+2 = 72
    roll i: floor(72*(85+i)/100) -> STAB 1.5 (pokeRound) -> x1 effectiveness
    """
    a = _mon(gd, "garchomp", {"hp": 2, "atk": 32, "spe": 32}, "jolly", "roughskin")
    d = _mon(gd, "primarina", {"hp": 32, "def": 20, "spa": 14}, "modest", "torrent")
    assert a.stats["atk"] == 182 and d.stats["def"] == 114 and d.stats["hp"] == 187
    r = dc.calculate(gd, a, d, "earthquake")
    base = math.floor(math.floor(22 * 100 * 182 / 114) / 50) + 2
    exp = []
    for i in range(16):
        x = math.floor(base * (85 + i) / 100)
        x = dc.poke_round(x * 6144 / 4096)
        exp.append(x)
    assert r.rolls == exp
    assert r.min == exp[0] and r.max == exp[-1]


def test_immunities(gd):
    a = _mon(gd, "garchomp", {"atk": 32}, "jolly", "roughskin")
    rotom = _mon(gd, "rotomwash", {"hp": 32}, "bold", "levitate")
    assert dc.calculate(gd, a, rotom, "earthquake").immune_reason == "ふゆう"
    corv = _mon(gd, "corviknight", {}, "impish", "pressure")
    assert dc.calculate(gd, a, corv, "earthquake").immune_reason == "タイプ相性"
    gengar = _mon(gd, "gengar", {}, "timid", "cursedbody")
    assert dc.calculate(gd, gengar, a, "shadowball").immune_reason is None


def test_ko_probability_and_text(gd):
    a = _mon(gd, "garchomp", {"atk": 32}, "adamant", "roughskin", "choiceband")
    d = _mon(gd, "gengar", {}, "timid", "cursedbody")
    r = dc.calculate(gd, a, d, "earthquake")
    assert r.ko_chance(1) == 1.0 and r.ko_text() == "確定1発"


def test_multihit_distribution(gd):
    a = _mon(gd, "garchomp", {"atk": 32}, "jolly", "roughskin")
    d = _mon(gd, "primarina", {"hp": 32}, "bold", "torrent")
    # Scale Shot vs Fairy is immune; use a neutral target
    d2 = _mon(gd, "corviknight", {"hp": 32}, "impish", "pressure")
    r = dc.calculate(gd, a, d2, "scaleshot")
    assert r.hit_distribution == {2: 0.35, 3: 0.35, 4: 0.15, 5: 0.15}
    assert r.min == 2 * min(r.rolls) and r.max == 5 * max(r.rolls)
    assert abs(sum(r.damage_distribution().values()) - 1) < 1e-9
    assert dc.calculate(gd, a, d, "scaleshot").immune_reason == "タイプ相性"


def test_screens_and_crit(gd):
    a = _mon(gd, "garchomp", {"atk": 32}, "jolly", "roughskin")
    d = _mon(gd, "kingambit", {"hp": 32}, "adamant", "supremeoverlord")
    plain = dc.calculate(gd, a, d, "earthquake")
    refl = dc.calculate(gd, a, d, "earthquake", Field(defender_side=SideState(reflect=True)))
    crit = dc.calculate(gd, a, d, "earthquake", Field(defender_side=SideState(reflect=True)), dc.MoveContext(is_crit=True))
    assert max(refl.rolls) < max(plain.rolls)
    assert max(crit.rolls) > max(plain.rolls)  # crit ignores reflect and multiplies by 1.5


def test_speed_paralysis_scarf_tailwind(gd):
    m = _mon(gd, "garchomp", {"spe": 32}, "jolly", "roughskin")
    assert dc.final_speed(m, Field(), False) == 169
    m.item = "choicescarf"
    assert dc.final_speed(m, Field(), False) == 253
    m.item = None
    m.status = "par"
    assert dc.final_speed(m, Field(), False) == 84
    m.status = None
    assert dc.final_speed(m, Field(), True) == 338


def test_mega_evolution_stats(gd):
    s = PokemonSet("garchomp", "roughskin", "garchompite", "jolly", {"hp": 2, "atk": 32, "spe": 32})
    m = BattleMon.from_set(gd, s, mega=True)
    assert m.species.id == "garchompmega"
    assert m.ability == gd.resolve("ability", gd.species["garchompmega"].abilities["0"])
    assert m.stats["hp"] == 185


def test_hit_chance(gd):
    a = _mon(gd, "garchomp", {}, "jolly", "roughskin")
    d = _mon(gd, "kingambit", {}, "adamant", "supremeoverlord")
    assert dc.hit_chance(gd.moves["stoneedge"], a, d) == 0.8
    a.boosts["accuracy"] = 1
    assert abs(dc.hit_chance(gd.moves["stoneedge"], a, d) - 1.0) < 1e-9
    assert dc.hit_chance(gd.moves["swift"], a, d) == 1.0
