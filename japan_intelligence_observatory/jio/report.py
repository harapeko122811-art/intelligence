"""日次インテリジェンスレポート（Markdown）の生成。実際に収集・保存したデータのみを用いる。"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db
from .analysis import CREDIBILITY_LABELS, category_label
from .cluster import CROSS_LINGUAL_WEAK
from .queries import fetch_status, load_articles, load_clusters, ranked_events, to_jst, totals
from .scenarios import build_scenarios
from .sources import PERSPECTIVE_LABELS, RELIABILITY_LABELS, SOURCE_BY_ID
from .taxonomy import CATEGORIES, ENTITIES

JST = timezone(timedelta(hours=9))
STARS = {1: "★☆☆☆☆", 2: "★★☆☆☆", 3: "★★★☆☆", 4: "★★★★☆", 5: "★★★★★"}


def _md(s: str) -> str:
    return (s or "").replace("|", "／").replace("\n", " ").replace("[", "［").replace("]", "］")


def _link(a: dict) -> str:
    return f"[{_md(a['title'])[:110]}]({a['url']})"


def _persp(p: str) -> str:
    return PERSPECTIVE_LABELS.get(p, p)


def _event_block(i: int, ev: dict) -> list[str]:
    c, lead, members = ev["cluster"], ev["lead"], ev["members"]
    cons = c.get("consensus") or {}
    cats = "、".join(category_label(x) for x in c.get("categories", [])[:3])
    L = [f"### {i}. {_md(lead['title'])[:120]}",
         "",
         f"- **重要度**: {STARS[c['importance']]}（{c['importance']}/5） / **分野**: {cats}",
         f"- **情報の確からしさ**: {CREDIBILITY_LABELS[ev['best_cred']]}" + (f"（{ev['cred_note']}）" if ev.get("cred_note") else ""),
         f"- **独立情報源数**: {cons.get('n_independent', c['n_sources'])}（掲載媒体 {cons.get('n_publishers', 1)}） / "
         f"**立場**: {'、'.join(_persp(p) for p in cons.get('perspectives', []))}",
         f"- **期間**: {to_jst(c.get('first_seen'))} 〜 {to_jst(c.get('last_seen'))}（JST）"]
    det = lead.get("importance_detail") or {}
    why = []
    for k, lab in (("japan_security", "日本の安保"), ("economic", "経済"), ("spillover", "波及性"), ("urgency", "緊急性")):
        d = det.get(k) or {}
        why.append(f"{lab}{d.get('score', 0)}")
    pen = (det.get("penalty") or {}).get("score")
    L.append(f"- **重要度の内訳**: {' / '.join(why)}" + (f" / 減点{pen}" if pen else "") + f"（計{det.get('total', 0)}/12）")
    if cons.get("agree"):
        L.append(f"- **情報源間の一致点（共通する要素）**: {'、'.join(cons['agree'][:6])}")
    if cons.get("differ"):
        diffs = "; ".join(f"{_md(d['publisher'])}のみ: {'、'.join(d['only_here'][:3])}" for d in cons["differ"][:3])
        L.append(f"- **相違点・独自要素**: {diffs}")
    if cons.get("numbers"):
        L.append("- **数値の不一致**: " + "; ".join(f"{u}: {'、'.join(v)}" for u, v in cons["numbers"].items()))
    if len(cons.get("official_sides", [])) >= 2:
        L.append(f"- **当事国の公式発表が並立**: {'・'.join(_persp(p) for p in cons['official_sides'])}"
                 "（主張が対立している可能性。各発表は自国の立場を示すもので、事実認定は別途必要）")
    if cons.get("hedged_publishers"):
        L.append(f"- **推測・伝聞表現を含む報道**: {'、'.join(_md(x) for x in cons['hedged_publishers'][:4])}")
    imp = lead.get("japan_impact") or {}
    if imp.get("points"):
        L.append(f"- **日本への影響（{imp.get('level')}・推論）**:")
        for p in imp["points"][:3]:
            L.append(f"  - 〔{p['dimension']}〕{p['text']}")
    if lead["source_id"] == "fmprc_presser_qa" and lead.get("summary"):
        L.append(f"- **中国外交部の回答（原文抜粋）**: “{_md(lead['summary'].split('回答（中国政府の立場）: ')[-1])[:400]}…”")
    L.append("- **情報源**:")
    for m in members[:6]:
        L.append(f"  - [{m['tier']}] {_md(m.get('publisher') or m['source_name'])}: {_link(m)}"
                 f"（{to_jst(m.get('published_at'))}）")
    if len(members) > 6:
        L.append(f"  - ほか {len(members) - 6} 件")
    L.append("")
    return L


def _linkages(events: list[dict]) -> list[dict]:
    """固有エンティティを共有する重要事象群を抽出（複数事象の関連性）。"""
    ent_events: dict[str, list[dict]] = defaultdict(list)
    for ev in events:
        for e in set(ev["cluster"].get("entities", [])) - (CROSS_LINGUAL_WEAK - {"TARIFF", "SANCTION", "RU", "KR"}):
            ent_events[e].append(ev)
    out = []
    for e, evs in ent_events.items():
        if len(evs) >= 2:
            cats = Counter(c for ev in evs for c in ev["cluster"].get("categories", []))
            out.append({"entity": e, "events": evs, "cats": [c for c, _ in cats.most_common(3)],
                        "weight": sum(ev["cluster"]["importance"] for ev in evs)})
    out.sort(key=lambda x: -x["weight"])
    return out[:6]


def _domain_section(arts: list[dict], events: list[dict], domain: str) -> list[str]:
    L = []
    cats = [c for c, v in CATEGORIES.items() if v[1] == domain]
    cnt = Counter(c for a in arts for c in a["categories"] if c in cats)
    if not cnt:
        return ["（該当期間に該当分野の情報は収集されませんでした）", ""]
    L.append("| 分野 | 件数 | 重要度4以上 | 主な立場（件数） |")
    L.append("|---|---:|---:|---|")
    for c, n in cnt.most_common():
        sub = [a for a in arts if c in a["categories"]]
        hi = sum(1 for a in sub if a["importance"] >= 4)
        ps = Counter(a["perspective"] for a in sub).most_common(3)
        L.append(f"| {category_label(c)} | {n} | {hi} | {'、'.join(f'{_persp(p)}({k})' for p, k in ps)} |")
    L.append("")
    for c, n in cnt.most_common(5):
        evs = [e for e in events if c in e["cluster"].get("categories", [])][:3]
        if not evs:
            continue
        L.append(f"**{category_label(c)}**")
        for e in evs:
            cons = e["cluster"].get("consensus") or {}
            L.append(f"- {_link(e['lead'])} — 重要度{e['cluster']['importance']}、独立情報源{cons.get('n_independent', 1)}、"
                     f"立場: {'・'.join(_persp(p) for p in cons.get('perspectives', []))}")
        cn_off = [a for a in arts if c in a["categories"] and a["perspective"] == "CN" and a["tier"] == "A"]
        jp_off = [a for a in arts if c in a["categories"] and a["perspective"] == "JP" and a["tier"] == "A"]
        us_off = [a for a in arts if c in a["categories"] and a["perspective"] == "US" and a["tier"] == "A"]
        if cn_off or jp_off or us_off:
            L.append(f"- 公式発表の件数: 日本{len(jp_off)}・米国{len(us_off)}・中国{len(cn_off)}"
                     "（政府発表の量的な偏りは各国の発信方針も反映する点に注意）")
        L.append("")
    return L


def generate_report(db_path=None, hours: int = 48, out_dir: str | Path | None = None) -> Path:
    now = datetime.now(timezone.utc)
    out_dir = Path(out_dir) if out_dir else Path(db.ROOT) / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    with db.session(db_path) as conn:
        allarts = load_articles(conn, days=hours / 24)
        arts = [a for a in allarts if a.get("relevant")]
        wk = load_articles(conn, days=7, relevant_only=True)
        clusters = load_clusters(conn)
        events = ranked_events(arts, clusters, limit=40)
        top10 = events[:10]
        scen = build_scenarios(wk, clusters, days=7, now=now)
        run, logs = fetch_status(conn)
        tot = totals(conn)
        L: list[str] = []
        d = now.astimezone(JST)
        L += [f"# 日次インテリジェンスレポート（{d:%Y年%m月%d日}）",
              "",
              f"- 生成日時: {d:%Y-%m-%d %H:%M} JST",
              f"- 対象期間: 直近{hours}時間（公開日時ベース） / 対象記事 {len(allarts)} 件、うち調査分野に該当 {len(arts)} 件",
              f"- データベース累計: {tot['articles']} 件（収集実行 {tot['runs']} 回、初回 {to_jst(tot['first_fetch'])}）",
              f"- 最終収集: {to_jst(run['finished_at']) if run else '未実行'} JST",
              "- 分析方式: **ルールベース**（キーワード辞書・スコアリング・類似度クラスタリング）。LLM は使用していない。",
              "- 表記: 「事実」＝情報源が報じた/発表した内容。「分析」「予測」は本システムの推論であり確認済み事実ではない。",
              ""]

        # ---------------- エグゼクティブサマリー
        L += ["## 1. エグゼクティブサマリー", ""]
        cat_cnt = Counter(c for a in arts for c in a["categories"])
        hi = [a for a in arts if a["importance"] >= 4]
        L.append(f"直近{hours}時間で調査分野に該当する情報は {len(arts)} 件、重要度4以上は {len(hi)} 件。"
                 f"報道量の多い分野は {'、'.join(f'{category_label(c)}（{n}件）' for c, n in cat_cnt.most_common(4))}。")
        L.append("")
        L.append("**主要事象（事実：情報源の報道・発表）**")
        for ev in top10[:5]:
            cons = ev["cluster"].get("consensus") or {}
            L.append(f"- {_md(ev['lead']['title'])[:100]}（重要度{ev['cluster']['importance']}、"
                     f"独立情報源{cons.get('n_independent', 1)}、確からしさ{ev['best_cred']}）")
        L.append("")
        links = _linkages(events[:25])
        if links:
            L.append("**事象間の関連性（分析）**")
            for lk in links[:4]:
                ent = ENTITIES.get(lk["entity"], (lk["entity"],))[0]
                labels = "／".join(_md(e["lead"]["title"])[:40] for e in lk["events"][:3])
                L.append(f"- 「{ent}」を共通要素として {len(lk['events'])} 件の重要事象が連動"
                         f"（分野: {'、'.join(category_label(c) for c in lk['cats'])}）: {labels}")
            L.append("")
        if scen:
            L.append("**今後の焦点（予測・要検証）**: " + "、".join(s["title"] for s in scen[:3]) +
                     "。詳細は「6. 今後の注目点」のシナリオと兆候を参照。")
            L.append("")

        # ---------------- TOP10
        L += ["## 2. 重要ニューストップ10（事象単位）", "",
              "同一事象を報じた複数の記事を1件に統合し、重要度・独立情報源数・情報源ランクで順位付けした。", ""]
        for i, ev in enumerate(top10, 1):
            L += _event_block(i, ev)

        # ---------------- 国際・経済
        L += ["## 3. 国際情勢の分析", ""] + _domain_section(arts, events, "international")
        L += ["## 4. 経済安全保障の分析", ""] + _domain_section(arts, events, "economic")

        # ---------------- 日本への影響
        L += ["## 5. 日本への影響", "",
              "記事ごとの影響推論（ルールベース）を観点別に集計。件数は該当記事数、重要度は平均値。", "",
              "| 観点 | 該当記事 | 平均重要度 | 直接言及の割合 |", "|---|---:|---:|---:|"]
        dim: dict[str, list[dict]] = defaultdict(list)
        for a in arts:
            for p in (a.get("japan_impact") or {}).get("points", []):
                dim[p["dimension"]].append(a)
        for k, v in sorted(dim.items(), key=lambda kv: -len(kv[1])):
            direct = sum(1 for a in v if (a.get("japan_impact") or {}).get("direct_mention"))
            L.append(f"| {k} | {len(v)} | {sum(a['importance'] for a in v) / len(v):.2f} | {direct * 100 // len(v)}% |")
        L.append("")
        for k, v in sorted(dim.items(), key=lambda kv: -len(kv[1]))[:6]:
            v = sorted(v, key=lambda a: -a["importance"])
            L.append(f"**〔{k}〕**")
            seen = set()
            for a in v:
                if a.get("cluster_id") in seen:
                    continue
                seen.add(a.get("cluster_id"))
                txt = next(p["text"] for p in a["japan_impact"]["points"] if p["dimension"] == k)
                L.append(f"- {_link(a)}（重要度{a['importance']}）→ {txt}")
                if len(seen) >= 3:
                    break
            L.append("")
        L += ["**国内安全保障（日本政府・防衛・情報・インフラ・影響工作）**", ""] + _domain_section(arts, events, "domestic")

        # ---------------- シナリオ
        L += ["## 6. 今後の注目点（シナリオ分析：予測）", "",
              "> 以下は**予測**であり確認済み事実ではない。シナリオの枠組みは分析テンプレート、"
              "「兆候の観測」は直近7日間の収集データにおける関連報道の件数（兆候の存在を示すのみで、発生確率ではない）。", ""]
        for s in scen:
            L.append(f"### {s['title']}")
            L.append(f"- 直近7日の関連情報: {s['n_articles']} 件（平均重要度 {s['avg_importance']}、最大 {s['max_importance']}）")
            if s["evidence"]:
                L.append("- 根拠となる事象（事実）: " + "／".join(
                    f"[{_md(e['label'])[:50]}]({e['url']})" for e in s["evidence"][:3]))
            L.append("")
            for sc in s["scenarios"]:
                L.append(f"**{sc['name']}** — {sc['signal']}")
                L.append(f"- 発生条件: {sc['conditions']}")
                L.append(f"- 想定される展開: {sc['development']}")
                L.append(f"- 日本への影響: {sc['japan_impact']}")
                inds = "、".join(f"{i['name']}（{i['observed']}件）" for i in sc["indicators"])
                L.append(f"- 注目すべき兆候（観測件数）: {inds}")
                L.append("")

        # ---------------- 情報源
        L += ["## 7. 情報源一覧（最終収集実行の結果）", "",
              "| 情報源 | 種別 | 信頼性ランク | 取得件数 | 新規 | 状態 |", "|---|---|---|---:|---:|---|"]
        for lg in logs:
            src = SOURCE_BY_ID.get(lg["source_id"])
            if not src:
                continue
            state = "取得成功" if lg["ok"] else f"取得不可: {_md(lg['error'] or '0件')}"
            if lg["stale_skipped"] and not lg["items"]:
                state = f"更新停止または古い情報のみ（{lg['stale_skipped']}件を鮮度で除外）"
            kind = {"rss": "RSS", "html": "公式一覧ページ", "gnews": "公開検索RSS"}.get(src.kind, src.kind)
            L.append(f"| {src.name} | {kind} | {src.tier} | {lg['items']} | {lg['new_items']} | {state} |")
        L.append("")
        pubc = Counter((a.get("publisher") or a["source_name"], a["tier"]) for a in arts)
        L.append(f"対象期間に登場した発行元は {len(pubc)}。信頼性ランク別の記事数: " +
                 "、".join(f"{t}={sum(n for (p, tt), n in pubc.items() if tt == t)}" for t in "ABCDE"))
        L.append("")
        L.append("信頼性ランクの定義: " + " / ".join(RELIABILITY_LABELS.values()))
        L.append("")

        # ---------------- 不確実性
        e_share = sum(1 for a in arts if a["tier"] == "E") * 100 // max(1, len(arts))
        gn_share = sum(1 for a in arts if a["via"] == "gnews") * 100 // max(1, len(arts))
        ng = [SOURCE_BY_ID[lg["source_id"]].name for lg in logs if not lg["ok"] and lg["source_id"] in SOURCE_BY_ID]
        L += ["## 8. 分析上の不確実性", "",
              f"- **見出し中心の分析**: 公開検索RSS経由の記事（{gn_share}%）は見出しのみを取得しており、本文の内容は評価していない。",
              f"- **発行元未確認の記事**: 信頼性ランクEが {e_share}% を占める。転載・まとめサイトを含むため、単独情報は確からしさを低く評価している。",
              "- **独立性の推定**: 見出しの類似度で転載を判定しているため、同一通信社配信の別見出し記事は独立情報源として数えられる場合がある。",
              "- **ルールベースの限界**: 分類・重要度・影響分析はキーワード辞書に依存し、皮肉・否定文脈・新しい固有名詞を誤判定しうる。重要度は相対的な目安である。",
              "- **言語間の統合**: 日本語と英語の記事はエンティティ一致による厳格な条件でのみ統合しており、同一事象が別クラスタに分かれている場合がある。",
              "- **公式発表の位置付け**: 政府発表（ランクA）は『発表された事実』としては確実だが、主張内容（例: 領有権・相手国の意図）は発表国の立場であり、真偽は検証していない。",
              "- **取得経路の制約**: 外務省（mofa.go.jp）は自動取得を拒否（HTTP 403）、米国防総省・中国国防部・NATO・EU・CSIS は直接RSSが利用できないため、公開検索索引経由で見出しのみ取得した。",
              ]
        if ng:
            L.append(f"- **今回取得できなかった/古い情報のみの情報源**: {'、'.join(ng)}")
        L.append("- **シナリオ**: テンプレートに基づく予測であり、兆候件数は報道量に左右される（報道が多い＝事態が進行している、とは限らない）。")
        L.append("")
        L.append("---")
        L.append("本レポートは Japan Intelligence Observatory により自動生成された。サンプルデータは含まない。")
        path = out_dir / f"daily_report_{d:%Y%m%d}.md"
        path.write_text("\n".join(L), encoding="utf-8")
        conn.execute("INSERT INTO reports (report_date, path, created_at, n_articles) VALUES (?,?,?,?)",
                     (d.strftime("%Y-%m-%d"), str(path.relative_to(db.ROOT)) if path.is_relative_to(db.ROOT) else str(path),
                      now.isoformat(timespec="seconds"), len(arts)))
    return path
