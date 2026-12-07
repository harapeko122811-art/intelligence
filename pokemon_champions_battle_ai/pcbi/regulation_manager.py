"""Regulation management (regulation_manager).

Regulations are stored in SQLite (``regulations``, ``regulation_species``,
``regulation_banned_items``) with the data source they came from. New regulations can be
registered without code changes (:func:`register_regulation`) so that the tool can follow
future seasons. Team legality checks report every violation; nothing is auto-corrected.
"""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Optional

from .data_manager import register_source, transaction, utcnow
from .gamedata import GameData
from .models import PokemonSet
from .stat_calculator import NATURES, SPError, validate_sp


@dataclass
class Regulation:
    id: str
    name: str
    battle_format: str
    team_size: int
    pick_size: int
    level: int
    item_clause: bool
    species_clause: bool
    mega_per_battle: int
    starts_at: Optional[str]
    ends_at: Optional[str]
    is_current: bool
    clauses: list
    notes: Optional[str]
    source: Optional[dict]
    legal_species: frozenset = field(default_factory=frozenset)
    banned_items: frozenset = field(default_factory=frozenset)


def list_regulations(conn: sqlite3.Connection) -> list[Regulation]:
    return [get_regulation(conn, r["id"]) for r in conn.execute(
        "SELECT id FROM regulations ORDER BY is_current DESC, COALESCE(starts_at,'') DESC, id DESC")]


def get_regulation(conn: sqlite3.Connection, reg_id: Optional[str] = None) -> Optional[Regulation]:
    if reg_id is None:
        r = conn.execute("SELECT * FROM regulations WHERE is_current=1 LIMIT 1").fetchone()
    else:
        r = conn.execute("SELECT * FROM regulations WHERE id=?", (reg_id,)).fetchone()
    if not r:
        return None
    src = conn.execute("SELECT key, kind, reliability, fetched_at, revision, notes FROM data_sources WHERE id=?",
                       (r["source_id"],)).fetchone() if r["source_id"] else None
    species = frozenset(x[0] for x in conn.execute(
        "SELECT species_id FROM regulation_species WHERE regulation_id=?", (r["id"],)))
    items = frozenset(x[0] for x in conn.execute(
        "SELECT item_id FROM regulation_banned_items WHERE regulation_id=?", (r["id"],)))
    rules = json.loads(r["rules_json"] or "{}")
    return Regulation(r["id"], r["name"], r["battle_format"], r["team_size"], r["pick_size"], r["level"],
                      bool(r["item_clause"]), bool(r["species_clause"]), r["mega_per_battle"], r["starts_at"],
                      r["ends_at"], bool(r["is_current"]), rules.get("clauses", []), r["notes"],
                      dict(src) if src else None, species, items)


def set_current(conn: sqlite3.Connection, reg_id: str):
    with transaction(conn):
        if not conn.execute("SELECT 1 FROM regulations WHERE id=?", (reg_id,)).fetchone():
            raise KeyError(reg_id)
        conn.execute("UPDATE regulations SET is_current = (id = ?)", (reg_id,))


def register_regulation(conn: sqlite3.Connection, reg_id: str, name: str, species: list[str], *,
                        banned_items: Optional[list[str]] = None, battle_format: str = "singles",
                        team_size: int = 6, pick_size: int = 3, level: int = 50, item_clause: bool = True,
                        species_clause: bool = True, mega_per_battle: int = 1, starts_at: Optional[str] = None,
                        ends_at: Optional[str] = None, clauses: Optional[list] = None, notes: str = "",
                        source_key: str = "manual", source_kind: str = "unverified",
                        source_url: Optional[str] = None, make_current: bool = False) -> Regulation:
    """Add or replace a regulation (e.g. a newly announced season). The source and its
    reliability are recorded; a manual entry is 'unverified' until checked against the game."""
    with transaction(conn):
        sid = register_source(conn, source_key, f"regulation {reg_id}", source_kind, url=source_url, regulation=reg_id,
                              notes=f"regulation {reg_id} registered {utcnow()}")
        conn.execute("DELETE FROM regulation_species WHERE regulation_id=?", (reg_id,))
        conn.execute("DELETE FROM regulation_banned_items WHERE regulation_id=?", (reg_id,))
        conn.execute("DELETE FROM regulations WHERE id=?", (reg_id,))
        conn.execute(
            "INSERT INTO regulations(id,name,battle_format,team_size,pick_size,level,item_clause,species_clause,"
            "mega_per_battle,starts_at,ends_at,is_current,rules_json,notes,source_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?,?,?)",
            (reg_id, name, battle_format, team_size, pick_size, level, int(item_clause), int(species_clause),
             mega_per_battle, starts_at, ends_at, json.dumps({"clauses": clauses or []}, ensure_ascii=False), notes, sid))
        conn.executemany("INSERT INTO regulation_species VALUES (?,?)", [(reg_id, s) for s in dict.fromkeys(species)])
        conn.executemany("INSERT INTO regulation_banned_items VALUES (?,?)",
                         [(reg_id, i) for i in dict.fromkeys(banned_items or [])])
    if make_current:
        set_current(conn, reg_id)
    return get_regulation(conn, reg_id)


def diff(conn: sqlite3.Connection, old_id: str, new_id: str) -> dict:
    a, b = get_regulation(conn, old_id), get_regulation(conn, new_id)
    return {"added_species": sorted(b.legal_species - a.legal_species),
            "removed_species": sorted(a.legal_species - b.legal_species),
            "newly_banned_items": sorted(b.banned_items - a.banned_items),
            "unbanned_items": sorted(a.banned_items - b.banned_items)}


def is_species_legal(reg: Regulation, gd: GameData, species_id: str) -> bool:
    sp = gd.species.get(species_id)
    if not sp:
        return False
    sid = sp.base_species if (sp.is_mega or sp.battle_only) else species_id
    return sid in reg.legal_species or species_id in reg.legal_species


def is_item_legal(reg: Regulation, gd: GameData, item_id: Optional[str]) -> bool:
    if not item_id:
        return True
    it = gd.items.get(item_id)
    return bool(it and it.is_legal and item_id not in reg.banned_items)


def check_team(reg: Regulation, gd: GameData, team: list[PokemonSet]) -> list[str]:
    """All rule violations of a registered team (empty list = legal)."""
    errs = []
    if len(team) > reg.team_size:
        errs.append(f"登録数が上限 {reg.team_size} を超えています（{len(team)}体）")
    if len(team) < reg.pick_size:
        errs.append(f"選出数 {reg.pick_size} 体に足りません（{len(team)}体）")
    seen_base, seen_item = {}, {}
    for s in team:
        sp = gd.species.get(s.species)
        if not sp:
            errs.append(f"不明なポケモン: {s.species}")
            continue
        n = sp.name
        if not is_species_legal(reg, gd, s.species):
            errs.append(f"{n} は {reg.id} で使用できません")
        if reg.species_clause:
            if sp.base_species in seen_base:
                errs.append(f"同じポケモンが重複しています: {n}")
            seen_base[sp.base_species] = n
        if s.item:
            it = gd.items.get(s.item)
            if not it:
                errs.append(f"{n}: 不明な持ち物 {s.item}")
            elif not is_item_legal(reg, gd, s.item):
                errs.append(f"{n}: 持ち物 {it.name} は {reg.id} で使用できません")
            if reg.item_clause and s.item in seen_item:
                errs.append(f"持ち物が重複しています: {gd.items[s.item].name if it else s.item}（{seen_item[s.item]} と {n}）")
            seen_item[s.item] = n
            if it and it.mega_stone and sp.name_en not in it.mega_stone:
                errs.append(f"{n}: {it.name} はこのポケモンのメガストーンではありません（効果なし）")
        if s.ability:
            if s.ability not in sp.ability_list():
                ab = gd.abilities.get(s.ability)
                errs.append(f"{n}: 特性 {ab.name if ab else s.ability} を持てません")
        if s.nature and s.nature not in NATURES:
            errs.append(f"{n}: 不明な性格 {s.nature}")
        try:
            validate_sp(s.sp)
        except SPError as e:
            errs.append(f"{n}: {e}")
        if len(s.moves) > 4:
            errs.append(f"{n}: 技が5つ以上あります")
        if len(set(s.moves)) != len(s.moves):
            errs.append(f"{n}: 同じ技が重複しています")
        ls = gd.learnset(s.species)
        for m in s.moves:
            mv = gd.moves.get(m)
            if not mv:
                errs.append(f"{n}: 不明な技 {m}")
            elif not mv.is_legal:
                errs.append(f"{n}: {mv.name} はチャンピオンズで使用できない技です")
            elif ls and m not in ls:
                errs.append(f"{n}: {mv.name} を覚えません")
    return errs
