"""Japan Intelligence Observatory — 日本の安全保障・経済安全保障 公開情報分析ダッシュボード

起動: streamlit run app.py
"""
from __future__ import annotations

import os
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from jio import db
from jio.analysis import CREDIBILITY_LABELS, category_label
from jio.queries import (TIER_ORDER, fetch_status, load_articles, load_clusters, ranked_events,
                         to_jst, totals)
from jio.scenarios import build_scenarios
from jio.sources import PERSPECTIVE_LABELS, RELIABILITY_LABELS, SOURCE_BY_ID, SOURCES
from jio.taxonomy import CATEGORIES, DOMAINS, ENTITIES

DB_PATH = os.environ.get("JIO_DB") or str(db.DEFAULT_DB)
BAR = "#338ced"  # 単一系列の棒（ダークサーフェス向けの青）

st.set_page_config(page_title="Japan Intelligence Observatory", page_icon="🛰️", layout="wide")

st.markdown("""
<style>
:root { --ink:#e6e9ef; --ink2:#9aa4b2; --line:#2a3240; --card:#161b24; --accent:#338ced; }
.block-container { padding-top: 3.2rem; max-width: 1500px; }
h1, h2, h3 { letter-spacing: .01em; }
.jio-head { border-bottom:1px solid var(--line); padding-bottom:.6rem; margin-bottom:1rem; }
.jio-head .t { font-size:1.55rem; font-weight:700; color:var(--ink); }
.jio-head .s { color:var(--ink2); font-size:.88rem; }
.card { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:.85rem 1rem; margin-bottom:.7rem; }
.card .ttl { font-weight:600; font-size:1.0rem; color:var(--ink); }
.card .meta { color:var(--ink2); font-size:.8rem; margin-top:.2rem; }
.badge { display:inline-block; padding:1px 7px; border-radius:4px; font-size:.74rem; margin-right:4px;
         border:1px solid var(--line); color:var(--ink); background:#1d2430; }
.imp5 { border-color:#e0413a; } .imp4 { border-color:#ec835a; } .imp3 { border-color:#fbb315; }
.note { color:var(--ink2); font-size:.8rem; }
.fact { border-left:3px solid #338ced; padding-left:.6rem; }
.pred { border-left:3px solid #a46cf0; padding-left:.6rem; }
a { color:#6cb0f5 !important; }
</style>""", unsafe_allow_html=True)

STARS = {1: "★☆☆☆☆", 2: "★★☆☆☆", 3: "★★★☆☆", 4: "★★★★☆", 5: "★★★★★"}


@st.cache_data(ttl=60, show_spinner=False)
def load(days: int):
    with db.session(DB_PATH) as conn:
        arts = load_articles(conn, days=days)
        clusters = load_clusters(conn)
        run, logs = fetch_status(conn)
        tot = totals(conn)
        reports = [dict(r) for r in conn.execute("SELECT * FROM reports ORDER BY id DESC LIMIT 20")]
    return arts, clusters, run, logs, tot, reports


def persp(p):
    return PERSPECTIVE_LABELS.get(p, p)


def cats_str(cs):
    return "、".join(category_label(c) for c in cs)


def event_card(ev, rank=None):
    c, lead = ev["cluster"], ev["lead"]
    cons = c.get("consensus") or {}
    imp = c["importance"]
    head = f"{rank}. " if rank else ""
    st.markdown(
        f"""<div class="card"><div class="ttl">{head}<a href="{lead['url']}" target="_blank">{lead['title'][:140]}</a></div>
<div class="meta"><span class="badge imp{imp}">重要度 {imp} {STARS[imp]}</span>
<span class="badge">確からしさ {ev['best_cred']}</span>
<span class="badge">独立情報源 {cons.get('n_independent', c['n_sources'])}</span>
<span class="badge">{cats_str(c.get('categories', [])[:3])}</span>
立場: {'・'.join(persp(p) for p in cons.get('perspectives', []))} ／ {to_jst(c.get('last_seen'))} JST</div></div>""",
        unsafe_allow_html=True)


# ------------------------------------------------------------------ サイドバー
with st.sidebar:
    st.markdown("### 🛰️ JIO")
    days = st.select_slider("表示期間", options=[1, 2, 3, 7, 14, 30], value=3, format_func=lambda d: f"直近{d}日")
    arts, clusters, run, logs, tot, reports = load(days)
    rel_arts = [a for a in arts if a.get("relevant")]
    st.markdown("**絞り込み**")
    q = st.text_input("キーワード検索", placeholder="例: 台湾 / tariff / レアアース")
    dom_sel = st.multiselect("領域", list(DOMAINS), format_func=lambda d: DOMAINS[d])
    cat_opts = [c for c in CATEGORIES if not dom_sel or CATEGORIES[c][1] in dom_sel]
    cat_sel = st.multiselect("分野", cat_opts, format_func=category_label)
    min_imp = st.slider("最低重要度", 1, 5, 1)
    tier_sel = st.multiselect("情報源の信頼性ランク", list("ABCDE"), format_func=lambda t: RELIABILITY_LABELS[t])
    persp_sel = st.multiselect("立場（発信国・主体）", sorted({a["perspective"] for a in arts}), format_func=persp)
    lang_sel = st.radio("言語", ["すべて", "日本語", "英語"], horizontal=True)
    only_rel = st.checkbox("調査分野に該当する記事のみ", value=True)
    st.divider()
    st.caption(f"最終収集: {to_jst(run['finished_at']) if run else '未実行'} JST")
    st.caption(f"DB: {Path(DB_PATH).name} ／ 累計 {tot['articles']:,} 件")
    if st.button("🔄 今すぐ収集・分析を実行", help="全情報源から取得し再分析します（1〜2分）"):
        from jio.collect import enrich_fmprc, run_collection
        from jio.pipeline import run_analysis
        with st.spinner("収集中…"):
            r = run_collection(DB_PATH, log=lambda *_: None)
            enrich_fmprc(DB_PATH, log=lambda *_: None)
        with st.spinner("分析中…"):
            run_analysis(DB_PATH, log=lambda *_: None)
        st.cache_data.clear()
        st.success(f"新規 {r['total_new']} 件を保存しました")
        st.rerun()


def apply_filters(items):
    out = []
    ql = q.strip().lower()
    for a in items:
        if only_rel and not a.get("relevant"):
            continue
        if ql and ql not in (a["title"] + " " + (a.get("summary") or "") + " " + (a.get("publisher") or "")).lower():
            continue
        if dom_sel and not set(a.get("domains", [])) & set(dom_sel):
            continue
        if cat_sel and not set(a.get("categories", [])) & set(cat_sel):
            continue
        if a.get("importance", 1) < min_imp:
            continue
        if tier_sel and a["tier"] not in tier_sel:
            continue
        if persp_sel and a["perspective"] not in persp_sel:
            continue
        if lang_sel == "日本語" and a["lang"] != "ja" or lang_sel == "英語" and a["lang"] != "en":
            continue
        out.append(a)
    return out


fl = apply_filters(arts)

# ------------------------------------------------------------------ ヘッダ
now_jst = datetime.now(timezone(timedelta(hours=9)))
st.markdown(f"""<div class="jio-head"><div class="t">Japan Intelligence Observatory</div>
<div class="s">日本の安全保障・経済安全保障に関する公開情報分析 ／ 表示 {now_jst:%Y-%m-%d %H:%M} JST ／
最終収集 {to_jst(run['finished_at']) if run else '未実行'} JST ／ 分析方式: ルールベース（LLM不使用）</div></div>""",
            unsafe_allow_html=True)

if not arts:
    st.warning("データがありません。サイドバーの「今すぐ収集・分析を実行」または `python -m jio all` を実行してください。")
    st.stop()

tabs = st.tabs(["概況", "最新ニュース", "重要度ランキング", "事象・関連ニュース", "日本への影響",
                "今後の展開", "日次レポート", "情報源・収集状況"])

# ------------------------------------------------------------------ 概況
with tabs[0]:
    ok_src = sum(1 for lg in logs if lg["ok"])
    k = st.columns(5)
    k[0].metric("期間内の記事", f"{len(arts):,}")
    k[1].metric("調査分野に該当", f"{len(rel_arts):,}")
    k[2].metric("重要度4以上", f"{sum(1 for a in rel_arts if a['importance'] >= 4):,}")
    k[3].metric("事象クラスタ（複数情報源）",
                f"{sum(1 for c in clusters.values() if c['n_sources'] >= 2):,}")
    k[4].metric("取得成功の情報源", f"{ok_src}/{len(logs)}")
    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown("##### 分野別の件数（調査分野に該当する記事）")
        cnt = Counter(c for a in fl for c in a.get("categories", []))
        if cnt:
            df = pd.DataFrame([{"分野": category_label(c), "領域": DOMAINS[CATEGORIES[c][1]], "件数": n}
                               for c, n in cnt.most_common()])
            ch = alt.Chart(df).mark_bar(color=BAR, cornerRadiusEnd=4, height=14).encode(
                x=alt.X("件数:Q", title=None, axis=alt.Axis(grid=True, gridOpacity=.15)),
                y=alt.Y("分野:N", sort="-x", title=None, axis=alt.Axis(labelLimit=220, labelOverlap=False)),
                tooltip=["分野", "領域", "件数"]).properties(height=max(240, 28 * len(df)))
            st.altair_chart(ch, use_container_width=True)
    with c2:
        st.markdown("##### 重要度の分布")
        di = Counter(a["importance"] for a in fl)
        df2 = pd.DataFrame([{"重要度": f"{i}", "件数": di.get(i, 0)} for i in range(1, 6)])
        ch2 = alt.Chart(df2).mark_bar(color=BAR, cornerRadiusEnd=4, size=28).encode(
            x=alt.X("重要度:N", title="重要度（1=低〜5=高）", axis=alt.Axis(labelAngle=0)),
            y=alt.Y("件数:Q", title=None, axis=alt.Axis(gridOpacity=.15)), tooltip=["重要度", "件数"]).properties(height=220)
        st.altair_chart(ch2, use_container_width=True)
        st.markdown("##### 情報源の信頼性ランク別")
        dt = Counter(a["tier"] for a in fl)
        st.dataframe(pd.DataFrame([{"ランク": RELIABILITY_LABELS[t], "件数": dt.get(t, 0)} for t in "ABCDE"]),
                     hide_index=True, use_container_width=True)
    st.markdown("##### 注目事象（上位5件）")
    for i, ev in enumerate(ranked_events(fl, clusters, 5), 1):
        event_card(ev, i)

# ------------------------------------------------------------------ 最新ニュース
with tabs[1]:
    st.markdown(f"##### 最新ニュース一覧（{len(fl):,} 件）")
    st.caption("タイトルのリンクから原文（または公開検索索引経由の原文リンク）を開けます。時刻は公開日時（JST）。")
    rows = [{
        "公開(JST)": to_jst(a.get("published_at")), "重要度": a["importance"], "確からしさ": a["credibility"],
        "タイトル": a["title"], "原文": a["url"], "発行元": a.get("publisher") or a["source_name"],
        "ランク": a["tier"], "立場": persp(a["perspective"]), "分野": cats_str(a.get("categories", [])),
        "取得経路": {"direct": "RSS", "html": "公式一覧", "gnews": "検索索引"}.get(a["via"], a["via"]),
        "取得(JST)": to_jst(a.get("fetched_at")),
    } for a in fl[:3000]]
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True, height=620,
                 column_config={"原文": st.column_config.LinkColumn("原文", display_text="開く"),
                                "重要度": st.column_config.NumberColumn(format="%d ★"),
                                "タイトル": st.column_config.TextColumn(width="large")})
    st.download_button("CSVでダウンロード", pd.DataFrame(rows).to_csv(index=False).encode("utf-8-sig"),
                       "jio_articles.csv", "text/csv")

# ------------------------------------------------------------------ ランキング
with tabs[2]:
    st.markdown("##### 重要度ランキング（事象単位）")
    st.caption("同一事象の記事を統合し、重要度×独立情報源数×情報源ランクで順位付け。重要度は4基準（日本の安保・経済・波及性・緊急性）各0〜3点の合計から算出。")
    evs = ranked_events(fl, clusters, 30)
    for i, ev in enumerate(evs, 1):
        event_card(ev, i)
        with st.expander("評価の根拠"):
            det = ev["lead"].get("importance_detail") or {}
            for key, lab in (("japan_security", "日本の安全保障への影響"), ("economic", "経済的影響"),
                             ("spillover", "国際情勢への波及性"), ("urgency", "緊急性"), ("penalty", "減点")):
                d = det.get(key)
                if d:
                    st.markdown(f"- **{lab}**: {d['score']} 点 — {'; '.join(d['why']) or '該当なし'}")
            if ev.get("cred_note"):
                st.markdown(f"- **事象としての確からしさ**: {CREDIBILITY_LABELS[ev['best_cred']]} — {ev['cred_note']}")
            cd = ev["lead"].get("credibility_detail") or {}
            st.markdown(f"- **内容の確からしさ**: {CREDIBILITY_LABELS[ev['lead']['credibility']]} — {'; '.join(cd.get('reasons', []))}")

# ------------------------------------------------------------------ 事象・関連
with tabs[3]:
    st.markdown("##### 事象の詳細と関連ニュース")
    evs = ranked_events(fl, clusters, 80)
    if not evs:
        st.info("条件に合う事象がありません。")
    else:
        labels = {i: f"[重要度{e['cluster']['importance']}・情報源{e['cluster']['n_sources']}] {e['lead']['title'][:90]}"
                  for i, e in enumerate(evs)}
        pick = st.selectbox("事象を選択", list(labels), format_func=lambda i: labels[i])
        ev = evs[pick]
        c, cons = ev["cluster"], ev["cluster"].get("consensus") or {}
        a1, a2 = st.columns([3, 2])
        with a1:
            st.markdown('<div class="fact">', unsafe_allow_html=True)
            st.markdown("**報じた情報源（事実：各情報源の報道・発表内容）**")
            for m in ev["members"]:
                st.markdown(f"- `{m['tier']}` **{m.get('publisher') or m['source_name']}**（{persp(m['perspective'])}・{to_jst(m.get('published_at'))}）: "
                            f"[{m['title']}]({m['url']})")
                if m["source_id"] == "fmprc_presser_qa" and m.get("summary"):
                    st.caption(m["summary"][:700])
            st.markdown('</div>', unsafe_allow_html=True)
        with a2:
            st.markdown("**情報源間の比較（自動抽出）**")
            st.markdown(f"- 独立情報源: {cons.get('n_independent', 1)}（掲載媒体 {cons.get('n_publishers', 1)}）")
            if cons.get("agree"):
                st.markdown(f"- 一致点: {'、'.join(cons['agree'])}")
            for d in cons.get("differ", []):
                st.markdown(f"- 相違・独自: **{d['publisher']}** のみ「{'、'.join(d['only_here'])}」")
            for u, v in (cons.get("numbers") or {}).items():
                st.markdown(f"- ⚠ 数値の不一致（{u}）: {'、'.join(v)}")
            if len(cons.get("official_sides", [])) >= 2:
                st.markdown(f"- ⚠ 当事国の公式発表が並立: {'・'.join(persp(p) for p in cons['official_sides'])}（主張の対立に注意）")
            if cons.get("hedged_publishers"):
                st.markdown(f"- 推測・伝聞表現あり: {'、'.join(cons['hedged_publishers'])}")
            if cons.get("note"):
                st.caption(cons["note"])
            imp = ev["lead"].get("japan_impact") or {}
            if imp.get("points"):
                st.markdown('<div class="pred">', unsafe_allow_html=True)
                st.markdown(f"**日本への影響（{imp.get('level')}／推論）**")
                for p in imp["points"]:
                    st.markdown(f"- 〔{p['dimension']}〕{p['text']}  \n  <span class='note'>根拠: {p.get('basis', '')}</span>",
                                unsafe_allow_html=True)
                st.markdown('</div>', unsafe_allow_html=True)
        # 関連する他の事象（固有エンティティ・分野の共有）
        ents = set(c.get("entities", [])) - {"JP", "CN", "US"}
        rel = []
        for e2 in evs:
            if e2 is ev:
                continue
            sh = ents & set(e2["cluster"].get("entities", []))
            if sh and set(c.get("categories", [])) & set(e2["cluster"].get("categories", [])):
                rel.append((len(sh), e2, sh))
        rel.sort(key=lambda x: (-x[0], -x[1]["score"]))
        st.markdown("**関連する他の事象**（共通要素で連動）")
        if not rel:
            st.caption("関連事象は見つかりませんでした。")
        for _, e2, sh in rel[:8]:
            st.markdown(f"- [{e2['lead']['title'][:100]}]({e2['lead']['url']}) — 共通: "
                        f"{'、'.join(ENTITIES[x][0] for x in sh if x in ENTITIES)}（重要度{e2['cluster']['importance']}）")

# ------------------------------------------------------------------ 日本への影響
with tabs[4]:
    st.markdown("##### 日本への影響（観点別）")
    st.caption("記事ごとの影響はルールベース推論（分類・検出語に基づく）であり、確認済み事実ではありません。")
    dims: dict[str, list] = {}
    for a in fl:
        for p in (a.get("japan_impact") or {}).get("points", []):
            dims.setdefault(p["dimension"], []).append((a, p))
    if dims:
        dfd = pd.DataFrame([{"観点": k, "該当記事": len(v),
                             "平均重要度": round(sum(a["importance"] for a, _ in v) / len(v), 2),
                             "日本への直接言及": f"{sum(1 for a, _ in v if a['japan_impact'].get('direct_mention')) * 100 // len(v)}%"}
                            for k, v in sorted(dims.items(), key=lambda kv: -len(kv[1]))])
        st.dataframe(dfd, hide_index=True, use_container_width=True)
        dim = st.radio("観点", list(dfd["観点"]), horizontal=True)
        seen = set()
        for a, p in sorted(dims[dim], key=lambda x: (-x[0]["importance"], x[0]["tier"])):
            if a.get("cluster_id") in seen:
                continue
            seen.add(a.get("cluster_id"))
            st.markdown(f"- **重要度{a['importance']}** [{a['title'][:110]}]({a['url']})（{a.get('publisher')}）  \n"
                        f"  → {p['text']}")
            if len(seen) >= 25:
                break

# ------------------------------------------------------------------ 今後の展開
with tabs[5]:
    st.markdown("##### 今後の展開（シナリオ分析）")
    st.markdown('<div class="pred note">以下は<b>予測</b>であり確認済み事実ではありません。シナリオの枠組みは分析テンプレート、'
                '「兆候の観測」は直近7日間の収集データ中の関連報道件数（発生確率ではありません）。</div>', unsafe_allow_html=True)
    arts7, cl7 = load(7)[0], load(7)[1]
    for si, s in enumerate(build_scenarios(arts7, cl7, days=7)):
        with st.expander(f"{s['title']} — 関連 {s['n_articles']} 件／最大重要度 {s['max_importance']}", expanded=si == 0):
            if s["evidence"]:
                st.markdown("**根拠となる事象（事実）**")
                for e in s["evidence"]:
                    st.markdown(f"- [{e['label'][:100]}]({e['url']})（{e['n']}件・重要度{e['importance']}）")
            for sc in s["scenarios"]:
                st.markdown(f"**{sc['name']}** — <span class='note'>{sc['signal']}</span>", unsafe_allow_html=True)
                st.markdown(f"- 発生条件: {sc['conditions']}\n- 想定される展開: {sc['development']}\n- 日本への影響: {sc['japan_impact']}")
                for ind in sc["indicators"]:
                    ex = "／".join(f"[{x['title'][:40]}]({x['url']})" for x in ind["examples"])
                    st.markdown(f"  - 兆候「{ind['name']}」: {ind['observed']} 件 {ex}")

# ------------------------------------------------------------------ 日次レポート
with tabs[6]:
    st.markdown("##### 日次インテリジェンスレポート（Markdown）")
    hours = st.selectbox("対象期間", [24, 48, 72], index=1, format_func=lambda h: f"直近{h}時間")
    if st.button("📝 レポートを生成"):
        from jio.report import generate_report
        p = generate_report(DB_PATH, hours=hours)
        st.cache_data.clear()
        st.success(f"生成しました: {p.name}")
    rep_dir = Path(db.ROOT) / "reports"
    files = sorted(rep_dir.glob("daily_report_*.md"), reverse=True)
    if files:
        f = st.selectbox("表示するレポート", files, format_func=lambda p: p.name)
        txt = f.read_text(encoding="utf-8")
        st.download_button("Markdownをダウンロード", txt.encode("utf-8"), f.name, "text/markdown")
        st.markdown(txt)
    else:
        st.info("レポートはまだありません。")

# ------------------------------------------------------------------ 情報源
with tabs[7]:
    st.markdown("##### 情報源と最終収集の結果")
    lg = {x["source_id"]: x for x in logs}
    rows = []
    for s in SOURCES:
        x = lg.get(s.id, {})
        rows.append({"情報源": s.name, "組織": s.org, "種別": {"rss": "RSS", "html": "公式一覧ページ", "gnews": "公開検索RSS"}[s.kind],
                     "信頼性": s.tier, "立場": persp(s.perspective), "取得件数": x.get("items"), "新規": x.get("new_items"),
                     "鮮度除外": x.get("stale_skipped"), "状態": ("成功" if x.get("ok") else f"不可 {x.get('error', '')}") if x else "未実行",
                     "備考": s.note, "URL": s.url})
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True, height=560,
                 column_config={"URL": st.column_config.LinkColumn("URL", display_text="フィード")})
    st.markdown("**信頼性ランクの定義**")
    for t, lab in RELIABILITY_LABELS.items():
        st.markdown(f"- {lab}")
    st.markdown("**内容の確からしさ（情報源の信頼性とは別に評価）**")
    for k_, lab in CREDIBILITY_LABELS.items():
        st.markdown(f"- {lab}")
    st.caption(f"収集実行の累計 {tot['runs']} 回 ／ 初回取得 {to_jst(tot['first_fetch'])} JST ／ 最終取得 {to_jst(tot['last_fetch'])} JST ／ 発行元 {tot['publishers']} 種")
    with db.session(DB_PATH) as conn:
        hist = [dict(r) for r in conn.execute("SELECT id, started_at, finished_at, total_new, total_seen FROM fetch_runs ORDER BY id DESC LIMIT 30")]
    st.markdown("**収集履歴**")
    st.dataframe(pd.DataFrame([{"実行ID": h["id"], "開始(JST)": to_jst(h["started_at"]), "終了(JST)": to_jst(h["finished_at"]),
                                "取得": h["total_seen"], "新規保存": h["total_new"]} for h in hist]), hide_index=True)
