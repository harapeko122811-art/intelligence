"""Nature / SP inference from a summary screenshot (stat_calculator.infer_nature_sp).

The fixture is a real summary screen: Volcarona (base 85/60/65/135/105/100) shown with
H192 A72 B128 C157 D125 S120, SP 32/0/32/2/0/0, raised defence, lowered attack, 能力補正 ずぶとい.
"""
from pcbi.stat_calculator import infer_nature_sp

BASE = {"hp": 85, "atk": 60, "def": 65, "spa": 135, "spd": 105, "spe": 100}
SEEN = {"hp": 192, "atk": 72, "def": 128, "spa": 157, "spd": 125, "spe": 120}
SP = {"hp": 32, "atk": 0, "def": 32, "spa": 2, "spd": 0, "spe": 0}


def test_marks_give_the_nature_and_stats_confirm_it():
    r = infer_nature_sp(BASE, SEEN, up="def", down="atk", sp=SP)
    assert r["nature"] == "bold" and r["source"] == "marks" and r["verified"] is True
    assert r["sp"] == SP and not r["sp_from_stats"] and r["sp_mismatch"] == []


def test_stats_alone_decide_nature_and_sp():
    r = infer_nature_sp(BASE, SEEN)
    assert r["nature"] == "bold" and r["source"] == "stats" and r["verified"] is True
    assert r["stats_natures"] == ["bold"]
    assert r["sp"] == SP and r["sp_from_stats"]


def test_name_is_used_when_there_are_no_marks():
    r = infer_nature_sp(BASE, SEEN, nature="bold", sp=SP)
    assert r["nature"] == "bold" and r["source"] == "name" and r["verified"] is True


def test_marks_that_disagree_with_stats_are_kept_but_not_verified():
    r = infer_nature_sp(BASE, SEEN, up="spa", down="atk", nature="bold", sp=SP)
    assert r["nature"] == "modest" and r["verified"] is False
    assert r["name_conflict"] and r["stats_natures"] == ["bold"]


def test_misread_sp_is_corrected_from_stats():
    r = infer_nature_sp(BASE, SEEN, up="def", down="atk", sp={**SP, "spa": 7})
    assert r["verified"] is True and r["sp"]["spa"] == 2 and r["sp_mismatch"] == ["spa"] and r["sp_from_stats"]


def test_neutral_marks_and_neutral_stats():
    seen = {"hp": 192, "atk": 80, "def": 117, "spa": 157, "spd": 125, "spe": 120}
    r = infer_nature_sp(BASE, seen, neutral=True, nature="hardy", sp=SP)
    assert r["nature"] == "hardy" and r["verified"] is True  # the name shown is kept when it fits the marks


def test_lowered_stat_can_leave_sp_ambiguous():
    # attack 80 -> x0.9: SP 0 gives 72, SP 1 gives 72 as well (81*0.9 = 72.9)
    r = infer_nature_sp(BASE, SEEN, up="def", down="atk")
    assert r["sp"]["atk"] == 0 and "atk" in r["sp_ambiguous"]


def test_without_stats_nothing_is_verified():
    r = infer_nature_sp(BASE, None, up="def", down="atk")
    assert r["nature"] == "bold" and r["verified"] is None and r["sp"] is None
