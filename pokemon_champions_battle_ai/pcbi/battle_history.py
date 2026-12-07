"""Battle history (battle_history).

A separate SQLite file (``config.HISTORY_DB_PATH``) so that rebuilding the game-data DB
never touches the user's own records. Stores saved teams, battles, and per-turn logs
(state before the turn, both actions, observed events, and the recommendation that was shown).
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Optional

from . import config
from .battle_state_manager import BattleState
from .data_manager import utcnow
from .models import PokemonSet

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    regulation TEXT,
    team_json TEXT NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS battles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    regulation TEXT,
    team_id INTEGER REFERENCES teams(id),
    my_team_json TEXT NOT NULL,          -- registered 6
    opp_preview_json TEXT,               -- opponent's 6 at team preview
    my_pick_json TEXT,                   -- species ids brought (lead first)
    opp_pick_json TEXT,                  -- opponent species seen in battle
    selection_json TEXT,                 -- selection analysis shown before the battle (optional)
    result TEXT CHECK(result IN ('win','loss','unknown')) DEFAULT 'unknown',
    final_state_json TEXT,
    notes TEXT
);
CREATE TABLE IF NOT EXISTS turns (
    battle_id INTEGER NOT NULL REFERENCES battles(id) ON DELETE CASCADE,
    turn INTEGER NOT NULL,
    state_before_json TEXT,
    my_action TEXT,
    opp_action TEXT,
    events_json TEXT,                    -- observed events, e.g. ["crit_received", "miss_mine"]
    recommendation_json TEXT,            -- what the analyzer showed (options with scores)
    user_note TEXT,
    PRIMARY KEY (battle_id, turn)
);
"""

# Observed random events (used to separate luck from decision quality)
EVENT_LABELS = {
    "crit_mine": "自分の急所", "crit_received": "相手の急所",
    "miss_mine": "自分の技が外れた", "miss_opp": "相手の技が外れた",
    "full_para_mine": "自分がしびれて動けない", "full_para_opp": "相手がしびれて動けない",
    "secondary_mine": "自分の追加効果発動", "secondary_opp": "相手の追加効果発動",
    "roll_high_opp": "相手の高乱数", "roll_low_mine": "自分の低乱数",
    "sleep_turns": "ねむりターン", "freeze": "こおり",
}
LUCK_AGAINST_ME = {"crit_received", "miss_mine", "full_para_mine", "secondary_opp", "roll_high_opp", "roll_low_mine"}
LUCK_FOR_ME = {"crit_mine", "miss_opp", "full_para_opp", "secondary_mine"}


def connect(path: Optional[Path | str] = None) -> sqlite3.Connection:
    p = Path(path or config.HISTORY_DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def _j(x) -> Optional[str]:
    return None if x is None else json.dumps(x, ensure_ascii=False)


def _l(s):
    return None if s is None else json.loads(s)


# ------------------------------------------------------------------------------ teams
def save_team(conn, name: str, team: list[PokemonSet], regulation: Optional[str] = None, notes: str = "",
              team_id: Optional[int] = None) -> int:
    now = utcnow()
    data = _j([s.to_dict() for s in team])
    if team_id:
        conn.execute("UPDATE teams SET name=?, regulation=?, team_json=?, notes=?, updated_at=? WHERE id=?",
                     (name, regulation, data, notes, now, team_id))
        conn.commit()
        return team_id
    cur = conn.execute("INSERT INTO teams(name, regulation, team_json, notes, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                       (name, regulation, data, notes, now, now))
    conn.commit()
    return cur.lastrowid


def list_teams(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT id, name, regulation, notes, updated_at FROM teams ORDER BY updated_at DESC")]


def load_team(conn, team_id: int) -> list[PokemonSet]:
    r = conn.execute("SELECT team_json FROM teams WHERE id=?", (team_id,)).fetchone()
    if not r:
        raise KeyError(team_id)
    return [PokemonSet.from_dict(d) for d in json.loads(r["team_json"])]


def delete_team(conn, team_id: int):
    conn.execute("UPDATE battles SET team_id=NULL WHERE team_id=?", (team_id,))
    conn.execute("DELETE FROM teams WHERE id=?", (team_id,))
    conn.commit()


# ------------------------------------------------------------------------------ battles
def start_battle(conn, my_team: list[PokemonSet], opp_preview: list[str], *, regulation: Optional[str] = None,
                 team_id: Optional[int] = None, my_pick: Optional[list[str]] = None,
                 selection: Optional[dict] = None, notes: str = "") -> int:
    cur = conn.execute(
        "INSERT INTO battles(created_at, regulation, team_id, my_team_json, opp_preview_json, my_pick_json, selection_json, notes)"
        " VALUES (?,?,?,?,?,?,?,?)",
        (utcnow(), regulation, team_id, _j([s.to_dict() for s in my_team]), _j(opp_preview), _j(my_pick),
         _j(selection), notes))
    conn.commit()
    return cur.lastrowid


def record_turn(conn, battle_id: int, turn: int, *, state_before: Optional[dict] = None, my_action: Optional[str] = None,
                opp_action: Optional[str] = None, events: Optional[list] = None,
                recommendation: Optional[dict] = None, user_note: Optional[str] = None):
    conn.execute(
        "INSERT INTO turns VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(battle_id, turn) DO UPDATE SET "
        "state_before_json=COALESCE(excluded.state_before_json, state_before_json), "
        "my_action=COALESCE(excluded.my_action, my_action), opp_action=COALESCE(excluded.opp_action, opp_action), "
        "events_json=COALESCE(excluded.events_json, events_json), "
        "recommendation_json=COALESCE(excluded.recommendation_json, recommendation_json), "
        "user_note=COALESCE(excluded.user_note, user_note)",
        (battle_id, turn, _j(state_before), my_action, opp_action, _j(events), _j(recommendation), user_note))
    conn.commit()


def save_from_state(conn, battle_id: int, state: BattleState):
    """Write all logged turns of a BattleState and the final state."""
    for t in state.log:
        record_turn(conn, battle_id, t.turn, state_before=t.state_before, my_action=t.my_action,
                    opp_action=t.opp_action, events=t.events, recommendation=t.recommendation)
    opp_pick = [m.species for m in state.opp.team if m.revealed]
    my_pick = [m.species for m in state.me.team]
    conn.execute("UPDATE battles SET final_state_json=?, opp_pick_json=?, my_pick_json=COALESCE(my_pick_json, ?) WHERE id=?",
                 (_j(state.to_dict()), _j(opp_pick), _j(my_pick), battle_id))
    conn.commit()


def finish_battle(conn, battle_id: int, result: str, notes: Optional[str] = None):
    if result not in ("win", "loss", "unknown"):
        raise ValueError("result must be win / loss / unknown")
    conn.execute("UPDATE battles SET result=?, notes=COALESCE(?, notes) WHERE id=?", (result, notes, battle_id))
    conn.commit()


def list_battles(conn, limit: int = 100) -> list[dict]:
    out = []
    for r in conn.execute("SELECT * FROM battles ORDER BY id DESC LIMIT ?", (limit,)):
        n = conn.execute("SELECT COUNT(*) FROM turns WHERE battle_id=?", (r["id"],)).fetchone()[0]
        out.append({"id": r["id"], "日時": r["created_at"], "レギュ": r["regulation"], "結果": r["result"],
                    "相手6体": _l(r["opp_preview_json"]), "自分の選出": _l(r["my_pick_json"]),
                    "相手の選出": _l(r["opp_pick_json"]), "ターン数": n, "メモ": r["notes"]})
    return out


def load_battle(conn, battle_id: int) -> dict:
    r = conn.execute("SELECT * FROM battles WHERE id=?", (battle_id,)).fetchone()
    if not r:
        raise KeyError(battle_id)
    turns = [{"turn": t["turn"], "state_before": _l(t["state_before_json"]), "my_action": t["my_action"],
              "opp_action": t["opp_action"], "events": _l(t["events_json"]) or [],
              "recommendation": _l(t["recommendation_json"]), "user_note": t["user_note"]}
             for t in conn.execute("SELECT * FROM turns WHERE battle_id=? ORDER BY turn", (battle_id,))]
    d = dict(r)
    for k in ("my_team_json", "opp_preview_json", "my_pick_json", "opp_pick_json", "selection_json", "final_state_json"):
        d[k.replace("_json", "")] = _l(d.pop(k))
    d["turns"] = turns
    return d


def delete_battle(conn, battle_id: int):
    conn.execute("DELETE FROM turns WHERE battle_id=?", (battle_id,))
    conn.execute("DELETE FROM battles WHERE id=?", (battle_id,))
    conn.commit()


def stats(conn) -> dict:
    """Aggregate win rates (by opponent species seen, by my lead)."""
    rows = conn.execute("SELECT result, opp_pick_json, opp_preview_json, my_pick_json FROM battles WHERE result != 'unknown'").fetchall()
    total = len(rows)
    wins = sum(1 for r in rows if r["result"] == "win")
    by_opp: dict = {}
    by_lead: dict = {}
    for r in rows:
        w = r["result"] == "win"
        for sp in set(_l(r["opp_pick_json"]) or []):
            a = by_opp.setdefault(sp, [0, 0])
            a[0] += w
            a[1] += 1
        pick = _l(r["my_pick_json"]) or []
        if pick:
            a = by_lead.setdefault(pick[0], [0, 0])
            a[0] += w
            a[1] += 1
    return {"battles": total, "wins": wins, "win_rate": (wins / total) if total else None,
            "by_opponent": {k: {"win": v[0], "n": v[1], "rate": v[0] / v[1]} for k, v in by_opp.items()},
            "by_lead": {k: {"win": v[0], "n": v[1], "rate": v[0] / v[1]} for k, v in by_lead.items()},
            "note": "試合数が少ない場合の勝率は偶然の影響が大きい（n を確認すること）"}


def report_to_dict(report) -> dict:
    """Compact, JSON-safe form of an ActionReport to store with the turn."""
    if report is None:
        return None
    return {
        "recommended": report.recommended.key if report.recommended else None,
        "value": report.current_value,
        "options": [{"key": o.key, "label": o.label, "kind": o.kind, "score": o.score, "likely": o.likely,
                     "worst": o.worst, "reasons": o.reasons, "risks": o.risks} for o in report.options],
        "unranked": [{"key": o.key, "label": o.label, "reasons": o.reasons} for o in report.unranked],
        "opp_expected": report.opp_expected[:5],
        "assumptions": report.assumptions,
    }


def selection_to_dict(analysis, my_team: list[PokemonSet], opp_species: list[str], top: int = 5) -> dict:
    """Compact form of a selection_optimizer.SelectionAnalysis to store with the battle."""
    name_to_id = dict(zip(analysis.opp_names, opp_species))
    my_name_to_id = {n: s.species for n, s in zip(analysis.my_names, my_team)}
    out = {"top": [], "opp_trios": []}
    for r in analysis.trios[:top]:
        out["top"].append({"species": [my_team[i].species for i in r.members], "names": r.names, "score": r.score,
                           "expected": r.expected, "worst": r.worst, "lead": r.lead,
                           "lead_id": my_name_to_id.get(r.lead) if r.lead else None})
    for names, p in analysis.opp_trios:
        out["opp_trios"].append([names, p, [name_to_id[n] for n in names]])
    out["assumptions"] = analysis.assumptions
    return out
