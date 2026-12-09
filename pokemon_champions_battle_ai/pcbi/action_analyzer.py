"""In-battle decision support (action_analyzer).

Given a :class:`BattleState`, compare the actions available this turn (attacks, switches,
status / setup / protect / recovery moves) and recommend one *with the numbers behind it*.

Method (all numeric; text is generated from the numbers afterwards)
-------------------------------------------------------------------
1. Opponent hypotheses: the opponent's active Pokémon is expanded into the most likely sets
   (``meta_analyzer.likely_sets`` with everything revealed so far forced in), weighted by their
   estimated probability. Unknowns are never fixed to a single guess.
2. One turn is simulated exactly for every (my action, opponent action, hypothesis):
   priority / Speed order, accuracy, critical hits and the full damage-roll distribution,
   Focus Sash / Sturdy, Stealth Rock / Spikes on switch-in, status, stat boosts, recovery.
3. The position after the turn is scored by letting both sides make one stay/switch decision
   (maximin; the incoming Pokémon takes a hit and hazards) and then playing the rest out with
   the 3v3 elimination model of ``battle_predictor`` (remaining HP, boosts and status carried
   over) → estimated P(win).
4. The opponent's reply is modelled two ways: worst case (min) and a softmax "likely" reply
   (β = 8 on the opponent's own value). Option score = 0.7·likely + 0.3·worst.
5. Actions whose main effect the model cannot evaluate (sleep, hazards, Taunt, ...) are listed
   with the facts but are not ranked against the others.
"""
from __future__ import annotations

import copy
import dataclasses
import math
import sqlite3
from dataclasses import dataclass, field
from typing import Optional

from . import damage_calculator as dc
from . import meta_analyzer as ma
from .battle_predictor import Predictor, _key, make_cond
from .battle_state_manager import BattleState, MonState
from .gamedata import GameData
from .models import BattleMon, PokemonSet

OPP_BETA = 8.0
N_HYPOTHESES = 3
BUCKET = 0.05

PROTECT_MOVES = {"protect", "detect", "spikyshield", "kingsshield", "banefulbunker", "silktrap", "burningbulwark",
                 "obstruct"}
WEATHER_HEAL = {"moonlight", "morningsun", "synthesis"}
SCREEN_MOVES = {"reflect": "reflect", "lightscreen": "light_screen", "auroraveil": "aurora_veil"}
SCREEN_JA = {"reflect": "リフレクター", "light_screen": "ひかりのかべ", "aurora_veil": "オーロラベール"}
PIVOT_MOVES = {"uturn", "voltswitch", "flipturn", "partingshot", "teleport", "chillyreception", "shedtail"}
STATUS_IMMUNE_ABIL = {
    "brn": {"waterveil", "waterbubble", "thermalexchange", "comatose", "purifyingsalt", "magicbounce", "goodasgold"},
    "par": {"limber", "comatose", "purifyingsalt", "magicbounce", "goodasgold"},
    "tox": {"immunity", "pastelveil", "comatose", "purifyingsalt", "magicbounce", "goodasgold"},
    "psn": {"immunity", "pastelveil", "comatose", "purifyingsalt", "magicbounce", "goodasgold"},
}
STATUS_IMMUNE_TYPE = {"brn": {"Fire"}, "par": {"Electric"}, "tox": {"Poison", "Steel"}, "psn": {"Poison", "Steel"}}
STATUS_JA = {"brn": "やけど", "par": "まひ", "tox": "もうどく", "psn": "どく", "slp": "ねむり", "frz": "こおり"}


# ------------------------------------------------------------------------------ data classes
@dataclass
class Hypothesis:
    set: PokemonSet
    weight: float
    note: str


@dataclass
class MoveCalc:
    move_id: str
    name: str
    min_pct: float
    max_pct: float
    ko_now: float              # P(KO with this one use) incl. accuracy & crits (weighted over hypotheses)
    ko_text: str
    effectiveness: float
    per_hypothesis: list = field(default_factory=list)


@dataclass
class Option:
    kind: str                  # attack / switch / setup / protect / recover / status / unmodelled
    key: str                   # "move:<id>" / "switch:<idx>"
    label: str
    score: Optional[float] = None
    likely: Optional[float] = None
    worst: Optional[float] = None
    opp_reply: dict = field(default_factory=dict)   # opponent action label -> probability (softmax)
    reasons: list = field(default_factory=list)
    risks: list = field(default_factory=list)
    outlook: list = field(default_factory=list)


@dataclass
class ActionReport:
    recommended: Optional[Option]
    options: list
    unranked: list
    hypotheses: list
    my_attacks: list
    opp_attacks: list
    speed: dict
    opp_expected: list         # [(label, probability)]
    current_value: Optional[float]
    assumptions: list
    warnings: list

    def text(self) -> str:
        """Conclusion-first summary in the fixed format."""
        if not self.recommended:
            return "【推奨行動】判断材料が不足しています\n" + "\n".join("・" + w for w in self.warnings)
        r = self.recommended
        alt = [o for o in self.options if o is not r][:2]
        lines = [f"【推奨行動】{r.label}（推定勝率 {r.score:.0%}）",
                 "【推奨理由】" + (" / ".join(r.reasons) or "他の選択肢より推定勝率が高い"),
                 "【相手の想定行動】" + " / ".join(f"{k} {v:.0%}" for k, v in self.opp_expected[:3]),
                 "【別の選択肢】" + (" / ".join(f"{o.label}（{o.score:.0%}）" for o in alt) or "なし"),
                 "【危険性】" + (" / ".join(r.risks) or "大きなリスクは検出されず"),
                 "【次ターンの展望】" + (" / ".join(r.outlook) or "-")]
        return "\n".join(lines)


# ------------------------------------------------------------------------------ helpers
def _bucket(x: float) -> float:
    if x <= 0:
        return 0.0
    return max(0.01, round(x / BUCKET) * BUCKET)


def _frac_dist(dist: dict, max_hp: int) -> dict:
    out: dict = {}
    for v, p in dist.items():
        f = round(v / max_hp / BUCKET) * BUCKET if v else 0.0
        out[f] = out.get(f, 0) + p
    return out


def _move_dist(gd, pred: Predictor, a: BattleMon, b: BattleMon, mid: str,
               rev: bool = False) -> Optional[tuple[dict, dc.DamageResult]]:
    """``rev``: the attacker is the opponent (field seen from its side)."""
    mv = gd.moves.get(mid)
    if not mv or mv.category == "Status":
        return None
    f = pred.fr if rev else pred.f
    r = dc.calculate(gd, a, b, mv, f)
    if r.immune_reason:
        return {0: 1.0}, r
    rc = dc.calculate(gd, a, b, mv, f, dc.MoveContext(is_crit=True))
    return dc._mixture(r, rc, dc.crit_chance(mv, a), dc.hit_chance(mv, a, b, f)), r


def _priority(gd, m: BattleMon, mid: Optional[str]) -> int:
    if mid is None:
        return 0
    if mid.startswith("switch"):
        return 7
    mv = gd.moves.get(mid)
    if not mv:
        return 0
    p = mv.priority
    if m.has_ability("galewings") and mv.type == "Flying" and m.cur_hp == m.max_hp:
        p += 1
    if m.has_ability("prankster") and mv.category == "Status":
        p += 1
    return p


def _hazard_frac(gd, m: BattleMon, side) -> float:
    if m.has_item("heavydutyboots") or m.has_ability("magicguard"):
        return 0.0
    x = 0.0
    if side.stealth_rock:
        x += 0.125 * gd.effectiveness("Rock", m.types)
    if side.spikes and dc.is_grounded(m, _NoField):
        x += {1: 1 / 8, 2: 1 / 6, 3: 1 / 4}.get(side.spikes, 0)
    return x


class _NF:
    gravity = False


_NoField = _NF()


# ------------------------------------------------------------------------------ analyzer
class ActionAnalyzer:
    def __init__(self, gd: GameData, conn: Optional[sqlite3.Connection], state: BattleState,
                 snap_id: Optional[int] = None, opp_sets: Optional[dict] = None, n_hyp: int = N_HYPOTHESES):
        self.gd, self.conn, self.st = gd, conn, state
        if snap_id is None and conn is not None:
            s = ma.latest_snapshot(conn)
            snap_id = s.id if s else None
        self.snap_id = snap_id
        self.opp_sets = opp_sets or {}          # species id -> PokemonSet given explicitly by the user
        self.n_hyp = n_hyp
        self.pred = Predictor(gd, state.field_for(True))
        self._memo: dict = {}
        self._leafmemo: dict = {}
        self._chips: dict = {}
        self._keys: dict = {}  # id(set) -> (set, _key(set)); sets are not changed once built
        self._preds: dict = {}  # my-side extras (frozenset of SideState flags) -> Predictor
        self._enc: dict = {}    # id(encored copy) -> (copy, original set)
        self._enc_made: dict = {}  # (id(original), move) -> encored copy

    # ---------------------------------------------------------------- sets
    def hypotheses(self, m: MonState) -> list[Hypothesis]:
        if m.species in self.opp_sets:
            return [Hypothesis(self.opp_sets[m.species], 1.0, "ユーザー指定の型")]
        if self.conn is None:
            raise ValueError("使用率DBが必要です")
        c = ma.likely_sets(self.conn, self.gd, self.snap_id, m.species, self.n_hyp, m.known_info())
        tot = sum(x.probability for x in c) or 1
        out = []
        for x in c:
            item = None if m.item_consumed else x.item
            out.append(Hypothesis(PokemonSet(m.species, x.ability, item, x.nature, x.sp, list(x.moves)),
                                  x.probability / tot, x.note))
        return out

    def _main_set(self, m: MonState) -> PokemonSet:
        return self.hypotheses(m)[0].set

    def _my_set(self, m: MonState) -> PokemonSet:
        s = m.to_set()
        if s is None:
            raise ValueError(f"自分の {self.gd.species[m.species].name} の型（性格・SP・技）が未登録です")
        if m.item_consumed:
            s.item = None
        return s

    # ---------------------------------------------------------------- opponent backline
    def opp_roster(self) -> list[tuple[MonState, bool]]:
        """Opponent's brought Pokémon: revealed ones + assumed ones for unknown slots."""
        opp = self.st.opp
        seen = [m for m in opp.team if m.revealed]
        out = [(m, False) for m in seen]
        missing = 3 - len(seen)
        if missing > 0:
            cands = [m for m in opp.team if not m.revealed]
            mine = [self._my_set(m) for m in self.st.me.team if not m.fainted]
            scored = []
            for m in cands:
                s = self._main_set(m)
                scored.append((sum(1 - self.pred.duel(x, s).p_win for x in mine) / max(1, len(mine)), m))
            scored.sort(key=lambda t: -t[0])
            out += [(m, True) for _, m in scored[:missing]]
        return out

    def _sk(self, s) -> tuple:
        e = self._keys.get(id(s))
        if e is None or e[0] is not s:
            e = self._keys[id(s)] = (s, _key(s))
        return e[1]

    def _P(self, fx) -> Predictor:
        """Predictor whose field has the extra flags ``fx`` set on my side (screens I just set up)."""
        if not fx:
            return self.pred
        if fx not in self._preds:
            f = copy.deepcopy(self.pred.f)
            for k in fx:
                setattr(f.attacker_side, k, True)
            self._preds[fx] = Predictor(self.gd, f)
        return self._preds[fx]

    def _encored(self, s, move: str):
        """A copy of the opponent's set that can only use ``move`` (Encore)."""
        k = (id(s), move)
        c = self._enc_made.get(k)
        if c is None:
            c = dataclasses.replace(s, moves=[move])
            self._enc_made[k] = c
            self._enc[id(c)] = (c, s)
        return c

    def _unenc(self, side) -> tuple:
        """Side tuple with Encore lifted (after the fight it applied to, or on a switch)."""
        if not self._enc:
            return side
        out = []
        for x in side:
            e = self._enc.get(id(x[0]))
            out.append((e[1],) + tuple(x[1:]) if e and e[0] is x[0] else x)
        return tuple(out)

    def _pos(self, side) -> tuple:
        return tuple((self._sk(x[0]),) + tuple(x[1:]) for x in side)

    # ---------------------------------------------------------------- position value
    def _value(self, my, op, a, b, a_cond, b_cond, fx=None) -> float:
        """3v3 elimination estimate. my/op: tuples of (set, hp, status, mega_ok)."""
        key = (self._pos(my), self._pos(op), a, b, a_cond, b_cond, fx)
        if key in self._memo:
            return self._memo[key]
        alive_a = [i for i, x in enumerate(my) if x[1] > 0]
        alive_b = [j for j, x in enumerate(op) if x[1] > 0]
        if not alive_b:
            return 1.0
        if not alive_a:
            return 0.0
        if a is None or my[a][1] <= 0:
            v = max(self._value(my, op, i, b, make_cond(None, my[i][2]), b_cond, fx) for i in alive_a)
        elif b is None or op[b][1] <= 0:
            v = min(self._value(my, op, a, j, a_cond, make_cond(None, op[j][2]), fx) for j in alive_b)
        else:
            sa, sb = my[a], op[b]
            d = self._P(fx).duel(sa[0], sb[0], sa[1], sb[1], a_cond, b_cond, sa[3], sb[3])
            my_w = my[:a] + ((sa[0], _bucket(max(d.a_hp_left, 0.05)), sa[2], sa[3]),) + my[a + 1:]
            op_w = op[:b] + ((sb[0], 0.0, sb[2], sb[3]),) + op[b + 1:]
            va = self._value(my_w, self._unenc(op_w), a, None, a_cond, None)
            my_l = my[:a] + ((sa[0], 0.0, sa[2], sa[3]),) + my[a + 1:]
            op_l = op[:b] + ((sb[0], _bucket(max(d.b_hp_left, 0.05)), sb[2], sb[3]),) + op[b + 1:]
            vb = self._value(my_l, self._unenc(op_l), None, b, None, b_cond)
            v = d.p_win * va + (1 - d.p_win) * vb
        self._memo[key] = v
        return v

    def _chip(self, att, dfn, rev: bool = False, fx=None) -> float:
        """Mean damage fraction of the attacker's strongest move (by mean) on the defender.
        ``rev``: the attacker is the opponent."""
        k = (self._sk(att[0]), att[3], self._sk(dfn[0]), dfn[3], dfn[2], rev, fx)
        if k not in self._chips:
            P = self._P(fx)
            A = P.mon(att[0], att[3], make_cond(None, att[2]))
            B = P.mon(dfn[0], dfn[3], make_cond(None, dfn[2]))
            evs = P.move_evals(att[0], dfn[0], A, B, rev=rev)
            self._chips[k] = max((e.mean for e in evs), default=0.0) / B.max_hp
        return self._chips[k]

    def _leaf(self, my, op, a, b, a_cond, b_cond, fx=None) -> float:
        """Position value after a turn, letting each side make one switch decision first
        (maximin: I choose stay/switch, the opponent answers). The incoming Pokémon takes the
        mean damage of the staying side's strongest move plus entry hazards; the elimination
        model (:meth:`_value`) then plays the rest out without further switches."""
        my, op = tuple(my), tuple(op)
        if a is None or b is None or my[a][1] <= 0 or op[b][1] <= 0:
            return self._value(my, op, a, b, a_cond, b_cond, fx)
        key = (self._pos(my), self._pos(op), a, b, a_cond, b_cond, fx)
        if key in self._leafmemo:
            return self._leafmemo[key]
        gd, st = self.gd, self.st
        mine = [None] + [i for i, x in enumerate(my) if i != a and x[1] > 0]
        theirs = [None] + [j for j, x in enumerate(op) if j != b and x[1] > 0]
        best = -1.0
        for i in mine:
            worst = 2.0
            for j in theirs:
                my2, op2 = list(my), list(op if j is None else self._unenc(op))  # switching out ends Encore
                a2, ac2, b2, bc2 = a, a_cond, b, b_cond
                if i is not None:
                    a2, ac2 = i, make_cond(None, my[i][2])
                    m = self.pred.mon(my[i][0], my[i][3], ac2)
                    dmg = _hazard_frac(gd, m, st.me.side) + (self._chip(op[b], my[i], True, fx) if j is None else 0.0)
                    my2[i] = (my[i][0], _bucket(my[i][1] - dmg), my[i][2], my[i][3])
                if j is not None:
                    b2, bc2 = j, make_cond(None, op[j][2])
                    m = self.pred.mon(op[j][0], op[j][3], bc2)
                    dmg = _hazard_frac(gd, m, st.opp.side) + (self._chip(my[a], op2[j], False, fx) if i is None else 0.0)
                    op2[j] = (op[j][0], _bucket(op[j][1] - dmg), op[j][2], op[j][3])
                v = self._value(tuple(my2), tuple(op2), a2 if my2[a2][1] > 0 else None,
                                b2 if op2[b2][1] > 0 else None, ac2, bc2, fx)
                worst = min(worst, v)
            best = max(best, worst)
        self._leafmemo[key] = best
        return best

    # ---------------------------------------------------------------- main
    def analyze(self) -> ActionReport:
        gd, st = self.gd, self.st
        warnings = st.validate(gd)
        me_m, op_m = st.me.active_mon(), st.opp.active_mon()
        if me_m is None or op_m is None:
            return ActionReport(None, [], [], [], [], [], {}, [], None, [], warnings + ["場のポケモンが未入力です"])
        if me_m.fainted:
            return self._replacement_report(warnings)
        my_set = self._my_set(me_m)
        hyps = self.hypotheses(op_m)
        roster = self.opp_roster()
        my_mega_ok = lambda idx: (not st.me.mega_used) or st.me.team[idx].mega  # noqa: E731
        op_mega_ok = lambda m: (not st.opp.mega_used) or m.mega  # noqa: E731

        my_list = []
        for i, m in enumerate(st.me.team):
            my_list.append((self._my_set(m), _bucket(m.hp_pct / 100), m.status, my_mega_ok(i)))
        a_idx = st.me.active
        a_cond = make_cond(me_m.boosts, me_m.status, me_m.item_consumed)
        b_cond = make_cond(op_m.boosts, op_m.status, op_m.item_consumed)

        assumptions = [
            "相手の型は使用率データ上位の候補で場合分け（判明済みの技・持ち物・特性は固定）",
            "1ターンを厳密計算（乱数・急所・命中・行動順）した後の局面を3対3の逐次ダメージレースで評価",
            f"相手の行動は『相手にとっての評価値』のソフトマックス（β={OPP_BETA}）で想定、最悪ケースも併記",
            "相手の変化技・積み技、どく/もうどく・天候の継続ダメージ、交代読みの二重読みは数値モデル外",
        ]
        if any(self._kind(gd.moves[m]) in ("screen", "encore") for m in my_set.moves if m in gd.moves):
            assumptions.append("壁・アンコールの効果は今の1対1が終わるまで続くとみなす（実際は壁5ターン・ひかりのねんどで8ターン、"
                               "アンコール3ターン。相手が交代すればアンコールは解ける）")
        if any(assumed for _, assumed in roster):
            assumptions.append("相手の未判明の控えは、こちらの残りメンバーに強い個体を選出していると仮定")

        # opponent side list per hypothesis
        def op_list(h: Hypothesis):
            lst, b_i = [], None
            for m, assumed in roster:
                if m is op_m:
                    s = h.set
                    b_i = len(lst)
                else:
                    s = self._main_set(m)
                lst.append((s, _bucket(m.hp_pct / 100), m.status, op_mega_ok(m)))
            if b_i is None:
                lst.append((h.set, _bucket(op_m.hp_pct / 100), op_m.status, op_mega_ok(op_m)))
                b_i = len(lst) - 1
            return tuple(lst), b_i

        my_t = tuple(my_list)
        cur = 0.0
        hyp_lists = []
        for h in hyps:
            ol, b_i = op_list(h)
            hyp_lists.append((h, ol, b_i))
            cur += h.weight * self._leaf(my_t, ol, a_idx, b_i, a_cond, b_cond)

        # ----------------------------------------------------------- my options
        options, unranked = [], []
        locked = None
        if me_m.last_move and gd.items.get(my_set.item) and gd.items[my_set.item].is_choice:
            locked = me_m.last_move
        for mid in my_set.moves:
            mv = gd.moves.get(mid)
            if not mv:
                continue
            if locked and mid != locked:
                continue
            kind = self._kind(mv)
            label = mv.name
            if kind == "protect" and st.log and (st.log[-1].my_action or "") == f"move:{mid}":
                unranked.append(Option("unmodelled", f"move:{mid}", label,
                                       reasons=["連続使用は失敗しやすい（成功率1/3）"]))
                continue
            if kind == "screen" and getattr(st.me.side, SCREEN_MOVES[mid]):
                unranked.append(Option("unmodelled", f"move:{mid}", label, reasons=["既に張られているため失敗する"]))
                continue
            if kind == "screen" and mid == "auroraveil" and st.weather != "Snow":
                unranked.append(Option("unmodelled", f"move:{mid}", label, reasons=["天気が「ゆき」でないと失敗する"]))
                continue
            if kind == "unmodelled":
                unranked.append(Option("unmodelled", f"move:{mid}", label, reasons=self._unmodelled_note(mv)))
                continue
            options.append(Option(kind, f"move:{mid}", label))
        for i in st.me.bench():
            options.append(Option("switch", f"switch:{i}", f"{gd.species[st.me.team[i].species].name}に交代"))

        # ----------------------------------------------------------- evaluate
        opp_choice_tot: dict = {}
        for o in options:
            likely = worst = 0.0
            reply: dict = {}
            outcomes = []
            for h, ol, b_i in hyp_lists:
                vals = self._eval_option(o, my_t, ol, a_idx, b_i, a_cond, b_cond, h, roster, op_m)
                # vals: opp action label -> (value, detail)
                labels = list(vals)
                vs = [vals[k][0] for k in labels]
                mn = min(vs)
                ws = [math.exp(-OPP_BETA * (v - mn)) for v in vs]
                tw = sum(ws)
                probs = [w / tw for w in ws]
                likely += h.weight * sum(p * v for p, v in zip(probs, vs))
                worst += h.weight * mn
                for k, p in zip(labels, probs):
                    reply[k] = reply.get(k, 0) + h.weight * p
                outcomes.append((h, vals, dict(zip(labels, probs))))
            o.likely, o.worst = round(likely, 4), round(worst, 4)
            o.score = round(0.7 * likely + 0.3 * worst, 4)
            o.opp_reply = dict(sorted(reply.items(), key=lambda kv: -kv[1]))
            o._outcomes = outcomes  # type: ignore[attr-defined]
            for k, p in reply.items():
                opp_choice_tot[k] = opp_choice_tot.get(k, 0) + p / max(1, len(options))
        options.sort(key=lambda o: -(o.score or 0))
        best = options[0] if options else None

        # ----------------------------------------------------------- facts for display
        my_mon = self.pred.mon(my_set, my_mega_ok(a_idx), a_cond)
        my_attacks, opp_attacks, speed = self._facts(my_set, my_mon, hyps, op_m, b_cond)
        for o in options:
            self._explain(o, my_attacks, opp_attacks, speed, cur)
        if best is not None:
            opp_expected = list(best.opp_reply.items())
        else:
            opp_expected = sorted(opp_choice_tot.items(), key=lambda kv: -kv[1])
        if any("信頼度低" in h.note for h in hyps):
            warnings.append("相手の型推定は使用率データがなく信頼度が低い")
        # position value = value of the best available action (consistent with the option scores)
        value = best.score if best is not None else round(cur, 4)
        return ActionReport(best, options, unranked, hyps, my_attacks, opp_attacks, speed, opp_expected,
                            value, assumptions, warnings)

    # ---------------------------------------------------------------- option kinds
    def _kind(self, mv) -> str:
        if mv.category != "Status":
            return "attack"
        if mv.id in PROTECT_MOVES:
            return "protect"
        if mv.id in SCREEN_MOVES:
            return "screen"
        if mv.id == "encore":
            return "encore"
        if mv.heal or mv.id in WEATHER_HEAL:
            return "recover"
        if mv.target == "self" and mv.boosts:
            return "setup"
        if mv.status in ("brn", "par", "tox", "psn") and mv.target == "normal":
            return "status"
        return "unmodelled"

    def _unmodelled_note(self, mv) -> list:
        if mv.status == "slp":
            return ["ねむり状態は数値モデル外（成功すれば1〜3ターン行動不能）"]
        if mv.target == "foeSide":
            return ["設置技：交代先へのダメージは数値モデル外"]
        return ["この技の効果は数値モデル外（効果説明を参照）"]

    # ---------------------------------------------------------------- one-turn simulation
    def _eval_option(self, o: Option, my_t, op_t, a_i, b_i, a_cond, b_cond, h, roster, op_m) -> dict:
        gd, pred, st = self.gd, self.pred, self.st
        out = {}
        my_set, my_hp, my_status, my_mega = my_t[a_i]
        op_set, op_hp, op_status, op_mega = op_t[b_i]
        # opponent actions: damaging moves of this hypothesis (+ Choice lock), and switches
        op_item = gd.items.get(op_set.item) if op_set.item else None
        opp_moves = [m for m in op_set.moves if m in gd.moves and gd.moves[m].category != "Status"]
        if op_m.last_move and op_item and op_item.is_choice and op_m.last_move in opp_moves:
            opp_moves = [op_m.last_move]
        opp_actions = [("move", m) for m in opp_moves] or [("none", None)]
        for j, x in enumerate(op_t):
            if j != b_i and x[1] > 0:
                opp_actions.append(("switch", j))

        for kind_b, arg_b in opp_actions:
            label = (gd.moves[arg_b].name if kind_b == "move" else
                     f"{gd.species[op_t[arg_b][0].species].name}に交代" if kind_b == "switch" else "何もしない")
            v = self._simulate(o, kind_b, arg_b, my_t, op_t, a_i, b_i, a_cond, b_cond)
            out[label] = (v, None)
        return out

    def _simulate(self, o, kind_b, arg_b, my_t, op_t, a_i, b_i, a_cond, b_cond) -> float:
        """Expected position value after one turn."""
        gd, pred, st = self.gd, self.pred, self.st
        # who is on the field after switches
        new_a, new_acond = a_i, a_cond
        if o.kind == "switch":
            new_a = int(o.key.split(":")[1])
            new_acond = make_cond(None, my_t[new_a][2])
        new_b, new_bcond = b_i, b_cond
        if kind_b == "switch":
            new_b = arg_b
            new_bcond = make_cond(None, op_t[new_b][2])
        my = list(my_t)
        op = list(op_t)
        # hazards on switch-in
        if new_a != a_i:
            m = pred.mon(my[new_a][0], my[new_a][3], new_acond)
            my[new_a] = (my[new_a][0], _bucket(my[new_a][1] - _hazard_frac(gd, m, st.me.side)), my[new_a][2], my[new_a][3])
        if new_b != b_i:
            m = pred.mon(op[new_b][0], op[new_b][3], new_bcond)
            op[new_b] = (op[new_b][0], _bucket(op[new_b][1] - _hazard_frac(gd, m, st.opp.side)), op[new_b][2], op[new_b][3])
        A = pred.mon(my[new_a][0], my[new_a][3], new_acond)
        B = pred.mon(op[new_b][0], op[new_b][3], new_bcond)
        a_move = o.key.split(":")[1] if o.key.startswith("move:") else None
        b_move = arg_b if kind_b == "move" else None

        # each side's effect distribution
        def attack_dist(att, dfn, mid, dfn_hp, rev=False, P=None):
            if mid is None:
                return None
            mv = gd.moves[mid]
            if mv.category == "Status":
                return None
            r = _move_dist(gd, P or pred, att, dfn, mid, rev)
            if r is None:
                return None
            dist, res = r
            fd = _frac_dist(dist, dfn.max_hp)
            # Focus Sash / Sturdy at full HP vs single-hit moves
            if dfn_hp >= 1.0 and (dfn.has_item("focussash") or dfn.has_ability("sturdy")) and res.hits == 1 \
                    and res.hit_distribution == {1: 1.0}:
                fd2: dict = {}
                for f_, p in fd.items():
                    k = min(f_, 0.99) if f_ >= 1.0 else f_
                    fd2[k] = fd2.get(k, 0) + p
                fd = fd2
            return fd

        pa = _priority(gd, A, a_move) if o.kind != "switch" else 7
        pb = _priority(gd, B, b_move) if kind_b != "switch" else 7
        if pa != pb:
            a_first = 1.0 if pa > pb else 0.0
        else:
            sa = dc.final_speed(A, pred.f, st.me.side.tailwind)
            sb = dc.final_speed(B, pred.f, st.opp.side.tailwind)
            a_first = 0.5 if sa == sb else (1.0 if (sa > sb) != pred.f.trick_room else 0.0)

        a_hp0, b_hp0 = my[new_a][1], op[new_b][1]
        da = attack_dist(A, B, a_move, b_hp0) if o.kind == "attack" else None
        db = attack_dist(B, A, b_move, a_hp0, True) if (b_move and not (o.kind == "protect")) else None
        if b_move and gd.moves[b_move].category != "Status" and o.kind == "protect" and not gd.moves[b_move].flag("protect"):
            db = attack_dist(B, A, b_move, a_hp0, True)  # moves that bypass Protect
        par_a = 7 / 8 if A.status == "par" else 1.0
        par_b = 7 / 8 if B.status == "par" else 1.0

        # screens: set before the opponent's hit only when I move first
        scr = frozenset([SCREEN_MOVES[a_move]]) if o.kind == "screen" else None
        db_scr = (attack_dist(B, A, b_move, a_hp0, True, self._P(scr)) if scr and b_move else None)
        # Encore: locks the target into the move it used last. Moving first, that is its previous move,
        # and it is made to use it this very turn; moving second, it is the move it just used.
        # Fails on a target that has just switched in, and against Aroma Veil / Mental Herb.
        op_last = st.opp.active_mon().last_move if st.opp.active_mon() else None
        enc_blocked = B.has_ability("aromaveil") or (B.has_item("mentalherb") and not B.item_consumed)

        total = 0.0
        for first, pf in ((True, a_first), (False, 1 - a_first)):
            if pf <= 0:
                continue
            dbx, enc = db, None
            if scr and first:
                dbx = db_scr
            if o.kind == "encore" and not enc_blocked and kind_b != "switch":
                if first:
                    enc = op_last if (new_b == b_i and op_last in gd.moves) else None
                    if enc:
                        dbx = attack_dist(B, A, enc, a_hp0, True)
                else:
                    enc = b_move
            for (fa, qa) in (da.items() if da else [(0.0, 1.0)]):
                for (fb, qb) in (dbx.items() if dbx else [(0.0, 1.0)]):
                    p = pf * qa * qb
                    if p < 1e-6:
                        continue
                    total += p * self._resolve(o, first, fa, fb, par_a, par_b, my, op, new_a, new_b, new_acond,
                                               new_bcond, A, B, scr, enc)
        return total

    def _resolve(self, o, a_first, fa, fb, par_a, par_b, my, op, ia, ib, acond, bcond, A, B,
                 scr=None, enc=None) -> float:
        gd, st = self.gd, self.st
        a_hp, b_hp = my[ia][1], op[ib][1]
        acts_a = o.kind not in ("switch",)
        value = 0.0
        # full paralysis split
        for a_moves, pa_ in ((True, par_a), (False, 1 - par_a)) if acts_a else ((False, 1.0),):
            for b_moves, pb_ in ((True, par_b), (False, 1 - par_b)):
                if pa_ * pb_ <= 0:
                    continue
                ah, bh = a_hp, b_hp
                ac, bc = acond, bcond
                b_status = op[ib][2]
                status_used = False
                acted = False
                order = ("a", "b") if a_first else ("b", "a")
                for side in order:
                    if side == "a":
                        if not a_moves or ah <= 0:
                            continue
                        acted = True
                        if o.kind == "attack":
                            bh = max(0.0, bh - fa)
                        elif o.kind == "setup":
                            ac = self._boosted(ac, gd.moves[o.key.split(":")[1]].boosts, A)
                        elif o.kind == "recover":
                            ah = min(1.0, ah + self._heal_frac(o.key.split(":")[1]))
                        elif o.kind == "status":
                            status_used = True  # resolved below as a hit / miss split
                    else:
                        if not b_moves or bh <= 0:
                            continue
                        ah = max(0.0, ah - fb)
                my2 = list(my)
                op2 = list(op)
                my2[ia] = (my2[ia][0], _bucket(ah), my2[ia][2], my2[ia][3])
                op2[ib] = (op2[ib][0], _bucket(bh), op2[ib][2], op2[ib][3])
                fx = scr if (scr and acted) else None
                if enc and acted and bh > 0:
                    op2[ib] = (self._encored(op2[ib][0], enc),) + tuple(op2[ib][1:])
                if status_used:
                    mid = o.key.split(":")[1]
                    mv = gd.moves[mid]
                    p_hit = self._status_chance(mv, A, B, b_status)
                    v_hit = 0.0
                    if p_hit > 0 and bh > 0:
                        op3 = list(op2)
                        op3[ib] = (op3[ib][0], op3[ib][1], mv.status, op3[ib][3])
                        bc3 = make_cond(dict(bc[0]) if bc else None, mv.status, bool(bc and bc[2]))
                        v_hit = self._leaf(tuple(my2), tuple(op3), ia, ib, ac, bc3)
                    v_miss = self._leaf(tuple(my2), tuple(op2), ia, ib, ac, bc)
                    v = p_hit * v_hit + (1 - p_hit) * v_miss if bh > 0 else v_miss
                else:
                    v = self._leaf(tuple(my2), tuple(op2), ia if ah > 0 else None, ib if bh > 0 else None,
                                    ac if ah > 0 else None, bc if bh > 0 else None, fx)
                value += pa_ * pb_ * v
        return value

    def _boosted(self, cond, boosts: dict, A: BattleMon):
        cur = dict(cond[0]) if cond else {}
        for k, v in (boosts or {}).items():
            if A.has_ability("contrary"):
                v = -v
            if A.has_ability("simple"):
                v *= 2
            cur[k] = max(-6, min(6, cur.get(k, 0) + v))
        return make_cond(cur, cond[1] if cond else A.status, bool(cond and cond[2]))

    def _heal_frac(self, mid: str) -> float:
        mv = self.gd.moves[mid]
        if mid in WEATHER_HEAL:
            w = self.st.weather
            return 2 / 3 if w == "Sun" else 0.5 if w is None else 0.25
        if mv.heal:
            if mid == "shoreup" and self.st.weather == "Sand":
                return 2 / 3
            return mv.heal[0] / mv.heal[1]
        return 0.0

    def _status_chance(self, mv, A: BattleMon, B: BattleMon, b_status) -> float:
        if b_status:
            return 0.0
        st = mv.status
        if B.ability in STATUS_IMMUNE_ABIL.get(st, set()):
            return 0.0
        if set(B.types) & STATUS_IMMUNE_TYPE.get(st, set()) and not (st in ("tox", "psn") and A.has_ability("corrosion")):
            return 0.0
        if mv.id == "thunderwave" and self.gd.effectiveness("Electric", B.types) == 0:
            return 0.0
        if self.st.terrain == "Misty" and dc.is_grounded(B, self.pred.f):
            return 0.0
        return dc.hit_chance(mv, A, B, self.pred.f)

    # ---------------------------------------------------------------- facts
    def _facts(self, my_set, my_mon, hyps, op_m, b_cond):
        gd, pred, st = self.gd, self.pred, self.st
        my_attacks, opp_attacks = [], []
        for mid in my_set.moves:
            mv = gd.moves.get(mid)
            if not mv or mv.category == "Status":
                continue
            rows, ko, lo, hi, eff = [], 0.0, 1e9, 0.0, 1.0
            for h in hyps:
                B = pred.mon(h.set, (not st.opp.mega_used) or op_m.mega, b_cond)
                B = _with_hp(B, op_m.hp_pct / 100)
                r = dc.calculate(gd, my_mon, B, mv, pred.f)
                if r.immune_reason:
                    rows.append((h, r, 0.0))
                    lo = 0 if lo == 1e9 else min(lo, 0)
                    eff = 0
                    continue
                rc = dc.calculate(gd, my_mon, B, mv, pred.f, dc.MoveContext(is_crit=True))
                dist = dc._mixture(r, rc, dc.crit_chance(mv, my_mon), dc.hit_chance(mv, my_mon, B, pred.f))
                k = sum(p for v, p in dist.items() if v >= B.cur_hp)
                if B.cur_hp == B.max_hp and (B.has_item("focussash") or B.has_ability("sturdy")) and r.hits == 1:
                    k = 0.0
                ko += h.weight * k
                lo, hi = min(lo, r.min_pct), max(hi, r.max_pct)
                eff = r.effectiveness
                rows.append((h, r, k))
            my_attacks.append(MoveCalc(mid, mv.name, round(lo if lo != 1e9 else 0, 1), round(hi, 1), round(ko, 4),
                                       rows[0][1].ko_text() if rows and not rows[0][1].immune_reason else "効果なし",
                                       eff, rows))
        my_cur = _with_hp(my_mon, (st.me.active_mon().hp_pct) / 100)
        seen: dict = {}
        for h in hyps:
            B = pred.mon(h.set, (not st.opp.mega_used) or op_m.mega, b_cond)
            for mid in h.set.moves:
                mv = gd.moves.get(mid)
                if not mv or mv.category == "Status":
                    continue
                r = dc.calculate(gd, B, my_cur, mv, pred.fr)
                if r.immune_reason:
                    continue
                rc = dc.calculate(gd, B, my_cur, mv, pred.fr, dc.MoveContext(is_crit=True))
                dist = dc._mixture(r, rc, dc.crit_chance(mv, B), dc.hit_chance(mv, B, my_cur, pred.fr))
                k = sum(p for v, p in dist.items() if v >= my_cur.cur_hp)
                d = seen.setdefault(mid, {"w": 0.0, "lo": 1e9, "hi": 0.0, "ko": 0.0, "r": r,
                                          "revealed": mid in op_m.moves})
                d["w"] += h.weight
                d["lo"], d["hi"] = min(d["lo"], r.min_pct), max(d["hi"], r.max_pct)
                d["ko"] += h.weight * k
        for mid, d in sorted(seen.items(), key=lambda kv: -kv[1]["hi"]):
            mc = MoveCalc(mid, gd.moves[mid].name, round(d["lo"], 1), round(d["hi"], 1),
                          round(d["ko"], 4), d["r"].ko_text(), d["r"].effectiveness)
            mc.per_hypothesis = [("判明済み" if d["revealed"] else f"所持推定 {d['w']:.0%}")]
            opp_attacks.append(mc)
        # speed facts
        my_spe = dc.final_speed(my_mon, pred.f, st.me.side.tailwind)
        rows = []
        for h in hyps:
            B = pred.mon(h.set, (not st.opp.mega_used) or op_m.mega, b_cond)
            rows.append((h.weight, dc.final_speed(B, pred.f, st.opp.side.tailwind), self.gd.items[h.set.item].name
                         if h.set.item in self.gd.items else "-"))
        p_faster = sum(w for w, s, _ in rows if (my_spe > s) != pred.f.trick_room and my_spe != s)
        p_tie = sum(w for w, s, _ in rows if my_spe == s)
        rng = _speed_range(gd, op_m, pred, st, b_cond)
        speed = {"mine": my_spe, "opp_candidates": rows, "p_faster": round(p_faster, 3), "p_tie": round(p_tie, 3),
                 "opp_range": rng, "trick_room": pred.f.trick_room}
        return my_attacks, opp_attacks, speed

    def _explain(self, o: Option, my_attacks, opp_attacks, speed, cur):
        gd = self.gd
        if o.kind == "attack":
            mc = next((m for m in my_attacks if m.move_id == o.key.split(":")[1]), None)
            if mc:
                o.reasons.append(f"{mc.name}: {mc.min_pct:.0f}〜{mc.max_pct:.0f}%（このターン撃破率 {mc.ko_now:.0%}）")
                if mc.effectiveness >= 2:
                    o.reasons.append(f"効果抜群（×{mc.effectiveness:g}）")
                elif 0 < mc.effectiveness < 1:
                    o.risks.append(f"今ばつぐんでない（×{mc.effectiveness:g}）")
                elif mc.effectiveness == 0:
                    o.risks.append("相手に効果がない可能性")
            mv = gd.moves[o.key.split(":")[1]]
            if mv.id in PIVOT_MOVES:
                o.reasons.append("攻撃後に交代できる（交代先の評価は簡略化）")
            if mv.priority > 0:
                o.reasons.append(f"先制技（優先度+{mv.priority}）")
            if mv.id in ("suckerpunch", "thunderclap"):
                o.risks.append("相手が変化技・交代を選ぶと失敗する")
            if mv.recoil or (mv.self_effect or {}).get("boosts"):
                o.risks.append("反動・能力低下あり（評価に一部未反映）")
        elif o.kind == "switch":
            o.reasons.append("交代先が相手の攻撃を受ける前提で評価")
        elif o.kind == "setup":
            o.reasons.append("能力上昇後の対面を再評価")
        elif o.kind == "recover":
            o.reasons.append(f"HP回復（{self._heal_frac(o.key.split(':')[1]):.0%}）")
        elif o.kind == "status":
            o.reasons.append("状態異常を入れた後の対面を再評価")
        elif o.kind == "protect":
            o.reasons.append("相手の技を1回防ぎ、技構成を確認できる")
        elif o.kind == "screen":
            k = SCREEN_MOVES[o.key.split(":")[1]]
            o.reasons.append(f"{SCREEN_JA[k]}を張った後の対面を再評価（受けるダメージ軽減。先に動けばこのターンの攻撃から軽減）")
        elif o.kind == "encore":
            last = self.st.opp.active_mon().last_move if self.st.opp.active_mon() else None
            if last and last in gd.moves:
                o.reasons.append(f"先に動けば相手を直前の技「{gd.moves[last].name}」に固定（このターンから）")
            else:
                o.reasons.append("相手の直前の技が未記録のため、先に動くと失敗する扱い")
            o.reasons.append("後から動けば、相手がこのターンに使った技に固定")
            o.risks.append("相手が交代するとアンコールは解ける")
        if speed["p_faster"] >= 0.99:
            o.reasons.append(f"素早さ {speed['mine']} で先手を取れる（推定）")
        elif o.kind == "attack" and gd.moves[o.key.split(":")[1]].priority > 0:
            pass
        elif speed["p_faster"] <= 0.01 and o.kind == "attack":
            o.risks.append(f"相手が先手の可能性が高い（自分 {speed['mine']}）")
        elif o.kind == "attack":
            o.risks.append(f"先手率 {speed['p_faster']:.0%}（相手の型次第）")
        top = opp_attacks[0] if opp_attacks else None
        if top and top.ko_now >= 0.3 and o.kind != "protect":
            o.risks.append(f"相手の{top.name}で倒される確率 {top.ko_now:.0%}（{top.min_pct:.0f}〜{top.max_pct:.0f}%）")
        if o.worst is not None and o.likely is not None and o.likely - o.worst > 0.15:
            o.risks.append(f"相手の行動次第で推定勝率 {o.worst:.0%} まで下がる")
        if o.opp_reply:
            k, p = next(iter(o.opp_reply.items()))
            o.outlook.append(f"相手は「{k}」の可能性が最も高い（{p:.0%}）")
        o.outlook.append(f"この行動後の推定勝率 {o.likely:.0%}（相手の最善対応なら {o.worst:.0%}）")

    # ---------------------------------------------------------------- replacement
    def _replacement_report(self, warnings) -> ActionReport:
        st = self.st
        opts = []
        for i in st.me.bench():
            o = Option("switch", f"switch:{i}", f"{self.gd.species[st.me.team[i].species].name}を出す")
            saved = st.me.active
            st.me.active = i
            try:
                r = ActionAnalyzer(self.gd, self.conn, st, self.snap_id, self.opp_sets, self.n_hyp).analyze()
                o.score = r.current_value
                o.reasons = [f"この対面の推定勝率 {r.current_value:.0%}"]
            finally:
                st.me.active = saved
            opts.append(o)
        opts.sort(key=lambda o: -(o.score or 0))
        return ActionReport(opts[0] if opts else None, opts, [], [], [], [], {}, [], None,
                            ["ひんし後の交代先：各候補を場に出した局面の推定勝率で比較"], warnings)


def _with_hp(m: BattleMon, frac: float) -> BattleMon:
    import copy
    x = copy.copy(m)
    x.boosts = dict(m.boosts)
    x.cur_hp = max(1, round(m.max_hp * frac))
    return x


def _speed_range(gd, op_m: MonState, pred, st, b_cond) -> dict:
    """True Speed range of the opponent (fact, not estimate): 0 SP with -Spe nature … 32 SP +Spe,
    with/without Choice Scarf unless the item is known."""
    from .stat_calculator import calc_stat
    sid = op_m.species
    if op_m.mega:
        from .data_manager import to_id
        cands = [to_id(x) for x in gd.species[sid].mega_formes]
        if len(cands) == 1 and cands[0] in gd.species:
            sid = cands[0]
    base = gd.species[sid].base_stats["spe"]
    lo = calc_stat("spe", base, 0, "brave")
    hi = calc_stat("spe", base, 32, "timid")
    stage = (b_cond[0] and dict(b_cond[0]).get("spe", 0)) if b_cond else 0
    from .stat_calculator import apply_stage
    lo, hi = apply_stage(lo, stage), apply_stage(hi, stage)
    out = {"min": lo, "max": hi}
    if not op_m.item_known:
        out["max_scarf"] = int(hi * 1.5)
    if st.opp.side.tailwind:
        out = {k: v * 2 for k, v in out.items()}
    if op_m.status == "par":
        out = {k: v // 2 for k, v in out.items()}
    return out


def analyze(gd: GameData, conn, state: BattleState, **kw) -> ActionReport:
    return ActionAnalyzer(gd, conn, state, **kw).analyze()
