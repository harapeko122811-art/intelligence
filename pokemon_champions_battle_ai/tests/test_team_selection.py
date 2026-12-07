"""Team evaluation, building and 3-of-6 selection."""
import pytest

from pcbi import regulation_manager as rm
from pcbi.selection_optimizer import analyze, meta_selection
from pcbi.team_builder import BuildRequest, Builder
from pcbi.team_evaluator import compare_variants, describe_member, evaluate_team
from pcbi.models import PokemonSet

TEAM = ["garchomp", "primarina", "kingambit", "dragonite", "gholdengo", "rotomwash"]
OPP = ["greninja", "cinderace", "golisopod", "heatran", "latios", "salamence"]


@pytest.fixture(scope="module")
def team(mkset):
    return [mkset(s) for s in TEAM]


def test_describe_member_roles(gd, team):
    m = describe_member(gd, team[2])  # Kingambit with Swords Dance
    assert m.setup_moves and m.priority_moves


def test_evaluate_team_scores(gd, conn, team, pred, snap):
    rep = evaluate_team(gd, conn, team, "balance", pred, snap.id, 10)
    assert 0 <= rep.total <= 100
    assert set(rep.scores) == {"type", "offense", "defense", "speed", "synergy", "meta"}
    assert all(0 <= v <= 100 for v in rep.scores.values())
    assert len(rep.type_rows) == 18


def test_selection_analysis(gd, conn, team, pred, snap):
    res = analyze(gd, conn, team, OPP, snap.id, predictor=pred, max_opp_trios=4)
    assert len(res.trios) == 20
    scores = [t.score for t in res.trios]
    assert scores == sorted(scores, reverse=True)
    assert abs(sum(p for _, p in res.opp_trios) - 1) < 1e-3
    top = res.trios[0]
    assert top.lead in top.names
    assert all(0 <= t.worst <= t.expected + 1e-9 <= 1 + 1e-9 for t in res.trios)
    assert res.assumptions  # assumptions must be reported


def test_selection_known_info_is_used(gd, conn, team, pred, snap):
    res = analyze(gd, conn, team, OPP, snap.id, known={"heatran": {"item": "choicescarf"}}, predictor=pred,
                  max_opp_trios=2)
    heatran = res.opp_sets[OPP.index("heatran")]
    assert all(s.item == "choicescarf" for s, _, _ in heatran)


def test_meta_selection(gd, conn, team, pred, snap):
    out = meta_selection(gd, conn, team, snap.id, pred, 8)
    assert len(out) == 20 and out[0][1] >= out[-1][1]


def test_builder_respects_rules(gd, conn, pred, snap):
    b = Builder(gd, conn, snap.id, pred)
    props = b.build(BuildRequest("balance", core=["garchomp"], exclude=["primarina"], n_proposals=1, pool_size=14,
                                 n_threats=6))
    assert len(props) == 1
    t = props[0].team
    assert len(t) == 6
    assert t[0].species == "garchomp"
    assert "primarina" not in [s.species for s in t]
    reg = rm.get_regulation(conn)
    errs = rm.check_team(reg, gd, t)
    assert errs == [], errs
    assert props[0].win_routes or props[0].loss_routes


def test_compare_variants(gd, conn, team, pred, snap):
    base = team[0]
    alt = PokemonSet(base.species, base.ability, "choicescarf", base.nature, base.sp, base.moves)
    res = compare_variants(gd, conn, [("基準", base), ("スカーフ", alt)], pred, snap.id, 6)
    assert {r["案"] for r in res["rows"]} == {"基準", "スカーフ"}
    assert len(res["threats"]) == 6
