"""Battle state, action analysis, history and post-battle review."""
import pytest

from pcbi import battle_history as bh
from pcbi import result_analyzer as ra
from pcbi.action_analyzer import ActionAnalyzer, analyze
from pcbi.battle_state_manager import BattleState

OPP = ["garchomp", "greninja", "cinderace", "gholdengo", "rotomwash", "incineroar"]


@pytest.fixture()
def state(gd, mkset):
    mine = [mkset(x) for x in ("kingambit", "primarina", "dragonite")]
    return BattleState.start(gd, mine, OPP, 0, "garchomp", "M-D")


def test_state_roundtrip_and_hp(state, gd):
    m = state.me.active_mon()
    assert m.max_hp and m.hp_abs == m.max_hp
    m.set_hp(abs_hp=m.max_hp // 2)
    assert abs(m.hp_pct - 50) < 1
    m.set_hp(pct=25)
    assert m.hp_abs == round(m.max_hp * 0.25)
    d = state.to_dict()
    s2 = BattleState.from_dict(d)
    assert s2.to_dict() == d
    assert state.validate(gd) == []


def test_unknowns_stay_unknown(state):
    opp = state.opp.active_mon()
    assert opp.item is None and not opp.item_known and opp.moves == []
    assert opp.known_info() == {}
    state.reveal("opp", move="earthquake", item="focussash")
    assert opp.known_info() == {"item": "focussash", "moves": ["earthquake"]}


def test_validate_flags_problems(state, gd):
    state.me.active_mon().boosts["atk"] = 9
    state.opp.team[0].revealed = state.opp.team[1].revealed = state.opp.team[2].revealed = state.opp.team[3].revealed = True
    w = "\n".join(state.validate(gd))
    assert "ランクが範囲外" in w and "4体以上" in w


def test_switch_resets_boosts(state):
    state.me.active_mon().boosts["atk"] = 2
    state.set_my_active(1)
    assert state.me.team[0].boosts["atk"] == 0
    with pytest.raises(ValueError):
        state.me.team[2].set_hp(0)
        state.set_my_active(2)


def test_obvious_ko_is_recommended(gd, conn, state):
    # opponent Garchomp at 5 % HP: an attack that KOs must be preferred over setup / switching
    state.opp.active_mon().set_hp(5)
    rep = analyze(gd, conn, state)
    assert rep.recommended.kind == "attack"
    assert rep.recommended.score >= max(o.score for o in rep.options) - 1e-9
    assert rep.text().startswith("【推奨行動】")
    for section in ("【推奨理由】", "【相手の想定行動】", "【別の選択肢】", "【危険性】", "【次ターンの展望】"):
        assert section in rep.text()
    assert rep.assumptions and rep.my_attacks and rep.opp_attacks


def test_choice_lock_limits_moves(gd, conn, mkset):
    mine = [mkset("gholdengo"), mkset("primarina"), mkset("kingambit")]
    assert mine[0].item and gd.items[mine[0].item].is_choice
    st = BattleState.start(gd, mine, OPP, 0, "garchomp")
    st.reveal("me", move=mine[0].moves[0])
    rep = analyze(gd, conn, st)
    moves = [o for o in rep.options if o.key.startswith("move:")]
    assert len(moves) == 1 and moves[0].key == f"move:{mine[0].moves[0]}"


def test_speed_range_is_fact(gd, conn, state):
    rep = analyze(gd, conn, state)
    rng = rep.speed["opp_range"]
    assert rng["min"] < rng["max"] < rng["max_scarf"]


def test_replacement_after_faint(gd, conn, state):
    state.me.active_mon().set_hp(0)
    rep = analyze(gd, conn, state)
    assert all(o.kind == "switch" for o in rep.options) and len(rep.options) == 2


def test_history_and_review(tmp_path, gd, conn, state):
    h = bh.connect(tmp_path / "h.sqlite")
    my = [m.to_set() for m in state.me.team]
    tid = bh.save_team(h, "t", my, "M-D")
    assert [s.species for s in bh.load_team(h, tid)] == [s.species for s in my]
    bid = bh.start_battle(h, my, OPP, regulation="M-D", team_id=tid, my_pick=[s.species for s in my])
    rec_good = {"recommended": "move:a", "value": 0.6, "options": [
        {"key": "move:a", "label": "A", "kind": "attack", "score": 0.6, "likely": 0.6, "worst": 0.5},
        {"key": "move:b", "label": "B", "kind": "attack", "score": 0.3, "likely": 0.3, "worst": 0.2}], "unranked": []}
    bh.record_turn(h, bid, 1, my_action="move:a", events=["crit_received"], recommendation=rec_good)
    bh.record_turn(h, bid, 2, my_action="move:b", recommendation={**rec_good, "value": 0.2})
    bh.record_turn(h, bid, 3, my_action="move:a")
    bh.finish_battle(h, bid, "loss")
    rv = ra.review_battle(bh.load_battle(h, bid))
    v = {t.turn: t.verdict for t in rv.turns}
    assert v[1] == "最善手" and v[2] == "疑問手" and v[3].startswith("評価なし")
    # the critical hit is luck, not a mistake
    assert rv.luck_against == [(1, "相手の急所")]
    assert [m.turn for m in rv.mistakes] == [2]
    assert rv.turning_points and rv.turning_points[0]["turn"] == 1
    assert bh.stats(h)["battles"] == 1
    bh.delete_battle(h, bid)
    assert bh.list_battles(h) == []


def test_loss_without_mistakes_is_not_blamed(tmp_path, gd, state):
    h = bh.connect(tmp_path / "h2.sqlite")
    my = [m.to_set() for m in state.me.team]
    bid = bh.start_battle(h, my, OPP)
    rec = {"recommended": "move:a", "value": 0.7, "options": [
        {"key": "move:a", "label": "A", "kind": "attack", "score": 0.7, "likely": 0.7, "worst": 0.6}], "unranked": []}
    bh.record_turn(h, bid, 1, my_action="move:a", events=["miss_mine"], recommendation=rec)
    bh.finish_battle(h, bid, "loss")
    rv = ra.review_battle(bh.load_battle(h, bid))
    assert not rv.mistakes
    assert any("判断ミスは見つかりません" in s for s in rv.summary)


def test_report_to_dict_roundtrip(gd, conn, state):
    rep = analyze(gd, conn, state)
    d = bh.report_to_dict(rep)
    import json
    json.dumps(d)
    assert d["recommended"] == rep.recommended.key and len(d["options"]) == len(rep.options)
