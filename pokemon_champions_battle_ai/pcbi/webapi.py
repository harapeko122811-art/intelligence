"""JSON API over the engine for the browser app (webapp/, run with Pyodide).

Every function takes and returns plain JSON-compatible values (dicts / lists / str / numbers)
so the JavaScript side never touches Python objects. Text in the results is derived from the
computed numbers, exactly as in the Streamlit UI.
"""
from __future__ import annotations

import json
from typing import Optional

from . import damage_calculator as dc
from . import gamedata
from . import meta_analyzer as ma
from . import pokemon_database as pdb
from . import regulation_manager as rm
from . import result_analyzer as ra
from . import type_analyzer as ta
from .battle_predictor import Predictor
from .battle_state_manager import BattleState
from .data_manager import connect, source_freshness
from .models import BattleMon, Field, PokemonSet, SideState
from .stat_calculator import NATURES, calc_stats, infer_nature_sp, speed_tiers, validate_sp

_S: dict = {}


def _gd():
    return _S["gd"]


def _conn():
    return _S["conn"]


def _pred() -> Predictor:
    if "pred" not in _S:
        _S["pred"] = Predictor(_gd())
    return _S["pred"]


def _snap() -> Optional[int]:
    return _S.get("snap")


def _reg(reg_id: Optional[str] = None):
    return rm.get_regulation(_conn(), reg_id or _S.get("reg"))


def _set(d: dict) -> PokemonSet:
    return PokemonSet.from_dict(d)


def _sets(ds: list) -> list[PokemonSet]:
    return [_set(d) for d in ds if d and d.get("species")]


def _name(kind: str, i: Optional[str]) -> str:
    gd = _gd()
    tbl = {"species": gd.species, "move": gd.moves, "item": gd.items, "ability": gd.abilities}[kind]
    return tbl[i].name if i and i in tbl else (i or "")


# ------------------------------------------------------------------------------ bootstrap
def init(db_path: str) -> dict:
    gd = gamedata.load(db_path)
    conn = connect(db_path)
    _S.update(gd=gd, conn=conn)
    snap = ma.latest_snapshot(conn)
    _S["snap"] = snap.id if snap else None
    reg = rm.get_regulation(conn)
    _S["reg"] = reg.id
    natures = [{"id": r["id"], "name": r["name_ja"], "plus": r["plus"], "minus": r["minus"]}
               for r in conn.execute("SELECT * FROM natures")]
    order = {n: i for i, n in enumerate(NATURES)}
    natures.sort(key=lambda n: order.get(n["id"], 99))
    species = []
    for s in gd.species.values():
        if s.battle_only and not s.is_mega:
            continue
        species.append({"id": s.id, "name": s.name, "en": s.name_en, "num": s.num, "types": list(s.types),
                        "base": s.base_stats, "abilities": s.ability_list(), "mega": s.is_mega,
                        "legal": rm.is_species_legal(reg, gd, s.id) and not s.is_mega})
    species.sort(key=lambda x: (x["num"], x["id"]))
    rank = {r["species_id"]: r["rank"] for r in ma.ranking(conn, _S["snap"])} if _S["snap"] else {}
    for s in species:
        s["rank"] = rank.get(s["id"])
    items = [{"id": i.id, "name": i.name, "en": i.name_en, "legal": rm.is_item_legal(reg, gd, i.id),
              "mega": bool(i.mega_stone), "choice": i.is_choice} for i in gd.items.values()]
    items.sort(key=lambda x: x["name"])
    moves = {m.id: {"name": m.name, "en": m.name_en, "type": m.type, "cat": m.category, "power": m.power,
                    "acc": m.accuracy, "pri": m.priority, "legal": m.is_legal} for m in gd.moves.values()}
    abilities = {a.id: a.name for a in gd.abilities.values()}
    return {
        "regulation": {"id": reg.id, "name": reg.name, "starts": reg.starts_at, "ends": reg.ends_at,
                       "clauses": reg.clauses, "n_species": len(reg.legal_species), "notes": reg.notes,
                       "all": [r.id for r in rm.list_regulations(conn)]},
        "snapshot": _snap_info(snap) if snap else None,
        "sources": [{"key": r["key"], "kind": r["kind"], "reliability": r["reliability"],
                     "fetched_at": r["fetched_at"], "updated": r.get("source_updated_at"),
                     "age_days": r["age_days"], "stale": r["stale"]} for r in source_freshness(conn)],
        "species": species, "items": items, "moves": moves, "abilities": abilities, "natures": natures,
        "types": {t: ta.ja(t) for t in ta.TYPE_JA},
    }


def init_json(json_path: str, db_path: str) -> dict:
    """Rebuild the SQLite database from webapp/pcbi_db.json (see scripts/build_webapp.py), then init()."""
    import sqlite3
    with open(json_path, encoding="utf-8") as f:
        d = json.load(f)
    c = sqlite3.connect(db_path)
    for sql in d["schema"]:
        c.execute(sql)
    for name, t in d["tables"].items():
        if t["rows"]:
            cols = ",".join(f'"{x}"' for x in t["cols"])
            c.executemany(f'INSERT INTO "{name}" ({cols}) VALUES ({",".join("?" * len(t["cols"]))})', t["rows"])
    c.commit()
    c.close()
    del d
    return init(db_path)


def _snap_info(s) -> dict:
    return {"id": s.id, "source": s.source_key, "season": s.season, "collected_at": s.collected_at,
            "stat_kind": s.stat_kind, "reliability": s.reliability}


def set_regulation(reg_id: str) -> dict:
    reg = _reg(reg_id)
    _S["reg"] = reg.id
    gd = _gd()
    return {"legal": [s for s in gd.species if rm.is_species_legal(reg, gd, s)],
            "items_legal": [i for i in gd.items if rm.is_item_legal(reg, gd, i)], "name": reg.name}


# ------------------------------------------------------------------------------ lookup
def learnset(sid: str) -> list:
    gd = _gd()
    sp = gd.species[sid]
    lid = sp.base_species if sp.is_mega else sid
    return sorted([m for m in gd.learnset(lid) if m in gd.moves and gd.moves[m].is_legal], key=lambda m: gd.moves[m].name)


def species_detail(sid: str) -> dict:
    gd, conn = _gd(), _conn()
    sp = gd.species[sid]
    d = pdb.species_detail(gd, conn, sid, _snap())
    prof = d.get("usage") or {}

    def rows(k, kind, n=8):
        out = []
        for r in (prof.get(k) or [])[:n]:
            nm = _name(kind, r["key"]) if kind else (NATURE_JA().get(r["key"]) or r["key"])
            out.append({"name": nm, "pct": r["pct"]})
        return out
    cands = ma.likely_sets(conn, gd, _snap(), sp.base_species if sp.is_mega else sid, 3)
    return {
        "id": sid, "name": sp.name, "en": sp.name_en, "types": list(sp.types), "base": sp.base_stats,
        "bst": sp.bst, "abilities": [_name("ability", a) for a in sp.ability_list()],
        "megas": [{"id": m, "name": _name("species", m), "base": gd.species[m].base_stats,
                   "types": list(gd.species[m].types), "ability": _name("ability", gd.species[m].ability_list()[0])}
                  for m in [x for x in (gd.resolve("species", y) for y in sp.mega_formes) if x]],
        "speed_tiers": speed_tiers(sp.base_stats["spe"]),
        "defense": {ta.ja(k): v for k, v in sorted(d["defense"].items(), key=lambda kv: -kv[1]) if v != 1},
        "rank": prof.get("rank"), "moves": rows("move", "move"), "items": rows("item", "item"),
        "abilities_usage": rows("ability", "ability"), "natures": rows("nature", None),
        "teammates": rows("teammate", "species"), "kos": rows("ko_target", "species", 6),
        "ko_by": rows("ko_by", "species", 6),
        "sets": [_cand(c) for c in cands], "set_note": cands[0].note if cands else "",
        "learnset_n": len(d["moves"]),
    }


_NJ: dict = {}


def NATURE_JA() -> dict:
    if not _NJ:
        _NJ.update({r["id"]: r["name_ja"] for r in _conn().execute("SELECT id, name_ja FROM natures")})
    return _NJ


def _cand(c) -> dict:
    return {"species": c.species_id, "item": c.item, "ability": c.ability, "nature": c.nature, "sp": c.sp,
            "moves": c.moves, "p": round(c.probability, 4), "note": c.note}


def likely_set(sid: str, known: Optional[dict] = None) -> dict:
    c = ma.likely_sets(_conn(), _gd(), _snap(), sid, 1, known)
    if not c:
        gd = _gd()
        return {"species": sid, "ability": gd.species[sid].ability_list()[0], "item": None, "nature": "hardy",
                "sp": {}, "moves": []}
    x = c[0]
    return {"species": sid, "ability": x.ability, "item": x.item, "nature": x.nature, "sp": x.sp, "moves": x.moves}


def search_moves(q: str = "", type_: Optional[str] = None, cat: Optional[str] = None, changed: bool = False) -> list:
    return pdb.search_moves(_gd(), q, type_=type_, category=cat, changed_only=changed)[:300]


def search_items(q: str = "", cat: Optional[str] = None) -> list:
    return pdb.search_items(_gd(), q, reg=_reg(), category=cat)[:300]


def search_abilities(q: str = "", changed: bool = False) -> list:
    return pdb.search_abilities(_gd(), q, changed)[:300]


def infer_stats(species: str, observed: Optional[dict] = None, up: Optional[str] = None, down: Optional[str] = None,
                neutral: bool = False, nature: Optional[str] = None, sp: Optional[dict] = None) -> dict:
    """Nature / SP from a summary screenshot (see stat_calculator.infer_nature_sp)."""
    return infer_nature_sp(_gd().species[species].base_stats, observed, up, down, neutral, nature, sp)


def stats(set_d: dict, mega: bool = False) -> dict:
    gd = _gd()
    s = _set(set_d)
    out = {"stats": calc_stats(gd.species[s.species].base_stats, s.sp, s.nature, validate=False),
           "sp_total": sum((s.sp or {}).values())}
    ms = s.mega_species(gd)
    if ms:
        m = BattleMon.from_set(gd, s, mega=True)
        out["mega"] = {"id": ms, "name": _name("species", ms), "stats": m.stats, "ability": _name("ability", m.ability)}
    try:
        validate_sp(s.sp)
        out["sp_error"] = None
    except ValueError as e:
        out["sp_error"] = str(e)
    return out


# ------------------------------------------------------------------------------ damage
def _mon(gd, d: dict, cond: dict) -> BattleMon:
    s = _set(d)
    m = BattleMon.from_set(gd, s, mega=bool(cond.get("mega", True)) and bool(s.mega_species(gd)))
    m.boosts.update({k: int(v) for k, v in (cond.get("boosts") or {}).items()})
    m.status = cond.get("status") or None
    m.cur_hp = max(1, round(m.max_hp * float(cond.get("hp", 100)) / 100))
    return m


def _field(f: dict) -> Field:
    a, d = f.get("atk_side") or {}, f.get("def_side") or {}
    return Field(f.get("weather") or None, f.get("terrain") or None, bool(f.get("trick_room")), bool(f.get("gravity")),
                 SideState(**{k: v for k, v in a.items() if k in SideState.__dataclass_fields__}),
                 SideState(**{k: v for k, v in d.items() if k in SideState.__dataclass_fields__}))


def damage(att: dict, dfn: dict, att_cond: dict, def_cond: dict, field: dict) -> dict:
    gd = _gd()
    A, D = _mon(gd, att, att_cond or {}), _mon(gd, dfn, def_cond or {})
    f = _field(field or {})

    def rows(X, Y, moves, fld):
        out = []
        for mid in moves:
            mv = gd.moves.get(mid)
            if not mv or mv.category == "Status":
                continue
            r = dc.calculate(gd, X, Y, mv, fld)
            acc = dc.hit_chance(mv, X, Y, fld)
            if r.immune_reason:
                out.append({"move": mv.name, "type": mv.type, "immune": r.immune_reason, "acc": acc})
                continue
            rc = dc.calculate(gd, X, Y, mv, fld, dc.MoveContext(is_crit=True))
            dist = dc._mixture(r, rc, dc.crit_chance(mv, X), acc)
            ko1 = sum(p for v, p in dist.items() if v >= Y.cur_hp)
            out.append({"move": mv.name, "type": mv.type, "cat": mv.category, "min": r.min, "max": r.max,
                        "min_pct": round(r.min_pct, 1), "max_pct": round(r.max_pct, 1), "ko": r.ko_text(),
                        "crit_min_pct": round(rc.min_pct, 1), "crit_max_pct": round(rc.max_pct, 1), "acc": acc,
                        "ko1": round(ko1, 4), "eff": r.effectiveness, "notes": r.notes,
                        "rolls": r.rolls if r.hits == 1 else r.total_rolls[:16]})
        return out
    sa = dc.final_speed(A, f, f.attacker_side.tailwind)
    sd = dc.final_speed(D, f, f.defender_side.tailwind)
    return {
        "att": {"name": A.species.name, "stats": A.stats, "hp": A.cur_hp, "max_hp": A.max_hp, "speed": sa,
                "ability": _name("ability", A.ability)},
        "def": {"name": D.species.name, "stats": D.stats, "hp": D.cur_hp, "max_hp": D.max_hp, "speed": sd,
                "ability": _name("ability", D.ability)},
        "forward": rows(A, D, _set(att).moves, f), "back": rows(D, A, _set(dfn).moves, f.swapped()),
        "trick_room": f.trick_room,
    }


# ------------------------------------------------------------------------------ team
def check_team(team: list) -> list:
    return rm.check_team(_reg(), _gd(), _sets(team))


def evaluate(team: list, style: str = "balance") -> dict:
    from .team_evaluator import evaluate_team
    rep = evaluate_team(_gd(), _conn(), _sets(team), style, _pred(), _snap())
    return _report(rep)


def _report(rep) -> dict:
    return {"total": round(rep.total, 1), "scores": {k: round(v, 1) for k, v in rep.scores.items()},
            "issues": rep.issues, "strengths": rep.strengths,
            "members": [{"name": m.name, "types": list(m.types), "roles": m.roles, "speed": m.speed} for m in rep.members],
            "threats": [{"name": t["name"], "rank": t["rank"], "p_win": t["p_win"], "best": t.get("best")} for t in rep.threats],
            "type_rows": [{"type": r["type_ja"], "weak": r["weak"], "quad": r["quad"], "resist": r["resist"],
                           "immune": r["immune"], "unanswered": bool(r["unanswered"])} for r in rep.type_rows]}


def compare_variants(variants: list) -> dict:
    from .team_evaluator import compare_variants as cv
    return cv(_gd(), _conn(), [(v["label"], _set(v["set"])) for v in variants], _pred(), _snap())


def build(style: str, core: list, favorites: list, exclude: list, types: list, n: int = 1) -> list:
    from .team_builder import BuildRequest, Builder
    b = Builder(_gd(), _conn(), _snap(), _pred())
    props = b.build(BuildRequest(style, core, favorites, types, exclude, int(n), pool_size=35, n_threats=15))
    return [{"team": [s.to_dict() for s in p.team], "report": _report(p.report), "win": p.win_routes,
             "loss": p.loss_routes, "notes": p.member_notes,
             "selections": [{"names": list(n_), "score": sc} for n_, sc in p.selections]} for p in props]


# ------------------------------------------------------------------------------ selection
def selection(team: list, opp: list, known: Optional[dict] = None) -> dict:
    from .selection_optimizer import analyze
    my = _sets(team)
    res = analyze(_gd(), _conn(), my, opp, _snap(), known=known or None, predictor=_pred(), max_opp_trios=8)
    return {
        "trios": [{"members": list(t.members), "names": t.names, "score": t.score, "expected": t.expected,
                   "worst": t.worst, "lead": t.lead, "lead_values": t.lead_values, "reasons": t.reasons,
                   "risks": t.risks} for t in res.trios[:10]],
        "opp_trios": [{"names": n, "p": p} for n, p in res.opp_trios],
        "matrix": [[round(x, 3) for x in row] for row in res.matrix], "my_names": res.my_names,
        "opp_names": res.opp_names,
        "opp_sets": [[{"item": _name("item", s.item), "moves": [_name("move", m) for m in s.moves], "w": round(w, 3),
                       "note": note} for s, w, note in c] for c in res.opp_sets],
        "assumptions": res.assumptions,
        "store": {"top": [{"species": [my[i].species for i in t.members], "names": t.names, "score": t.score,
                           "lead": t.lead, "lead_id": next((my[i].species for i in t.members
                                                            if res.my_names[i] == t.lead), None)}
                          for t in res.trios[:5]],
                  "opp_trios": [[n, p, [opp[res.opp_names.index(x)] for x in n]] for n, p in res.opp_trios]},
    }


# ------------------------------------------------------------------------------ battle
def battle_start(picks: list, opp: list, lead_opp: Optional[str]) -> dict:
    st = BattleState.start(_gd(), _sets(picks), opp, 0, lead_opp or None, _S.get("reg"))
    return st.to_dict()


def battle_validate(state: dict) -> list:
    return BattleState.from_dict(state).validate(_gd())


def battle_set_active(state: dict, side: str, idx: int) -> dict:
    st = BattleState.from_dict(state)
    if side == "me":
        st.set_my_active(int(idx))
    else:
        st.set_opp_active(st.opp.team[int(idx)].species)
    return st.to_dict()


def battle_set_hp(state: dict, side: str, idx: int, pct=None, abs_hp=None) -> dict:
    st = BattleState.from_dict(state)
    m = (st.me if side == "me" else st.opp).team[int(idx)]
    m.set_hp(pct=None if pct is None else float(pct), abs_hp=None if abs_hp is None else int(abs_hp))
    return st.to_dict()


def battle_analyze(state: dict) -> dict:
    from .action_analyzer import analyze
    from .battle_history import report_to_dict
    st = BattleState.from_dict(state)
    rep = analyze(_gd(), _conn(), st)
    d = report_to_dict(rep) or {}
    d["text"] = rep.text()
    d["warnings"] = rep.warnings
    d["my_attacks"] = [{"name": m.name, "min": m.min_pct, "max": m.max_pct, "ko": m.ko_now, "ko_text": m.ko_text}
                       for m in rep.my_attacks]
    d["opp_attacks"] = [{"name": m.name, "min": m.min_pct, "max": m.max_pct, "ko": m.ko_now,
                         "basis": " ".join(str(x) for x in m.per_hypothesis)} for m in rep.opp_attacks]
    sp = rep.speed or {}
    d["speed"] = {k: sp[k] for k in ("mine", "p_faster", "p_tie", "opp_range")} if sp else None
    d["hypotheses"] = [{"w": round(h.weight, 3), "item": _name("item", h.set.item), "ability": _name("ability", h.set.ability),
                        "nature": NATURE_JA().get(h.set.nature, h.set.nature), "sp": h.set.sp,
                        "moves": [_name("move", m) for m in h.set.moves], "note": h.note} for h in rep.hypotheses]
    return d


def battle_next_turn(state: dict, my_action: Optional[str], opp_action: Optional[str], events: list,
                     recommendation: Optional[dict]) -> dict:
    st = BattleState.from_dict(state)
    if opp_action and st.opp.active_mon():
        mid = _gd().resolve("move", opp_action.strip())
        if mid:
            st.reveal("opp", move=mid)
    before = st.snapshot()
    st.next_turn(my_action, opp_action, events, recommendation, before)
    return st.to_dict()


def resolve(kind: str, text: str) -> Optional[str]:
    return _gd().resolve(kind, text)


def review(battle: dict) -> dict:
    """battle: {result, my_pick, opp_pick, selection, turns:[{turn, my_action, events, recommendation}]}"""
    rv = ra.review_battle(battle)
    return {"summary": rv.summary, "learning": rv.learning_points, "turning_points": rv.turning_points,
            "selection": rv.selection_review, "luck_for": rv.luck_for, "luck_against": rv.luck_against,
            "limits": rv.limits, "quality": rv.decision_quality,
            "turns": [{"turn": t.turn, "chosen": t.chosen_label, "best": t.best_label, "loss": t.loss,
                       "verdict": t.verdict, "luck": t.luck} for t in rv.turns]}


# ------------------------------------------------------------------------------ meta
def meta_overview() -> dict:
    gd, conn, sid = _gd(), _conn(), _snap()
    snaps = ma.snapshots(conn)
    ranking = [{"rank": r["rank"], "id": r["species_id"], "name": _name("species", r["species_id"]),
                "change": r["rank_change"], "types": list(gd.species[r["species_id"]].types)}
               for r in ma.ranking(conn, sid, 100)]
    ts = ma.type_structure(conn, gd, sid)
    sb = [{"name": _name("species", r["species_id"]), "rank": r["rank"], "base": r["base_spe"],
           "typical": r["typical_speed"], "lo": r["speed_range"][0], "hi": r["speed_range"][1],
           "scarf": r["scarf_pct"]} for r in ma.speed_benchmarks(conn, gd, sid)]
    with_detail = {r[0] for r in conn.execute("SELECT DISTINCT snapshot_id FROM usage_detail")}
    prev = [s for s in snaps if s.id != sid and s.id in with_detail and s.source_key.startswith("cbd")]
    changes, shifts = None, []
    if prev:
        old = min(prev, key=lambda s: s.collected_at)
        ch = ma.rank_changes(conn, old.id, sid)
        changes = {"vs": _snap_info(old), **{k: [{"name": _name("species", r.get("species_id")), **{
            kk: vv for kk, vv in r.items() if kk != "species_id"}} for r in ch[k][:15]]
            for k in ("rising", "falling", "new", "dropped")}}
        shifts = [{"name": _name("species", r["species_id"]), "kind": r["kind"],
                   "key": _name(r["kind"], r["key"]) if r["kind"] in ("move", "item", "ability") else r["key"],
                   "old": r["old"], "new": r["new"], "delta": round(r["delta"], 1)}
                  for r in ma.meta_shifts(conn, old.id, sid)[:30]]
    cross = ma.cross_check_sources(conn)
    series = {}
    return {"ranking": ranking, "attacking": {ta.ja(k): v for k, v in ts["attacking"].items()},
            "defensive": {ta.ja(k): v for k, v in ts["defensive"].items()}, "physical_ratio": ts["physical_ratio"],
            "status_share": ts["status_move_share"], "weighting": ts["weighting"], "speed": sb,
            "changes": changes, "shifts": shifts, "cross": cross[:1],
            "pairs": [{"a": _name("species", r["a"]), "b": _name("species", r["b"]), "score": r["score"]}
                      for r in ma.teammate_pairs(conn, sid)[:20]], "series": series}


def counters(target: str) -> list:
    return [{"name": _name("species", r["species_id"]), "rank": r["rank"], "score": r["score"],
             "stab": r["stab_effectiveness"]} for r in ma.counter_candidates(_conn(), _gd(), _snap(), target)[:15]]


def season_series(sid: str) -> list:
    return ma.season_series(_conn(), sid)


def call(name: str, args_json: str) -> str:
    """Single entry point used by the worker: name + JSON args -> JSON result."""
    fn = globals()[name]
    args = json.loads(args_json or "[]")
    return json.dumps(fn(*args) if isinstance(args, list) else fn(**args), ensure_ascii=False, default=_default)


def _default(o):
    if isinstance(o, (set, frozenset, tuple)):
        return list(o)
    if hasattr(o, "__dataclass_fields__"):
        from dataclasses import asdict
        return asdict(o)
    return str(o)
