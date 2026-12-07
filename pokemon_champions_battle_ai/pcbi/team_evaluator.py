"""Team evaluation (team_evaluator).

All sub-scores are computed from game data, the damage engine and usage statistics;
each comes with the raw numbers that produced it so the UI can show the reasoning.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from typing import Optional

from . import meta_analyzer as ma
from . import type_analyzer as ta
from .battle_predictor import Predictor
from .gamedata import GameData
from .models import PokemonSet
from .stat_calculator import calc_stats

SETUP_HINT = {"atk", "spa", "spe"}
HAZARDS = {"stealthrock", "spikes", "toxicspikes", "stickyweb"}
PIVOTS = {"uturn", "voltswitch", "flipturn", "partingshot", "teleport", "chillyreception", "shedtail"}
PHAZE_ANTISETUP = {"haze", "clearsmog", "whirlwind", "roar", "dragontail", "circlethrow", "encore", "taunt",
                   "yawn", "perishsong", "spectralthief"}
STATUS_SPREAD = {"willowisp", "thunderwave", "toxic", "spore", "sleeppowder", "hypnosis", "glare", "nuzzle", "yawn"}
ANTI_SETUP_ABILITIES = {"unaware"}


@dataclass
class MemberInfo:
    set: PokemonSet
    name: str
    types: tuple
    stats: dict
    roles: list
    physical: int
    special: int
    priority_moves: list
    setup_moves: list
    recovery: list
    hazards: list
    pivots: list
    anti_setup: list
    is_mega_holder: bool
    speed: int


def describe_member(gd: GameData, s: PokemonSet) -> MemberInfo:
    sp = gd.species[s.species]
    mega_id = s.mega_species(gd)
    battle_sp = gd.species[mega_id] if mega_id else sp
    stats = calc_stats(battle_sp.base_stats, s.sp, s.nature)
    moves = [gd.moves[m] for m in s.moves if m in gd.moves]
    phys = sum(1 for m in moves if m.category == "Physical")
    spec = sum(1 for m in moves if m.category == "Special")
    prio = [m.id for m in moves if m.priority > 0 and m.category != "Status"]
    setup = [m.id for m in moves if m.category == "Status" and m.boosts and m.target == "self"
             and any(k in SETUP_HINT and v > 0 for k, v in m.boosts.items())]
    recovery = [m.id for m in moves if m.heal or m.id in ("rest", "strengthsap", "synthesis", "moonlight",
                                                          "morningsun", "shoreup", "slackoff", "roost", "recover",
                                                          "softboiled", "milkdrink", "wish", "leechseed")]
    hazards = [m.id for m in moves if m.id in HAZARDS]
    pivots = [m.id for m in moves if m.id in PIVOTS]
    anti = [m.id for m in moves if m.id in PHAZE_ANTISETUP]
    if s.ability in ANTI_SETUP_ABILITIES:
        anti.append(s.ability)
    roles = []
    off_stat = "atk" if phys >= spec else "spa"
    bulk = stats["hp"] * (stats["def"] + stats["spd"]) / 2
    if s.item == "choicescarf":
        roles.append("スカーフ（上から殴る）")
    if setup:
        roles.append("積みアタッカー")
    if (s.sp or {}).get(off_stat, 0) >= 24 or (phys + spec >= 3):
        roles.append("物理アタッカー" if phys >= spec else "特殊アタッカー")
    if recovery and bulk > 25000:
        roles.append("受け・クッション")
    elif bulk > 30000 and (s.sp or {}).get("hp", 0) >= 24:
        roles.append("クッション")
    if hazards:
        roles.append("起点作成（設置）")
    if pivots:
        roles.append("サイクル（対面操作）")
    if s.item == "focussash":
        roles.append("襷（先発・行動保証）")
    if anti:
        roles.append("積み対策")
    if mega_id:
        roles.append("メガシンカ枠")
    if not roles:
        roles.append("補助")
    return MemberInfo(s, battle_sp.name, battle_sp.types, stats, roles, phys, spec, prio, setup, recovery,
                      hazards, pivots, anti, bool(mega_id), stats["spe"])


@dataclass
class TeamReport:
    members: list
    scores: dict                       # name -> 0..100
    total: float
    type_rows: list
    issues: list = field(default_factory=list)
    strengths: list = field(default_factory=list)
    threats: list = field(default_factory=list)       # top meta threats poorly answered
    answers: dict = field(default_factory=dict)       # threat -> best answer & p
    details: dict = field(default_factory=dict)


STYLE_WEIGHTS = {
    "balance":  {"type": 1.0, "offense": 1.0, "defense": 1.0, "speed": 1.0, "synergy": 1.0, "meta": 1.5},
    "offense":  {"type": 0.7, "offense": 1.6, "defense": 0.6, "speed": 1.4, "synergy": 0.9, "meta": 1.5},
    "defense":  {"type": 1.3, "offense": 0.7, "defense": 1.6, "speed": 0.6, "synergy": 1.0, "meta": 1.5},
    "hyper":    {"type": 0.6, "offense": 1.8, "defense": 0.4, "speed": 1.6, "synergy": 0.8, "meta": 1.4},
    "cycle":    {"type": 1.5, "offense": 0.8, "defense": 1.2, "speed": 0.8, "synergy": 1.4, "meta": 1.5},
}


def evaluate_team(gd: GameData, conn: Optional[sqlite3.Connection], team: list[PokemonSet],
                  style: str = "balance", predictor: Optional[Predictor] = None, snap_id: Optional[int] = None,
                  n_threats: int = 20) -> TeamReport:
    info = [describe_member(gd, s) for s in team]
    members = [(m.name, m.types, m.set.ability) for m in info]
    type_rows = ta.team_type_summary(gd, members)
    issues, strengths = [], []
    details: dict = {}

    # ---------------- type
    stacked = [r for r in type_rows if r["weak"] >= 3]
    unanswered = [r for r in type_rows if r["unanswered"]]
    quad = [(r["type_ja"], r["quad"]) for r in type_rows if r["quad"]]
    type_score = 100 - 12 * len(stacked) - 8 * len(unanswered) - 3 * sum(q for _, q in quad)
    for r in stacked:
        issues.append(f"{r['type_ja']}弱点が{r['weak']}体に集中（{', '.join(r['weak_members'])}）")
    for r in unanswered:
        issues.append(f"{r['type_ja']}技を半減以下で受けられる枠がない")
    for t, q in quad:
        issues.append(f"{t} 4倍弱点 {q}体")
    atk_types = {gd.moves[m].type for s in team for m in s.moves if m in gd.moves and gd.moves[m].category != "Status"}
    cov = ta.coverage(gd, atk_types)
    no_se = [k for k, v in cov.items() if "/" not in k and v < 1]
    details["attack_types"] = sorted(atk_types)
    details["resisted_single_types"] = no_se
    type_score -= 4 * len(no_se)

    # ---------------- offense
    phys = sum(m.physical for m in info)
    spec = sum(m.special for m in info)
    bal = min(phys, spec) / max(1, max(phys, spec))
    prio = [p for m in info for p in m.priority_moves]
    setup = [p for m in info for p in m.setup_moves]
    off = 45 + 25 * bal + min(15, 5 * len(set(prio))) + min(15, 7 * len(setup))
    details.update(physical_moves=phys, special_moves=spec, priority=prio, setup=setup)
    if bal < 0.25:
        issues.append(f"攻撃が{'物理' if phys > spec else '特殊'}に偏っている（物理{phys}/特殊{spec}）")
    if not prio:
        issues.append("先制技がない（襷・削れた高速アタッカーに弱い）")

    # ---------------- defense
    recovery = [r for m in info for r in m.recovery]
    anti = [a for m in info for a in m.anti_setup]
    bulks = [m.stats["hp"] * m.stats["def"] / 1000 + m.stats["hp"] * m.stats["spd"] / 1000 for m in info]
    dfn = 35 + min(25, sum(bulks) / len(bulks) / 2.4) + min(20, 7 * len(set(recovery))) + min(20, 10 * len(anti))
    details.update(recovery=recovery, anti_setup=anti, avg_bulk_index=round(sum(bulks) / len(bulks), 1))
    if not anti:
        issues.append("積み技への明確な対策（ちょうはつ・ほえる・くろいきり・てんねん等）がない")

    # ---------------- speed
    speeds = sorted([m.speed for m in info], reverse=True)
    spd_score = 50
    if conn is not None and snap_id:
        bench = ma.speed_benchmarks(conn, gd, snap_id, 30)
        meta_speeds = [b["typical_speed"] for b in bench]
        if meta_speeds:
            outspeed = [sum(1 for x in meta_speeds if s > x) / len(meta_speeds) for s in speeds]
            spd_score = 30 + 50 * max(outspeed) + 20 * (sum(outspeed) / len(outspeed))
            details["outspeed_share_by_member"] = {info[i].name: round(o, 2) for i, o in
                                                   enumerate([sum(1 for x in meta_speeds if m.speed > x) / len(meta_speeds) for m in info])}
    scarf = any(m.set.item == "choicescarf" for m in info)
    if scarf:
        spd_score += 5
    details["speeds"] = {m.name: m.speed for m in info}

    # ---------------- synergy
    items = [m.set.item for m in info if m.set.item]
    dup_items = {i for i in items if items.count(i) > 1}
    species_base = [gd.species[m.set.species].base_species for m in info]
    dup_species = {s for s in species_base if species_base.count(s) > 1}
    megas = [m.name for m in info if m.is_mega_holder]
    roles = [r for m in info for r in m.roles]
    syn = 70
    if dup_items:
        syn -= 40
        issues.append(f"アイテムクローズ違反：{', '.join(dup_items)}")
    if dup_species:
        syn -= 40
        issues.append(f"同じポケモンが重複：{', '.join(dup_species)}")
    if len(megas) > 2:
        syn -= 8 * (len(megas) - 2)
        issues.append(f"メガストーン持ちが{len(megas)}体（1戦で1回しかメガシンカできない）")
    if any(m.hazards for m in info):
        syn += 6
    if any(m.pivots for m in info):
        syn += 6
    attackers = sum(1 for r in roles if "アタッカー" in r)
    if attackers < 2:
        syn -= 15
        issues.append("主な勝ち筋となるアタッカーが2体未満")
    if attackers >= 5:
        syn -= 5
    # pairwise defensive complement: for each member weakness, is there a teammate resisting it?
    comp = 0
    total = 0
    for m in info:
        for t, mult in ta.weaknesses(gd, m.types, m.set.ability).items():
            total += 1
            if any(ta.defensive_profile(gd, o.types, o.set.ability)[t] < 1 for o in info if o is not m):
                comp += 1
    details["weakness_cover_ratio"] = round(comp / total, 2) if total else 1.0
    syn += 20 * (details["weakness_cover_ratio"] - 0.7)
    details["megas"] = megas
    details["roles"] = {m.name: m.roles for m in info}

    # ---------------- meta matchup
    meta_score = 50.0
    threats, answers = [], {}
    if conn is not None and snap_id:
        predictor = predictor or Predictor(gd)
        top = ma.ranking(conn, snap_id, n_threats)
        tot_w = 0.0
        acc = 0.0
        for r in top:
            sid = r["species_id"]
            cands = ma.likely_sets(conn, gd, snap_id, sid, 2)
            if not cands:
                continue
            opp = [(PokemonSet(sid, c.ability, c.item, c.nature, c.sp, c.moves), c.probability) for c in cands]
            tot = sum(w for _, w in opp) or 1
            ps = sorted(((sum(predictor.duel(m.set, o).p_win * w for o, w in opp) / tot, m.name) for m in info),
                        reverse=True)
            best_p, best_name = ps[0]
            second = ps[1][0] if len(ps) > 1 else 0.0
            w = ma.rank_weight(r["rank"])
            tot_w += w
            acc += w * (0.7 * best_p + 0.3 * second)  # second answer = robustness when the first is not selected
            answers[sid] = {"best": best_name, "p_win": round(best_p, 3), "rank": r["rank"]}
            if best_p < 0.5:
                threats.append({"species_id": sid, "name": gd.species[sid].name, "rank": r["rank"],
                                "best_answer": best_name, "p_win": round(best_p, 3)})
        meta_score = 100 * acc / tot_w if tot_w else 50
        if threats:
            issues.append("1対1で有利を取れる枠がない環境上位: " + ", ".join(t["name"] for t in threats[:6]))
        else:
            strengths.append(f"使用率上位{n_threats}体すべてに1対1で有利な枠がある（ダメージレース推定）")

    scores = {k: round(max(0.0, min(100.0, v)), 1) for k, v in
              {"type": type_score, "offense": off, "defense": dfn, "speed": spd_score, "synergy": syn,
               "meta": meta_score}.items()}
    w = STYLE_WEIGHTS.get(style, STYLE_WEIGHTS["balance"])
    total = round(sum(scores[k] * w[k] for k in scores) / sum(w.values()), 1)
    if scores["type"] >= 80:
        strengths.append("タイプ相性の補完が良好")
    if bal >= 0.5:
        strengths.append(f"物理/特殊のバランスが良い（{phys}/{spec}）")
    if len(set(prio)) >= 2:
        strengths.append("複数の先制技を持つ")
    return TeamReport([m for m in info], scores, total, type_rows, issues, strengths, threats, answers, details)


# ------------------------------------------------------------------------------ variant comparison
def compare_variants(gd: GameData, conn: Optional[sqlite3.Connection], variants: list[tuple[str, PokemonSet]],
                     predictor: Optional[Predictor] = None, snap_id: Optional[int] = None,
                     n_threats: int = 20) -> dict:
    """Compare alternative sets of one Pokémon (moves / item / SP / nature) against the top
    ``n_threats`` of the metagame. Score = rank-weighted mean P(win 1v1) (damage race model).
    Returns {"rows": [...], "per_threat": {label: {threat: p}}, "threats": [names]}."""
    predictor = predictor or Predictor(gd)
    if snap_id is None and conn is not None:
        s = ma.latest_snapshot(conn)
        snap_id = s.id if s else None
    threats = []
    for r in ma.ranking(conn, snap_id, n_threats):
        c = ma.likely_sets(conn, gd, snap_id, r["species_id"], 1)
        if c:
            x = c[0]
            threats.append((gd.species[r["species_id"]].name,
                            PokemonSet(r["species_id"], x.ability, x.item, x.nature, x.sp, x.moves),
                            ma.rank_weight(r["rank"])))
    tw = sum(w for _, _, w in threats) or 1
    rows, per = [], {}
    for label, s in variants:
        ps = {n: predictor.duel(s, t).p_win for n, t, _ in threats}
        score = sum(ps[n] * w for n, _, w in threats) / tw
        m = predictor.mon(s)
        rows.append({"案": label, "対環境スコア": round(score, 4),
                     "有利(≥65%)": sum(1 for v in ps.values() if v >= 0.65),
                     "不利(<35%)": sum(1 for v in ps.values() if v < 0.35),
                     "実数値": "-".join(str(m.stats[k]) for k in ("hp", "atk", "def", "spa", "spd", "spe")),
                     "持ち物": gd.items[s.item].name if s.item in gd.items else "-",
                     "技": " / ".join(gd.moves[x].name for x in s.moves if x in gd.moves)})
        per[label] = ps
    rows.sort(key=lambda r: -r["対環境スコア"])
    return {"rows": rows, "per_threat": per, "threats": [n for n, _, _ in threats],
            "note": "1対1ダメージレース推定（変化技・交代は未考慮）。使用率上位の代表的な型が相手。"}
