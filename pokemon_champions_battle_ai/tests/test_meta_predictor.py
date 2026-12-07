"""Metagame analysis and the 1v1 / 3v3 predictor."""
import pytest

from pcbi import meta_analyzer as ma
from pcbi.battle_predictor import make_cond
from pcbi.models import PokemonSet


def test_snapshot_and_ranking(conn, snap):
    assert snap is not None and snap.stat_kind == "rank_only"
    r = ma.ranking(conn, snap.id, 30)
    assert len(r) == 30
    assert [x["rank"] for x in r] == sorted(x["rank"] for x in r)


def test_rank_weight_monotone():
    assert ma.rank_weight(1) > ma.rank_weight(2) > ma.rank_weight(50) > 0


def test_likely_sets_probabilities_and_known_info(conn, gd, snap):
    c = ma.likely_sets(conn, gd, snap.id, "garchomp", 5)
    assert c and all(0 <= x.probability <= 1 for x in c)
    assert sum(x.probability for x in c) <= 1.0 + 1e-9
    assert [x.probability for x in c] == sorted((x.probability for x in c), reverse=True)
    forced = ma.likely_sets(conn, gd, snap.id, "garchomp", 3, {"item": "focussash", "moves": ["swordsdance"]})
    assert all(x.item == "focussash" and "swordsdance" in x.moves for x in forced)


def test_likely_sets_coherent_with_moves(conn, gd, snap):
    # physical attackers should not be given Sp. Atk investment / +SpA natures as the top set
    for sid in ("garchomp", "kingambit", "dragonite"):
        top = ma.likely_sets(conn, gd, snap.id, sid, 1)[0]
        phys = sum(gd.moves[m].category == "Physical" for m in top.moves if m in gd.moves)
        spec = sum(gd.moves[m].category == "Special" for m in top.moves if m in gd.moves)
        if phys and not spec:
            assert top.sp.get("spa", 0) < 16


def test_no_data_fallback_is_flagged(conn, gd, snap):
    ranked = {r["species_id"] for r in ma.ranking(conn, snap.id)}
    unranked = next(s for s in sorted(gd.species) if s not in ranked and not gd.species[s].is_mega
                    and not gd.species[s].battle_only and gd.learnset(s))
    c = ma.likely_sets(conn, gd, snap.id, unranked, 1)
    assert c and "信頼度低" in c[0].note


def test_sources_cross_check_agree(conn):
    rows = ma.cross_check_sources(conn)
    assert rows, "two independent usage sources expected"
    assert rows[0]["rank_spearman_top"] > 0.9


def test_duel_monotone_in_hp(mkset, pred):
    a, b = mkset("garchomp"), mkset("dragonite")
    ps = [pred.duel(a, b, 1.0, hp).p_win for hp in (1.0, 0.7, 0.4, 0.1)]
    assert all(y >= x - 1e-9 for x, y in zip(ps, ps[1:])), ps
    ps = [pred.duel(a, b, hp, 1.0).p_win for hp in (1.0, 0.7, 0.4, 0.1)]
    assert all(y <= x + 1e-9 for x, y in zip(ps, ps[1:])), ps


def test_duel_bounds_and_fainted(mkset, pred):
    a, b = mkset("greninja"), mkset("primarina")
    d = pred.duel(a, b)
    assert 0 <= d.p_win <= 1
    assert pred.duel(a, b, 1.0, 0.0).p_win == 1.0
    assert pred.duel(a, b, 0.0, 1.0).p_win == 0.0


def test_boost_condition_helps(mkset, pred):
    a, b = mkset("kingambit"), mkset("cinderace")
    base = pred.duel(a, b).p_win
    boosted = pred.duel(a, b, a_cond=make_cond({"atk": 2})).p_win
    assert boosted >= base
    assert make_cond({}) is None


def test_first_turn_only_moves_are_openers(gd, pred):
    # First Impression must not be usable every turn
    golisopod = PokemonSet("golisopod", "emergencyexit", None, "adamant", {"atk": 32, "hp": 32},
                           ["firstimpression"])
    target = PokemonSet("garchomp", "roughskin", None, "jolly", {"hp": 32, "def": 32}, ["earthquake"])
    d_full = pred.duel(golisopod, target)
    d_later = pred.duel(golisopod, target, 0.95, 1.0)  # not fresh: First Impression unavailable
    assert d_later.p_win <= d_full.p_win


def test_trio_value_bounds(mkset, pred):
    mine = [mkset(x) for x in ("garchomp", "greninja", "cinderace")]
    theirs = [mkset(x) for x in ("primarina", "golisopod", "dragonite")]
    v = pred.trio_value(mine, theirs)
    assert 0 <= v <= 1
    assert pred.trio_value(mine, theirs) == v  # deterministic / cached
