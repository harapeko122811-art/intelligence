"""ダッシュボード・レポート共通のデータ取得。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import db

TIER_ORDER = {"A": 0, "B": 1, "C": 2, "D": 3, "E": 4}


def load_articles(conn, days: float | None = None, relevant_only: bool = False) -> list[dict]:
    q = "SELECT * FROM articles WHERE 1=1"
    args: list = []
    if days:
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        q += " AND COALESCE(published_at, fetched_at) >= ?"
        args.append(since)
    if relevant_only:
        q += " AND relevant=1"
    q += " ORDER BY COALESCE(published_at, fetched_at) DESC"
    return [db.row_to_dict(r) for r in conn.execute(q, args)]


def load_clusters(conn) -> dict[int, dict]:
    return {r["id"]: db.row_to_dict(r) for r in conn.execute("SELECT * FROM clusters")}


def cluster_score(c: dict, members: list[dict]) -> float:
    best_tier = min(TIER_ORDER.get(m["tier"], 4) for m in members)
    return c["importance"] * 8 + min(c["n_sources"], 8) * 3 + (4 - best_tier) + min(len(members), 12) * 0.8


def ranked_events(articles: list[dict], clusters: dict[int, dict], limit: int = 10) -> list[dict]:
    """クラスタ（事象）単位の重要度ランキング。"""
    by_c: dict[int, list[dict]] = {}
    for a in articles:
        if a.get("relevant") and a.get("cluster_id"):
            by_c.setdefault(a["cluster_id"], []).append(a)
    evs = []
    for cid, members in by_c.items():
        c = clusters.get(cid)
        if not c:
            continue
        members.sort(key=lambda m: (-m["importance"], TIER_ORDER.get(m["tier"], 4), 0 if m["lang"] == "ja" else 1))
        best = min(m["credibility"] for m in members)
        hedged = sum(1 for m in members if (m.get("credibility_detail") or {}).get("hedges"))
        note = ""
        if members and hedged / len(members) >= 0.4 and best < 4:
            # 多数が推測・伝聞表現で報じている場合、「報じられたこと」は確かでも内容は未確認として扱う
            note = (f"{len(members)}件中{hedged}件が推測・伝聞表現（〜か、関係者によると等）。"
                    "報道・発表があったこと自体は確実だが、内容は未確認")
            best = 4
        evs.append({"cluster": c, "members": members, "score": cluster_score(c, members),
                    "lead": members[0], "best_cred": best, "cred_note": note})
    evs.sort(key=lambda e: -e["score"])
    return evs[:limit]


def fetch_status(conn) -> tuple[dict | None, list[dict]]:
    run = conn.execute("SELECT * FROM fetch_runs WHERE status='done' ORDER BY id DESC LIMIT 1").fetchone()
    if not run:
        return None, []
    logs = [dict(r) for r in conn.execute("SELECT * FROM fetch_log WHERE run_id=? ORDER BY source_id", (run["id"],))]
    return dict(run), logs


def totals(conn) -> dict:
    r = conn.execute("""SELECT COUNT(*) n, SUM(relevant) rel, MIN(fetched_at) first, MAX(fetched_at) last,
                        COUNT(DISTINCT publisher) pubs FROM articles""").fetchone()
    runs = conn.execute("SELECT COUNT(*) FROM fetch_runs WHERE status='done'").fetchone()[0]
    return {"articles": r["n"], "relevant": r["rel"] or 0, "first_fetch": r["first"], "last_fetch": r["last"],
            "publishers": r["pubs"], "runs": runs}


def to_jst(iso_str: str | None, fmt: str = "%Y-%m-%d %H:%M") -> str:
    if not iso_str:
        return "不明"
    try:
        return datetime.fromisoformat(iso_str).astimezone(timezone(timedelta(hours=9))).strftime(fmt)
    except ValueError:
        return iso_str
