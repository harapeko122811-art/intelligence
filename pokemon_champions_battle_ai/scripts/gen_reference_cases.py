"""Generate random but realistic damage-calculation cases for reference testing.

    python scripts/gen_reference_cases.py [N] > tests/fixtures/reference_cases.json

Sets are drawn from the in-game usage data (moves/items/abilities/natures/SP spreads of the
top species) plus random field conditions, boosts, statuses, HP and critical hits.
The cases are then evaluated by scripts/gen_reference_vectors.js with @smogon/calc and the
outputs are compared with pcbi.damage_calculator in tests/test_damage_reference.py.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pcbi import gamedata  # noqa: E402
from pcbi.data_manager import connect  # noqa: E402
from pcbi.stat_calculator import calc_stats  # noqa: E402

WEATHERS = [None, None, None, "Sun", "Rain", "Sand", "Snow"]
TERRAINS = [None, None, None, "Electric", "Grassy", "Psychic", "Misty"]
STATUSES = [None] * 6 + ["brn", "par", "psn"]


def main(n: int = 400, seed: int = 20261207) -> list[dict]:
    rnd = random.Random(seed)
    gd = gamedata.load()
    conn = connect()
    snap = conn.execute("SELECT id FROM usage_snapshots WHERE source_id=(SELECT id FROM data_sources "
                        "WHERE key LIKE 'opgg%') ORDER BY collected_at DESC LIMIT 1").fetchone()[0]
    top = [r[0] for r in conn.execute("SELECT species_id FROM usage_pokemon WHERE snapshot_id=? ORDER BY rank LIMIT 120",
                                      (snap,))]

    def dist(sid, kind):
        return [(r[0], r[1] or 1) for r in conn.execute(
            "SELECT key,pct FROM usage_detail WHERE snapshot_id=? AND species_id=? AND kind=? ORDER BY ord",
            (snap, sid, kind))]

    def pick(rows):
        if not rows:
            return None
        keys, w = zip(*rows)
        return rnd.choices(keys, weights=[max(x, 0.1) for x in w])[0]

    def make(sid, need_damaging=False):
        sp_s = pick(dist(sid, "spread")) or "0-0-0-0-0-0"
        sp = dict(zip(("hp", "atk", "def", "spa", "spd", "spe"), map(int, sp_s.split("-"))))
        nature = pick(dist(sid, "nature")) or "serious"
        item = pick(dist(sid, "item"))
        ability = pick(dist(sid, "ability")) or gd.species[sid].ability_list()[0]
        species = gd.species[sid]
        if item and gd.items.get(item) and gd.items[item].mega_stone and species.name_en in gd.items[item].mega_stone \
                and rnd.random() < 0.7:
            mega = gd.resolve("species", gd.items[item].mega_stone[species.name_en])
            if mega and mega in gd.species:
                species = gd.species[mega]
                ability = gd.resolve("ability", species.abilities["0"])
        moves = [m for m, _ in dist(sid, "move") if m in gd.moves and gd.moves[m].category != "Status"]
        return species, sp, nature, item, ability, moves

    cases = []
    while len(cases) < n:
        a_id, d_id = rnd.choice(top), rnd.choice(top)
        a_sp, a_spread, a_nat, a_item, a_ab, a_moves = make(a_id)
        d_sp, d_spread, d_nat, d_item, d_ab, _ = make(d_id)
        if not a_moves:
            continue
        move = rnd.choice(a_moves)
        stats_d = calc_stats(d_sp.base_stats, d_spread, d_nat)
        stats_a = calc_stats(a_sp.base_stats, a_spread, a_nat)
        side = {k: rnd.random() < 0.12 for k in ("reflect", "light_screen", "aurora_veil")}
        side["stealth_rock"] = rnd.random() < 0.15
        case = {
            "attacker": {"species": a_sp.name_en, "species_id": a_sp.id, "nature": a_nat, "sp": a_spread,
                         "item": gd.items[a_item].name_en if a_item in gd.items else None, "item_id": a_item,
                         "ability": gd.abilities[a_ab].name_en if a_ab in gd.abilities else None, "ability_id": a_ab,
                         "boosts": {k: rnd.choice([0, 0, 0, 0, 1, 2, -1, 6, -2]) for k in ("atk", "spa")},
                         "status": rnd.choice(STATUSES),
                         "cur_hp": rnd.choice([stats_a["hp"], stats_a["hp"], max(1, stats_a["hp"] // 3)])},
            "defender": {"species": d_sp.name_en, "species_id": d_sp.id, "nature": d_nat, "sp": d_spread,
                         "item": gd.items[d_item].name_en if d_item in gd.items else None, "item_id": d_item,
                         "ability": gd.abilities[d_ab].name_en if d_ab in gd.abilities else None, "ability_id": d_ab,
                         "boosts": {k: rnd.choice([0, 0, 0, 0, 1, 2, -1]) for k in ("def", "spd")},
                         "status": rnd.choice(STATUSES),
                         "cur_hp": rnd.choice([stats_d["hp"], stats_d["hp"], max(1, stats_d["hp"] // 2)])},
            "move": gd.moves[move].name_en, "move_id": move,
            "crit": rnd.random() < 0.1,
            "field": {"weather": rnd.choice(WEATHERS), "terrain": rnd.choice(TERRAINS), "defender_side": side},
        }
        cases.append(case)
    return cases


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 400
    json.dump(main(n), sys.stdout, ensure_ascii=False, indent=0)
