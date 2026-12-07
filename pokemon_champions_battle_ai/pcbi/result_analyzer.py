"""Post-battle analysis (result_analyzer).

Judges *decisions*, not results:
* Each turn's chosen action is compared with the options the analyzer evaluated **with the
  information available at that time** (stored recommendation, or a re-analysis of the stored
  state). The loss in estimated win probability ("期待値損失") is the decision quality measure.
* Random events (critical hits, misses, full paralysis, secondary effects, high/low rolls) are
  listed separately as luck and are never counted as mistakes.
* A lost game with good decisions is reported as such, and a won game with poor decisions too.

Thresholds: loss ≤ 0.03 → 最善手, ≤ 0.10 → 許容範囲, > 0.10 → 疑問手 (estimated, model-based).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .battle_history import EVENT_LABELS, LUCK_AGAINST_ME, LUCK_FOR_ME

BEST, OK = 0.03, 0.10


@dataclass
class TurnReview:
    turn: int
    my_action: Optional[str]
    chosen_label: Optional[str]
    best_label: Optional[str]
    chosen_score: Optional[float]
    best_score: Optional[float]
    loss: Optional[float]
    verdict: str
    luck: list = field(default_factory=list)
    note: str = ""


@dataclass
class BattleReview:
    result: str
    turns: list
    decision_quality: Optional[float]       # mean loss over evaluated turns
    n_evaluated: int
    mistakes: list
    good_moves: list
    luck_for: list
    luck_against: list
    turning_points: list
    selection_review: list
    summary: list
    learning_points: list
    limits: list


def _match_option(rec: dict, my_action: Optional[str]) -> Optional[dict]:
    if not rec or not my_action:
        return None
    for o in rec.get("options", []):
        if o["key"] == my_action:
            return o
    return None


def review_battle(battle: dict, reanalyze=None) -> BattleReview:
    """``battle`` = :func:`battle_history.load_battle` output. ``reanalyze(state_dict)`` may be
    given to compute a recommendation for turns that have none (returns the same dict shape
    as :func:`battle_history.report_to_dict`)."""
    turns_out: list[TurnReview] = []
    luck_for, luck_against = [], []
    values = []
    for t in battle.get("turns", []):
        rec = t.get("recommendation")
        if not rec and reanalyze and t.get("state_before"):
            try:
                rec = reanalyze(t["state_before"])
            except Exception as e:  # pragma: no cover - reported, not hidden
                rec = None
                t["user_note"] = (t.get("user_note") or "") + f" [再分析失敗: {e}]"
        ev = t.get("events") or []
        lk = [EVENT_LABELS.get(e, e) for e in ev]
        for e in ev:
            if e in LUCK_AGAINST_ME:
                luck_against.append((t["turn"], EVENT_LABELS.get(e, e)))
            elif e in LUCK_FOR_ME:
                luck_for.append((t["turn"], EVENT_LABELS.get(e, e)))
        if not rec or not rec.get("options"):
            turns_out.append(TurnReview(t["turn"], t.get("my_action"), None, None, None, None, None,
                                        "評価なし（分析結果が保存されていません）", lk))
            continue
        best = max(rec["options"], key=lambda o: o["score"] if o["score"] is not None else -1)
        values.append((t["turn"], rec.get("value", best["score"])))
        chosen = _match_option(rec, t.get("my_action"))
        if chosen is None:
            unr = next((u for u in rec.get("unranked", []) if u["key"] == t.get("my_action")), None)
            verdict = "評価対象外の行動（数値モデル外）" if unr else "評価なし（行動が選択肢に一致しません）"
            turns_out.append(TurnReview(t["turn"], t.get("my_action"), unr["label"] if unr else t.get("my_action"),
                                        best["label"], None, best["score"], None, verdict, lk))
            continue
        loss = max(0.0, (best["score"] or 0) - (chosen["score"] or 0))
        verdict = "最善手" if loss <= BEST else "許容範囲" if loss <= OK else "疑問手"
        turns_out.append(TurnReview(t["turn"], t["my_action"], chosen["label"], best["label"], chosen["score"],
                                    best["score"], round(loss, 4), verdict, lk))

    evald = [x for x in turns_out if x.loss is not None]
    dq = round(sum(x.loss for x in evald) / len(evald), 4) if evald else None
    mistakes = [x for x in evald if x.verdict == "疑問手"]
    good = [x for x in evald if x.verdict == "最善手"]
    # turning points: largest drops / rises of the estimated position value between turns
    tps = []
    for (t0, v0), (t1, v1) in zip(values, values[1:]):
        if v0 is None or v1 is None:
            continue
        d = v1 - v0
        if abs(d) >= 0.15:
            cause = []
            if any(t == t0 for t, _ in luck_against) and d < 0:
                cause.append("運要素（不利）")
            if any(t == t0 for t, _ in luck_for) and d > 0:
                cause.append("運要素（有利）")
            if any(m.turn == t0 for m in mistakes) and d < 0:
                cause.append("判断ミス")
            tps.append({"turn": t0, "from": round(v0, 3), "to": round(v1, 3), "delta": round(d, 3),
                        "cause": "・".join(cause) or ("相手の好判断／モデル外要因" if d < 0 else "好判断／相手のミス")})
    sel = _selection_review(battle)
    result = battle.get("result", "unknown")
    summary = _summary(result, dq, mistakes, luck_for, luck_against, len(evald))
    lp = _learning_points(mistakes, turns_out, luck_against)
    limits = ["評価は本ツールのモデル（ダメージレース＋1ターン厳密計算）による推定値であり、真の最善手を保証しない",
              "その時点で判明していた情報のみで評価（後から判明した型は使っていない）",
              "運要素は記録されたイベントのみを考慮（未記録の乱数は判別できない）"]
    return BattleReview(result, turns_out, dq, len(evald), mistakes, good, luck_for, luck_against, tps, sel,
                        summary, lp, limits)


def _selection_review(battle: dict) -> list:
    sel = battle.get("selection")
    pick = battle.get("my_pick") or []
    out = []
    if not sel or not pick:
        return out
    top = sel.get("top") or []
    if top:
        best = top[0]
        chosen = next((t for t in top if set(t["species"]) == set(pick)), None)
        if chosen is None:
            out.append(f"選出 {pick} は分析上位{len(top)}案に含まれていません（推奨: {best['species']}、スコア {best['score']:.0%}）")
        elif chosen is best:
            out.append(f"選出は分析の推奨と一致（スコア {best['score']:.0%}）")
        else:
            out.append(f"選出スコア {chosen['score']:.0%}（推奨 {best['score']:.0%}、差 {best['score'] - chosen['score']:.0%}）")
        if best.get("lead") and pick and pick[0] != best.get("lead_id"):
            out.append(f"推奨先発は {best['lead']}")
    opp_pred = sel.get("opp_trios") or []
    opp_pick = set(battle.get("opp_pick") or [])
    if opp_pred and opp_pick:
        hit = sum(p for _names, p, ids in opp_pred if set(ids) >= opp_pick) if len(opp_pick) == 3 else None
        if hit:
            out.append(f"相手の選出は事前予測に含まれていた（予測確率 {hit:.0%}）")
    return out


def _summary(result, dq, mistakes, luck_for, luck_against, n) -> list:
    res = {"win": "勝利", "loss": "敗北"}.get(result, "結果未記録")
    out = []
    if dq is None:
        out.append(f"{res}。分析結果が保存されたターンがないため判断の質は評価できません。")
        return out
    quality = "良好" if dq <= BEST else "おおむね良好" if dq <= OK / 2 else "改善余地あり"
    out.append(f"{res}。判断の質：{quality}（評価{n}ターン、平均期待値損失 {dq:.1%}、疑問手 {len(mistakes)}回）")
    if result == "loss" and not mistakes:
        out.append("大きな判断ミスは見つかりませんでした。敗因は運要素・相手の好判断・構築/選出段階の不利の可能性があります。")
    if result == "win" and mistakes:
        out.append("勝利しましたが、期待値の低い選択がありました（結果オーライの可能性）。")
    if len(luck_against) > len(luck_for):
        out.append(f"運要素は不利寄り（不利 {len(luck_against)} / 有利 {len(luck_for)}）")
    elif len(luck_for) > len(luck_against):
        out.append(f"運要素は有利寄り（有利 {len(luck_for)} / 不利 {len(luck_against)}）")
    return out


def _learning_points(mistakes, turns, luck_against) -> list:
    out = []
    for m in mistakes[:3]:
        out.append(f"{m.turn}ターン目：{m.chosen_label} より {m.best_label} の方が推定勝率が {m.loss:.0%} 高かった")
    kinds = [t.chosen_label for t in turns if t.verdict == "疑問手"]
    if len(kinds) >= 2:
        out.append("疑問手が複数あります：相手の行動の想定（交代読み・先制技）を確認しましょう")
    if not out:
        out.append("判断面での明確な改善点は検出されませんでした")
    return out
