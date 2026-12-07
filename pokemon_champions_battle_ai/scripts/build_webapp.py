"""Build the browser app's data files into webapp/.

* webapp/pcbi_db.json  : game data + usage data trimmed to the snapshots the web app uses
  (latest OP.GG, latest CBD for the cross-check, previous season's last CBD for trends),
  as {"schema": [CREATE ...], "tables": {name: {"cols": [...], "rows": [[...]]}}}.
  The browser rebuilds the SQLite file from it (webapi.init_json); the artifact host serves
  only web file types, so the database travels as JSON.
* webapp/pcbi_src.json : the pure-Python engine modules as {"pcbi/x.py": source} (run with Pyodide).

* webapp/py/ : the Pyodide 0.27.7 runtime, served from the artifact itself (the artifact frame blocks
  fetch() to CDNs). pyodide.js / pyodide.asm.js / pyodide.asm.wasm / pyodide-lock.json are copied as
  they are; the two archives Pyodide downloads (python_stdlib.zip, the sqlite3 wheel) become
  python_stdlib.json and sqlite3.json ({path: text}) plus _sqlite3.wasm, and webapp/pyfiles.js
  rebuilds the zip in the browser. Give the unpacked release folder with --pyodide DIR
  (pyodide-core-0.27.7 from GitHub releases, plus the sqlite3 wheel from the full release);
  the wheel's sha256 is checked against pyodide-lock.json.

Usage: python scripts/build_webapp.py [--pyodide DIR]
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


PYODIDE_FILES = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json"]


def _texts(zpath: Path) -> dict:
    import zipfile
    out = {}
    with zipfile.ZipFile(zpath) as z:
        for i in z.infolist():
            if i.is_dir():
                out[i.filename] = ""
            elif not i.filename.endswith(".so"):
                out[i.filename] = z.read(i).decode("utf-8")  # all text; raises if not
    return out


def build_pyodide(src: Path):
    import hashlib
    import zipfile
    dst = OUT / "py"
    dst.mkdir(exist_ok=True)
    for f in PYODIDE_FILES:
        shutil.copy(src / f, dst / f)
    (dst / "python_stdlib.json").write_text(json.dumps(_texts(src / "python_stdlib.zip"), ensure_ascii=False), encoding="utf-8")
    lock = json.loads((src / "pyodide-lock.json").read_text(encoding="utf-8"))
    pkg = lock["packages"]["sqlite3"]
    whl = src / pkg["file_name"]
    if hashlib.sha256(whl.read_bytes()).hexdigest() != pkg["sha256"]:
        sys.exit(f"{whl.name}: sha256 does not match pyodide-lock.json")
    (dst / "sqlite3.json").write_text(json.dumps(_texts(whl), ensure_ascii=False), encoding="utf-8")
    with zipfile.ZipFile(whl) as z:
        so = z.read("_sqlite3.so")
    if so[:4] != b"\0asm":
        sys.exit("_sqlite3.so is not a WebAssembly module")
    (dst / "_sqlite3.wasm").write_bytes(so)
    for f in sorted(dst.iterdir()):
        print("py/" + f.name, f.stat().st_size)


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
    if "--pyodide" in sys.argv:
        build_pyodide(Path(sys.argv[sys.argv.index("--pyodide") + 1]))
