"""Pokémon / move / ability / item lookup (pokemon_database, move_database, ability_database,
item_database). Thin, read-only query layer over :mod:`gamedata` + usage data, returning plain
rows (dicts) so the UI can show them as tables. Every row carries the data source."""
from __future__ import annotations

import sqlite3
from typing import Optional

from . import meta_analyzer as ma
from . import type_analyzer as ta
from .gamedata import GameData
from .regulation_manager import Regulation, is_item_legal, is_species_legal
from .stat_calculator import calc_stats, speed_tiers

SOURCE_NOTE = "Pokémon Showdown champions mod（コミュニティ整備・ゲーム内検証は未実施分あり）"


CHANGE_LABEL = {"isNonstandard": "チャンピオンズで追加/解禁", "basePower": "威力", "accuracy": "命中", "pp": "PP",
                "desc": "説明", "shortDesc": "説明", "secondary": "追加効果", "type": "タイプ", "priority": "優先度",
                "category": "分類", "flags": "フラグ", "num": "", "name": ""}


def changes(fields) -> str:
    out = [CHANGE_LABEL.get(f, f) for f in (fields or ())]
    return "・".join(dict.fromkeys(x for x in out if x))


def _match(q: Optional[str], *names) -> bool:
    if not q:
        return True
    q = q.lower().strip()
    return any(n and q in n.lower() for n in names)


# ------------------------------------------------------------------------------ species
def search_species(gd: GameData, query: str = "", *, reg: Optional[Regulation] = None, types: Optional[list] = None,
                   ability: Optional[str] = None, move: Optional[str] = None, min_speed: Optional[int] = None,
                   include_megas: bool = True, legal_only: bool = True) -> list[dict]:
    rows = []
    for sp in gd.species.values():
        if sp.battle_only and not sp.is_mega:
            continue
        if sp.is_mega and not include_megas:
            continue
        if legal_only and reg is not None and not is_species_legal(reg, gd, sp.id):
            continue
        if not _match(query, sp.name_en, sp.name_ja, sp.id):
            continue
        if types and not set(types) <= set(sp.types):
            continue
        if ability and ability not in sp.ability_list():
            continue
        if move and move not in gd.learnset(sp.base_species if sp.is_mega else sp.id):
            continue
        if min_speed and sp.base_stats["spe"] < min_speed:
            continue
        rows.append(species_row(gd, sp.id))
    return sorted(rows, key=lambda r: (r["num"], r["id"]))


def species_row(gd: GameData, sid: str) -> dict:
    sp = gd.species[sid]
    b = sp.base_stats
    return {"id": sp.id, "num": sp.num, "名前": sp.name, "英名": sp.name_en,
            "タイプ": "/".join(ta.ja(t) for t in sp.types),
            "H": b["hp"], "A": b["atk"], "B": b["def"], "C": b["spa"], "D": b["spd"], "S": b["spe"], "合計": sp.bst,
            "特性": " / ".join(gd.abilities[a].name if a in gd.abilities else a for a in sp.ability_list()),
            "メガ": "○" if sp.is_mega else ("可" if sp.mega_formes else "")}


def species_detail(gd: GameData, conn: Optional[sqlite3.Connection], sid: str, snap_id: Optional[int] = None) -> dict:
    sp = gd.species[sid]
    lid = sp.base_species if sp.is_mega else sid
    moves = sorted((gd.moves[m] for m in gd.learnset(lid) if m in gd.moves),
                   key=lambda m: (m.category == "Status", -m.power, m.name))
    prof = ta.defensive_profile(gd, sp.types, None)
    out = {
        "row": species_row(gd, sid),
        "weightkg": sp.weightkg,
        "stats_range": {"無振り（性格補正なし）": calc_stats(sp.base_stats, {}, "hardy"),
                        "全能力SP32（性格補正なし・参考）": calc_stats(sp.base_stats, {k: 32 for k in sp.base_stats}, "hardy", validate=False)},
        "speed_tiers": speed_tiers(sp.base_stats["spe"]),
        "defense": prof,
        "moves": [move_row(m) for m in moves if m.is_legal],
        "megas": [gd.species[m].name for m in sp.mega_formes if m in gd.species],
        "source": SOURCE_NOTE,
    }
    if conn is not None:
        if snap_id is None:
            s = ma.latest_snapshot(conn)
            snap_id = s.id if s else None
        if snap_id:
            out["usage"] = ma.species_profile(conn, snap_id, lid)
    return out


# ------------------------------------------------------------------------------ moves
def move_row(m) -> dict:
    return {"id": m.id, "技": m.name, "英名": m.name_en, "タイプ": ta.ja(m.type),
            "分類": {"Physical": "物理", "Special": "特殊", "Status": "変化"}[m.category],
            "威力": m.power or None, "命中": str(m.accuracy) if m.accuracy else "必中", "PP": m.pp,
            "優先度": m.priority, "接触": "○" if m.contact else "",
            "チャンピオンズ変更": changes(m.champions_changed),
            "説明": m.short_desc_en or ""}


def search_moves(gd: GameData, query: str = "", *, type_: Optional[str] = None, category: Optional[str] = None,
                 min_power: Optional[int] = None, priority_only: bool = False, learned_by: Optional[str] = None,
                 legal_only: bool = True, changed_only: bool = False) -> list[dict]:
    ls = gd.learnset(learned_by) if learned_by else None
    out = []
    for m in gd.moves.values():
        if legal_only and not m.is_legal:
            continue
        if not _match(query, m.name_en, m.name_ja, m.id):
            continue
        if type_ and m.type != type_:
            continue
        if category and m.category != category:
            continue
        if min_power and (m.power or 0) < min_power:
            continue
        if priority_only and m.priority <= 0:
            continue
        if ls is not None and m.id not in ls:
            continue
        if changed_only and not m.champions_changed:
            continue
        out.append(move_row(m))
    return sorted(out, key=lambda r: r["技"])


# ------------------------------------------------------------------------------ abilities
def search_abilities(gd: GameData, query: str = "", changed_only: bool = False) -> list[dict]:
    holders: dict = {}
    for sp in gd.species.values():
        if sp.battle_only and not sp.is_mega:
            continue
        for a in sp.ability_list():
            holders.setdefault(a, []).append(sp.name)
    out = []
    for a in gd.abilities.values():
        if not _match(query, a.name_en, a.name_ja, a.id):
            continue
        if changed_only and not a.champions_changed:
            continue
        if a.id not in holders:
            continue
        out.append({"id": a.id, "特性": a.name, "英名": a.name_en, "説明": a.short_desc_en or "",
                    "チャンピオンズ変更": changes(a.champions_changed),
                    "持つポケモン": ", ".join(holders[a.id][:8]) + (" …" if len(holders[a.id]) > 8 else "")})
    return sorted(out, key=lambda r: r["特性"])


# ------------------------------------------------------------------------------ items
ITEM_CATEGORY = {"mega": "メガストーン", "berry": "きのみ", "choice": "こだわり系", "other": "その他"}


def item_category(it) -> str:
    if it.mega_stone:
        return "mega"
    if it.is_berry:
        return "berry"
    if it.is_choice:
        return "choice"
    return "other"


def search_items(gd: GameData, query: str = "", *, reg: Optional[Regulation] = None, category: Optional[str] = None,
                 legal_only: bool = True) -> list[dict]:
    out = []
    for it in gd.items.values():
        if legal_only and not (is_item_legal(reg, gd, it.id) if reg else it.is_legal):
            continue
        if not _match(query, it.name_en, it.name_ja, it.id):
            continue
        cat = item_category(it)
        if category and cat != category:
            continue
        out.append({"id": it.id, "持ち物": it.name, "英名": it.name_en, "分類": ITEM_CATEGORY[cat],
                    "メガシンカ": ", ".join(f"{k}→{v}" for k, v in (it.mega_stone or {}).items()),
                    "説明": it.short_desc_en or "",
                    "チャンピオンズ変更": changes(it.champions_changed)})
    return sorted(out, key=lambda r: (r["分類"], r["持ち物"]))
