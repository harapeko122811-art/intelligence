"""Metagame analysis on top of the usage snapshots (meta_analyzer).

Important properties of the available data (see DATA_SOURCES.md):

* In-game ranked statistics provide **rank order only** for Pokémon (no absolute
  usage %, no number of battles, no win rate). Wherever an aggregate needs weights,
  a rank-based weight ``w = 1 / rank**alpha`` is used and labelled as an estimate.
* Per-species distributions (moves, items, abilities, natures, SP spreads) are
  shares *within* that species (top 10 entries only).
* ``ko_target`` / ``ko_by`` are the in-game "defeated" / "defeated by" lists, i.e.
  KO relationships – not win rates.
"""
from __future__ import annotations


import sqlite3
from dataclasses import dataclass
from typing import Optional

from .gamedata import GameData

RANK_ALPHA = 1.0  # exponent for the rank-based weight (documented assumption)


@dataclass
class Snapshot:
    id: int
    source: str
    source_key: str
    season: Optional[str]
    regulation: Optional[str]
    battle_format: str
    collected_at: str
    stat_kind: str
    data_kind: str
    reliability: float


def snapshots(conn: sqlite3.Connection, battle_format: str = "singles") -> list[Snapshot]:
    rows = conn.execute(
        """SELECT s.id, d.name, d.key, s.season, s.regulation, s.battle_format, s.collected_at, s.stat_kind,
                  s.data_kind, d.reliability
           FROM usage_snapshots s JOIN data_sources d ON d.id = s.source_id
           WHERE s.battle_format=? ORDER BY s.collected_at""", (battle_format,)).fetchall()
    return [Snapshot(*r) for r in rows]


def latest_snapshot(conn: sqlite3.Connection, battle_format: str = "singles", regulation: Optional[str] = None,
                    prefer: str = "opgg") -> Optional[Snapshot]:
    snaps = [s for s in snapshots(conn, battle_format) if regulation is None or s.regulation == regulation]
    if not snaps:
        return None
    pref = [s for s in snaps if s.source_key.startswith(prefer)]
    return (pref or snaps)[-1]


def rank_weight(rank: Optional[int], alpha: float = RANK_ALPHA) -> float:
    return 0.0 if not rank else 1.0 / (rank ** alpha)


def ranking(conn: sqlite3.Connection, snap_id: int, limit: Optional[int] = None) -> list[dict]:
    q = "SELECT species_id, rank, usage_pct, rank_change FROM usage_pokemon WHERE snapshot_id=? ORDER BY rank"
    rows = conn.execute(q + (f" LIMIT {int(limit)}" if limit else ""), (snap_id,)).fetchall()
    return [dict(r) for r in rows]


def distribution(conn: sqlite3.Connection, snap_id: int, species_id: str, kind: str) -> list[dict]:
    rows = conn.execute("SELECT key, pct, ord FROM usage_detail WHERE snapshot_id=? AND species_id=? AND kind=? "
                        "ORDER BY ord", (snap_id, species_id, kind)).fetchall()
    return [dict(r) for r in rows]


def species_profile(conn: sqlite3.Connection, snap_id: int, species_id: str) -> dict:
    out = {}
    for k in ("move", "item", "ability", "nature", "spread", "teammate", "ko_target", "ko_by"):
        out[k] = distribution(conn, snap_id, species_id, k)
    r = conn.execute("SELECT rank, rank_change FROM usage_pokemon WHERE snapshot_id=? AND species_id=?",
                     (snap_id, species_id)).fetchone()
    out["rank"] = r["rank"] if r else None
    out["rank_change"] = r["rank_change"] if r else None
    return out


# ------------------------------------------------------------------------------ trends
def rank_changes(conn: sqlite3.Connection, old_id: int, new_id: int, top: int = 100,
                 threshold: int = 10) -> dict:
    """Rising / falling / new / dropped species between two snapshots."""
    old = {r["species_id"]: r["rank"] for r in ranking(conn, old_id)}
    new = {r["species_id"]: r["rank"] for r in ranking(conn, new_id)}
    rows = []
    for sid, rk in new.items():
        if rk > top and old.get(sid, 10 ** 6) > top:
            continue
        prev = old.get(sid)
        rows.append({"species_id": sid, "rank": rk, "prev_rank": prev,
                     "delta": None if prev is None else prev - rk})
    rising = sorted([r for r in rows if r["delta"] is not None and r["delta"] >= threshold], key=lambda r: -r["delta"])
    falling = sorted([r for r in rows if r["delta"] is not None and r["delta"] <= -threshold], key=lambda r: r["delta"])
    new_entries = [r for r in rows if r["prev_rank"] is None and r["rank"] <= top]
    dropped = [{"species_id": s, "prev_rank": rk} for s, rk in old.items() if rk <= top and s not in new]
    return {"rising": rising, "falling": falling, "new": new_entries, "dropped": dropped, "all": rows}


def distribution_changes(conn: sqlite3.Connection, old_id: int, new_id: int, species_id: str, kind: str,
                         min_delta: float = 5.0) -> list[dict]:
    """Changes of adoption rate (percentage points) for one species' moves/items/natures/... .

    Entries outside a source's top-10 list are unknown (None), not 0."""
    old = {r["key"]: r["pct"] for r in distribution(conn, old_id, species_id, kind)}
    new = {r["key"]: r["pct"] for r in distribution(conn, new_id, species_id, kind)}
    out = []
    for k in set(old) | set(new):
        o, n = old.get(k), new.get(k)
        if o is not None and n is not None:
            d = n - o
        else:
            d = None
        if d is None or abs(d) >= min_delta:
            out.append({"key": k, "old": o, "new": n, "delta": d})
    return sorted(out, key=lambda r: -(abs(r["delta"]) if r["delta"] is not None else 999))


def meta_shifts(conn: sqlite3.Connection, old_id: int, new_id: int, top: int = 30, min_delta: float = 10.0) -> list[dict]:
    """Largest move/item/nature/ability adoption changes among the top species."""
    out = []
    for r in ranking(conn, new_id, top):
        for kind in ("move", "item", "ability", "nature"):
            for ch in distribution_changes(conn, old_id, new_id, r["species_id"], kind, min_delta):
                if ch["delta"] is not None:
                    out.append({"species_id": r["species_id"], "rank": r["rank"], "kind": kind, **ch})
    return sorted(out, key=lambda x: -abs(x["delta"]))


# ------------------------------------------------------------------------------ structure
def type_structure(conn: sqlite3.Connection, gd: GameData, snap_id: int, top: int = 60) -> dict:
    """Estimated attacking-type and defensive-type shares of the metagame.

    attacking: Σ_species w(rank) * Σ_damaging moves pct(move)/100 grouped by move type
    defensive: Σ_species w(rank) for each of the species' types
    physical/special: same weights, by move category
    """
    atk: dict[str, float] = {}
    dfn: dict[str, float] = {}
    phys = spec = status = 0.0
    total_w = 0.0
    for r in ranking(conn, snap_id, top):
        sid = r["species_id"]
        if sid not in gd.species:
            continue
        w = rank_weight(r["rank"])
        total_w += w
        for t in gd.species[sid].types:
            dfn[t] = dfn.get(t, 0) + w
        for m in distribution(conn, snap_id, sid, "move"):
            mv = gd.moves.get(m["key"])
            if not mv or m["pct"] is None:
                continue
            share = w * m["pct"] / 100
            if mv.category == "Status":
                status += share
                continue
            atk[mv.type] = atk.get(mv.type, 0) + share
            if mv.category == "Physical":
                phys += share
            else:
                spec += share
    norm = lambda d: {k: round(v / sum(d.values()), 4) for k, v in sorted(d.items(), key=lambda kv: -kv[1])} if d else {}
    return {"attacking": norm(atk), "defensive": norm(dfn),
            "physical_ratio": round(phys / (phys + spec), 3) if phys + spec else None,
            "status_move_share": round(status / (phys + spec + status), 3) if phys + spec + status else None,
            "weighting": f"rank-based estimate w=1/rank^{RANK_ALPHA} (no absolute usage % available)",
            "top": top}


def speed_benchmarks(conn: sqlite3.Connection, gd: GameData, snap_id: int, top: int = 40) -> list[dict]:
    """Speed of top species with their most common nature/SP spreads (+ Choice Scarf share)."""
    from .stat_calculator import calc_stat
    out = []
    for r in ranking(conn, snap_id, top):
        sid = r["species_id"]
        sp = gd.species.get(sid)
        if not sp:
            continue
        spreads = distribution(conn, snap_id, sid, "spread")
        natures = distribution(conn, snap_id, sid, "nature")
        items = {i["key"]: i["pct"] for i in distribution(conn, snap_id, sid, "item")}
        nat = natures[0]["key"] if natures else None
        spe_sp = int(spreads[0]["key"].split("-")[5]) if spreads else 0
        speeds = sorted({calc_stat("spe", sp.base_stats["spe"], int(s["key"].split("-")[5]), n["key"])
                         for s in spreads[:5] for n in natures[:3]})
        out.append({"species_id": sid, "rank": r["rank"], "base_spe": sp.base_stats["spe"],
                    "typical_speed": calc_stat("spe", sp.base_stats["spe"], spe_sp, nat),
                    "speed_range": (speeds[0], speeds[-1]) if speeds else None,
                    "scarf_pct": items.get("choicescarf"), "top_nature": nat})
    return sorted(out, key=lambda x: -x["typical_speed"])


def teammate_pairs(conn: sqlite3.Connection, snap_id: int, top: int = 60, k: int = 10) -> list[dict]:
    """Symmetric association between species from the ordered teammate lists.

    score(a,b) = (1/ord_ab + 1/ord_ba) / 2 using list positions (no co-occurrence counts are published).
    """
    tm: dict[tuple, float] = {}
    rk = {r["species_id"]: r["rank"] for r in ranking(conn, snap_id, top)}
    for a in rk:
        for t in distribution(conn, snap_id, a, "teammate")[:k]:
            tm[(a, t["key"])] = 1.0 / t["ord"]
    out = {}
    for (a, b), s in tm.items():
        key = tuple(sorted((a, b)))
        out.setdefault(key, [0.0, 0.0])
        out[key][0 if key[0] == a else 1] = s
    rows = [{"a": a, "b": b, "score": round((x + y) / 2, 3), "mutual": x > 0 and y > 0}
            for (a, b), (x, y) in out.items()]
    return sorted(rows, key=lambda r: -r["score"])


def threat_matrix(conn: sqlite3.Connection, snap_id: int, top: int = 30) -> list[dict]:
    """For each top species: who it KOs most / who KOs it most (in-game defeated lists)."""
    out = []
    for r in ranking(conn, snap_id, top):
        sid = r["species_id"]
        out.append({"species_id": sid, "rank": r["rank"],
                    "kos": [x["key"] for x in distribution(conn, snap_id, sid, "ko_target")[:5]],
                    "ko_by": [x["key"] for x in distribution(conn, snap_id, sid, "ko_by")[:5]],
                    "ko_by_moves": []})
    return out


def counter_candidates(conn: sqlite3.Connection, gd: GameData, snap_id: int, target: str, top: int = 80) -> list[dict]:
    """Species that most often KO ``target`` (in-game data) combined with type advantage of their STAB."""
    ko_by = {x["key"]: x["ord"] for x in distribution(conn, snap_id, target, "ko_by")}
    t_types = gd.species[target].types
    rows = []
    for r in ranking(conn, snap_id, top):
        sid = r["species_id"]
        if sid not in gd.species or sid == target:
            continue
        stab = max(gd.effectiveness(t, t_types) for t in gd.species[sid].types)
        score = (2.0 / ko_by[sid] if sid in ko_by else 0) + (0.5 if stab >= 2 else 0) + rank_weight(r["rank"]) * 2
        if sid in ko_by or stab >= 2:
            rows.append({"species_id": sid, "rank": r["rank"], "ko_by_order": ko_by.get(sid),
                         "stab_effectiveness": stab, "score": round(score, 3)})
    return sorted(rows, key=lambda x: -x["score"])[:15]


# ------------------------------------------------------------------------------ data quality
def spearman(a: list, b: list) -> Optional[float]:
    n = len(a)
    if n < 3:
        return None
    ra = {x: i for i, x in enumerate(a)}
    rb = {x: i for i, x in enumerate(b)}
    common = [x for x in a if x in rb]
    n = len(common)
    if n < 3:
        return None
    ca = sorted(common, key=lambda x: ra[x])
    cb = sorted(common, key=lambda x: rb[x])
    ia = {x: i for i, x in enumerate(ca)}
    ib = {x: i for i, x in enumerate(cb)}
    d2 = sum((ia[x] - ib[x]) ** 2 for x in common)
    return 1 - 6 * d2 / (n * (n * n - 1))


def cross_check_sources(conn: sqlite3.Connection, battle_format: str = "singles", top: int = 50) -> list[dict]:
    """Compare the two independent collectors of in-game statistics on the closest dates.

    Reports rank correlation and mean absolute difference of move adoption rates."""
    snaps = snapshots(conn, battle_format)
    op = [s for s in snaps if s.source_key.startswith("opgg")]
    cbd = [s for s in snaps if s.source_key.startswith("cbd")]
    out = []
    for o in op:
        if not cbd:
            break
        c = min(cbd, key=lambda s: abs(_days(s.collected_at) - _days(o.collected_at)))
        ra = [r["species_id"] for r in ranking(conn, o.id, top)]
        rb = [r["species_id"] for r in ranking(conn, c.id, top)]
        diffs = []
        for sid in ra[:20]:
            ma = {x["key"]: x["pct"] for x in distribution(conn, o.id, sid, "move")}
            mb = {x["key"]: x["pct"] for x in distribution(conn, c.id, sid, "move")}
            for k in set(ma) & set(mb):
                if ma[k] is not None and mb[k] is not None:
                    diffs.append(abs(ma[k] - mb[k]))
        out.append({"opgg_snapshot": o.id, "opgg_date": o.collected_at, "cbd_snapshot": c.id, "cbd_date": c.collected_at,
                    "rank_spearman_top": round(spearman(ra, rb) or 0, 3), "top_overlap": len(set(ra) & set(rb)),
                    "move_pct_mean_abs_diff": round(sum(diffs) / len(diffs), 2) if diffs else None, "n_pairs": len(diffs)})
    return out


def _days(s: str) -> float:
    from datetime import datetime
    s = s.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s if "T" in s else s + "T00:00:00+00:00")
    except ValueError:
        return 0.0
    return dt.timestamp() / 86400


# ------------------------------------------------------------------------------ estimated sets
@dataclass
class SetCandidate:
    species_id: str
    item: Optional[str]
    ability: Optional[str]
    nature: Optional[str]
    sp: dict
    moves: list
    probability: float           # under the independence assumption
    note: str = ""


def likely_sets(conn: sqlite3.Connection, gd: GameData, snap_id: Optional[int], species_id: str,
                n: int = 3, known: Optional[dict] = None) -> list[SetCandidate]:
    """Most likely sets for an opponent's Pokémon given usage data and revealed information.

    Assumes independence between item / ability / nature / spread (joint distributions are not
    published). Moves: the four most adopted moves, with revealed moves forced in.
    ``known`` may contain item / ability / nature / moves already revealed in battle.
    Falls back to a data-free default when no usage data exists (flagged in ``note``)."""
    known = known or {}
    sp_ = gd.species[species_id]
    base_id = sp_.base_species if sp_.is_mega else species_id
    items = distribution(conn, snap_id, base_id, "item") if snap_id else []
    abilities = distribution(conn, snap_id, base_id, "ability") if snap_id else []
    natures = distribution(conn, snap_id, base_id, "nature") if snap_id else []
    spreads = distribution(conn, snap_id, base_id, "spread") if snap_id else []
    moves = distribution(conn, snap_id, base_id, "move") if snap_id else []

    def opts(rows, k, forced):
        if forced:
            return [(forced, 1.0)]
        rows = [(r["key"], (r["pct"] or 0) / 100) for r in rows[:k] if r["key"]]
        return rows or [(None, 1.0)]

    def norm(o):
        s = sum(p for _, p in o) or 1
        return [(k, p / s) for k, p in o]

    io = norm(opts(items, 3, known.get("item")))
    ao = norm(opts(abilities, 2, known.get("ability")))
    no = norm(opts(natures, 2, known.get("nature")))
    so = norm(opts(spreads, 2, None))
    revealed = list(dict.fromkeys(known.get("moves") or []))
    mv = revealed + [r["key"] for r in moves if r["key"] not in revealed]
    mv = mv[:4]
    note = "使用率データから推定（項目間は独立と仮定）"
    if not moves:
        # no usage data: pick STAB / strongest damaging moves from learnset (flagged)
        ls = [gd.moves[m] for m in gd.learnset(base_id) if m in gd.moves and gd.moves[m].is_legal]
        dmg = sorted([m for m in ls if m.category != "Status"],
                     key=lambda m: -(m.power * (1.5 if m.type in sp_.types else 1) * ((m.accuracy or 100) / 100)))
        seen_types = set()
        picks = []
        for m in dmg:
            if m.type not in seen_types:
                picks.append(m.id)
                seen_types.add(m.type)
            if len(picks) >= 4:
                break
        mv = (revealed + [p for p in picks if p not in revealed])[:4]
        note = "使用率データなし：覚える技から機械的に推定（信頼度低）"
    if abilities == [] and not known.get("ability"):
        ao = [(gd.resolve("ability", sp_.abilities.get("0")), 1.0)]
    # physical / special orientation from the chosen moves -> penalise incoherent nature / SP
    phys = sum(1 for m in mv if m in gd.moves and gd.moves[m].category == "Physical")
    spec = sum(1 for m in mv if m in gd.moves and gd.moves[m].category == "Special")
    unused = "spa" if phys > 0 and spec == 0 else "atk" if spec > 0 and phys == 0 else None
    so = norm(opts(spreads, 4, None))
    no = norm(opts(natures, 3, known.get("nature")))
    from .stat_calculator import NATURES

    def coherence(nt, spd):
        c = 1.0
        if unused and spd.get(unused, 0) >= 16:
            c *= 0.05
        if unused and nt and NATURES.get(nt, (None, None))[0] == unused:
            c *= 0.05
        return c

    out = []
    for i, pi in io:
        for a, pa in ao:
            for nt, pn in no:
                for s, ps in so:
                    spd = dict(zip(("hp", "atk", "def", "spa", "spd", "spe"), map(int, s.split("-")))) if s else {}
                    if not s:
                        spd = _default_spread(sp_, nt)
                    out.append(SetCandidate(species_id, i, a, nt, spd, mv, pi * pa * pn * ps * coherence(nt, spd), note))
    tot = sum(c.probability for c in out) or 1
    for c in out:
        c.probability /= tot
    out.sort(key=lambda c: -c.probability)
    return out[:n]


def _default_spread(sp, nature) -> dict:
    """Data-free fallback: max HP + the higher attacking stat (flagged as low confidence by callers)."""
    atk_stat = "atk" if sp.base_stats["atk"] >= sp.base_stats["spa"] else "spa"
    return {"hp": 32, atk_stat: 32, "spe": 2}


def season_series(conn: sqlite3.Connection, species_id: str, battle_format: str = "singles") -> list[dict]:
    """Rank history of a species across all stored snapshots (per source)."""
    rows = conn.execute(
        """SELECT s.collected_at, s.season, d.key, u.rank FROM usage_pokemon u
           JOIN usage_snapshots s ON s.id = u.snapshot_id JOIN data_sources d ON d.id = s.source_id
           WHERE u.species_id=? AND s.battle_format=? ORDER BY s.collected_at""",
        (species_id, battle_format)).fetchall()
    return [{"date": r[0][:10], "season": r[1], "source": r[2].split(":")[0], "rank": r[3]} for r in rows]


def log_weight_note() -> str:
    return (f"順位ベースの推定重み w = 1/順位^{RANK_ALPHA}。ゲーム内統計は使用率%を公開していないため、"
            "絶対的な使用率ではありません。")



