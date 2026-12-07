"""Team preview: choose 3 of my 6 against the opponent's 6 (selection_optimizer).

Method
------
1. Opponent sets: up to 2 likely sets per species from usage data (or revealed info).
2. 1v1 matrix M[i][j] = P(my i beats opponent j) from battle_predictor (damage race).
3. Opponent selections: all 20 trios. Real selection rates are not published, so the
   distribution is *modelled*: P(T) ∝ exp(β · S_opp(T)) where S_opp(T) is how well trio T
   performs against my six (opponents tend to bring what is good against what they see).
   β = 4 by default; the assumption is reported with the result.
4. For each of my 20 trios S and the most likely opponent trios T (covering ≥ 90 % of the
   mass, at most 10), V(S,T) = estimated 3v3 win probability (battle_predictor.trio_value).
5. Score(S) = 0.7·E_T[V] + 0.3·min_T V  (robust to the uncertainty of the opponent's pick).
"""
from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass, field
from itertools import combinations
from typing import Optional

from . import meta_analyzer as ma
from .battle_predictor import Predictor
from .gamedata import GameData
from .models import PokemonSet

BETA = 4.0


@dataclass
class TrioResult:
    members: tuple                  # indices into my team
    names: list
    score: float
    expected: float
    worst: float
    vs: list                        # [(opp trio names, P(T), V)]
    lead: Optional[str] = None
    lead_values: dict = field(default_factory=dict)
    reasons: list = field(default_factory=list)
    risks: list = field(default_factory=list)


@dataclass
class SelectionAnalysis:
    trios: list
    opp_trios: list                 # [(names, probability)]
    matrix: list
    my_names: list
    opp_names: list
    opp_sets: list                  # per opponent: list of (set, weight, note)
    assumptions: list


def opponent_candidates(conn: sqlite3.Connection, gd: GameData, snap_id: Optional[int], species_ids: list[str],
                        known: Optional[dict] = None, n: int = 2) -> list[list[tuple[PokemonSet, float, str]]]:
    out = []
    for sid in species_ids:
        cands = ma.likely_sets(conn, gd, snap_id, sid, n, (known or {}).get(sid))
        tot = sum(c.probability for c in cands) or 1
        out.append([(PokemonSet(sid, c.ability, c.item, c.nature, c.sp, c.moves), c.probability / tot, c.note)
                    for c in cands])
    return out


def analyze(gd: GameData, conn: sqlite3.Connection, my_team: list[PokemonSet], opp_species: list[str],
            snap_id: Optional[int] = None, known: Optional[dict] = None, predictor: Optional[Predictor] = None,
            beta: float = BETA, max_opp_trios: int = 10) -> SelectionAnalysis:
    predictor = predictor or Predictor(gd)
    if snap_id is None:
        s = ma.latest_snapshot(conn)
        snap_id = s.id if s else None
    opp = opponent_candidates(conn, gd, snap_id, opp_species, known)
    my_names = [gd.species[s.species].name for s in my_team]
    opp_names = [gd.species[o].name for o in opp_species]
    M = predictor.matrix(my_team, [[(s, w) for s, w, _ in c] for c in opp])
    opp_main = [c[0][0] for c in opp]  # most likely set for the 3v3 estimates

    # --- opponent trio distribution (modelled)
    n_me, n_op = len(my_team), len(opp_species)
    opp_trios = list(combinations(range(n_op), 3))
    s_opp = []
    for T in opp_trios:
        # opponent's view: for each of my Pokémon, best P(opp beats it) within T; average
        s_opp.append(sum(max(1 - M[i][j] for j in T) for i in range(n_me)) / n_me)
    mx = max(s_opp)
    wts = [math.exp(beta * (v - mx)) for v in s_opp]
    tot = sum(wts)
    probs = [w / tot for w in wts]
    order = sorted(range(len(opp_trios)), key=lambda k: -probs[k])
    chosen, mass = [], 0.0
    for k in order:
        chosen.append(k)
        mass += probs[k]
        if mass >= 0.9 or len(chosen) >= max_opp_trios:
            break
    norm = sum(probs[k] for k in chosen)

    # --- evaluate my trios
    results = []
    for S in combinations(range(n_me), 3):
        vs = []
        for k in chosen:
            T = opp_trios[k]
            v = predictor.trio_value([my_team[i] for i in S], [opp_main[j] for j in T])
            vs.append(([opp_names[j] for j in T], probs[k] / norm, v))
        exp_v = sum(p * v for _, p, v in vs)
        worst = min(v for _, _, v in vs)
        score = 0.7 * exp_v + 0.3 * worst
        reasons, risks = _explain(S, M, my_names, opp_names)
        results.append(TrioResult(S, [my_names[i] for i in S], round(score, 4), round(exp_v, 4), round(worst, 4),
                                  sorted(vs, key=lambda x: -x[1]), reasons=reasons, risks=risks))
    results.sort(key=lambda r: -r.score)
    # lead recommendation for the top 3 trios
    likely_leads = _lead_distribution([opp_trios[k] for k in chosen], [probs[k] / norm for k in chosen])
    for r in results[:3]:
        lv = {}
        for i in r.members:
            others = [my_team[x] for x in r.members if x != i]
            val = 0.0
            for j, pj in likely_leads.items():
                rest = _likely_backline(j, [opp_trios[k] for k in chosen], [probs[k] for k in chosen])
                val += pj * predictor.trio_value_fixed_lead([my_team[i]] + others,
                                                            [opp_main[j]] + [opp_main[x] for x in rest])
            lv[my_names[i]] = round(val, 4)
        r.lead_values = lv
        r.lead = max(lv, key=lv.get)
    assumptions = [
        "1対1はダメージレース推定（変化技・積み・交代・反動は未考慮）",
        f"相手の選出確率は公開データがないためモデル化: P ∝ exp({beta}×相手から見た有利度)",
        "相手の型は使用率データの上位候補（持ち物・特性・性格・SPは独立と仮定）",
        "3対3は『1対1の勝者が残りHPで次の相手と戦う』逐次モデル",
    ]
    if any("データなし" in c[0][2] for c in opp):
        assumptions.append("一部の相手は使用率データがなく、型推定の信頼度が低い")
    return SelectionAnalysis(results, [([opp_names[j] for j in opp_trios[k]], round(probs[k] / norm, 4)) for k in chosen],
                             M, my_names, opp_names, opp, assumptions)


def _explain(S, M, my_names, opp_names) -> tuple[list, list]:
    reasons, risks = [], []
    for j, on in enumerate(opp_names):
        best = max(S, key=lambda i: M[i][j])
        p = M[best][j]
        if p >= 0.65:
            reasons.append(f"{on} → {my_names[best]}（1対1勝率 {p:.0%}）")
        elif p < 0.4:
            risks.append(f"{on} に有利な枠がない（最大 {p:.0%}: {my_names[best]}）")
    return reasons, risks


def _lead_distribution(trios, probs) -> dict:
    """Opponent lead distribution: uniform within each likely trio (no public lead data)."""
    out: dict = {}
    for T, p in zip(trios, probs):
        for j in T:
            out[j] = out.get(j, 0) + p / 3
    tot = sum(out.values()) or 1
    return {k: v / tot for k, v in out.items()}


def _likely_backline(lead, trios, probs) -> list:
    best = max(((T, p) for T, p in zip(trios, probs) if lead in T), key=lambda x: x[1], default=None)
    if not best:
        return []
    return [j for j in best[0] if j != lead]


def meta_selection(gd: GameData, conn: sqlite3.Connection, team: list[PokemonSet], snap_id: int,
                   predictor: Predictor, top: int = 20) -> list[tuple[tuple, float]]:
    """Generic 'basic selection' against the metagame (no specific opponent):
    trio score = Σ_threat w(rank) · max_{i∈trio} P(i beats threat)."""
    threats = []
    for r in ma.ranking(conn, snap_id, top):
        c = ma.likely_sets(conn, gd, snap_id, r["species_id"], 1)
        if c:
            x = c[0]
            threats.append((PokemonSet(r["species_id"], x.ability, x.item, x.nature, x.sp, x.moves), ma.rank_weight(r["rank"])))
    P = [[predictor.duel(s, t).p_win for t, _ in threats] for s in team]
    tw = sum(w for _, w in threats) or 1
    out = []
    for S in combinations(range(len(team)), 3):
        sc = sum(w * max(P[i][k] for i in S) for k, (_, w) in enumerate(threats)) / tw
        out.append((S, round(sc, 4)))
    return sorted(out, key=lambda x: -x[1])
