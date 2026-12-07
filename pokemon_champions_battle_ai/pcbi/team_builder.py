"""Team building (team_builder).

Search: candidate sets come from in-game usage data (several variants per species: most
common set, alternative item, alternative 4th move). A fast proxy objective is optimised
with greedy construction + local search; the final teams are re-scored with the full
team_evaluator. Constraints: Species Clause, Item Clause, at most two Mega Stone holders,
user-fixed core members, excluded species.

The proxy objective combines
* meta coverage: Σ_threat w(rank) · (0.7·best + 0.3·second best P(member beats threat))
* type balance: penalties for stacked / unanswered weaknesses
* style terms (offense / defense / speed / pivots / hazards)
* user preferences (favourite species bonus, preferred types)
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass, field
from itertools import combinations
from typing import Optional

from . import meta_analyzer as ma
from . import type_analyzer as ta
from .battle_predictor import Predictor
from .gamedata import GameData
from .models import PokemonSet
from .selection_optimizer import meta_selection
from .team_evaluator import TeamReport, describe_member, evaluate_team

STYLES = {
    "balance": "バランス", "offense": "攻撃的", "defense": "防御的", "hyper": "高速展開",
    "cycle": "サイクル", "anti_meta": "環境上位対策",
}


@dataclass
class BuildRequest:
    style: str = "balance"
    core: list = field(default_factory=list)            # species ids (or PokemonSet) that must be included
    favorites: list = field(default_factory=list)       # species ids preferred
    preferred_types: list = field(default_factory=list)
    exclude: list = field(default_factory=list)
    n_proposals: int = 3
    pool_size: int = 45
    n_threats: int = 20


@dataclass
class Proposal:
    team: list
    report: TeamReport
    proxy: float
    selections: list                    # [(member indices, score)]
    win_routes: list
    loss_routes: list
    member_notes: dict


def candidate_variants(conn, gd: GameData, snap_id: int, sid: str) -> list[PokemonSet]:
    """Up to three distinct, usage-backed sets for a species."""
    base = ma.likely_sets(conn, gd, snap_id, sid, 6)
    if not base:
        return []
    variants: list[PokemonSet] = []
    seen = set()
    moves_all = [r["key"] for r in ma.distribution(conn, snap_id, sid, "move")]

    def add(c, moves=None, item=None):
        s = PokemonSet(sid, c.ability, item if item is not None else c.item, c.nature, c.sp, list(moves or c.moves))
        k = (s.item, tuple(sorted(s.moves)))
        if k not in seen:
            seen.add(k)
            variants.append(s)

    top = base[0]
    add(top)
    for c in base[1:]:
        if c.item != top.item:
            add(c)
            break
    if len(moves_all) > 4:
        alt = top.moves[:3] + [moves_all[4]]
        add(top, moves=alt)
    return variants[:3]


class Builder:
    def __init__(self, gd: GameData, conn: sqlite3.Connection, snap_id: Optional[int] = None,
                 predictor: Optional[Predictor] = None):
        self.gd = gd
        self.conn = conn
        s = ma.latest_snapshot(conn) if snap_id is None else None
        self.snap_id = snap_id if snap_id is not None else (s.id if s else None)
        self.pred = predictor or Predictor(gd)
        self._threats = None
        self._pwin: dict = {}

    # ---------------------------------------------------------------- threats
    def threats(self, n: int) -> list[tuple[str, list, float]]:
        if self._threats is None or len(self._threats) != n:
            out = []
            for r in ma.ranking(self.conn, self.snap_id, n):
                c = ma.likely_sets(self.conn, self.gd, self.snap_id, r["species_id"], 2)
                tot = sum(x.probability for x in c) or 1
                sets = [(PokemonSet(r["species_id"], x.ability, x.item, x.nature, x.sp, x.moves), x.probability / tot)
                        for x in c]
                out.append((r["species_id"], sets, ma.rank_weight(r["rank"])))
            self._threats = out
        return self._threats

    def pwin_vector(self, s: PokemonSet, n_threats: int) -> list[float]:
        key = (s.species, s.item, s.ability, s.nature, tuple(sorted(s.sp.items())), tuple(s.moves), n_threats)
        if key not in self._pwin:
            v = []
            for _, sets, _ in self.threats(n_threats):
                v.append(sum(self.pred.duel(s, t).p_win * w for t, w in sets))
            self._pwin[key] = v
        return self._pwin[key]

    # ---------------------------------------------------------------- proxy objective
    def proxy(self, team: list[PokemonSet], req: BuildRequest) -> float:
        if not team:
            return 0.0
        th = self.threats(req.n_threats)
        vecs = [self.pwin_vector(s, req.n_threats) for s in team]
        tw = sum(w for _, _, w in th) or 1
        cov = 0.0
        for k, (_, _, w) in enumerate(th):
            ps = sorted((v[k] for v in vecs), reverse=True)
            cov += w * (0.7 * ps[0] + 0.3 * (ps[1] if len(ps) > 1 else 0))
        cov /= tw
        info = [describe_member(self.gd, s) for s in team]
        rows = ta.team_type_summary(self.gd, [(m.name, m.types, m.set.ability) for m in info])
        type_pen = sum(0.04 * max(0, r["weak"] - 2) + (0.03 if r["unanswered"] else 0) + 0.02 * r["quad"] for r in rows)
        phys = sum(m.physical for m in info)
        spec = sum(m.special for m in info)
        bal = min(phys, spec) / max(1, max(phys, spec))
        speed_share = sum(1 for m in info if m.speed >= 150) / len(info)
        bulk = sum(m.stats["hp"] * (m.stats["def"] + m.stats["spd"]) for m in info) / len(info) / 60000
        pivots = any(m.pivots for m in info)
        hazards = any(m.hazards for m in info)
        setup = sum(1 for m in info if m.setup_moves)
        style = req.style
        st = 0.0
        if style == "offense":
            st = 0.08 * speed_share + 0.03 * setup + 0.04 * bal
        elif style == "hyper":
            st = 0.15 * speed_share + 0.05 * setup + 0.03 * hazards
        elif style == "defense":
            st = 0.12 * bulk + 0.03 * sum(1 for m in info if m.recovery)
        elif style == "cycle":
            st = 0.06 * pivots + 0.05 * bulk + 0.03 * hazards
        elif style == "anti_meta":
            st = 0.1 * cov
        else:
            st = 0.04 * bal + 0.03 * pivots + 0.02 * hazards + 0.03 * speed_share
        fav = 0.03 * sum(1 for s in team if s.species in req.favorites)
        ptype = 0.02 * sum(1 for m in info if set(m.types) & set(req.preferred_types))
        megas = sum(1 for m in info if m.is_mega_holder)
        mega_pen = 0.05 * max(0, megas - 2)
        return cov - type_pen + st + fav + ptype - mega_pen

    @staticmethod
    def legal_add(team: list[PokemonSet], s: PokemonSet, gd: GameData) -> bool:
        base = gd.species[s.species].base_species
        if any(gd.species[t.species].base_species == base for t in team):
            return False
        if s.item and any(t.item == s.item for t in team):
            return False
        return True

    # ---------------------------------------------------------------- build
    def build(self, req: BuildRequest) -> list[Proposal]:
        pool_species = [r["species_id"] for r in ma.ranking(self.conn, self.snap_id, req.pool_size)]
        for f in req.favorites + [c for c in req.core if isinstance(c, str)]:
            if f not in pool_species and f in self.gd.species:
                pool_species.append(f)
        pool_species = [s for s in pool_species if s not in req.exclude]
        pool = {sid: candidate_variants(self.conn, self.gd, self.snap_id, sid) for sid in pool_species}
        pool = {k: v for k, v in pool.items() if v}
        core_sets: list[PokemonSet] = []
        for c in req.core:
            if isinstance(c, PokemonSet):
                core_sets.append(c)
            elif c in pool:
                core_sets.append(pool[c][0])
        proposals: list[Proposal] = []
        banned: set = set()
        for p_i in range(req.n_proposals):
            team = list(core_sets)
            while len(team) < 6:
                best, best_v = None, -1e9
                for sid, vs in pool.items():
                    if sid in banned and sid not in req.core:
                        continue
                    for v in vs:
                        if not self.legal_add(team, v, self.gd):
                            continue
                        val = self.proxy(team + [v], req)
                        if val > best_v:
                            best, best_v = v, val
                if best is None:
                    break
                team.append(best)
            team = self._local_search(team, pool, req, banned, len(core_sets))
            rep = evaluate_team(self.gd, self.conn, team, req.style if req.style in ("balance", "offense", "defense",
                                                                                      "hyper", "cycle") else "balance",
                                self.pred, self.snap_id, req.n_threats)
            sels = meta_selection(self.gd, self.conn, team, self.snap_id, self.pred, req.n_threats)
            proposals.append(self._proposal(team, rep, self.proxy(team, req), sels))
            # diversify: ban the two highest-ranked non-core members of this proposal
            non_core = [s.species for s in team[len(core_sets):]]
            for s in non_core[:2]:
                banned.add(s)
        return proposals

    def _local_search(self, team, pool, req, banned, n_core, passes: int = 2):
        cur = self.proxy(team, req)
        for _ in range(passes):
            improved = False
            for i in range(n_core, len(team)):
                rest = team[:i] + team[i + 1:]
                for sid, vs in pool.items():
                    if sid in banned and sid not in req.core:
                        continue
                    for v in vs:
                        if not self.legal_add(rest, v, self.gd):
                            continue
                        cand = rest[:i] + [v] + rest[i:]
                        val = self.proxy(cand, req)
                        if val > cur + 1e-6:
                            team, cur, improved = cand, val, True
                            rest = team[:i] + team[i + 1:]
            if not improved:
                break
        return team

    def _proposal(self, team, rep: TeamReport, proxy: float, sels) -> Proposal:
        names = [m.name for m in rep.members]
        win, loss = [], []
        for m in rep.members:
            if m.setup_moves:
                win.append(f"{m.name}で{'/'.join(self.gd.moves[x].name for x in m.setup_moves)}を積んで全抜き")
        carriers: dict = {}
        for sid, a in rep.answers.items():
            if a["best"]:
                carriers.setdefault(a["best"], []).append(self.gd.species[sid].name)
        for k, v in sorted(carriers.items(), key=lambda kv: -len(kv[1]))[:3]:
            win.append(f"{k}が環境上位（{', '.join(v[:4])}）に対面有利")
        for t in rep.threats[:4]:
            loss.append(f"{t['name']}（使用率{t['rank']}位）に対面有利な枠がない（最大勝率{t['p_win']:.0%}）")
        for issue in rep.issues:
            if "集中" in issue or "4倍" in issue:
                loss.append(issue)
        notes = {}
        for m in rep.members:
            notes[m.name] = {
                "roles": m.roles, "item": self.gd.items[m.set.item].name if m.set.item in self.gd.items else None,
                "reason": self._member_reason(m, rep),
            }
        return Proposal(team, rep, round(proxy, 4), [(tuple(names[i] for i in s), v) for s, v in sels[:3]],
                        win, loss, notes)

    def _member_reason(self, m, rep: TeamReport) -> str:
        handles = [self.gd.species[sid].name for sid, a in rep.answers.items() if a["best"] == m.name]
        parts = ["役割: " + "・".join(m.roles)]
        if handles:
            parts.append("対面有利: " + ", ".join(handles[:5]))
        return " / ".join(parts)


def compare(proposals: list[Proposal]) -> list[dict]:
    rows = []
    for i, p in enumerate(proposals, 1):
        rows.append({"案": i, "総合": p.report.total, **p.report.scores,
                     "メンバー": " / ".join(m.name for m in p.report.members),
                     "主な課題": "; ".join(p.report.issues[:3])})
    return rows



