"""1v1 matchup model and 3v3 elimination estimate (battle_predictor).

Everything here is derived from damage_calculator distributions; no free-form guessing.

1v1 model (documented simplifications)
--------------------------------------
* Each side repeatedly uses one damaging move: A takes the move with the best worst case
  over B's replies (maximin), B takes its best reply to that move.
* Turn order: move priority, then effective Speed (Trick Room reverses); ties split 50/50.
* Per use, the damage distribution mixes accuracy (miss = 0), critical hits and multi-hit counts.
* Focus Sash / Sturdy: from full HP the first lethal hit leaves 1 HP (single-hit moves).
* Paralysis full-para chance in Champions is 1/8 per turn (Showdown champions conditions).
* NOT modelled: status moves, stat boosting, switching, recoil / Life Orb / Rough Skin chip,
  recovery items, weather/terrain changes during the fight. Results are therefore a
  *damage race* estimate and are labelled as such in the UI.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from itertools import combinations
from typing import Optional

from . import damage_calculator as dc
from .gamedata import GameData
from .models import BattleMon, Field, PokemonSet

MAX_TURNS = 8
HP_BUCKETS = 20  # HP fractions are bucketed to 5 % for caching


@dataclass
class MoveEval:
    move_id: str
    dist: dict          # damage -> probability for one use (accuracy/crit/multi-hit mixed)
    mean: float
    priority: int
    result: dc.DamageResult


@dataclass
class Duel:
    p_win: float                  # P(A wins the 1v1)
    a_move: Optional[str]
    b_move: Optional[str]
    a_first: float                # P(A acts first each turn)
    a_hits_to_ko: Optional[int]
    b_hits_to_ko: Optional[int]
    a_hp_left: float              # expected HP fraction of A if A wins
    b_hp_left: float              # expected HP fraction of B if B wins
    notes: list = field(default_factory=list)


class Predictor:
    """Caches damage distributions between concrete sets."""

    def __init__(self, gd: GameData, f: Optional[Field] = None):
        self.gd = gd
        self.f = f or Field()
        self._mons: dict = {}
        self._moves: dict = {}

    # ------------------------------------------------------------------ mons
    def mon(self, s: PokemonSet, mega: bool = True) -> BattleMon:
        key = (s.species, s.ability, s.item, s.nature, tuple(sorted((s.sp or {}).items())), mega)
        if key not in self._mons:
            use_mega = mega and s.mega_species(self.gd) is not None
            self._mons[key] = BattleMon.from_set(self.gd, s, mega=use_mega)
        return self._mons[key]

    def move_evals(self, a_set: PokemonSet, b_set: PokemonSet, a: BattleMon, b: BattleMon) -> list[MoveEval]:
        key = (id(a), id(b), tuple(a_set.moves))
        if key in self._moves:
            return self._moves[key]
        out = []
        for mid in a_set.moves:
            mv = self.gd.moves.get(mid)
            if not mv or mv.category == "Status":
                continue
            r = dc.calculate(self.gd, a, b, mv, self.f)
            if r.immune_reason:
                continue
            rc = dc.calculate(self.gd, a, b, mv, self.f, dc.MoveContext(is_crit=True))
            pc = dc.crit_chance(mv, a)
            acc = dc.hit_chance(mv, a, b, self.f)
            dist = dc._mixture(r, rc, pc, acc)
            mean = sum(v * p for v, p in dist.items())
            prio = mv.priority
            if a.has_ability("galewings") and mv.type == "Flying" and a.cur_hp == a.max_hp:
                prio += 1
            if a.has_ability("prankster") and mv.category == "Status":
                prio += 1
            out.append(MoveEval(mid, dist, mean, prio, r))
        self._moves[key] = out
        return out

    # ------------------------------------------------------------------ 1v1
    def duel(self, a_set: PokemonSet, b_set: PokemonSet, a_hp: float = 1.0, b_hp: float = 1.0) -> Duel:
        a_hp = round(a_hp * HP_BUCKETS) / HP_BUCKETS
        b_hp = round(b_hp * HP_BUCKETS) / HP_BUCKETS
        return self._duel(_key(a_set), _key(b_set), a_hp, b_hp, a_set, b_set)

    def _duel(self, ka, kb, a_hp, b_hp, a_set, b_set) -> Duel:
        ck = (ka, kb, a_hp, b_hp)
        cache = self.__dict__.setdefault("_duels", {})
        if ck in cache:
            return cache[ck]
        a = self.mon(a_set)
        b = self.mon(b_set)
        a_cur = max(1, round(a.max_hp * a_hp))
        b_cur = max(1, round(b.max_hp * b_hp))
        ma = self.move_evals(a_set, b_set, a, b)
        mb = self.move_evals(b_set, a_set, b, a)
        sa = dc.final_speed(a, self.f, self.f.attacker_side.tailwind)
        sb = dc.final_speed(b, self.f, self.f.defender_side.tailwind)
        notes = []
        if not ma and not mb:
            d = Duel(0.5, None, None, 0.5, None, None, a_hp, b_hp, ["双方有効な攻撃技なし"])
            cache[ck] = d
            return d

        def first_prob(pa, pb):
            if pa != pb:
                return 1.0 if pa > pb else 0.0
            if sa == sb:
                return 0.5
            faster = sa > sb
            if self.f.trick_room:
                faster = not faster
            return 1.0 if faster else 0.0

        def cum_ko(ev: Optional[MoveEval], hp: int, full: bool, holder: BattleMon) -> list[float]:
            if ev is None:
                return [0.0] * (MAX_TURNS + 1)
            sash = full and (holder.has_item("focussash") or holder.has_ability("sturdy")) and \
                (ev.result.hit_distribution == {1: 1.0})
            one = dc._compress(ev.dist, hp)
            d = {0: 1.0}
            out = [0.0]
            for k in range(1, MAX_TURNS + 1):
                nd: dict = {}
                for v, p in d.items():
                    for x, q in one.items():
                        nv = v + x
                        if sash and v == 0 and nv >= hp:
                            nv = hp - 1
                        nv = min(nv, hp)
                        nd[nv] = nd.get(nv, 0) + p * q
                d = nd
                out.append(sum(p for v, p in d.items() if v >= hp))
            return out

        par_a = 7 / 8 if a.status == "par" else 1.0
        par_b = 7 / 8 if b.status == "par" else 1.0

        def win_prob(ea: Optional[MoveEval], eb: Optional[MoveEval]) -> tuple[float, float]:
            Fa = cum_ko(ea, b_cur, b_hp >= 1.0, b)
            Fb = cum_ko(eb, a_cur, a_hp >= 1.0, a)
            if par_a < 1 or par_b < 1:  # full paralysis approximated as fewer effective attacks
                Fa = [Fa[min(MAX_TURNS, int(k * par_a + 0.5))] for k in range(MAX_TURNS + 1)]
                Fb = [Fb[min(MAX_TURNS, int(k * par_b + 0.5))] for k in range(MAX_TURNS + 1)]
            fp = first_prob(ea.priority if ea else -9, eb.priority if eb else -9)
            pw_first = sum((Fa[k] - Fa[k - 1]) * (1 - Fb[k - 1]) for k in range(1, MAX_TURNS + 1))
            pw_second = sum((Fa[k] - Fa[k - 1]) * (1 - Fb[k]) for k in range(1, MAX_TURNS + 1))
            pl_first = sum((Fb[k] - Fb[k - 1]) * (1 - Fa[k]) for k in range(1, MAX_TURNS + 1))
            pl_second = sum((Fb[k] - Fb[k - 1]) * (1 - Fa[k - 1]) for k in range(1, MAX_TURNS + 1))
            pw = fp * pw_first + (1 - fp) * pw_second
            pl = fp * pl_first + (1 - fp) * pl_second
            undecided = max(0.0, 1 - pw - pl)
            return pw + undecided / 2, fp

        # maximin move choice: A picks the move with the best worst case over B's replies,
        # then B picks its best reply to it (pure-strategy security level; avoids best-response cycling)
        b_opts = mb or [None]
        a_opts = ma or [None]
        ea = max(a_opts, key=lambda e: (round(min(win_prob(e, f)[0] for f in b_opts), 9), e.mean if e else 0))
        eb = min(b_opts, key=lambda f: (round(win_prob(ea, f)[0], 9), -(f.mean if f else 0)))
        p, fp = win_prob(ea, eb)
        na = _hits(ea, b_cur)
        nb = _hits(eb, a_cur)
        # expected remaining HP of the winner (damage taken before the KO)
        a_left = max(0.0, a_hp - (eb.mean / a.max_hp if eb else 0) * max(0, (na or MAX_TURNS) - (1 if fp >= 0.5 else 0)))
        b_left = max(0.0, b_hp - (ea.mean / b.max_hp if ea else 0) * max(0, (nb or MAX_TURNS) - (1 if fp < 0.5 else 0)))
        if sa == sb:
            notes.append("同速")
        d = Duel(round(p, 4), ea.move_id if ea else None, eb.move_id if eb else None, fp, na, nb,
                 round(max(a_left, 0.05) if p > 0.5 else a_left, 3), round(b_left, 3), notes)
        cache[ck] = d
        return d

    # ------------------------------------------------------------------ matrices
    def matrix(self, mine: list[PokemonSet], theirs: list[list[tuple[PokemonSet, float]]]) -> list[list[float]]:
        """P(mine[i] beats theirs[j]) averaged over each opponent's set candidates."""
        out = []
        for a in mine:
            row = []
            for cands in theirs:
                tot = sum(w for _, w in cands) or 1
                row.append(sum(self.duel(a, b).p_win * w for b, w in cands) / tot)
            out.append(row)
        return out

    # ------------------------------------------------------------------ 3v3
    def trio_value(self, mine: list[PokemonSet], theirs: list[PokemonSet]) -> float:
        """Estimated P(win) of a 3v3 elimination where each fight is a 1v1 duel, the winner keeps
        its remaining HP, and after a KO the side that lost a Pokémon sends in its best answer.
        Leads: average over the opponent's leads, my lead chosen to maximise that average."""
        mine_k = tuple(_key(s) for s in mine)
        theirs_k = tuple(_key(s) for s in theirs)
        sets = {**{_key(s): s for s in mine}, **{_key(s): s for s in theirs}}

        @lru_cache(maxsize=None)
        def V(alive_a: frozenset, alive_b: frozenset, act_a, hp_a, act_b, hp_b) -> float:
            # both actives fight
            d = self.duel(sets[act_a], sets[act_b], hp_a, hp_b)
            p = d.p_win
            ra = alive_a - {act_a}
            rb = alive_b - {act_b}
            # A wins this fight: B sends the replacement minimising A's value
            if rb:
                va = min(V(alive_a, rb, act_a, max(d.a_hp_left, 0.05), nb, 1.0) for nb in rb)
            else:
                va = 1.0
            # B wins: A sends best replacement
            if ra:
                vb = max(V(ra, alive_b, na, 1.0, act_b, max(d.b_hp_left, 0.05)) for na in ra)
            else:
                vb = 0.0
            return p * va + (1 - p) * vb

        fa, fb = frozenset(mine_k), frozenset(theirs_k)
        best = 0.0
        for la in mine_k:
            v = sum(V(fa, fb, la, 1.0, lb, 1.0) for lb in theirs_k) / len(theirs_k)
            best = max(best, v)
        return best

    def lead_values(self, mine: list[PokemonSet], theirs: list[PokemonSet]) -> dict:
        """Value of each of my leads (averaged over opponent leads)."""
        out = {}
        for la in mine:
            others = [s for s in mine if s is not la]
            vals = []
            for lb in theirs:
                vals.append(self._lead_value(la, others, lb, [s for s in theirs if s is not lb]))
            out[la.species] = sum(vals) / len(vals)
        return out

    def _lead_value(self, la, others_a, lb, others_b) -> float:
        # reuse trio_value machinery by ordering: lead first
        return self.trio_value_fixed_lead([la] + others_a, [lb] + others_b)

    def trio_value_fixed_lead(self, mine: list[PokemonSet], theirs: list[PokemonSet]) -> float:
        sets = {**{_key(s): s for s in mine}, **{_key(s): s for s in theirs}}

        @lru_cache(maxsize=None)
        def V(alive_a, alive_b, act_a, hp_a, act_b, hp_b):
            d = self.duel(sets[act_a], sets[act_b], hp_a, hp_b)
            ra, rb = alive_a - {act_a}, alive_b - {act_b}
            va = min((V(alive_a, rb, act_a, max(d.a_hp_left, 0.05), nb, 1.0) for nb in rb), default=1.0)
            vb = max((V(ra, alive_b, na, 1.0, act_b, max(d.b_hp_left, 0.05)) for na in ra), default=0.0)
            return d.p_win * va + (1 - d.p_win) * vb

        ka = [_key(s) for s in mine]
        kb = [_key(s) for s in theirs]
        return V(frozenset(ka), frozenset(kb), ka[0], 1.0, kb[0], 1.0)


def _hits(ev: Optional[MoveEval], hp: int) -> Optional[int]:
    if ev is None or ev.mean <= 0:
        return None
    one = dc._compress(ev.dist, hp)
    d = {0: 1.0}
    for k in range(1, MAX_TURNS + 1):
        nd: dict = {}
        for v, p in d.items():
            for x, q in one.items():
                nv = min(v + x, hp)
                nd[nv] = nd.get(nv, 0) + p * q
        d = nd
        if sum(p for v, p in d.items() if v >= hp) >= 0.5:
            return k
    return None


def _key(s: PokemonSet) -> tuple:
    return (s.species, s.ability, s.item, s.nature, tuple(sorted((s.sp or {}).items())), tuple(s.moves))


def all_trios(team: list) -> list[tuple]:
    return list(combinations(range(len(team)), 3))
