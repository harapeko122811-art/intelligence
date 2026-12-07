"""Download the latest in-game ranked usage statistics into data/raw/usage/.

Sources (see DATA_SOURCES.md):
  1. Tinyyysky/pokemon-champions-data  (OP.GG feed of in-game ranked data)  – current season
  2. Gheist23/pokemonbattledata        (championsbattledata.com daily snapshots) – history

Files are stored gzip-compressed. Only a bounded number of snapshots is cached
(current season: every day; past seasons: last day only), in line with the
"reasonable caching, no mirror" terms of championsbattledata.com.

Usage:  python scripts/fetch_usage.py [--format singles|doubles] [--max-days N]
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "usage"
TINY = "https://raw.githubusercontent.com/Tinyyysky/pokemon-champions-data/main/data/"
CBD = "https://raw.githubusercontent.com/Gheist23/pokemonbattledata/main/data/meta/"
DROP_KEYS = {"art_url", "pixel_art_url", "icon_url"}


def _strip(o):
    if isinstance(o, dict):
        return {k: _strip(v) for k, v in o.items() if k not in DROP_KEYS}
    if isinstance(o, list):
        return [_strip(x) for x in o]
    return o


def _get_json(url: str):
    r = requests.get(url, timeout=60)
    r.raise_for_status()
    return r.json()


def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(_strip(data), f, ensure_ascii=False, separators=(",", ":"))
    print("saved", path.relative_to(ROOT), path.stat().st_size, "bytes")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", default="singles", choices=["singles", "doubles"])
    ap.add_argument("--max-days", type=int, default=7, help="days of the current season to keep")
    a = ap.parse_args(argv)
    one = "single" if a.format == "singles" else "double"
    cap = "Singles" if a.format == "singles" else "Doubles"

    meta = _get_json(TINY + "meta.json")
    season = meta["current_season"]
    _save(OUT / f"opgg_rankings_{one}_{season}.json.gz", _get_json(TINY + f"rankings_{one}_{season}.json"))

    idx = _get_json(CBD + "index.json")
    for i, s in enumerate(idx["seasons"]):
        dates = s["dates"][: a.max_days] if i == 0 else s["dates"][:1]
        for d in dates:
            if cap not in s.get("formats", [cap]):
                continue
            try:
                data = _get_json(CBD + f"{s['season']}/{d}/{cap}.json")
            except requests.HTTPError as e:  # missing file for that day
                print("skip", s["season"], d, e, file=sys.stderr)
                continue
            _save(OUT / f"cbd_{s['season']}_{d}_{cap}.json.gz", data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
