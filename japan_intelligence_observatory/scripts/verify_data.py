"""実データ検証スクリプト: DB の整合性・保存内容・レポート出力を確認し、結果を表示する。

使い方: python scripts/verify_data.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jio import db  # noqa: E402
from jio.queries import fetch_status, totals  # noqa: E402

checks: list[tuple[str, bool, str]] = []


def check(name, cond, info=""):
    checks.append((name, bool(cond), info))


with db.session() as conn:
    t = totals(conn)
    check("記事が保存されている", t["articles"] > 0, f"{t['articles']} 件")
    check("収集実行が記録されている", t["runs"] >= 1, f"{t['runs']} 回")
    bad = conn.execute("SELECT COUNT(*) FROM articles WHERE url='' OR title='' OR fetched_at IS NULL").fetchone()[0]
    check("必須項目（URL・タイトル・取得日時）の欠落なし", bad == 0, f"欠落 {bad} 件")
    dup = conn.execute("SELECT COUNT(*) - COUNT(DISTINCT url) FROM articles").fetchone()[0]
    check("URL の重複なし", dup == 0, f"重複 {dup}")
    nopub = conn.execute("SELECT COUNT(*) FROM articles WHERE published_at IS NULL").fetchone()[0]
    check("公開日時の取得率", True, f"公開日時なし {nopub} 件 / {t['articles']} 件")
    rng = conn.execute("SELECT MIN(importance), MAX(importance), MIN(credibility), MAX(credibility) FROM articles WHERE relevant=1").fetchone()
    check("重要度が1〜5の範囲", rng[0] >= 1 and rng[1] <= 5, f"{rng[0]}〜{rng[1]}")
    check("確からしさが1〜6の範囲", rng[2] >= 1 and rng[3] <= 6, f"{rng[2]}〜{rng[3]}")
    ana = conn.execute("SELECT COUNT(*) FROM articles WHERE analyzed_at IS NULL AND COALESCE(published_at,fetched_at) >= datetime('now','-30 days')").fetchone()[0]
    check("直近30日の記事はすべて分析済み", ana == 0, f"未分析 {ana} 件")
    orphan = conn.execute("SELECT COUNT(*) FROM articles WHERE cluster_id IS NOT NULL AND cluster_id NOT IN (SELECT id FROM clusters)").fetchone()[0]
    check("クラスタ参照の整合性", orphan == 0, f"不整合 {orphan}")
    imp_ok = 0
    n = 0
    for r in conn.execute("SELECT japan_impact FROM articles WHERE relevant=1"):
        n += 1
        j = json.loads(r[0] or "{}")
        imp_ok += bool(j.get("basis"))
    check("該当記事すべてに日本への影響（推論根拠つき）", imp_ok == n, f"{imp_ok}/{n}")
    run, logs = fetch_status(conn)
    ok = sum(1 for lg in logs if lg["ok"])
    check("最終収集で過半の情報源から取得成功", ok > len(logs) / 2, f"{ok}/{len(logs)}")
    tiers = dict(conn.execute("SELECT tier, COUNT(*) FROM articles GROUP BY tier").fetchall())
    check("政府公式（ランクA）の情報を取得", tiers.get("A", 0) > 0, f"A={tiers.get('A', 0)}")
    rep = sorted((Path(db.ROOT) / "reports").glob("daily_report_*.md"))
    check("日次レポートが存在", bool(rep), rep[-1].name if rep else "")
    if rep:
        txt = rep[-1].read_text(encoding="utf-8")
        for h in ["エグゼクティブサマリー", "重要ニューストップ10", "国際情勢の分析", "経済安全保障の分析", "日本への影響",
                  "今後の注目点", "情報源一覧", "分析上の不確実性"]:
            check(f"レポートに「{h}」", h in txt)
        check("レポートに原文リンク", txt.count("](http") >= 10, f"{txt.count('](http')} 件")

w = max(len(c[0]) for c in checks)
fails = 0
for name, ok, info in checks:
    fails += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name.ljust(w)}  {info}")
print(f"\n{len(checks) - fails}/{len(checks)} checks passed")
sys.exit(1 if fails else 0)
