"""Regulation management and lookup modules."""
import shutil

import pytest

from pcbi import pokemon_database as pdb
from pcbi import regulation_manager as rm
from pcbi.data_manager import connect
from pcbi.models import PokemonSet

GOOD = PokemonSet("garchomp", "roughskin", "choicescarf", "jolly", {"hp": 2, "atk": 32, "spe": 32},
                  ["earthquake", "outrage", "stoneedge", "firefang"])


def test_current_regulation(conn):
    reg = rm.get_regulation(conn)
    assert reg.is_current and reg.team_size == 6 and reg.pick_size == 3 and reg.level == 50
    assert reg.source and reg.source["kind"]
    assert len(reg.legal_species) > 300


def test_check_team_detects_violations(gd, conn):
    reg = rm.get_regulation(conn)
    assert rm.check_team(reg, gd, [GOOD, PokemonSet("primarina", "torrent", "leftovers", "modest", {"hp": 32, "spa": 32},
                                                    ["moonblast"]), PokemonSet("kingambit", "supremeoverlord", None,
                                                                               "adamant", {}, ["suckerpunch"])]) == []
    bad = [GOOD,
           PokemonSet("garchomp", "levitate", "choicescarf", "jolly", {"atk": 40}, ["spore", "spore"])]
    errs = "\n".join(rm.check_team(reg, gd, bad))
    for frag in ("重複しています: ガブリアス", "持ち物が重複", "特性", "SP", "同じ技", "覚えません", "選出数"):
        assert frag in errs, frag


def test_banned_item_in_older_regulation(gd, conn):
    mc = rm.get_regulation(conn, "M-C")
    assert "choicespecs" in mc.banned_items
    s = PokemonSet("gholdengo", "goodasgold", "choicespecs", "modest", {"spa": 32}, ["makeitrain"])
    assert any("持ち物" in e for e in rm.check_team(mc, gd, [s]))
    assert not any("持ち物" in e for e in rm.check_team(rm.get_regulation(conn, "M-D"), gd, [s]))


def test_mega_forms_follow_base_legality(gd, conn):
    reg = rm.get_regulation(conn)
    assert rm.is_species_legal(reg, gd, "garchompmega")


def test_register_regulation_on_copy(tmp_path):
    from pcbi import config
    db = tmp_path / "copy.sqlite"
    shutil.copy(config.DB_PATH, db)
    c = connect(db)
    r = rm.register_regulation(c, "TEST", "テスト", ["garchomp", "primarina"], banned_items=["focussash"],
                               source_key="test", make_current=True)
    assert r.legal_species == frozenset({"garchomp", "primarina"})
    assert rm.get_regulation(c).id == "TEST"
    assert r.source["kind"] == "unverified"
    d = rm.diff(c, "M-D", "TEST")
    assert "kingambit" in d["removed_species"] and "focussash" in d["newly_banned_items"]
    c.close()


def test_lookup_modules(gd, conn):
    reg = rm.get_regulation(conn)
    rows = pdb.search_species(gd, "ガブ", reg=reg)
    assert {r["id"] for r in rows} >= {"garchomp", "garchompmega"}
    assert "garchomp" in {r["id"] for r in pdb.search_species(gd, "", reg=reg, types=["Dragon", "Ground"])}
    mv = pdb.search_moves(gd, "じしん")
    assert mv[0]["id"] == "earthquake" and mv[0]["威力"] == 100
    assert all(r["優先度"] > 0 for r in pdb.search_moves(gd, priority_only=True))
    assert pdb.search_abilities(gd, "", changed_only=True)
    megas = pdb.search_items(gd, "", reg=reg, category="mega")
    assert megas and all(r["分類"] == "メガストーン" for r in megas)
    d = pdb.species_detail(gd, conn, "garchomp")
    assert d["speed_tiers"] and d["moves"] and d["usage"]["rank"]
