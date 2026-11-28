"""分析パイプライン: 記事分析 → クラスタリング → 重要度・確からしさの再評価 → DB 保存。"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

from . import db
from .analysis import (assess_credibility, category_label, classify, extract_entities,
                       japan_impact, score_importance)
from .cluster import cluster_articles, consensus, independent_origins


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def run_analysis(db_path=None, window_days: int = 30, log=print) -> dict:
    now = datetime.now(timezone.utc)
    since = _iso(now - timedelta(days=window_days))
    with db.session(db_path) as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM articles WHERE COALESCE(published_at, fetched_at) >= ?", (since,))]
        # 1) 分類・エンティティ
        for a in rows:
            cats, domains, ev = classify(a)
            a["categories"], a["domains"], a["evidence"] = cats, domains, ev
            a["entities"] = extract_entities(a)
            # 国内の防衛・安保・情報政策を報じる日本語記事は、主語が省略されていても日本に関する情報とみなす
            if (a["lang"] == "ja" and a["perspective"] == "JP" and "JP" not in a["entities"]
                    and set(cats) & {"defense_policy", "security_policy", "intelligence"}):
                a["entities"].append("JP")
            a["relevant"] = 1 if cats else 0
            if a["source_id"] == "fmprc_presser":  # 会見全体の見出し。質疑応答単位の派生記事で分析する
                a["relevant"] = 0
            if len(a["title"].strip()) < 6:  # 「資料１」「入場無料」等、見出しとして意味をなさない断片
                a["relevant"] = 0
        rel = [a for a in rows if a["relevant"]]
        log(f"  分析対象 {len(rows)} 件 / 調査分野に該当 {len(rel)} 件")

        # 2) クラスタリング（関連情報の統合）
        groups = cluster_articles(rel)
        conn.execute("DELETE FROM clusters")
        conn.execute("UPDATE articles SET cluster_id=NULL")
        cluster_rows = []
        for cid, idxs in enumerate(groups, 1):
            members = [rel[i] for i in idxs]
            n_pub = len({m.get("publisher") or m["source_name"] for m in members})
            n_ind = min(len(independent_origins(members)), n_pub)  # 転載を除いた独立情報源数
            has_primary = any(m["tier"] in ("A", "B") for m in members)
            for m in members:
                m["cluster_id"] = cid
                m["_cinfo"] = {"n_publishers": n_ind, "has_primary": has_primary}
            cluster_rows.append((cid, members))

        # 3) 記事単位の評価
        for a in rows:
            ci = a.get("_cinfo", {"n_publishers": 1, "has_primary": a["tier"] in ("A", "B")})
            if a["relevant"]:
                lvl, det = score_importance(a, a["categories"], a["entities"], now, ci["n_publishers"])
            else:
                lvl, det = 1, {"total": 0, "note": "調査対象分野に該当せず"}
            det["evidence"] = a.get("evidence", {})
            cred, cdet = assess_credibility(a, ci)
            imp = japan_impact(a, a["categories"], a["entities"]) if a["relevant"] else {}
            a["importance"], a["credibility"], a["credibility_detail"] = lvl, cred, cdet
            conn.execute(
                """UPDATE articles SET analyzed_at=?, relevant=?, domains=?, categories=?, entities=?, importance=?,
                   importance_detail=?, credibility=?, credibility_detail=?, japan_impact=?, cluster_id=? WHERE id=?""",
                (_iso(now), a["relevant"], db.dumps(a["domains"]), db.dumps(a["categories"]),
                 db.dumps(a["entities"]), lvl, db.dumps(det), cred, db.dumps(cdet), db.dumps(imp),
                 a.get("cluster_id"), a["id"]))

        # 4) クラスタの保存（一致点・相違点）
        multi = 0
        for cid, members in cluster_rows:
            members.sort(key=lambda m: (-m["importance"], {"A": 0, "B": 1, "C": 2, "D": 3, "E": 4}[m["tier"]],
                                        0 if m["lang"] == "ja" else 1))
            cons = consensus(members)
            if cons["n_independent"] >= 2:
                multi += 1
            cats = Counter(c for m in members for c in m["categories"])
            ents = Counter(e for m in members for e in m["entities"])
            times = sorted(m.get("published_at") or m["fetched_at"] for m in members)
            imp = max(m["importance"] for m in members)
            conn.execute(
                """INSERT INTO clusters (id,label,categories,entities,article_ids,n_sources,n_perspectives,importance,
                   consensus,first_seen,last_seen,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (cid, members[0]["title"], db.dumps([c for c, _ in cats.most_common(4)]),
                 db.dumps([e for e, _ in ents.most_common(8)]), db.dumps([m["id"] for m in members]),
                 cons["n_independent"], len({m["perspective"] for m in members}), imp, db.dumps(cons),
                 times[0], times[-1], _iso(now)))
        log(f"  クラスタ {len(cluster_rows)} 件（独立した複数情報源が報じた事象 {multi} 件）")
        top = Counter(c for a in rel for c in a["categories"])
        log("  分野別: " + ", ".join(f"{category_label(c)}={n}" for c, n in top.most_common()))
    return {"analyzed": len(rows), "relevant": len(rel), "clusters": len(cluster_rows), "multi_source": multi}
