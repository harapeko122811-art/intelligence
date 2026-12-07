"""Build the browser app's data files into webapp/.

* webapp/pcbi_db.json  : game data + usage data trimmed to the snapshots the web app uses
  (latest OP.GG, latest CBD for the cross-check, previous season's last CBD for trends),
  as {"schema": [CREATE ...], "tables": {name: {"cols": [...], "rows": [[...]]}}}.
  The browser rebuilds the SQLite file from it (webapi.init_json); the artifact host serves
  only web file types, so the database travels as JSON.
* webapp/pcbi_src.json : the pure-Python engine modules as {"pcbi/x.py": source} (run with Pyodide).

Usage: python scripts/build_webapp.py
"""
import json
import shutil
import tempfile
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "webapp"
MODULES = ["__init__", "config", "data_manager", "gamedata", "models", "stat_calculator", "damage_calculator",
           "type_analyzer", "meta_analyzer", "battle_predictor", "team_evaluator", "team_builder",
           "selection_optimizer", "battle_state_manager", "action_analyzer", "regulation_manager",
           "pokemon_database", "battle_history", "result_analyzer", "webapi"]


def main():
    OUT.mkdir(exist_ok=True)
    src = ROOT / "data" / "pcbi.sqlite"
    if not src.exists():
        sys.exit("data/pcbi.sqlite がありません。先に scripts/build_database.py を実行してください。")
    tmp = Path(tempfile.mkdtemp())
    db = tmp / "pcbi.sqlite"
    shutil.copy(src, db)
    c = sqlite3.connect(db)
    snaps = c.execute("""SELECT s.id, d.key, s.season, s.collected_at FROM usage_snapshots s
                         JOIN data_sources d ON d.id=s.source_id WHERE s.battle_format='singles'
                         ORDER BY s.collected_at""").fetchall()
    keep = set()
    opgg = [s for s in snaps if s[1].startswith("opgg")]
    cbd = [s for s in snaps if s[1].startswith("cbd")]
    if opgg:
        keep.add(opgg[-1][0])
    if cbd:
        keep.add(cbd[-1][0])
        prev = [s for s in cbd if s[2] != cbd[-1][2]]
        if prev:
            keep.add(prev[-1][0])
    q = ",".join("?" * len(keep))
    c.execute(f"DELETE FROM usage_detail WHERE snapshot_id NOT IN ({q})", tuple(keep))
    c.commit()
    schema = [r[0] for r in c.execute(
        "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' "
        "ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END, name")]
    tables = {}
    for (name,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        cur = c.execute(f'SELECT * FROM "{name}"')
        tables[name] = {"cols": [d[0] for d in cur.description], "rows": [list(r) for r in cur]}
    c.close()
    shutil.rmtree(tmp)
    with open(OUT / "pcbi_db.json", "w", encoding="utf-8") as f:
        json.dump({"schema": schema, "tables": tables}, f, ensure_ascii=False, separators=(",", ":"))
    with open(OUT / "pcbi_src.json", "w", encoding="utf-8") as f:
        json.dump({f"pcbi/{m}.py": (ROOT / "pcbi" / f"{m}.py").read_text(encoding="utf-8") for m in MODULES}, f,
                  ensure_ascii=False)
    for old in ("pcbi.sqlite", "pcbi.zip"):
        (OUT / old).unlink(missing_ok=True)
    print("kept usage detail for snapshots", sorted(keep))
    for f in ("pcbi_db.json", "pcbi_src.json"):
        print(f, (OUT / f).stat().st_size)


if __name__ == "__main__":
    main()
