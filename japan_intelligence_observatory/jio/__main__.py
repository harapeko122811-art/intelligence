"""CLI: python -m jio [collect|analyze|report|all] [--db PATH]"""
from __future__ import annotations

import argparse
import sys

from .collect import enrich_fmprc, run_collection
from .pipeline import run_analysis
from .report import generate_report


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jio", description="Japan Intelligence Observatory")
    p.add_argument("command", choices=["collect", "analyze", "report", "all"])
    p.add_argument("--db", default=None, help="SQLite DB パス（既定: data/jio.db）")
    p.add_argument("--hours", type=int, default=48, help="レポート対象期間（時間）")
    p.add_argument("--max-age-days", type=int, default=14, help="収集時に除外する古い記事の日数")
    p.add_argument("--sources", default=None, help="カンマ区切りの情報源ID（既定: 全情報源）")
    a = p.parse_args(argv)
    if a.command in ("collect", "all"):
        print("[1/3] 収集")
        r = run_collection(a.db, a.sources.split(",") if a.sources else None, a.max_age_days)
        print(f"  新規 {r['total_new']} 件 / 取得 {r['total_seen']} 件")
        n = enrich_fmprc(a.db)
        print(f"  中国外交部 定例会見の質疑応答 新規 {n} 件")
    if a.command in ("analyze", "all"):
        print("[2/3] 分析")
        run_analysis(a.db)
    if a.command in ("report", "all"):
        print("[3/3] レポート生成")
        path = generate_report(a.db, hours=a.hours)
        print(f"  出力: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
