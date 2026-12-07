"""Browser app API (pcbi.webapi): JSON-in/JSON-out wrappers used by webapp/ through Pyodide."""
import json
import sqlite3

import pytest

from pcbi import config, webapi


def call(name, *args):
    return json.loads(webapi.call(name, json.dumps(list(args))))


@pytest.fixture(scope="module")
def meta(tmp_path_factory):
    """Export the game DB the way scripts/build_webapp.py does, then boot through init_json."""
    src = sqlite3.connect(config.DB_PATH)
    schema = [r[0] for r in src.execute(
        "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' "
        "ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END, name")]
    tables = {}
    for (name,) in src.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        cur = src.execute(f'SELECT * FROM "{name}"')
        tables[name] = {"cols": [d[0] for d in cur.description], "rows": [list(r) for r in cur]}
    counts = {n: len(t["rows"]) for n, t in tables.items()}
    d = tmp_path_factory.mktemp("web")
    (d / "db.json").write_text(json.dumps({"schema": schema, "tables": tables}), encoding="utf-8")
    m = call("init_json", str(d / "db.json"), str(d / "web.sqlite"))
    back = sqlite3.connect(d / "web.sqlite")
    for n, c in counts.items():
        assert back.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] == c, n
    return m


def test_init_metadata(meta):
    assert meta["regulation"]["id"] and meta["snapshot"]
    names = {s["name"] for s in meta["species"]}
    assert "ガブリアス" in names
    assert any(i["name"] == "こだわりスカーフ" for i in meta["items"])
    assert meta["moves"]["earthquake"]["name"] == "じしん"
    assert meta["natures"][0]["id"] and meta["types"]["Dragon"] == "ドラゴン"
    assert meta["sources"]


def test_sets_stats_damage(meta):
    s = call("likely_set", "garchomp", {})
    assert s["moves"] and sum(s["sp"].values()) <= 66
    st = call("stats", s)
    assert st["sp_error"] is None and st["stats"]["hp"] > 100
    assert "earthquake" in call("learnset", "garchomp")
    d = call("damage", s, call("likely_set", "primarina", {}), {}, {"hp": 50}, {"weather": "Rain"})
    eq = next(r for r in d["forward"] if r["move"] == "じしん")
    assert 0 < eq["min_pct"] <= eq["max_pct"] and len(eq["rolls"]) == 16 and 0 <= eq["ko1"] <= 1
    assert d["back"]
    assert call("resolve", "species", "ガブリアス") == "garchomp"


def test_team_selection_battle_review(meta):
    team = [call("likely_set", x, {}) for x in ("garchomp", "primarina", "kingambit", "dragonite", "gholdengo", "rotomwash")]
    assert call("check_team", team) == []
    ev = call("evaluate", team, "balance")
    assert 0 <= ev["total"] <= 100 and set(ev["scores"]) >= {"meta", "type"}
    opp = ["greninja", "cinderace", "incineroar", "hippowdon", "mimikyu", "salamence"]
    sel = call("selection", team, opp, {})
    assert len(sel["trios"]) == 10 and abs(sum(t["p"] for t in sel["opp_trios"]) - 1) < 1e-3
    assert sel["store"]["top"][0]["lead_id"] in sel["store"]["top"][0]["species"]
    st = call("battle_start", team[:3], opp, "greninja")
    assert call("battle_validate", st) == []
    st = call("battle_set_hp", st, "opp", st["opp"]["active"], 60)
    assert st["opp"]["team"][st["opp"]["active"]]["hp_pct"] == 60
    rep = {"recommended": "move:earthquake", "value": 0.6,
           "options": [{"key": "move:earthquake", "label": "じしん", "kind": "attack", "score": 0.6, "likely": 0.6, "worst": 0.5, "reasons": [], "risks": []},
                       {"key": "switch:1", "label": "交代", "kind": "switch", "score": 0.3, "likely": 0.3, "worst": 0.2, "reasons": [], "risks": []}],
           "unranked": [], "opp_expected": [], "assumptions": []}
    st = call("battle_next_turn", st, "switch:1", "なみのり", ["crit_received"], rep)
    assert st["turn"] == 2 and "surf" in st["opp"]["team"][st["opp"]["active"]]["moves"]
    battle = {"result": "loss", "my_pick": [s["species"] for s in team[:3]], "opp_pick": ["greninja"],
              "selection": sel["store"], "turns": [{k: t.get(k) for k in ("turn", "my_action", "events", "recommendation")} for t in st["log"]]}
    rv = call("review", battle)
    assert rv["turns"][0]["verdict"] == "疑問手"
    assert any("急所" in x[1] for x in rv["luck_against"])


def test_lookup_and_meta(meta):
    d = call("species_detail", "garchomp")
    assert d["name"] == "ガブリアス" and d["sets"]
    assert call("search_moves", "じしん")
    mo = call("meta_overview")
    assert mo["ranking"][0]["rank"] == 1 and mo["attacking"]
    assert call("counters", "garchomp")
    r = call("set_regulation", meta["regulation"]["id"])
    assert "garchomp" in r["legal"]


def test_infer_stats_from_summary_screen(meta):
    # values read off a real Volcarona summary screen (H192 A72 B128 C157 D125 S120, 能力補正 ずぶとい)
    seen = {"hp": 192, "atk": 72, "def": 128, "spa": 157, "spd": 125, "spe": 120}
    r = call("infer_stats", "volcarona", seen, "def", "atk")
    assert r["nature"] == "bold" and r["verified"] is True
    assert r["sp"] == {"hp": 32, "atk": 0, "def": 32, "spa": 2, "spd": 0, "spe": 0}


def test_stat_values_tell_regional_forms_apart(meta):
    # a real summary screen: キュウコン（アローラのすがた）H150 A78 B104 C133 D120 S161, SP 2/0/0/32/0/32, ずぶとい.
    # The name at the top of that screen is just キュウコン, so the stats must separate it from the Kanto form.
    seen = {"hp": 150, "atk": 78, "def": 104, "spa": 133, "spd": 120, "spe": 161}
    alola = call("infer_stats", "ninetalesalola", seen, "def", "atk")
    assert alola["verified"] is True and alola["nature"] == "bold"
    assert alola["sp"] == {"hp": 2, "atk": 0, "def": 0, "spa": 32, "spd": 0, "spe": 32}
    assert call("infer_stats", "ninetales", seen, "def", "atk")["verified"] is False
