"""(Re)build data/pcbi.sqlite from data/raw/.

    python scripts/build_database.py

Steps: schema -> Showdown champions data -> usage snapshots (OP.GG feed + daily snapshots).
Prints a summary including any names that could not be mapped.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pcbi import config, importers  # noqa: E402
from pcbi.data_manager import connect, init_schema  # noqa: E402


def build(db_path: Path | None = None, verbose: bool = True) -> Path:
    db_path = Path(db_path or config.DB_PATH)
    if db_path.exists():
        db_path.unlink()
    conn = connect(db_path)
    init_schema(conn)
    r = importers.import_showdown(conn)
    if verbose:
        print("showdown:", r)
    for p in sorted(config.USAGE_DIR.glob("opgg_rankings_*.json*")):
        r = importers.import_opgg_rankings(conn, p)
        if verbose:
            print(p.name, r)
    for p in sorted(config.USAGE_DIR.glob("cbd_*.json*")):
        r = importers.import_cbd_snapshot(conn, p)
        if verbose:
            print(p.name, r)
    for p in sorted(config.USAGE_DIR.glob("smogon_*.json*")):
        # file name convention: smogon_<regulation>_<season>_<yyyy-mm-dd>.json
        _, reg, season, date = p.name.split(".")[0].split("_", 3)
        r = importers.import_smogon_chaos(conn, p, regulation=reg, season=season, collected_at=date)
        if verbose:
            print(p.name, r)
    un = conn.execute("SELECT kind, raw, context FROM unmapped_names ORDER BY kind, raw").fetchall()
    if verbose and un:
        print(f"UNMAPPED ({len(un)}):")
        for u in un:
            print("  ", tuple(u))
    conn.execute("VACUUM")
    conn.close()
    return db_path


if __name__ == "__main__":
    build()
