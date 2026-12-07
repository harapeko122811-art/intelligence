"""Streamlit user interface (user_interface). Start with ``streamlit run app.py``.

Layout rule for every analysis: conclusion first, then the numbers, then reasons,
assumptions and data sources. Estimated values are always labelled as estimates.
"""
from __future__ import annotations

import json
from typing import Optional

import pandas as pd
import streamlit as st

from . import battle_history as bh
from . import damage_calculator as dc
from . import gamedata
from . import meta_analyzer as ma
from . import pokemon_database as pdb
from . import regulation_manager as rm
from . import result_analyzer as ra
from . import type_analyzer as ta
from .battle_predictor import Predictor
from .battle_state_manager import BOOST_KEYS, STATUSES, TERRAINS, WEATHERS, BattleState
from .data_manager import connect, source_freshness
from .models import BattleMon, Field, PokemonSet, SideState
from .stat_calculator import NATURES, SP_STAT_MAX, SP_TOTAL_MAX, calc_stats

PAGES = ["データ状況", "図鑑・検索", "環境分析", "パーティ構築", "ダメージ計算", "選出", "対戦サポート", "履歴・振り返り"]
STAT_JA = {"hp": "HP", "atk": "攻撃", "def": "防御", "spa": "特攻", "spd": "特防", "spe": "素早さ"}
BOOST_JA = {"atk": "攻撃", "def": "防御", "spa": "特攻", "spd": "特防", "spe": "素早さ", "accuracy": "命中", "evasion": "回避"}
STYLE_JA = {"balance": "バランス", "offense": "攻撃的", "defense": "防御的", "hyper": "高速展開", "cycle": "サイクル",
            "anti_meta": "環境上位対策"}


# ------------------------------------------------------------------------------ resources
@st.cache_resource(show_spinner="ゲームデータを読み込み中…")
def resources():
    gd = gamedata.load()
    conn = connect()
    hist = bh.connect()
    return gd, conn, hist


@st.cache_resource
def predictor():
    gd, _, _ = resources()
    return Predictor(gd)


@st.cache_resource
def lexicon():
    from .image_recognition import Lexicon
    gd, _, _ = resources()
    return Lexicon(gd)


@st.cache_data
def nature_names() -> dict:
    _, conn, _ = resources()
    return {r["id"]: f"{r['name_ja']}（{'+' + STAT_JA[r['plus']] if r['plus'] else '補正なし'}"
                     f"{' -' + STAT_JA[r['minus']] if r['minus'] else ''}）" for r in conn.execute("SELECT * FROM natures")}


def regulation() -> rm.Regulation:
    _, conn, _ = resources()
    rid = st.session_state.get("reg_id")
    return rm.get_regulation(conn, rid) or rm.get_regulation(conn)


def snap_id() -> Optional[int]:
    _, conn, _ = resources()
    sid = st.session_state.get("snap_id")
    if sid:
        return sid
    s = ma.latest_snapshot(conn)
    return s.id if s else None


def sp_name(sid: Optional[str]) -> str:
    gd, _, _ = resources()
    return gd.species[sid].name if sid and sid in gd.species else (sid or "-")


def mv_name(mid: Optional[str]) -> str:
    gd, _, _ = resources()
    return gd.moves[mid].name if mid and mid in gd.moves else (mid or "-")


def it_name(iid: Optional[str]) -> str:
    gd, _, _ = resources()
    return gd.items[iid].name if iid and iid in gd.items else (iid or "なし")


def ab_name(aid: Optional[str]) -> str:
    gd, _, _ = resources()
    return gd.abilities[aid].name if aid and aid in gd.abilities else (aid or "-")


def legal_species_ids(include_megas: bool = False) -> list[str]:
    gd, _, _ = resources()
    reg = regulation()
    ids = [s for s in gd.species if rm.is_species_legal(reg, gd, s)
           and not gd.species[s].battle_only and (include_megas or not gd.species[s].is_mega)]
    return sorted(ids, key=lambda s: (gd.species[s].num, s))


def names_df(rows: list[dict], cols=("species_id", "a", "b")) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    for c in cols:
        if c in df.columns:
            df[c] = df[c].map(lambda x: sp_name(x) if isinstance(x, str) else x)
    return df


def likely_set(sid: str, known: Optional[dict] = None) -> PokemonSet:
    gd, conn, _ = resources()
    c = ma.likely_sets(conn, gd, snap_id(), sid, 1, known)
    if not c:
        return PokemonSet(sid, gd.species[sid].ability_list()[0], None, "hardy", {}, [])
    x = c[0]
    return PokemonSet(sid, x.ability, x.item, x.nature, dict(x.sp), list(x.moves))


def set_label(s: PokemonSet) -> str:
    return f"{sp_name(s.species)} @{it_name(s.item)}"


# ------------------------------------------------------------------------------ set editor
def set_editor(key: str, default: Optional[PokemonSet] = None, species_ids: Optional[list] = None) -> Optional[PokemonSet]:
    """Full set editor (species / ability / item / nature / SP / moves) with validation."""
    gd, _, _ = resources()
    reg = regulation()
    ids = species_ids or legal_species_ids()
    d = default
    c1, c2 = st.columns([2, 1])
    idx = ids.index(d.species) + 1 if d and d.species in ids else 0
    _sanitize(f"{key}_sp", [None] + ids)
    sid = c1.selectbox("ポケモン", [None] + ids, key=f"{key}_sp",
                       format_func=lambda x: "（未選択）" if x is None else sp_name(x), **_default(f"{key}_sp", index=idx))
    if sid is None:
        return None
    if c2.button("使用率上位の型を入力", key=f"{key}_fill"):
        ls = likely_set(sid)
        _write_set_state(key, ls)
        st.rerun()
    if st.session_state.get(f"{key}_cur_sp") != sid:
        if st.session_state.get(f"{key}_cur_sp") is not None:
            for suffix in ("_ab", "_it", "_na", "_mv") + tuple(f"_sp_{k}" for k in STAT_JA):
                if st.session_state.get(f"{key}_loaded_sp") != sid:
                    st.session_state.pop(key + suffix, None)
        st.session_state[f"{key}_cur_sp"] = sid
    if d is None or d.species != sid:
        d = st.session_state.get(f"{key}_loaded") if st.session_state.get(f"{key}_loaded_sp") == sid else None
        d = d or PokemonSet(sid, gd.species[sid].ability_list()[0], None, "hardy", {}, [])
    sp = gd.species[sid]
    abil = sp.ability_list()
    items = [None] + sorted([i for i in gd.items if rm.is_item_legal(reg, gd, i)], key=lambda i: it_name(i))
    natures = list(NATURES)
    c1, c2, c3 = st.columns(3)
    _sanitize(f"{key}_ab", abil)
    _sanitize(f"{key}_it", items)
    ability = c1.selectbox("特性", abil, key=f"{key}_ab", format_func=ab_name,
                           **_default(f"{key}_ab", index=abil.index(d.ability) if d.ability in abil else 0))
    item = c2.selectbox("持ち物", items, key=f"{key}_it", format_func=it_name,
                        **_default(f"{key}_it", index=items.index(d.item) if d.item in items else 0))
    nature = c3.selectbox("性格", natures, key=f"{key}_na", format_func=lambda n: nature_names().get(n, n),
                          **_default(f"{key}_na", index=natures.index(d.nature) if d.nature in natures else 0))
    cols = st.columns(6)
    spd = {}
    for c, k in zip(cols, ("hp", "atk", "def", "spa", "spd", "spe")):
        spd[k] = c.number_input(f"SP {STAT_JA[k]}", 0, SP_STAT_MAX, key=f"{key}_sp_{k}",
                                **_default(f"{key}_sp_{k}", value=int((d.sp or {}).get(k, 0))))
    tot = sum(spd.values())
    learn = sorted([m for m in gd.learnset(sid) if m in gd.moves and gd.moves[m].is_legal], key=mv_name)
    if f"{key}_mv" in st.session_state:
        st.session_state[f"{key}_mv"] = [m for m in st.session_state[f"{key}_mv"] if m in learn][:4]
    moves = st.multiselect("技（最大4）", learn, max_selections=4, key=f"{key}_mv", format_func=mv_name,
                           **_default(f"{key}_mv", default=[m for m in d.moves if m in learn][:4]))
    s = PokemonSet(sid, ability, item, nature, spd, moves)
    stats = calc_stats(sp.base_stats, spd, nature, validate=False)
    msg = "実数値: " + " / ".join(f"{STAT_JA[k]} {stats[k]}" for k in stats)
    mega = s.mega_species(gd)
    if mega:
        m = BattleMon.from_set(gd, s, mega=True)
        msg += f"　｜ メガシンカ後（{sp_name(mega)}・{ab_name(m.ability)}）: " + " / ".join(
            f"{STAT_JA[k]} {m.stats[k]}" for k in m.stats)
    st.caption(msg + f"　｜ SP合計 {tot}/{SP_TOTAL_MAX}")
    if tot > SP_TOTAL_MAX:
        st.error(f"SPの合計が上限 {SP_TOTAL_MAX} を超えています")
    return s


def _default(key: str, **kw) -> dict:
    """Pass a widget default only when the value is not already held in session_state."""
    return {} if key in st.session_state else kw


def _sanitize(key: str, options: list):
    if key in st.session_state and st.session_state[key] not in options:
        del st.session_state[key]


def _write_set_state(key: str, s: PokemonSet):
    st.session_state[f"{key}_loaded"] = s
    st.session_state[f"{key}_loaded_sp"] = s.species
    st.session_state[f"{key}_ab"] = s.ability
    st.session_state[f"{key}_it"] = s.item
    st.session_state[f"{key}_na"] = s.nature or "hardy"
    for k in ("hp", "atk", "def", "spa", "spd", "spe"):
        st.session_state[f"{key}_sp_{k}"] = int((s.sp or {}).get(k, 0))
    st.session_state[f"{key}_mv"] = list(s.moves)[:4]


def load_team_into_editor(team: list[PokemonSet]):
    for i in range(6):
        key = f"team{i}"
        for suffix in ("_sp", "_ab", "_it", "_na", "_mv", "_loaded", "_loaded_sp", "_cur_sp") + tuple(f"_sp_{k}" for k in STAT_JA):
            st.session_state.pop(key + suffix, None)
        if i < len(team):
            st.session_state[f"{key}_sp"] = team[i].species
            _write_set_state(key, team[i])
    st.session_state["team"] = list(team)


def current_team() -> list[PokemonSet]:
    return [s for s in st.session_state.get("team", []) if s is not None]


# ------------------------------------------------------------------------------ pages
def page_data():
    gd, conn, _ = resources()
    st.header("データ状況")
    reg = regulation()
    st.subheader(f"現在のレギュレーション: {reg.name}")
    st.write(f"期間: {reg.starts_at or '不明'} 〜 {reg.ends_at or '不明'} ／ 登録{reg.team_size}体・選出{reg.pick_size}体・"
             f"Lv{reg.level} ／ 使用可能ポケモン {len(reg.legal_species)} 種")
    st.caption("ルール: " + "、".join(reg.clauses) + (f" ／ 備考: {reg.notes}" if reg.notes else ""))
    regs = rm.list_regulations(conn)
    with st.expander("レギュレーション一覧・差分"):
        st.dataframe(pd.DataFrame([{"ID": r.id, "名称": r.name, "現行": "○" if r.is_current else "", "使用可能数": len(r.legal_species),
                                    "禁止持ち物数": len(r.banned_items), "出典": (r.source or {}).get("key")} for r in regs]),
                     hide_index=True)
        ids = [r.id for r in regs]
        if len(ids) >= 2:
            a = st.selectbox("比較元", ids, index=1)
            b = st.selectbox("比較先", ids, index=0)
            d = rm.diff(conn, a, b)
            st.write({"追加": [sp_name(x) for x in d["added_species"]], "削除": [sp_name(x) for x in d["removed_species"]],
                      "新たに禁止の持ち物": [it_name(x) for x in d["newly_banned_items"]],
                      "解禁された持ち物": [it_name(x) for x in d["unbanned_items"]]})
    st.subheader("データソース（取得日時・信頼度）")
    rows = source_freshness(conn)
    df = pd.DataFrame([{"キー": r["key"], "種別": r["kind"], "信頼度": r["reliability"], "取得日時": r["fetched_at"],
                        "元データ更新": r.get("source_updated_at"), "経過日数": r["age_days"],
                        "古い": "⚠" if r["stale"] else "", "検証": r.get("verification"), "レギュ": r.get("regulation"),
                        "備考": r.get("notes")} for r in rows])
    st.dataframe(df, hide_index=True)
    if any(r["stale"] for r in rows):
        st.warning("取得から14日以上経過したデータがあります。`python scripts/fetch_usage.py` と "
                   "`python scripts/build_database.py` で更新してください。")
    st.caption("信頼度の基準: 公式 1.0 / ゲーム内検証済み 0.95 / コミュニティ整備 0.85 / コミュニティ統計 0.75 / 未検証 0.4")
    st.subheader("使用率スナップショット")
    snaps = ma.snapshots(conn)
    st.dataframe(pd.DataFrame([{"id": s.id, "出典": s.source_key, "シーズン": s.season, "レギュ": s.regulation,
                                "集計日": s.collected_at, "種別": s.data_kind, "形式": s.stat_kind,
                                "信頼度": s.reliability} for s in snaps]), hide_index=True)
    st.caption("使用率データは順位のみ公開のため、集計では順位から推定した重み（1/順位）を使用しています。")


def page_lookup():
    gd, conn, _ = resources()
    st.header("図鑑・検索")
    reg = regulation()
    t1, t2, t3, t4 = st.tabs(["ポケモン", "技", "特性", "持ち物"])
    with t1:
        c1, c2, c3 = st.columns(3)
        q = c1.text_input("名前（日本語/英語）", key="q_sp")
        types = c2.multiselect("タイプ", list(ta.TYPE_JA), format_func=ta.ja, key="q_types")
        legal = c3.checkbox(f"{reg.id}で使用可能のみ", True, key="q_legal")
        rows = pdb.search_species(gd, q, reg=reg, types=types or None, legal_only=legal)
        st.dataframe(pd.DataFrame(rows).drop(columns=["num"]) if rows else pd.DataFrame(), hide_index=True, height=300)
        ids = [r["id"] for r in rows]
        if ids:
            sid = st.selectbox("詳細を見る", ids, format_func=sp_name, key="q_detail")
            d = pdb.species_detail(gd, conn, sid, snap_id())
            c1, c2 = st.columns(2)
            c1.write("**実数値（参考）**")
            c1.dataframe(pd.DataFrame(d["stats_range"]).rename(index=STAT_JA), height=260)
            c2.write("**素早さライン**")
            c2.write(d["speed_tiers"])
            prof = d["defense"]
            c2.write("**タイプ相性（受け）**")
            c2.write({ta.ja(k): v for k, v in sorted(prof.items(), key=lambda kv: -kv[1]) if v != 1})
            if "usage" in d and d["usage"].get("rank"):
                u = d["usage"]
                st.write(f"**使用率順位: {u['rank']}位**（出典: 使用率スナップショット）")
                cols = st.columns(4)
                for c, (k, lab, f) in zip(cols, [("move", "技", mv_name), ("item", "持ち物", it_name),
                                                 ("ability", "特性", ab_name), ("nature", "性格",
                                                                              lambda n: nature_names().get(n, n))]):
                    c.dataframe(pd.DataFrame([{lab: f(r["key"]), "%": r["pct"]} for r in u.get(k, [])[:8]]),
                                hide_index=True)
            with st.expander("覚える技"):
                st.dataframe(pd.DataFrame(d["moves"]), hide_index=True)
            st.caption("出典: " + d["source"])
    with t2:
        c1, c2, c3, c4 = st.columns(4)
        q = c1.text_input("技名", key="q_mv")
        tp = c2.selectbox("タイプ", [None] + list(ta.TYPE_JA), format_func=lambda x: "すべて" if x is None else ta.ja(x))
        cat = c3.selectbox("分類", [None, "Physical", "Special", "Status"],
                           format_func=lambda x: {None: "すべて", "Physical": "物理", "Special": "特殊", "Status": "変化"}[x])
        ch = c4.checkbox("チャンピオンズで変更された技のみ")
        st.dataframe(pd.DataFrame(pdb.search_moves(gd, q, type_=tp, category=cat, changed_only=ch)), hide_index=True)
    with t3:
        q = st.text_input("特性名", key="q_ab")
        ch = st.checkbox("チャンピオンズで追加/変更のみ", key="q_abch")
        st.dataframe(pd.DataFrame(pdb.search_abilities(gd, q, ch)), hide_index=True)
    with t4:
        c1, c2 = st.columns(2)
        q = c1.text_input("持ち物名", key="q_it")
        cat = c2.selectbox("分類", [None] + list(pdb.ITEM_CATEGORY), format_func=lambda x: "すべて" if x is None else pdb.ITEM_CATEGORY[x])
        st.dataframe(pd.DataFrame(pdb.search_items(gd, q, reg=reg, category=cat)), hide_index=True)


def page_meta():
    gd, conn, _ = resources()
    st.header("環境分析")
    snaps = ma.snapshots(conn)
    if not snaps:
        st.error("使用率データがありません")
        return
    cur = snap_id()
    ids = [s.id for s in snaps]
    lab = {s.id: f"{s.source_key} {s.collected_at}" for s in snaps}
    sid = st.selectbox("集計データ", ids, index=ids.index(cur) if cur in ids else len(ids) - 1, format_func=lab.get)
    st.session_state["snap_id"] = sid
    snap = next(s for s in snaps if s.id == sid)
    st.caption(f"出典: {snap.source_key} ／ 集計日 {snap.collected_at} ／ 形式 {snap.stat_kind}（順位のみ）／ 信頼度 {snap.reliability}")
    t1, t2, t3, t4, t5 = st.tabs(["使用率順位", "環境の変化", "タイプ・速度構造", "相性・対策", "データ照合"])
    with t1:
        rows = ma.ranking(conn, sid, 100)
        df = pd.DataFrame([{"順位": r["rank"], "ポケモン": sp_name(r["species_id"]),
                            "前回比": "-" if r["rank_change"] is None else f"{r['rank_change']:+d}",
                            "タイプ": "/".join(ta.ja(t) for t in gd.species[r["species_id"]].types)} for r in rows])
        st.dataframe(df, hide_index=True, height=420)
        pick = st.selectbox("ポケモン詳細", [r["species_id"] for r in rows[:100]], format_func=sp_name)
        prof = ma.species_profile(conn, sid, pick)
        cols = st.columns(3)
        for c, (k, lab_, f) in zip(cols, [("move", "技", mv_name), ("item", "持ち物", it_name), ("teammate", "同居", sp_name)]):
            c.dataframe(pd.DataFrame([{lab_: f(r["key"]), "%": "-" if r["pct"] is None else r["pct"]}
                                      for r in prof.get(k, [])[:10]]), hide_index=True)
        st.write("**推定される型（上位3）**")
        cands = ma.likely_sets(conn, gd, sid, pick, 3)
        st.dataframe(pd.DataFrame([{"推定確率": f"{c.probability:.0%}", "持ち物": it_name(c.item), "特性": ab_name(c.ability),
                                    "性格": nature_names().get(c.nature, c.nature),
                                    "SP": "-".join(str(c.sp.get(k, 0)) for k in STAT_JA),
                                    "技": " / ".join(mv_name(m) for m in c.moves)} for c in cands]), hide_index=True)
        if cands:
            st.caption(cands[0].note)
        series = ma.season_series(conn, pick)
        if len(series) > 1:
            st.write("**シーズン推移（順位）**")
            st.line_chart(pd.DataFrame(series).set_index("date")["rank"])
    with t2:
        older = [s for s in snaps if s.id != sid]
        if older:
            o = st.selectbox("比較対象", [s.id for s in older], index=len(older) - 1, format_func=lab.get)
            ch = ma.rank_changes(conn, o, sid)
            c1, c2 = st.columns(2)
            c1.write("**上昇**")
            c1.dataframe(names_df(ch["rising"]), hide_index=True)
            c2.write("**下降**")
            c2.dataframe(names_df(ch["falling"]), hide_index=True)
            c1.write("**新規ランクイン**")
            c1.dataframe(names_df(ch["new"]), hide_index=True)
            c2.write("**圏外**")
            c2.dataframe(names_df(ch["dropped"]), hide_index=True)
            st.write("**型の変化（技・持ち物の採用率が大きく変わったもの）**")
            sh = ma.meta_shifts(conn, o, sid)
            st.dataframe(pd.DataFrame([{"ポケモン": sp_name(r["species_id"]), "順位": r["rank"], "種別": r["kind"],
                                        "項目": (mv_name if r["kind"] == "move" else it_name if r["kind"] == "item" else str)(r["key"]),
                                        "前": r["old"], "後": r["new"], "差": round(r["delta"], 1)} for r in sh]), hide_index=True)
    with t3:
        ts = ma.type_structure(conn, gd, sid)
        c1, c2 = st.columns(2)
        c1.write("**攻撃タイプの比重（推定）**")
        c1.bar_chart(pd.Series({ta.ja(k): v for k, v in ts["attacking"].items()}).sort_values(ascending=False))
        c2.write("**防御タイプの比重（推定）**")
        c2.bar_chart(pd.Series({ta.ja(k): v for k, v in ts["defensive"].items()}).sort_values(ascending=False))
        st.write(f"物理技の比率 {ts['physical_ratio']:.0%} ／ 変化技の比率 {ts['status_move_share']:.0%}")
        st.caption(ts["weighting"])
        st.write("**素早さライン（上位40）**")
        sb = ma.speed_benchmarks(conn, gd, sid)
        st.dataframe(pd.DataFrame([{"ポケモン": sp_name(r["species_id"]), "順位": r["rank"], "種族値": r["base_spe"],
                                    "代表的な実数値": r["typical_speed"], "範囲": f"{r['speed_range'][0]}〜{r['speed_range'][1]}",
                                    "スカーフ率%": r["scarf_pct"]} for r in sb]), hide_index=True)
    with t4:
        st.write("**同居が多い組み合わせ**")
        st.dataframe(names_df(ma.teammate_pairs(conn, sid)), hide_index=True)
        target = st.selectbox("対策を調べる相手", [r["species_id"] for r in ma.ranking(conn, sid, 60)], format_func=sp_name)
        st.write(f"**{sp_name(target)} への対策候補**（使用率データの『倒している相手』とタイプ相性から推定）")
        st.dataframe(names_df(ma.counter_candidates(conn, gd, sid, target)), hide_index=True)
        tm = ma.threat_matrix(conn, sid)
        st.write("**倒す／倒される相手（使用率データ）**")
        st.dataframe(pd.DataFrame([{"ポケモン": sp_name(r["species_id"]), "順位": r["rank"],
                                    "よく倒す相手": ", ".join(sp_name(x) for x in r["kos"]),
                                    "よく倒される相手": ", ".join(sp_name(x) for x in r["ko_by"])} for r in tm]), hide_index=True)
    with t5:
        st.write("**複数ソースの一致度（データの信頼性確認）**")
        st.dataframe(pd.DataFrame(ma.cross_check_sources(conn)), hide_index=True)
        st.caption("順位のスピアマン相関と技採用率の平均差。値が大きく乖離する場合はどちらかのデータに問題がある可能性。")


def page_team():
    gd, conn, hist = resources()
    st.header("パーティ構築")
    t1, t2, t3, t4 = st.tabs(["チーム編集・評価", "自動構築", "技・持ち物・SPの比較", "保存・読込"])
    with t1:
        team = []
        for i in range(6):
            cur = st.session_state.get("team", [None] * 6)
            d = cur[i] if i < len(cur) else None
            with st.expander(f"{i + 1}体目: {set_label(d) if d else '未設定'}", expanded=d is None and i == len(current_team())):
                s = set_editor(f"team{i}", d)
            team.append(s)
        st.session_state["team"] = team
        members = [s for s in team if s]
        errs = rm.check_team(regulation(), gd, members) if members else []
        if errs:
            st.error("レギュレーション違反: \n" + "\n".join("- " + e for e in errs))
        elif len(members) == 6:
            st.success(f"{regulation().id} のルールに適合しています")
        style = st.selectbox("評価スタイル", ["balance", "offense", "defense", "hyper", "cycle"], format_func=STYLE_JA.get)
        if st.button("チームを評価", disabled=len(members) < 3):
            from .team_evaluator import evaluate_team
            with st.spinner("評価中…（環境上位20体との1対1を計算）"):
                rep = evaluate_team(gd, conn, members, style, predictor(), snap_id())
            st.session_state["team_report"] = rep
        rep = st.session_state.get("team_report")
        if rep:
            show_team_report(rep)
    with t2:
        from .team_builder import BuildRequest, Builder, compare
        c1, c2 = st.columns(2)
        style = c1.selectbox("構築スタイル", list(STYLE_JA), format_func=STYLE_JA.get, key="b_style")
        n = c2.number_input("提案数", 1, 3, 2)
        ids = legal_species_ids()
        core = st.multiselect("必ず入れるポケモン（軸）", ids, format_func=sp_name, max_selections=5)
        fav = st.multiselect("好きなポケモン（優先）", ids, format_func=sp_name)
        excl = st.multiselect("使わないポケモン", ids, format_func=sp_name)
        ptypes = st.multiselect("使いたいタイプ", list(ta.TYPE_JA), format_func=ta.ja)
        st.caption("候補は使用率上位45種の使用率上位の型から探索します（1案あたり数十秒）。")
        if st.button("構築案を作成"):
            with st.spinner("構築中…"):
                b = Builder(gd, conn, snap_id(), predictor())
                props = b.build(BuildRequest(style, core, fav, ptypes, excl, int(n)))
            st.session_state["proposals"] = props
        props = st.session_state.get("proposals")
        if props:
            st.dataframe(pd.DataFrame(compare(props)), hide_index=True)
            for i, p in enumerate(props, 1):
                with st.expander(f"案{i}: " + " / ".join(m.name for m in p.report.members), expanded=i == 1):
                    st.write("**勝ち筋**")
                    st.write("\n".join("- " + w for w in p.win_routes) or "-")
                    st.write("**負け筋**")
                    st.write("\n".join("- " + w for w in p.loss_routes) or "-")
                    st.write("**メンバー**")
                    st.dataframe(pd.DataFrame([{"ポケモン": k, "持ち物": v["item"], "理由": v["reason"]}
                                               for k, v in p.member_notes.items()]), hide_index=True)
                    st.write("**基本選出（対環境）**")
                    st.write("\n".join(f"- {' / '.join(names)}（スコア {sc:.0%}）" for names, sc in p.selections))
                    show_team_report(p.report, brief=True)
                    if st.button("この案を編集画面に読み込む", key=f"loadprop{i}"):
                        load_team_into_editor(p.team)
                        st.rerun()
    with t3:
        members = current_team()
        if not members:
            st.info("先にチーム編集タブでポケモンを登録してください")
        else:
            idx = st.selectbox("比較するメンバー", range(len(members)), format_func=lambda i: set_label(members[i]))
            base = members[idx]
            st.write("比較案を作成（基準の型から1項目ずつ変更）")
            c1, c2 = st.columns(2)
            reg = regulation()
            items = sorted([i for i in gd.items if rm.is_item_legal(reg, gd, i)], key=it_name)
            alt_items = c1.multiselect("持ち物の候補", items, format_func=it_name)
            learn = sorted([m for m in gd.learnset(base.species) if m in gd.moves and gd.moves[m].is_legal], key=mv_name)
            alt_move = c2.selectbox("入れ替える技", [None] + learn, format_func=lambda x: "なし" if x is None else mv_name(x))
            out_move = c2.selectbox("外す技", base.moves, format_func=mv_name) if base.moves else None
            alt_nat = c1.selectbox("性格の候補", [None] + list(NATURES), format_func=lambda x: "なし" if x is None else nature_names()[x])
            alt_sp = c2.text_input("SP案（H-A-B-C-D-S）", placeholder="例: 32-32-0-0-0-2")
            if st.button("比較する"):
                from .team_evaluator import compare_variants
                vs = [("基準", base)]
                for it in alt_items:
                    vs.append((f"持ち物: {it_name(it)}", PokemonSet(base.species, base.ability, it, base.nature, base.sp, base.moves)))
                if alt_move and out_move:
                    mv = [alt_move if m == out_move else m for m in base.moves]
                    vs.append((f"技: {mv_name(out_move)}→{mv_name(alt_move)}", PokemonSet(base.species, base.ability, base.item, base.nature, base.sp, mv)))
                if alt_nat:
                    vs.append((f"性格: {nature_names()[alt_nat]}", PokemonSet(base.species, base.ability, base.item, alt_nat, base.sp, base.moves)))
                if alt_sp:
                    try:
                        vals = [int(x) for x in alt_sp.replace("/", "-").split("-")]
                        spd = dict(zip(STAT_JA, vals))
                        from .stat_calculator import validate_sp
                        validate_sp(spd)
                        vs.append((f"SP: {alt_sp}", PokemonSet(base.species, base.ability, base.item, base.nature, spd, base.moves)))
                    except Exception as e:
                        st.error(f"SP案が不正です: {e}")
                with st.spinner("計算中…"):
                    res = compare_variants(gd, conn, vs, predictor(), snap_id())
                st.dataframe(pd.DataFrame(res["rows"]), hide_index=True)
                st.dataframe(pd.DataFrame(res["per_threat"]).round(2), height=400)
                st.caption(res["note"])
    with t4:
        name = st.text_input("チーム名")
        if st.button("現在のチームを保存", disabled=not current_team() or not name):
            tid = bh.save_team(hist, name, current_team(), regulation().id)
            st.success(f"保存しました（id {tid}）")
        teams = bh.list_teams(hist)
        if teams:
            tid = st.selectbox("保存済みチーム", [t["id"] for t in teams],
                               format_func=lambda i: next(f"{t['name']}（{t['regulation']}, {t['updated_at'][:10]}）" for t in teams if t["id"] == i))
            c1, c2 = st.columns(2)
            if c1.button("読み込む"):
                load_team_into_editor(bh.load_team(hist, tid))
                st.rerun()
            if c2.button("削除"):
                bh.delete_team(hist, tid)
                st.rerun()
        st.write("**JSONで入出力**")
        st.code(json.dumps([s.to_dict() for s in current_team()], ensure_ascii=False, indent=1), language="json")
        txt = st.text_area("JSONを貼り付けて読み込み")
        if st.button("JSONを読み込む") and txt:
            try:
                load_team_into_editor([PokemonSet.from_dict(d) for d in json.loads(txt)])
                st.rerun()
            except Exception as e:
                st.error(f"読み込めませんでした: {e}")


def show_team_report(rep, brief: bool = False):
    c = st.columns(len(rep.scores) + 1)
    c[0].metric("総合", f"{rep.total:.0f}")
    lab = {"type": "タイプ", "offense": "攻撃", "defense": "耐久", "speed": "素早さ", "synergy": "連携", "meta": "環境"}
    for col, (k, v) in zip(c[1:], rep.scores.items()):
        col.metric(lab.get(k, k), f"{v:.0f}")
    c1, c2 = st.columns(2)
    c1.write("**課題**")
    c1.write("\n".join("- " + x for x in rep.issues) or "なし")
    c2.write("**強み**")
    c2.write("\n".join("- " + x for x in rep.strengths) or "-")
    if brief:
        return
    st.write("**メンバーの役割**")
    st.dataframe(pd.DataFrame([{"ポケモン": m.name, "タイプ": "/".join(ta.ja(t) for t in m.types), "役割": "・".join(m.roles),
                                "素早さ": m.speed} for m in rep.members]), hide_index=True)
    st.write("**苦手な相手（環境上位で対面有利が取れない）**")
    st.dataframe(pd.DataFrame([{"相手": t["name"], "使用率順位": t["rank"], "最大勝率": f"{t['p_win']:.0%}",
                                "最も戦える枠": t.get("best")} for t in rep.threats]), hide_index=True)
    st.write("**タイプ相性表（受け）**")
    st.dataframe(pd.DataFrame([{"タイプ": r["type_ja"], "弱点": r["weak"], "4倍": r["quad"], "半減": r["resist"],
                                "無効": r["immune"], "受け不在": "⚠" if r["unanswered"] else ""} for r in rep.type_rows]),
                 hide_index=True)
    st.caption("対面勝率は1対1ダメージレース推定（変化技・交代・積みは未考慮）。環境上位は使用率データの代表的な型。")


def page_damage():
    gd, _, _ = resources()
    st.header("ダメージ計算")
    team = current_team()
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("攻撃側")
        src = st.radio("入力", ["手入力", "チームから"], horizontal=True, key="atk_src") if team else "手入力"
        if src == "チームから":
            a_set = team[st.selectbox("メンバー", range(len(team)), format_func=lambda i: set_label(team[i]), key="atk_pick")]
        else:
            a_set = set_editor("atk", None, legal_species_ids())
        a_boost, a_status, a_hp, a_mega = mon_conditions("atk")
    with c2:
        st.subheader("防御側")
        d_set = set_editor("def", None, legal_species_ids())
        d_boost, d_status, d_hp, d_mega = mon_conditions("def")
    st.subheader("場の状態")
    f = field_editor("dmg")
    if not a_set or not d_set:
        st.info("攻撃側と防御側を入力してください（『使用率上位の型を入力』で環境の代表的な型を入れられます）")
        return
    A = BattleMon.from_set(gd, a_set, mega=a_mega and bool(a_set.mega_species(gd)))
    D = BattleMon.from_set(gd, d_set, mega=d_mega and bool(d_set.mega_species(gd)))
    A.boosts.update(a_boost)
    D.boosts.update(d_boost)
    A.status, D.status = a_status, d_status
    D.cur_hp = max(1, round(D.max_hp * d_hp / 100))
    A.cur_hp = max(1, round(A.max_hp * a_hp / 100))
    rows = []
    for mid in a_set.moves:
        mv = gd.moves[mid]
        if mv.category == "Status":
            continue
        r = dc.calculate(gd, A, D, mv, f)
        rc = dc.calculate(gd, A, D, mv, f, dc.MoveContext(is_crit=True))
        acc = dc.hit_chance(mv, A, D, f)
        if r.immune_reason:
            rows.append({"技": mv.name, "ダメージ": "0", "割合": "効果なし", "確定数": r.immune_reason, "急所時": "-",
                         "命中": f"{acc:.0%}", "補足": ""})
            continue
        rows.append({"技": mv.name, "ダメージ": f"{r.min}〜{r.max}", "割合": f"{r.min_pct:.1f}〜{r.max_pct:.1f}%",
                     "確定数": r.ko_text(), "急所時": f"{rc.min_pct:.1f}〜{rc.max_pct:.1f}%", "命中": f"{acc:.0%}",
                     "補足": " / ".join(r.notes)})
    st.subheader(f"{A.species.name} → {D.species.name}（HP {D.cur_hp}/{D.max_hp}）")
    st.dataframe(pd.DataFrame(rows), hide_index=True)
    sa, sd = dc.final_speed(A, f, f.attacker_side.tailwind), dc.final_speed(D, f, f.defender_side.tailwind)
    st.write(f"素早さ: {A.species.name} {sa} ／ {D.species.name} {sd} → "
             + ("同速" if sa == sd else f"{(A if (sa > sd) != f.trick_room else D).species.name}が先手（優先度0の技同士）"))
    st.caption("ダメージ計算はチャンピオンズ仕様（Showdown champions mod）。@smogon/calc 0.12.0 の 713 ケースと完全一致を確認済み。")
    with st.expander("反撃ダメージ（防御側 → 攻撃側）"):
        rows = []
        for mid in d_set.moves:
            mv = gd.moves[mid]
            if mv.category == "Status":
                continue
            r = dc.calculate(gd, D, A, mv, f.swapped())
            rows.append({"技": mv.name, "割合": "効果なし" if r.immune_reason else f"{r.min_pct:.1f}〜{r.max_pct:.1f}%",
                         "確定数": r.immune_reason or r.ko_text()})
        st.dataframe(pd.DataFrame(rows), hide_index=True)


def mon_conditions(key: str):
    with st.expander("ランク・状態・HP"):
        cols = st.columns(5)
        boosts = {k: cols[i].number_input(BOOST_JA[k], -6, 6, 0, key=f"{key}_b_{k}") for i, k in enumerate(("atk", "def", "spa", "spd", "spe"))}
        c1, c2, c3 = st.columns(3)
        status = c1.selectbox("状態異常", list(STATUSES), format_func=STATUSES.get, key=f"{key}_status")
        hp = c2.slider("残りHP%", 1, 100, 100, key=f"{key}_hp")
        mega = c3.checkbox("メガシンカ後", True, key=f"{key}_mega")
    return boosts, status, hp, mega


def field_editor(key: str) -> Field:
    c1, c2, c3, c4 = st.columns(4)
    w = c1.selectbox("天候", list(WEATHERS), format_func=WEATHERS.get, key=f"{key}_w")
    t = c2.selectbox("フィールド", list(TERRAINS), format_func=TERRAINS.get, key=f"{key}_t")
    tr = c3.checkbox("トリックルーム", key=f"{key}_tr")
    gr = c4.checkbox("じゅうりょく", key=f"{key}_gr")
    c1, c2 = st.columns(2)
    a = SideState(**{k: c1.checkbox(lab, key=f"{key}_a_{k}") for k, lab in
                     (("reflect", "攻撃側: リフレクター"), ("light_screen", "攻撃側: ひかりのかべ"), ("tailwind", "攻撃側: おいかぜ"))})
    d = SideState(**{k: c2.checkbox(lab, key=f"{key}_d_{k}") for k, lab in
                     (("reflect", "防御側: リフレクター"), ("light_screen", "防御側: ひかりのかべ"),
                      ("aurora_veil", "防御側: オーロラベール"), ("tailwind", "防御側: おいかぜ"))})
    return Field(w, t, tr, gr, a, d)


def opponent_six_input(key: str) -> list[str]:
    ids = legal_species_ids()
    return st.multiselect("相手の6体（チーム見せ合い）", ids, format_func=sp_name, max_selections=6, key=key)


def page_selection():
    gd, conn, _ = resources()
    st.header("選出（6体から3体）")
    team = current_team()
    if len(team) < 3:
        st.info("パーティ構築ページで自分のチームを登録してください")
        return
    st.write("自分: " + " / ".join(set_label(s) for s in team))
    opp = opponent_six_input("sel_opp")
    if st.button("選出を分析", disabled=len(opp) < 3):
        from .selection_optimizer import analyze
        with st.spinner("分析中…（3対3の推定を全組み合わせで計算・10秒前後）"):
            res = analyze(gd, conn, team, opp, snap_id(), predictor=predictor())
        st.session_state["selection"] = (res, [s.species for s in team], list(opp))
    if "selection" in st.session_state:
        res, team_ids, opp_ids = st.session_state["selection"]
        top = res.trios[0]
        st.success(f"【推奨選出】{' / '.join(top.names)}　先発: {top.lead}　（推定勝率 期待 {top.expected:.0%}・最悪 {top.worst:.0%}）")
        st.write("**推奨理由**")
        st.write("\n".join("- " + r for r in top.reasons) or "-")
        if top.risks:
            st.write("**リスク**")
            st.write("\n".join("- " + r for r in top.risks))
        st.write("**先発候補の評価**")
        st.write({k: f"{v:.0%}" for k, v in top.lead_values.items()})
        st.write("**選出候補ランキング**")
        st.dataframe(pd.DataFrame([{"選出": " / ".join(r.names), "スコア": r.score, "期待勝率": r.expected,
                                    "最悪ケース": r.worst, "先発": r.lead or ""} for r in res.trios[:10]]), hide_index=True)
        st.write("**相手の予想選出（モデル推定）**")
        st.dataframe(pd.DataFrame([{"相手の選出": " / ".join(n), "推定確率": f"{p:.0%}"} for n, p in res.opp_trios]), hide_index=True)
        st.write("**1対1勝率表（行: 自分、列: 相手）**")
        st.dataframe(pd.DataFrame(res.matrix, index=res.my_names, columns=res.opp_names).round(2))
        with st.expander("相手の想定した型"):
            for name, cands in zip(res.opp_names, res.opp_sets):
                st.write(f"**{name}**: " + " ／ ".join(f"{it_name(s.item)}・{' / '.join(mv_name(m) for m in s.moves)}（{w:.0%}）"
                                                       for s, w, _ in cands))
        st.caption("前提: " + "／".join(res.assumptions))


# ------------------------------------------------------------------------------ battle
def page_battle():
    gd, conn, hist = resources()
    st.header("対戦サポート")
    bs: Optional[BattleState] = st.session_state.get("battle")
    if bs is None:
        team = current_team()
        if len(team) < 3:
            st.info("パーティ構築ページで自分のチームを登録してください")
            return
        st.subheader("対戦開始")
        opp = opponent_six_input("bt_opp")
        sel = st.session_state.get("selection")
        default_pick = []
        if sel and sel[2] == list(opp):
            top = sel[0].trios[0]
            default_pick = sorted(top.members, key=lambda i: 0 if sel[0].my_names[i] == top.lead else 1)
        pick = st.multiselect("自分の選出（先発を最初に）", range(len(team)), default=default_pick,
                              format_func=lambda i: set_label(team[i]), max_selections=3)
        opp_lead = st.selectbox("相手の先発", [None] + list(opp), format_func=lambda x: "未入力" if x is None else sp_name(x))
        if st.button("対戦を開始", disabled=len(pick) != 3 or len(opp) < 1):
            my = [team[i] for i in pick]
            bs = BattleState.start(gd, my, list(opp), 0, opp_lead, regulation().id)
            sel_d = None
            if sel and sel[2] == list(opp):
                sel_d = bh.selection_to_dict(sel[0], team, list(opp))
            st.session_state["battle_id"] = bh.start_battle(hist, team, list(opp), regulation=regulation().id,
                                                            my_pick=[s.species for s in my], selection=sel_d)
            st.session_state["battle"] = bs
            st.rerun()
        return

    bid = st.session_state.get("battle_id")
    st.caption(f"記録ID {bid} ／ {bs.turn}ターン目")
    t1, t2, t3 = st.tabs(["状態入力・行動分析", "スクリーンショット読み取り", "ターン記録・終了"])
    with t1:
        state_editor(bs)
        warns = bs.validate(gd)
        for w in warns:
            st.warning(w)
        if st.button("この局面を分析", type="primary"):
            from .action_analyzer import analyze
            with st.spinner("分析中…（1ターン厳密計算＋局面評価・10〜20秒）"):
                try:
                    rep = analyze(gd, conn, bs)
                    st.session_state["last_report"] = rep
                except Exception as e:
                    st.error(f"分析できませんでした: {e}")
        rep = st.session_state.get("last_report")
        if rep:
            show_action_report(rep)
    with t2:
        screenshot_flow(bs)
    with t3:
        turn_recorder(bs, hist, bid)


def state_editor(bs: BattleState):
    gd, _, _ = resources()
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("自分")
        alive = [i for i, m in enumerate(bs.me.team)]
        a = st.selectbox("場のポケモン", alive, index=bs.me.active or 0, format_func=lambda i: sp_name(bs.me.team[i].species)
                         + ("（ひんし）" if bs.me.team[i].fainted else ""), key=f"me_act_{bs.turn}")
        if a != bs.me.active and not bs.me.team[a].fainted:
            bs.set_my_active(a)
        for i, m in enumerate(bs.me.team):
            with st.expander(f"{sp_name(m.species)}　HP {m.hp_pct:.0f}%" + (f"（{m.hp_abs}/{m.max_hp}）" if m.max_hp else ""),
                             expanded=i == bs.me.active):
                mon_editor(m, f"me{i}_{bs.turn}", own=True)
        bs.me.mega_used = st.checkbox("メガシンカ使用済み", bs.me.mega_used, key=f"me_mega_{bs.turn}")
        side_editor(bs.me.side, f"me_side_{bs.turn}")
    with c2:
        st.subheader("相手")
        opts = list(range(len(bs.opp.team)))
        cur = bs.opp.active if bs.opp.active is not None else None
        o = st.selectbox("場のポケモン", [None] + opts, index=(cur + 1) if cur is not None else 0,
                         format_func=lambda i: "未入力" if i is None else sp_name(bs.opp.team[i].species)
                         + ("（ひんし）" if bs.opp.team[i].fainted else ""), key=f"op_act_{bs.turn}")
        if o is not None and o != bs.opp.active:
            bs.set_opp_active(bs.opp.team[o].species)
        for i, m in enumerate(bs.opp.team):
            if not m.revealed and i != bs.opp.active:
                continue
            with st.expander(f"{sp_name(m.species)}　HP {m.hp_pct:.0f}%", expanded=i == bs.opp.active):
                mon_editor(m, f"op{i}_{bs.turn}", own=False)
        bs.opp.mega_used = st.checkbox("相手メガシンカ使用済み", bs.opp.mega_used, key=f"op_mega_{bs.turn}")
        side_editor(bs.opp.side, f"op_side_{bs.turn}")
    st.subheader("場")
    c1, c2, c3, c4 = st.columns(4)
    ws = list(WEATHERS)
    bs.weather = c1.selectbox("天候", ws, index=ws.index(bs.weather), format_func=WEATHERS.get, key=f"bw_{bs.turn}")
    ts = list(TERRAINS)
    bs.terrain = c2.selectbox("フィールド", ts, index=ts.index(bs.terrain), format_func=TERRAINS.get, key=f"bt_{bs.turn}")
    bs.trick_room = c3.checkbox("トリックルーム", bs.trick_room, key=f"btr_{bs.turn}")
    bs.gravity = c4.checkbox("じゅうりょく", bs.gravity, key=f"bgr_{bs.turn}")


def mon_editor(m, key: str, own: bool):
    gd, _, _ = resources()
    c1, c2 = st.columns(2)
    hp = c1.number_input("残りHP%", 0.0, 100.0, float(m.hp_pct), step=1.0, key=f"{key}_hp")
    if hp != m.hp_pct:
        m.set_hp(pct=hp)
    if own and m.max_hp:
        ab = c2.number_input(f"残りHP実数値（最大 {m.max_hp}）", 0, m.max_hp, int(m.hp_abs if m.hp_abs is not None else m.max_hp),
                             key=f"{key}_hpabs")
        if ab != m.hp_abs:
            m.set_hp(abs_hp=ab)
    st_list = list(STATUSES)
    m.status = c1.selectbox("状態異常", st_list, index=st_list.index(m.status), format_func=STATUSES.get, key=f"{key}_st")
    m.mega = c2.checkbox("メガシンカ済み", m.mega, key=f"{key}_mega")
    cols = st.columns(7)
    for i, k in enumerate(BOOST_KEYS):
        m.boosts[k] = cols[i].number_input(BOOST_JA[k], -6, 6, int(m.boosts.get(k, 0)), key=f"{key}_b{k}")
    if not own:
        learn = sorted([x for x in gd.learnset(m.species) if x in gd.moves and gd.moves[x].is_legal], key=mv_name)
        m.moves = st.multiselect("判明した技", learn, default=[x for x in m.moves if x in learn], max_selections=4,
                                 format_func=mv_name, key=f"{key}_mv")
        items = [None] + sorted(gd.items, key=it_name)
        it = st.selectbox("判明した持ち物", items, index=items.index(m.item) if m.item in items else 0,
                          format_func=lambda x: "不明" if x is None else it_name(x), key=f"{key}_it")
        m.item, m.item_known = it, it is not None
        abil = [None] + gd.species[m.species].ability_list()
        ab = st.selectbox("判明した特性", abil, index=abil.index(m.ability) if m.ability in abil else 0,
                          format_func=lambda x: "不明" if x is None else ab_name(x), key=f"{key}_ab")
        m.ability, m.ability_known = ab, ab is not None
    m.item_consumed = st.checkbox("持ち物を消費した／失った", m.item_consumed, key=f"{key}_ic")
    lm = [None] + list(m.moves)
    m.last_move = st.selectbox("直前に使った技（こだわり判定）", lm, index=lm.index(m.last_move) if m.last_move in lm else 0,
                               format_func=lambda x: "なし" if x is None else mv_name(x), key=f"{key}_lm")


def side_editor(side: SideState, key: str):
    with st.expander("壁・設置物"):
        c1, c2 = st.columns(2)
        side.reflect = c1.checkbox("リフレクター", side.reflect, key=f"{key}_r")
        side.light_screen = c1.checkbox("ひかりのかべ", side.light_screen, key=f"{key}_l")
        side.aurora_veil = c1.checkbox("オーロラベール", side.aurora_veil, key=f"{key}_a")
        side.tailwind = c1.checkbox("おいかぜ", side.tailwind, key=f"{key}_t")
        side.stealth_rock = c2.checkbox("ステルスロック", side.stealth_rock, key=f"{key}_s")
        side.spikes = c2.number_input("まきびし", 0, 3, side.spikes, key=f"{key}_sp")


def show_action_report(rep):
    if rep.recommended is None:
        st.warning("判断材料が不足しています: " + " / ".join(rep.warnings))
        return
    st.success(rep.text().split("\n")[0])
    st.text(rep.text())
    st.write("**行動の比較（推定勝率）**")
    st.dataframe(pd.DataFrame([{"行動": o.label, "スコア": o.score, "想定どおり": o.likely, "最悪": o.worst,
                                "理由": " / ".join(o.reasons), "危険性": " / ".join(o.risks)} for o in rep.options]), hide_index=True)
    if rep.unranked:
        st.write("**数値評価の対象外**: " + " ／ ".join(f"{o.label}（{' '.join(o.reasons)}）" for o in rep.unranked))
    c1, c2 = st.columns(2)
    c1.write("**自分の技 → 相手**")
    c1.dataframe(pd.DataFrame([{"技": m.name, "割合": f"{m.min_pct:.0f}〜{m.max_pct:.0f}%", "撃破率": f"{m.ko_now:.0%}",
                                "確定数": m.ko_text} for m in rep.my_attacks]), hide_index=True)
    c2.write("**相手の技 → 自分**")
    c2.dataframe(pd.DataFrame([{"技": m.name, "割合": f"{m.min_pct:.0f}〜{m.max_pct:.0f}%", "撃破率": f"{m.ko_now:.0%}",
                                "根拠": " ".join(m.per_hypothesis)} for m in rep.opp_attacks]), hide_index=True)
    sp = rep.speed
    if sp:
        rng = sp["opp_range"]
        st.write(f"**素早さ**: 自分 {sp['mine']} ／ 相手の取りうる範囲 {rng['min']}〜{rng['max']}"
                 + (f"（スカーフなら最大 {rng['max_scarf']}）" if "max_scarf" in rng else "")
                 + f" ／ 推定先手率 {sp['p_faster']:.0%}")
    with st.expander("相手の型の想定"):
        for h in rep.hypotheses:
            s = h.set
            st.write(f"{h.weight:.0%}: {it_name(s.item)}・{ab_name(s.ability)}・{nature_names().get(s.nature, s.nature)}・"
                     f"SP {'-'.join(str(s.sp.get(k, 0)) for k in STAT_JA)}・{' / '.join(mv_name(m) for m in s.moves)}（{h.note}）")
    for w in rep.warnings:
        st.warning(w)
    st.caption("前提: " + "／".join(rep.assumptions))


def screenshot_flow(bs: BattleState):
    gd, _, _ = resources()
    from . import image_recognition as ir
    st.write("スクリーンショットから読み取った内容は**未確定**として表示されます。確認・修正してから反映してください。")
    up = st.file_uploader("スクリーンショット", type=["png", "jpg", "jpeg", "webp"])
    force = st.checkbox("品質チェックで中止された画像も読み取る（非推奨）")
    if up is not None and st.button("読み取る"):
        with st.spinner("OCR中…"):
            try:
                rec = ir.recognize(gd, up.getvalue(), lex=lexicon(), force=force)
                st.session_state["ocr"] = rec
            except Exception as e:
                st.error(f"読み取りに失敗しました: {e}")
    rec = st.session_state.get("ocr")
    if rec is None:
        return
    if up is not None:
        st.image(up.getvalue())
    q = rec.quality
    st.caption(f"画像 {q.width}×{q.height} ／ 鮮明度 {q.blur} ／ 明るさ {q.brightness}")
    for w in rec.warnings:
        st.warning(w)
    if not rec.fields:
        return
    label = {"opp.species": "相手のポケモン", "me.species": "自分のポケモン", "opp.hp_pct": "相手HP%", "me.hp_pct": "自分HP%",
             "me.hp_abs": "自分HP実数値", "opp.move": "相手の技", "me.move": "自分の技", "opp.status": "相手の状態",
             "me.status": "自分の状態", "weather": "天候", "terrain": "フィールド"}

    def disp(f):
        if f.key.endswith("species"):
            return sp_name(f.value)
        if f.key.endswith("move"):
            return mv_name(f.value)
        if f.key.endswith("status"):
            return STATUSES.get(f.value, f.value)
        if f.key.endswith("hp_abs"):
            return f"{f.value[0]}/{f.value[1]}"
        return str(f.value)

    df = pd.DataFrame([{"反映": f.confidence >= 0.5, "項目": label.get(f.key, f.key), "読み取り値": disp(f),
                        "修正値（空欄=そのまま）": "", "信頼度": f.confidence, "原文": f.raw, "備考": f.note} for f in rec.fields])
    ed = st.data_editor(df, hide_index=True, disabled=["項目", "読み取り値", "信頼度", "原文", "備考"], key="ocr_editor")
    if st.button("確認した内容を反映"):
        confirmed = []
        for f, (_, row) in zip(rec.fields, ed.iterrows()):
            if not row["反映"]:
                continue
            fix = str(row["修正値（空欄=そのまま）"]).strip()
            if fix:
                try:
                    f.value = _parse_fix(gd, f.key, fix)
                except ValueError as e:
                    st.error(f"{label.get(f.key, f.key)}: {e}")
                    continue
            f.status = "確定"
            confirmed.append(f)
        log = ir.apply_confirmed(bs, confirmed)
        st.success("反映しました: " + " / ".join(log))
        st.session_state.pop("ocr", None)


def _parse_fix(gd, key: str, text: str):
    if key.endswith("species"):
        v = gd.resolve("species", text)
    elif key.endswith("move"):
        v = gd.resolve("move", text)
    elif key.endswith("hp_pct"):
        v = float(text.rstrip("%"))
    elif key.endswith("hp_abs"):
        a, b = text.split("/")
        v = (int(a), int(b))
    elif key.endswith("status"):
        inv = {v_: k for k, v_ in STATUSES.items()}
        v = inv.get(text, text if text in STATUSES else None)
    else:
        v = text
    if v is None:
        raise ValueError(f"『{text}』を解釈できません")
    return v


def turn_recorder(bs: BattleState, hist, bid):
    gd, _, _ = resources()
    from .battle_history import EVENT_LABELS
    me = bs.me.active_mon()
    acts = []
    if me:
        acts += [f"move:{m}" for m in me.moves]
    acts += [f"switch:{i}" for i in bs.me.bench()]

    def lab(a):
        k, v = a.split(":", 1)
        return mv_name(v) if k == "move" else f"{sp_name(bs.me.team[int(v)].species)}に交代"
    my_action = st.selectbox("自分が選んだ行動", [None] + acts, format_func=lambda x: "未入力" if x is None else lab(x))
    opp_action = st.text_input("相手の行動（例: じしん / 交代→ドドゲザン）")
    events = st.multiselect("このターンの運要素・出来事", list(EVENT_LABELS), format_func=EVENT_LABELS.get)
    note = st.text_input("メモ")
    rep = st.session_state.get("last_report")
    if st.button("このターンを記録して次へ", disabled=my_action is None):
        rec = bh.report_to_dict(rep) if rep and rep.recommended else None
        if opp_action and bs.opp.active_mon():
            mid = gd.resolve("move", opp_action.strip())
            if mid:
                bs.reveal("opp", move=mid)
        before = bs.snapshot()
        bs.next_turn(my_action, opp_action or None, events, rec, before)
        bh.record_turn(hist, bid, bs.turn - 1, state_before=before, my_action=my_action, opp_action=opp_action or None,
                       events=events, recommendation=rec, user_note=note or None)
        st.session_state.pop("last_report", None)
        st.rerun()
    st.divider()
    res = st.radio("結果", ["win", "loss", "unknown"], format_func={"win": "勝ち", "loss": "負け", "unknown": "不明"}.get,
                   horizontal=True)
    if st.button("対戦を終了して保存"):
        bh.save_from_state(hist, bid, bs)
        bh.finish_battle(hist, bid, res)
        for k in ("battle", "battle_id", "last_report", "ocr"):
            st.session_state.pop(k, None)
        st.success("保存しました。『履歴・振り返り』で分析できます。")
        st.rerun()
    if bs.log:
        st.write("**記録済みターン**")
        st.dataframe(pd.DataFrame([{"ターン": t.turn, "自分": lab(t.my_action) if t.my_action and ":" in t.my_action else t.my_action,
                                    "相手": t.opp_action, "出来事": ", ".join(EVENT_LABELS.get(e, e) for e in t.events),
                                    "推奨": (t.recommendation or {}).get("recommended")} for t in bs.log]), hide_index=True)


def page_history():
    gd, conn, hist = resources()
    st.header("履歴・振り返り")
    s = bh.stats(hist)
    c1, c2, c3 = st.columns(3)
    c1.metric("記録した対戦", s["battles"])
    c2.metric("勝ち", s["wins"])
    c3.metric("勝率", f"{s['win_rate']:.0%}" if s["win_rate"] is not None else "-")
    st.caption(s["note"])
    rows = bh.list_battles(hist)
    if not rows:
        st.info("記録がありません")
        return
    df = pd.DataFrame(rows)
    for c in ("相手6体", "自分の選出", "相手の選出"):
        df[c] = df[c].map(lambda v: " / ".join(sp_name(x) for x in (v or [])))
    st.dataframe(df, hide_index=True)
    bid = st.selectbox("振り返る対戦", [r["id"] for r in rows])
    reanalyze = st.checkbox("分析結果がないターンを再分析する（時間がかかります）")
    if st.button("振り返り分析"):
        b = bh.load_battle(hist, bid)
        fn = None
        if reanalyze:
            from .action_analyzer import analyze

            def fn(state_dict):
                return bh.report_to_dict(analyze(gd, conn, BattleState.from_dict(state_dict)))
        with st.spinner("分析中…"):
            st.session_state["review"] = ra.review_battle(b, fn)
    rv = st.session_state.get("review")
    if rv:
        for line in rv.summary:
            st.info(line)
        st.write("**ターンごとの判断**")
        st.dataframe(pd.DataFrame([{"ターン": t.turn, "選んだ行動": t.chosen_label, "推奨": t.best_label,
                                    "期待値損失": t.loss, "判定": t.verdict, "運要素": ", ".join(t.luck)} for t in rv.turns]),
                     hide_index=True)
        if rv.turning_points:
            st.write("**勝敗の分岐点（推定勝率の大きな変化）**")
            st.dataframe(pd.DataFrame(rv.turning_points), hide_index=True)
        if rv.selection_review:
            st.write("**選出の振り返り**")
            st.write("\n".join("- " + x for x in rv.selection_review))
        st.write("**学びのポイント**")
        st.write("\n".join("- " + x for x in rv.learning_points))
        st.write("**運要素**: 有利 " + (", ".join(f"{t}T {x}" for t, x in rv.luck_for) or "なし")
                 + " ／ 不利 " + (", ".join(f"{t}T {x}" for t, x in rv.luck_against) or "なし"))
        st.caption("評価の限界: " + "／".join(rv.limits))
    with st.expander("対戦記録の削除"):
        if st.button("選択中の対戦を削除"):
            bh.delete_battle(hist, bid)
            st.session_state.pop("review", None)
            st.rerun()


def main():
    st.set_page_config(page_title="Pokémon Champions Battle Intelligence", layout="wide")
    gd, conn, _ = resources()
    with st.sidebar:
        st.title("PCBI")
        st.caption("Pokémon Champions 対戦分析")
        page = st.radio("ページ", PAGES, key="page")
        regs = rm.list_regulations(conn)
        ids = [r.id for r in regs]
        cur = rm.get_regulation(conn)
        st.session_state["reg_id"] = st.selectbox("レギュレーション", ids, index=ids.index(cur.id) if cur else 0,
                                                  format_func=lambda i: f"{i}{'（現行）' if cur and i == cur.id else ''}")
        st.caption("推定値は必ず『推定』と表示します。数値は計算結果、文章はそれを説明したものです。")
        st.caption("Battle data provided by Pokémon Champions Battle Data")
    {"データ状況": page_data, "図鑑・検索": page_lookup, "環境分析": page_meta, "パーティ構築": page_team,
     "ダメージ計算": page_damage, "選出": page_selection, "対戦サポート": page_battle, "履歴・振り返り": page_history}[page]()
