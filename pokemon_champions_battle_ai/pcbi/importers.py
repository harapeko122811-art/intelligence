"""Builders that load raw source files into the SQLite database.

* Showdown ``champions`` mod (parsed by scripts/extract_showdown.js) -> species, moves,
  abilities, items, learnsets, natures, type chart, regulations.
* In-game ranked statistics (two independent community collectors) -> usage tables.

All names coming from statistics sources are mapped to Showdown ids. Anything that
cannot be mapped is written to ``unmapped_names`` instead of being guessed.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from . import config
from .data_manager import jdump, register_source, to_id, transaction

# --------------------------------------------------------------------------------------
# Regulation definitions.
# Sources: Showdown config/formats.ts ("[Gen 9 Champions] BSS Reg M-D" = Flat Rules:
# Adjust Level = 50, Species Clause, Item Clause = 1, Picked Team Size = Auto (3 in
# singles), -Mythical, -Restricted Legendary) and the M-C banlist in the same file.
# Dates of M-D: published news (see DATA_SOURCES.md). M-A / M-B dates are not recorded
# because they were not verified.
# --------------------------------------------------------------------------------------
MC_BANNED_SPECIES = [
    'Cobalion', 'Cryogonal', 'Dondozo', 'Flamigo', 'Flygon', 'Grafaiai', 'Greninja-Bond', 'Grumpig',
    'Heatran', 'Kecleon', 'Latias', 'Latios', 'Porygon-Z', 'Regice', 'Regidrago', 'Regieleki',
    'Regigigas', 'Regirock', 'Registeel', 'Seviper', 'Tatsugiri', 'Terrakion', 'Virizion', 'Zangoose',
]
MC_BANNED_ITEMS = [
    'Adrenaline Orb', 'Assault Vest', 'Choice Band', 'Choice Specs', 'Flame Orb', 'Heatranite',
    'Latiasite', 'Latiosite', 'Mirror Herb', 'Tatsugirinite', 'Toxic Orb', 'Weakness Policy',
]

NONSTANDARD_LEGAL = (None,)

REGIONAL_JA = {"Alola": "アローラのすがた", "Galar": "ガラルのすがた", "Hisui": "ヒスイのすがた",
               "Paldea": "パルデアのすがた"}


def _load(path: Path) -> Any:
    path = Path(path)
    if path.suffix == ".gz":
        import gzip
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _undef(v: Any) -> Any:
    """The extractor encodes JS ``undefined`` overrides as {"_undefined": true}."""
    if isinstance(v, dict) and v.get("_undefined"):
        return None
    return v


def _is_legal_entry(entry: dict) -> bool:
    return _undef(entry.get("isNonstandard")) is None


def champions_max_pp(pp: int | None, no_pp_boosts: bool) -> int | None:
    """In-battle PP in Champions (Showdown mods/champions/scripts.ts calculatePP)."""
    if pp is None:
        return None
    if no_pp_boosts:
        return pp
    return (pp // 5 + 1) * 4


# ======================================================================================
# Showdown import
# ======================================================================================
def import_showdown(conn: sqlite3.Connection, sd_dir: Path | None = None) -> dict:
    sd_dir = sd_dir or config.SHOWDOWN_DIR
    rev_line = (sd_dir / "REVISION").read_text().strip() if (sd_dir / "REVISION").exists() else ""
    sha, _, commit_time = rev_line.partition(" ")
    dex = _load(sd_dir / "champions_Pokedex.json")
    fd = _load(sd_dir / "champions_FormatsData.json")
    moves = _load(sd_dir / "champions_Moves.json")
    abilities = _load(sd_dir / "champions_Abilities.json")
    items = _load(sd_dir / "champions_Items.json")
    learn = _load(sd_dir / "champions_Learnsets.json")
    natures = _load(sd_dir / "champions_Natures.json")
    typechart = _load(sd_dir / "champions_TypeChart.json")
    ten = _load(sd_dir / "text_en.json")
    tja = _load(sd_dir / "text_ja.json")
    names_ja = _load(sd_dir / "text_ja_names.json")
    fd_mb = _load(sd_dir / "championsregmb_FormatsData.json")

    with transaction(conn):
        src = register_source(
            conn, f"showdown-champions@{sha[:12] or 'unknown'}",
            "Pokémon Showdown – data/mods/champions (+ base gen9 data, ja/en text)",
            "community_curated",
            url="https://github.com/smogon/pokemon-showdown/tree/master/data/mods/champions",
            source_updated_at=commit_time or None, revision=sha or None,
            verification="cross_checked",
            notes="Species/moves/items/abilities/learnsets/legality as implemented by the Showdown "
                  "Champions mod. Mechanics are community-reverse-engineered; numeric fields are "
                  "parsed from source without executing it. Cross-checked against @smogon/calc "
                  "(stat formula) and against in-game usage statistics (legal species list).",
        )
        for t in ("species", "moves", "abilities", "items", "learnsets", "type_chart", "natures",
                  "regulation_species", "regulation_banned_items", "regulations"):
            conn.execute(f"DELETE FROM {t}")

        # ---------- type chart ----------
        # damageTaken codes: 0 normal, 1 super effective, 2 resisted, 3 immune
        code = {0: 1.0, 1: 2.0, 2: 0.5, 3: 0.0}
        types = [t.capitalize() for t in typechart if t != "stellar"]
        for dtype, row in typechart.items():
            if dtype == "stellar":
                continue
            for atk, c in row["damageTaken"].items():
                if atk in types:
                    conn.execute("INSERT INTO type_chart VALUES (?,?,?)", (atk, dtype.capitalize(), code[c]))

        # ---------- natures ----------
        for nid, n in natures.items():
            conn.execute("INSERT INTO natures VALUES (?,?,?,?,?)",
                         (nid, n["name"], names_ja["NatureNames"].get(n["name"]), n.get("plus"), n.get("minus")))

        # ---------- species ----------
        legal = _legal_species(dex, fd)
        legal_mb = _legal_species(dex, fd_mb)
        needed = set(legal)
        for k in list(legal):  # include base species of legal formes for naming
            b = dex[k].get("baseSpecies")
            if b:
                needed.add(to_id(b))
        mega_of: dict[str, list[str]] = {}
        for k in legal:
            s = dex[k]
            if "Mega" in s.get("forme", ""):
                base = to_id(s.get("changesFrom") or s["baseSpecies"])
                mega_of.setdefault(base, []).append(k)
        for k in sorted(needed):
            s = dex[k]
            base_id = to_id(s.get("baseSpecies") or s["name"])
            forme = s.get("forme")
            conn.execute(
                """INSERT INTO species VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (k, s.get("num"), s["name"], _species_ja(k, s, dex, tja), base_id, forme,
                 jdump(s["types"]), *[s["baseStats"][x] for x in config.STAT_KEYS],
                 jdump(s["abilities"]), s.get("weightkg"), int(bool(forme and "Mega" in forme)), int(bool(s.get("battleOnly"))),
                 to_id(s["requiredItem"]) if s.get("requiredItem") else None,
                 jdump(sorted(mega_of.get(k, []))) if k in mega_of else None,
                 jdump(s.get("tags")), fd.get(k, {}).get("tier"), src))

        # ---------- learnsets ----------
        def own(sid: str) -> dict:
            return (learn.get(sid) or {}).get("learnset") or {}

        n_learn = 0
        for k in sorted(legal):
            s = dex[k]
            ls = dict(own(k))
            parent = s.get("changesFrom") or (s.get("baseSpecies") if not ls else None)
            if parent:
                for mid, srcs in own(to_id(parent)).items():
                    ls.setdefault(mid, srcs)
            for mid, srcs in ls.items():
                conn.execute("INSERT OR IGNORE INTO learnsets VALUES (?,?,?)", (k, mid, jdump(srcs)))
                n_learn += 1

        # ---------- moves ----------
        mtext = ten["Moves"]
        for mid, m in moves.items():
            if not isinstance(m, dict) or "name" not in m:
                continue
            t = mtext.get(mid, {})
            tch = t.get("champions") or {}
            acc = m.get("accuracy")
            extra_keys = ("selfSwitch", "forceSwitch", "breaksProtect", "ignoreDefensive", "ignoreEvasion",
                          "overrideOffensiveStat", "overrideOffensivePokemon", "overrideDefensiveStat",
                          "willCrit", "sideCondition", "weather", "terrain", "pseudoWeather", "volatileStatus",
                          "stallingMove", "selfdestruct", "mindBlownRecoil", "struggleRecoil", "hasCrashDamage",
                          "ohko", "damage", "thawsTarget", "multiaccuracy", "selfBoost", "ignoreAbility",
                          "sleepUsable", "noPPBoosts", "isZ", "isMax", "basePowerCallback", "_pp_capped_from")
            extra = {k2: _undef(m[k2]) for k2 in extra_keys if k2 in m and _undef(m[k2]) is not None}
            flags = m.get("flags") or {}
            conn.execute(
                """INSERT INTO moves VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (mid, m.get("num"), m["name"], (tja["Moves"].get(mid) or {}).get("name"), m["type"],
                 m["category"], m.get("basePower") or 0, None if acc is True else acc,
                 m.get("pp"), champions_max_pp(m.get("pp"), bool(m.get("noPPBoosts"))),
                 m.get("priority", 0), m.get("target"), int(bool(flags.get("contact"))),
                 jdump(m.get("multihit")), jdump(flags), jdump(_undef(m.get("secondary")) or m.get("secondaries")),
                 jdump(_undef(m.get("self"))), jdump(_undef(m.get("boosts"))), _undef(m.get("status")),
                 jdump(m.get("drain")), jdump(m.get("recoil")), jdump(m.get("heal")), m.get("critRatio"),
                 jdump(extra or None), jdump(m.get("_handlers")), jdump(m.get("_mod_changed")),
                 tch.get("desc") or t.get("desc"), tch.get("shortDesc") or t.get("shortDesc"),
                 int(_is_legal_entry(m) and not m.get("isZ") and not m.get("isMax")), src))

        # ---------- abilities ----------
        for aid, a in abilities.items():
            if not isinstance(a, dict) or "name" not in a:
                continue
            t = ten["Abilities"].get(aid, {})
            tch = t.get("champions") or {}
            conn.execute("INSERT INTO abilities VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                         (aid, a.get("num"), a["name"], (tja["Abilities"].get(aid) or {}).get("name"),
                          a.get("rating"), jdump(a.get("flags")), jdump(a.get("_handlers")),
                          jdump(a.get("_mod_changed")), tch.get("desc") or t.get("desc"),
                          tch.get("shortDesc") or t.get("shortDesc"), src))

        # ---------- items ----------
        for iid, it in items.items():
            if not isinstance(it, dict) or "name" not in it:
                continue
            t = ten["Items"].get(iid, {})
            tch = t.get("champions") or {}
            conn.execute("INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (iid, it.get("num"), it["name"], (tja["Items"].get(iid) or {}).get("name"),
                          jdump(it.get("megaStone")), int(bool(it.get("isBerry"))), int(bool(it.get("isChoice"))),
                          (it.get("fling") or {}).get("basePower"), jdump(it.get("_handlers")),
                          jdump(it.get("_mod_changed")), tch.get("desc") or t.get("desc"),
                          tch.get("shortDesc") or t.get("shortDesc"), int(_is_legal_entry(it)), src))

        # Mega stones without an official Japanese name in the source get a descriptive label
        # (NOT an official name): "<species>のメガストーン".
        for iid, it in items.items():
            if isinstance(it, dict) and it.get("megaStone") and not (tja["Items"].get(iid) or {}).get("name"):
                base = next(iter(it["megaStone"]))
                bja = conn.execute("SELECT name_ja FROM species WHERE id=?", (to_id(base),)).fetchone()
                if bja and bja[0]:
                    z = "（Z）" if it["name"].endswith(" Z") else ""
                    mega = next(iter(it["megaStone"].values()))
                    xy = mega[-1] if mega.endswith(("-X", "-Y")) else ""
                    conn.execute("UPDATE items SET name_ja=? WHERE id=?", (f"{bja[0]}のメガストーン{xy}{z}", iid))

        # ---------- regulations ----------
        restricted = {k for k in legal if {"Mythical", "Restricted Legendary"} & set(dex[k].get("tags", []))}
        _add_regulation(conn, src, "M-D", "レギュレーション M-D（シングル）", legal - restricted, [],
                        starts="2026-12-02T02:00:00+00:00", ends="2027-03-03T01:59:00+00:00", current=True,
                        notes="Flat Rules (Showdown '[Gen 9 Champions] BSS Reg M-D'). Dates from published news.")
        mc_species = {k for k in legal - restricted
                      if to_id(dex[k].get("baseSpecies") or dex[k]["name"]) not in {to_id(x) for x in MC_BANNED_SPECIES}
                      and k not in {to_id(x) for x in MC_BANNED_SPECIES}}
        _add_regulation(conn, src, "M-C", "レギュレーション M-C（シングル）", mc_species,
                        [to_id(x) for x in MC_BANNED_ITEMS], current=False,
                        notes="M-D legal list minus the M-C banlist in Showdown config/formats.ts.")
        _add_regulation(conn, src, "M-B", "レギュレーション M-B（シングル）", legal_mb - restricted, [], current=False,
                        notes="Showdown data/mods/championsregmb formats-data. Item legality not separately verified.")
    return {"species": len(needed), "legal_species": len(legal), "moves": len(moves), "learnset_rows": n_learn}


def _legal_species(dex: dict, fd: dict) -> set[str]:
    """Species legal under a formats-data table.

    Mirrors Showdown's rule that a forme without its own formats-data entry inherits the
    base species' entry (e.g. Meowstic-F, Maushold-Four). Battle-only formes, Mega/Gmax/Totem
    formes are only legal through their own entries.
    """
    legal = {k for k, v in fd.items() if _is_legal_entry(v) and v.get("tier") != "Illegal" and k in dex}
    for k, s in dex.items():
        if k in fd or not s.get("baseSpecies") or s.get("battleOnly"):
            continue
        forme = s.get("forme", "")
        if forme.startswith(("Mega", "Gmax", "Totem")) or "types" not in s:
            continue
        base = dex.get(to_id(s["baseSpecies"]), {})
        if to_id(s["baseSpecies"]) not in legal:
            continue
        # purely cosmetic formes (identical types/stats/abilities) are represented by the base species
        if all(s.get(f) == base.get(f) for f in ("types", "baseStats", "abilities")):
            continue
        legal.add(k)
    return legal


def _add_regulation(conn, src, rid, name, species, banned_items, *, starts=None, ends=None, current=False, notes=""):
    conn.execute(
        """INSERT INTO regulations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (rid, name, "singles", 6, 3, 50, 1, 1, 1, starts, ends, int(current),
         jdump({"clauses": ["Species Clause", "Item Clause = 1", "Adjust Level = 50", "-Mythical",
                            "-Restricted Legendary", "Mega Evolution: once per battle"]}), notes, src))
    for sid in sorted(species):
        conn.execute("INSERT INTO regulation_species VALUES (?,?)", (rid, sid))
    for iid in banned_items:
        conn.execute("INSERT INTO regulation_banned_items VALUES (?,?)", (rid, iid))


# Official Japanese names missing from Showdown's ja text (filled in by this project;
# see DATA_SOURCES.md "Japanese names").
JA_SPECIES_OVERRIDES = {
    "alcremie": "マホイップ", "basculegion": "イダイトウ", "basculegionf": "イダイトウ（メスのすがた）",
    "floette": "フラエッテ", "floetteeternal": "フラエッテ（えいえんのはな）", "floettemega": "メガフラエッテ",
    "florges": "フラージェス", "indeedee": "イエッサン", "indeedeef": "イエッサン（メスのすがた）",
    "lycanroc": "ルガルガン", "lycanrocdusk": "ルガルガン（たそがれのすがた）",
    "lycanrocmidnight": "ルガルガン（まよなかのすがた）", "maushold": "イッカネズミ", "meowstic": "ニャオニクス",
    "meowsticf": "ニャオニクス（メスのすがた）", "squawkabilly": "イキリンコ",
    "squawkabillyblue": "イキリンコ（ブルーフェザー）", "squawkabillywhite": "イキリンコ（ホワイトフェザー）",
    "squawkabillyyellow": "イキリンコ（イエローフェザー）", "tatsugiri": "シャリタツ",
    "tatsugiridroopy": "シャリタツ（たれたすがた）", "tatsugiristretchy": "シャリタツ（のびたすがた）",
    "greninjabond": "ゲッコウガ（きずなへんげ）",
    "taurospaldeacombat": "ケンタロス（パルデアのすがた・コンバットしゅ）",
    "taurospaldeablaze": "ケンタロス（パルデアのすがた・ブレイズしゅ）",
    "taurospaldeaaqua": "ケンタロス（パルデアのすがた・ウォーターしゅ）",
    "toxtricity": "ストリンダー", "toxtricitylowkey": "ストリンダー（ローなすがた）", "vivillon": "ビビヨン",
}


def _species_ja(sid: str, s: dict, dex: dict, tja: dict) -> str | None:
    t = tja["Pokedex"].get(sid) or {}
    if t.get("name"):
        return t["name"]
    if sid in JA_SPECIES_OVERRIDES:
        return JA_SPECIES_OVERRIDES[sid]
    if t.get("forme") and "Mega" in s.get("forme", ""):
        return t["forme"]
    base = s.get("baseSpecies")
    base_ja = (tja["Pokedex"].get(to_id(base)) or {}).get("name") if base else None
    if not base_ja:
        return None
    forme = s.get("forme") or ""
    if forme.startswith("Mega"):
        suffix = forme[4:].lstrip("-")
        return f"メガ{base_ja}{suffix}"
    for k, v in REGIONAL_JA.items():
        if forme.startswith(k):
            rest = forme[len(k):].lstrip("-")
            return f"{base_ja}（{v}{'・' + rest if rest else ''}）"
    return f"{base_ja}（{forme}）"


# ======================================================================================
# Usage statistics import
# ======================================================================================
SPECIES_KEY_ALIASES = {
    # OP.GG / PokeAPI style keys -> Showdown ids
    "basculegion-male": "basculegion", "basculegion-female": "basculegionf",
    "greninja-battle-bond": "greninjabond", "indeedee-male": "indeedee", "indeedee-female": "indeedeef",
    "meowstic-male": "meowstic", "meowstic-female": "meowsticf", "aegislash-shield": "aegislash",
    "lycanroc-midday": "lycanroc", "toxtricity-amped": "toxtricity", "toxtricity-low-key": "toxtricitylowkey",
    "gourgeist-average": "gourgeist", "tatsugiri-curly": "tatsugiri", "mimikyu-disguised": "mimikyu",
    "morpeko-full-belly": "morpeko", "floette-eternal": "floetteeternal", "squawkabilly-green-plumage": "squawkabilly",
    "squawkabilly-blue-plumage": "squawkabillyblue", "squawkabilly-yellow-plumage": "squawkabillyyellow",
    "squawkabilly-white-plumage": "squawkabillywhite", "maushold-family-of-four": "maushold",
    "palafin-zero": "palafin", "eiscue-ice": "eiscue", "wishiwashi-solo": "wishiwashi",
    "basculin-red-striped": "basculin", "oricorio-baile": "oricorio", "minior-red-meteor": "minior",
    "dudunsparce-two-segment": "dudunsparce", "tauros-paldea-combat-breed": "taurospaldeacombat",
    "tauros-paldea-blaze-breed": "taurospaldeablaze", "tauros-paldea-aqua-breed": "taurospaldeaaqua",
}
SPECIES_KEY_ALIASES.update({
    "floette-eternal-flower": "floetteeternal", "maushold-family-of-three": "maushold",
    "maushold-four": "maushold", "vivillon-fancy": "vivillon",
})
ITEM_KEY_ALIASES = {  # OP.GG / PokeAPI item keys whose Showdown id differs
    "barbaraclite": "barbaracite", "scolipedite": "scolipite", "scraftite": "scraftinite",
    "staraptorite": "staraptite",
}
# In-game nature index (0 = Hardy ... 24 = Quirky); used by the OP.GG feed.
NATURE_BY_INDEX = ["hardy", "lonely", "brave", "adamant", "naughty", "bold", "docile", "relaxed", "impish",
                   "lax", "timid", "hasty", "serious", "jolly", "naive", "modest", "mild", "quiet", "bashful",
                   "rash", "calm", "gentle", "sassy", "careful", "quirky"]
REGION_SUFFIX = {"alolan": "alola", "galarian": "galar", "hisuian": "hisui", "paldean": "paldea"}


class NameResolver:
    """Map names / keys from statistics sources to Showdown ids, never guessing silently."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.species = {r["id"]: r for r in conn.execute("SELECT id, name_en, num FROM species")}
        self.moves_by_num = {r["num"]: r["id"] for r in conn.execute("SELECT id,num FROM moves WHERE num>0")}
        self.moves = {r["id"] for r in conn.execute("SELECT id FROM moves")}
        self.abilities_by_num = {r["num"]: r["id"] for r in conn.execute("SELECT id,num FROM abilities WHERE num>0")}
        self.abilities = {r["id"] for r in conn.execute("SELECT id FROM abilities")}
        self.items = {r["id"] for r in conn.execute("SELECT id FROM items")}
        self.natures = {r["id"] for r in conn.execute("SELECT id FROM natures")}
        self.natures_by_name = {r["name_ja"]: r["id"] for r in conn.execute("SELECT id,name_ja FROM natures")}

    def species_id(self, key: str) -> str | None:
        k = key.lower().strip()
        if k in SPECIES_KEY_ALIASES:
            return SPECIES_KEY_ALIASES[k]
        for long, short in REGION_SUFFIX.items():
            k = k.replace(f"-{long}", f"-{short}")
        sid = to_id(k)
        if sid in self.species:
            return sid
        # 'mega' forms written as 'charizard-mega-x'
        sid2 = to_id(k.replace("-mega-", "mega"))
        if sid2 in self.species:
            return sid2
        return None

    def move_id(self, name: str | None = None, num: int | None = None) -> str | None:
        if num is not None and num in self.moves_by_num:
            return self.moves_by_num[num]
        if name:
            mid = to_id(name)
            if mid in self.moves:
                return mid
        return None

    def ability_id(self, name: str | None = None, num: int | None = None) -> str | None:
        if num is not None and num in self.abilities_by_num:
            return self.abilities_by_num[num]
        if name and to_id(name) in self.abilities:
            return to_id(name)
        return None

    def item_id(self, key: str) -> str | None:
        iid = to_id(ITEM_KEY_ALIASES.get(key.lower(), key))
        return iid if iid in self.items else None

    def nature_id(self, name: str) -> str | None:
        nid = to_id(name)
        if nid in self.natures:
            return nid
        return self.natures_by_name.get(name)


def _unmapped(conn, src, kind, raw, ctx):
    conn.execute("INSERT OR IGNORE INTO unmapped_names VALUES (?,?,?,?)", (src, kind, str(raw), ctx))


def _snapshot(conn, src, *, regulation, season, fmt, collected_at, population, method,
              data_kind="ranked", stat_kind="rank_only") -> int:
    conn.execute("DELETE FROM usage_snapshots WHERE source_id=? AND battle_format=? AND collected_at=?",
                 (src, fmt, collected_at))
    cur = conn.execute(
        """INSERT INTO usage_snapshots(source_id,regulation,season,battle_format,data_kind,stat_kind,
                                       collected_at,population,n_battles,method)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (src, regulation, season, fmt, data_kind, stat_kind, collected_at, population, None, method))
    return cur.lastrowid


def _detail(conn, snap, sid, kind, key, pct, ord_):
    conn.execute("INSERT OR REPLACE INTO usage_detail VALUES (?,?,?,?,?,?)", (snap, sid, kind, key, pct, ord_))


def import_opgg_rankings(conn: sqlite3.Connection, path: Path) -> dict:
    """Import ``rankings_single_<season>.json`` from Tinyyysky/pokemon-champions-data.

    Content: in-game Pokémon Champions ranked statistics synchronised from OP.GG.
    Ranking positions only (no absolute usage %); per-species distributions are shares
    within that species. ``win_pokemon``/``lose_pokemon``/``win_moves``/``lose_moves``
    correspond to the in-game "defeated" / "defeated by" lists (KO statistics, not win rate).
    """
    d = _load(path)
    fmt = "singles" if d.get("battle_type") == "single" else "doubles"
    res = NameResolver(conn)
    collected = _tz8_to_iso(d.get("created_at"))
    with transaction(conn):
        src = register_source(
            conn, f"opgg-via-tinyyysky:{d.get('season_id')}:{fmt}",
            "OP.GG in-game ranked statistics (via Tinyyysky/pokemon-champions-data)", "community_stats",
            url="https://github.com/Tinyyysky/pokemon-champions-data", source_updated_at=collected,
            regulation=d.get("regulation"), verification="cross_checked",
            notes="In-game ranked battle statistics as displayed by the game, synchronised by OP.GG. "
                  "Ranks only (no absolute usage %). Population/number of battles not disclosed.")
        snap = _snapshot(conn, src, regulation=d.get("regulation"), season=d.get("season"), fmt=fmt,
                         collected_at=collected, population="in-game ranked (population not disclosed)",
                         method="in-game ranking + per-species distributions (top 10)")
        n = 0
        for p in d["pokemon"]:
            sid = res.species_id(p["key"])
            if not sid:
                _unmapped(conn, src, "species", p["key"], p.get("name"))
                continue
            n += 1
            conn.execute("INSERT OR REPLACE INTO usage_pokemon VALUES (?,?,?,?,?)",
                         (snap, sid, p["rank"], None, p.get("rankChange")))
            for i, m in enumerate(p.get("moves") or [], 1):
                mid = res.move_id(num=m.get("id"))
                if mid:
                    _detail(conn, snap, sid, "move", mid, m.get("usagePercent"), i)
                else:
                    _unmapped(conn, src, "move", m.get("id"), m.get("name"))
            for i, it in enumerate(p.get("items") or [], 1):
                iid = res.item_id(it.get("key", ""))
                if iid:
                    _detail(conn, snap, sid, "item", iid, it.get("usagePercent"), i)
                else:
                    _unmapped(conn, src, "item", it.get("key"), it.get("name"))
            for i, a in enumerate(p.get("abilities") or [], 1):
                aid = res.ability_id(num=a.get("id"))
                if aid:
                    _detail(conn, snap, sid, "ability", aid, a.get("usagePercent"), i)
                else:
                    _unmapped(conn, src, "ability", a.get("id"), a.get("name"))
            for i, nat in enumerate(p.get("natures") or [], 1):
                idx = nat.get("id")
                nid = NATURE_BY_INDEX[idx] if isinstance(idx, int) and 0 <= idx < 25 else res.nature_id(nat.get("name", ""))
                if nid:
                    _detail(conn, snap, sid, "nature", nid, nat.get("usagePercent"), i)
                else:
                    _unmapped(conn, src, "nature", nat.get("name"), "")
            for i, tr in enumerate(p.get("training") or [], 1):
                _detail(conn, snap, sid, "spread", "-".join(str(x) for x in tr["sp"]), tr.get("usagePercent"), i)
            for kind, field in (("teammate", "teammates"), ("ko_target", "win_pokemon"), ("ko_by", "lose_pokemon")):
                for i, t in enumerate(p.get(field) or [], 1):
                    tid = res.species_id(t["key"])
                    if tid:
                        _detail(conn, snap, sid, kind, tid, None, i)
                    else:
                        _unmapped(conn, src, "species", t["key"], field)
    return {"snapshot": snap, "species": n}


def _tz8_to_iso(s: str | None) -> str | None:
    """'2026-12-07 10:24' (UTC+8) -> ISO with offset."""
    if not s:
        return None
    return s.replace(" ", "T") + ":00+08:00"


CBD_NAME_FIXES = {
    # championsbattledata display names -> Showdown ids where to_id() is not enough
    "Basculegion": "basculegion", "Basculegion-F": "basculegionf", "Greninja-Bond": "greninjabond",
}


def import_cbd_snapshot(conn: sqlite3.Connection, path: Path) -> dict:
    """Import a daily ``data/meta/<season>/<dd_mm_yyyy>/Singles.json`` of Gheist23/pokemonbattledata
    (championsbattledata.com). Same underlying in-game statistics, collected independently;
    used for history / trend analysis and to cross-check the OP.GG feed."""
    d = _load(path)
    fmt = d.get("format", "Singles").lower()
    fmt = "singles" if fmt.startswith("single") else "doubles"
    dd, mm, yyyy = d["date"].split("_")
    collected = d.get("generatedAt") or f"{yyyy}-{mm}-{dd}T00:00:00+00:00"
    res = NameResolver(conn)
    season = d.get("season")
    regulation = SEASON_REGULATION.get(season)
    with transaction(conn):
        src = register_source(
            conn, f"cbd:{season}:{fmt}", "Pokémon Champions Battle Data (Gheist23/pokemonbattledata)",
            "community_stats", url="https://github.com/Gheist23/pokemonbattledata",
            source_updated_at=collected, regulation=regulation, verification="cross_checked",
            notes="Daily snapshots of the in-game ranked statistics. Battle data provided by Pokémon Champions "
                  "Battle Data (championsbattledata.com). Ranks only; population not disclosed.")
        snap = _snapshot(conn, src, regulation=regulation, season=season, fmt=fmt,
                         collected_at=f"{yyyy}-{mm}-{dd}", population="in-game ranked (population not disclosed)",
                         method="daily snapshot of in-game ranking")
        n = 0
        for name, p in d["pokemon"].items():
            sid = CBD_NAME_FIXES.get(name) or res.species_id(name)
            if not sid:
                _unmapped(conn, src, "species", name, "")
                continue
            n += 1
            conn.execute("INSERT OR REPLACE INTO usage_pokemon VALUES (?,?,?,?,?)",
                         (snap, sid, p.get("position"), None, None))
            for mname, pct, o in p.get("move") or []:
                mid = res.move_id(name=mname)
                (_detail(conn, snap, sid, "move", mid, pct, o) if mid else _unmapped(conn, src, "move", mname, name))
            for iname, pct, o in p.get("held_item") or []:
                iid = res.item_id(iname)
                (_detail(conn, snap, sid, "item", iid, pct, o) if iid else _unmapped(conn, src, "item", iname, name))
            for row in p.get("ability") or []:
                aname, pct, o = row[0], row[1], row[-1]
                aid = res.ability_id(name=aname)
                (_detail(conn, snap, sid, "ability", aid, pct, o) if aid else _unmapped(conn, src, "ability", aname, name))
            for row in p.get("stat_alignment") or []:
                nid = res.nature_id(row[0])
                if nid:
                    _detail(conn, snap, sid, "nature", nid, row[1], row[-1])
            for row in p.get("stat_points") or []:
                pct, sp, o = row[0], row[1:7], row[7]
                _detail(conn, snap, sid, "spread", "-".join(str(x) for x in sp), pct, o)
            for tname, o in p.get("teammate") or []:
                tid = CBD_NAME_FIXES.get(tname) or res.species_id(tname)
                (_detail(conn, snap, sid, "teammate", tid, None, o) if tid else _unmapped(conn, src, "species", tname, "teammate"))
    return {"snapshot": snap, "species": n}


# Season -> regulation. Only M-9 = M-D is confirmed by the OP.GG feed ("regulation": "M-D",
# "season": "M-9"). Earlier seasons are left unknown rather than guessed.
SEASON_REGULATION = {"M9": "M-D", "M-9": "M-D"}


def import_smogon_chaos(conn: sqlite3.Connection, path: Path, *, regulation: str, season: str,
                        collected_at: str, fmt: str = "singles", label: str = "Smogon chaos") -> dict:
    """Import a Smogon ``chaos`` JSON usage file (Showdown ladder). Provides absolute usage %
    and counts, but the population is the Showdown ladder, NOT the in-game ranked ladder."""
    d = _load(path)
    res = NameResolver(conn)
    info = d.get("info", {})
    with transaction(conn):
        src = register_source(conn, f"smogon-chaos:{path.name}", label, "community_stats",
                              url="https://www.smogon.com/stats/", source_updated_at=collected_at,
                              regulation=regulation,
                              notes=f"Showdown ladder statistics. cutoff={info.get('cutoff')} "
                                    f"battles={info.get('number of battles')}")
        snap = _snapshot(conn, src, regulation=regulation, season=season, fmt=fmt, collected_at=collected_at,
                         population=f"Pokémon Showdown ladder, rating cutoff {info.get('cutoff')}",
                         method="Smogon chaos weighted usage", data_kind="showdown_ladder", stat_kind="usage_pct")
        conn.execute("UPDATE usage_snapshots SET n_battles=? WHERE id=?", (info.get("number of battles"), snap))
        total = sum(v.get("Raw count", 0) for v in d["data"].values()) or 1
        ranked = sorted(d["data"].items(), key=lambda kv: -kv[1].get("usage", 0))
        n = 0
        for rank, (name, v) in enumerate(ranked, 1):
            sid = res.species_id(name)
            if not sid:
                _unmapped(conn, src, "species", name, "")
                continue
            n += 1
            conn.execute("INSERT OR REPLACE INTO usage_pokemon VALUES (?,?,?,?,?)",
                         (snap, sid, rank, round(100 * v.get("usage", 0), 3), None))
            cnt = sum(v.get("Abilities", {}).values()) or 1
            for kind, field, fn in (("move", "Moves", lambda x: res.move_id(name=x)),
                                    ("item", "Items", res.item_id), ("ability", "Abilities", lambda x: res.ability_id(name=x)),
                                    ("teammate", "Teammates", res.species_id)):
                entries = sorted(v.get(field, {}).items(), key=lambda kv: -kv[1])
                for o, (k, c) in enumerate(entries, 1):
                    kid = fn(k)
                    if kid:
                        _detail(conn, snap, sid, kind, kid, round(100 * c / cnt, 2) if kind != "teammate" else None, o)
            spreads = sorted(v.get("Spreads", {}).items(), key=lambda kv: -kv[1])[:20]
            for o, (sp, c) in enumerate(spreads, 1):
                nat, _, vals = sp.partition(":")
                _detail(conn, snap, sid, "spread", f"{to_id(nat)}:{vals.replace('/', '-')}", round(100 * c / cnt, 2), o)
        _ = total
    return {"snapshot": snap, "species": n}
