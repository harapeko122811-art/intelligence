"""In-battle state (battle_state_manager).

Holds everything the user (or the screenshot reader) has entered about a running battle.
Principles
* Unknown information stays ``None`` – it is never filled with a guess. Analysis modules
  enumerate candidate sets for unknown parts and label the result as an estimate.
* Opponent HP is tracked as a percentage (that is what the game shows); own HP as an
  absolute value when known.
* Every change is a new turn snapshot so that the history can be replayed / analysed.
"""
from __future__ import annotations

import copy
import json
from dataclasses import asdict, dataclass, field
from typing import Optional

from .gamedata import GameData
from .models import Field, PokemonSet, SideState

BOOST_KEYS = ("atk", "def", "spa", "spd", "spe", "accuracy", "evasion")
STATUSES = {None: "なし", "brn": "やけど", "par": "まひ", "psn": "どく", "tox": "もうどく", "slp": "ねむり", "frz": "こおり"}
WEATHERS = {None: "なし", "Sun": "にほんばれ", "Rain": "あめ", "Sand": "すなあらし", "Snow": "ゆき"}
TERRAINS = {None: "なし", "Electric": "エレキフィールド", "Grassy": "グラスフィールド", "Psychic": "サイコフィールド",
            "Misty": "ミストフィールド"}


@dataclass
class MonState:
    species: str                                  # species id (base forme)
    hp_pct: float = 100.0                         # remaining HP in % (0 = fainted) – authoritative
    hp_abs: Optional[int] = None                  # absolute HP when known (own side); see set_hp
    max_hp: Optional[int] = None
    status: Optional[str] = None
    boosts: dict = field(default_factory=lambda: {k: 0 for k in BOOST_KEYS})
    mega: bool = False                            # has mega evolved
    # what is known about the set (opponent: revealed only; own: full registered set)
    item: Optional[str] = None
    item_known: bool = False
    item_consumed: bool = False
    ability: Optional[str] = None
    ability_known: bool = False
    moves: list = field(default_factory=list)     # revealed / registered moves
    nature: Optional[str] = None
    sp: Optional[dict] = None
    revealed: bool = True                         # opponent: seen in battle (vs only on preview)
    last_move: Optional[str] = None               # last move used since switching in (Choice lock)
    notes: list = field(default_factory=list)

    def set_hp(self, pct: Optional[float] = None, abs_hp: Optional[int] = None):
        """Set remaining HP by percentage or (own side) absolute value; keeps both in sync."""
        if abs_hp is not None:
            if not self.max_hp:
                raise ValueError("最大HPが不明なため実数値では入力できません")
            abs_hp = max(0, min(self.max_hp, int(abs_hp)))
            self.hp_abs = abs_hp
            self.hp_pct = round(100 * abs_hp / self.max_hp, 1)
        elif pct is not None:
            self.hp_pct = max(0.0, min(100.0, float(pct)))
            self.hp_abs = round(self.max_hp * self.hp_pct / 100) if self.max_hp else None

    @property
    def fainted(self) -> bool:
        return self.hp_pct <= 0

    def known_info(self) -> dict:
        """Revealed information in the form ``meta_analyzer.likely_sets(known=...)`` expects."""
        d = {}
        if self.item_known and self.item:
            d["item"] = self.item
        if self.ability_known and self.ability:
            d["ability"] = self.ability
        if self.moves:
            d["moves"] = list(self.moves)
        if self.nature:
            d["nature"] = self.nature
        return d

    def to_set(self) -> Optional[PokemonSet]:
        """A complete set if everything is known (own side), else None."""
        if self.sp is None or self.nature is None or not self.moves:
            return None
        return PokemonSet(self.species, self.ability, self.item, self.nature, dict(self.sp), list(self.moves))


@dataclass
class SideBattle:
    team: list = field(default_factory=list)      # MonState for each of (up to) 6 / the brought 3
    active: Optional[int] = None                  # index into team
    side: SideState = field(default_factory=SideState)
    mega_used: bool = False

    def active_mon(self) -> Optional[MonState]:
        return self.team[self.active] if self.active is not None and self.active < len(self.team) else None

    def bench(self) -> list[int]:
        return [i for i, m in enumerate(self.team) if i != self.active and not m.fainted]

    def remaining(self) -> int:
        return sum(1 for m in self.team if not m.fainted)


@dataclass
class TurnLog:
    turn: int
    my_action: Optional[str] = None               # "move:<id>" / "switch:<species>" / free text
    opp_action: Optional[str] = None
    events: list = field(default_factory=list)    # free-form observations (crit, miss, ...)
    recommendation: Optional[dict] = None         # what the analyzer recommended at that point
    state_before: Optional[dict] = None


@dataclass
class BattleState:
    me: SideBattle = field(default_factory=SideBattle)
    opp: SideBattle = field(default_factory=SideBattle)
    weather: Optional[str] = None
    weather_turns: Optional[int] = None
    terrain: Optional[str] = None
    terrain_turns: Optional[int] = None
    trick_room: bool = False
    trick_room_turns: Optional[int] = None
    gravity: bool = False
    turn: int = 1
    regulation: Optional[str] = None
    log: list = field(default_factory=list)
    opp_preview: list = field(default_factory=list)   # 6 species ids seen at team preview

    # ------------------------------------------------------------------ construction
    @classmethod
    def start(cls, gd: GameData, my_sets: list[PokemonSet], opp_species: list[str],
              my_lead: int = 0, opp_lead: Optional[str] = None, regulation: Optional[str] = None) -> "BattleState":
        me = SideBattle([_own_state(gd, s) for s in my_sets], active=my_lead if my_sets else None)
        opp_team = [MonState(sid, revealed=False) for sid in opp_species]
        st = cls(me=me, opp=SideBattle(opp_team), regulation=regulation, opp_preview=list(opp_species))
        if opp_lead:
            st.set_opp_active(opp_lead)
        return st

    # ------------------------------------------------------------------ updates
    def set_opp_active(self, species_id: str) -> int:
        self._reset_volatile(self.opp.active_mon())
        for i, m in enumerate(self.opp.team):
            if m.species == species_id:
                m.revealed = True
                self.opp.active = i
                return i
        self.opp.team.append(MonState(species_id))
        self.opp.active = len(self.opp.team) - 1
        return self.opp.active

    def set_my_active(self, idx: int):
        if not 0 <= idx < len(self.me.team):
            raise ValueError("invalid team index")
        if self.me.team[idx].fainted:
            raise ValueError("そのポケモンはひんしです")
        self._reset_volatile(self.me.active_mon())
        self.me.active = idx

    @staticmethod
    def _reset_volatile(m: Optional[MonState]):
        if m is not None:
            m.boosts = {k: 0 for k in BOOST_KEYS}
            m.last_move = None

    def reveal(self, side: str, *, move: Optional[str] = None, item: Optional[str] = None,
               ability: Optional[str] = None, item_consumed: bool = False):
        m = (self.opp if side == "opp" else self.me).active_mon()
        if m is None:
            return
        if move:
            if move not in m.moves:
                m.moves.append(move)
            m.last_move = move
        if item:
            m.item, m.item_known = item, True
        if item_consumed:
            m.item_consumed = True
            m.item_known = True
        if ability:
            m.ability, m.ability_known = ability, True

    def snapshot(self) -> dict:
        return json.loads(json.dumps(self.to_dict()))

    def next_turn(self, my_action=None, opp_action=None, events=None, recommendation=None, state_before=None):
        self.log.append(TurnLog(self.turn, my_action, opp_action, list(events or []), recommendation,
                                state_before or self.snapshot()))
        self.turn += 1
        for attr in ("weather_turns", "terrain_turns", "trick_room_turns"):
            v = getattr(self, attr)
            if v is not None:
                v -= 1
                setattr(self, attr, v if v > 0 else None)
                if v <= 0:
                    if attr == "weather_turns":
                        self.weather = None
                    elif attr == "terrain_turns":
                        self.terrain = None
                    else:
                        self.trick_room = False

    # ------------------------------------------------------------------ conversion
    def field_for(self, me_attacking: bool = True) -> Field:
        f = Field(self.weather, self.terrain, self.trick_room, self.gravity,
                  copy.copy(self.me.side), copy.copy(self.opp.side))
        return f if me_attacking else f.swapped()

    def validate(self, gd: GameData) -> list[str]:
        """Consistency warnings (shown to the user; nothing is silently corrected)."""
        w = []
        for name, side in (("自分", self.me), ("相手", self.opp)):
            for m in side.team:
                if m.species not in gd.species:
                    w.append(f"{name}: 不明なポケモン {m.species}")
                if not 0 <= m.hp_pct <= 100:
                    w.append(f"{name}: {m.species} のHP%が範囲外 ({m.hp_pct})")
                for k, v in m.boosts.items():
                    if not -6 <= v <= 6:
                        w.append(f"{name}: {m.species} の{k}ランクが範囲外 ({v})")
                if len(m.moves) > 4:
                    w.append(f"{name}: {m.species} の技が5つ以上登録されています")
                for mv in m.moves:
                    if mv not in gd.moves:
                        w.append(f"{name}: 不明な技 {mv}")
            if side.active is not None and side.active_mon() and side.active_mon().fainted:
                w.append(f"{name}: 場のポケモンがひんしです（交代先を入力してください）")
            if sum(1 for m in side.team if m.mega) > 1:
                w.append(f"{name}: メガシンカが2体以上になっています")
        if len([m for m in self.opp.team if m.revealed]) > 3:
            w.append("相手: 選出は3体のはずですが4体以上が場に出ています")
        return w

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "BattleState":
        def side(x):
            return SideBattle([MonState(**m) for m in x["team"]], x["active"], SideState(**x["side"]), x["mega_used"])
        st = cls(me=side(d["me"]), opp=side(d["opp"]),
                 **{k: d[k] for k in ("weather", "weather_turns", "terrain", "terrain_turns", "trick_room",
                                      "trick_room_turns", "gravity", "turn", "regulation", "opp_preview")})
        st.log = [TurnLog(**t) for t in d.get("log", [])]
        return st


def _own_state(gd: GameData, s: PokemonSet) -> MonState:
    from .stat_calculator import calc_stats
    hp = calc_stats(gd.species[s.species].base_stats, s.sp, s.nature)["hp"]
    return MonState(s.species, 100.0, hp, hp, item=s.item, item_known=True, ability=s.ability, ability_known=True,
                    moves=list(s.moves), nature=s.nature, sp=dict(s.sp or {}))
