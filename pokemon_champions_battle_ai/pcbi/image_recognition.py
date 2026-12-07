"""Screenshot reading (image_recognition).

Pipeline: quality check → preprocessing (OpenCV) → OCR (Tesseract jpn+eng) → dictionary
matching against the game data (species / moves / items / abilities, Japanese and English)
→ structured *candidates*.

Principles (from the project brief)
* Nothing read from an image is applied automatically: every field comes back with
  ``status="未確定"`` (unconfirmed), its confidence and the raw OCR text, and is applied to
  the battle state only after the user confirms / edits it (:func:`apply_confirmed`).
* Blurry, tiny or dark images are refused instead of guessed (:func:`assess_quality`).
* Fields that could not be read keep the previous turn's value (merge, never overwrite with
  blanks).

Known limits (documented in TECHNICAL_NOTES.md)
* Sprites / icons are not recognised (team preview shows sprites) – species are read from
  text only (HUD name, battle messages). Nicknames cannot be mapped to species.
* Stat stages are not displayed as text in the HUD and are not read.
* Screen layouts are configurable (``LayoutProfile``); the default only assumes
  "opponent = upper half, me = lower half" and is not tuned to a verified layout.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .gamedata import GameData

try:  # optional heavy deps: the module stays importable without them
    import cv2
except Exception:  # pragma: no cover
    cv2 = None
try:
    import pytesseract
except Exception:  # pragma: no cover
    pytesseract = None

MIN_WIDTH = 480
BLUR_THRESHOLD = 60.0          # variance of the Laplacian below this = too blurry
DARK_THRESHOLD = 25.0          # mean brightness
MATCH_THRESHOLD = 0.72
UNCONFIRMED = "未確定"

STATUS_WORDS = {"まひ": "par", "やけど": "brn", "もうどく": "tox", "どく": "psn", "ねむり": "slp", "こおり": "frz",
                "PAR": "par", "BRN": "brn", "PSN": "psn", "TOX": "tox", "SLP": "slp", "FRZ": "frz"}
WEATHER_MSG = [("日差しが", "Sun"), ("ひざしが", "Sun"), ("雨が", "Rain"), ("あめが", "Rain"),
               ("砂あらし", "Sand"), ("すなあらし", "Sand"), ("雪が", "Snow"), ("ゆきが", "Snow")]
TERRAIN_WORDS = {"エレキフィールド": "Electric", "グラスフィールド": "Grassy", "サイコフィールド": "Psychic",
                 "ミストフィールド": "Misty"}


# ------------------------------------------------------------------------------ data classes
@dataclass
class Quality:
    ok: bool
    width: int
    height: int
    blur: float
    brightness: float
    reasons: list = field(default_factory=list)


@dataclass
class OcrLine:
    text: str
    conf: float
    box: tuple                  # x0, y0, x1, y1 in pixels
    cy: float                   # relative vertical centre (0 top … 1 bottom)
    cx: float
    alts: list = field(default_factory=list)   # alternative readings (line re-OCR)


@dataclass
class ReadField:
    key: str                    # e.g. "opp.species", "me.hp_pct", "opp.move", "weather"
    value: object
    confidence: float
    raw: str
    status: str = UNCONFIRMED
    note: str = ""


@dataclass
class Recognition:
    quality: Quality
    fields: list
    lines: list
    warnings: list

    def get(self, key: str) -> list:
        return [f for f in self.fields if f.key == key]


@dataclass
class LayoutProfile:
    """Screen regions as fractions (x0, y0, x1, y1). ``None`` = whole image."""
    name: str = "既定（上=相手／下=自分・未検証）"
    opp_region: tuple = (0.0, 0.0, 1.0, 0.5)
    my_region: tuple = (0.0, 0.5, 1.0, 1.0)
    message_region: Optional[tuple] = None


# ------------------------------------------------------------------------------ helpers
def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s or "")
    s = re.sub(r"[\s・･\._'’]", "", s)
    s = re.sub(r"[－‐\-]", "ー", s)
    # hiragana -> katakana for matching (OCR mixes them)
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in s).lower()


def load_image(data) -> np.ndarray:
    """Accepts a path, bytes or a numpy array; returns a BGR array."""
    if isinstance(data, np.ndarray):
        return data
    if cv2 is None:
        raise RuntimeError("OpenCV がインストールされていません")
    if isinstance(data, (bytes, bytearray)):
        arr = np.frombuffer(data, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    else:
        img = cv2.imread(str(data), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("画像を読み込めませんでした")
    return img


def assess_quality(img: np.ndarray) -> Quality:
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    bright = float(gray.mean())
    reasons = []
    if w < MIN_WIDTH:
        reasons.append(f"解像度が低すぎます（幅 {w}px < {MIN_WIDTH}px）")
    if blur < BLUR_THRESHOLD:
        reasons.append(f"画像がぼやけています（鮮明度 {blur:.0f} < {BLUR_THRESHOLD:.0f}）")
    if bright < DARK_THRESHOLD:
        reasons.append("画像が暗すぎます")
    return Quality(not reasons, w, h, round(blur, 1), round(bright, 1), reasons)


def preprocess(img: np.ndarray) -> list[np.ndarray]:
    """Two binarised variants (dark-on-light and light-on-dark text), upscaled when small."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    h, w = gray.shape
    if w < 1600:
        f = 1600 / w
        gray = cv2.resize(gray, (int(w * f), int(h * f)), interpolation=cv2.INTER_CUBIC)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    _, th = cv2.threshold(clahe, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    variants = [th]
    if th.mean() < 127:  # mostly dark -> text probably light
        variants = [255 - th, th]
    else:
        variants = [th, 255 - th]
    return variants


def ocr_lines(img: np.ndarray, lang: str = "jpn+eng") -> list[OcrLine]:
    if pytesseract is None:
        raise RuntimeError("pytesseract / Tesseract がインストールされていません")
    H, W = img.shape[:2]
    best: list[OcrLine] = []
    best_score = -1.0
    for v in preprocess(img):
        sh, sw = v.shape[:2]
        sx, sy = W / sw, H / sh
        d = pytesseract.image_to_data(v, lang=lang, config="--psm 11", output_type=pytesseract.Output.DICT)
        groups: dict = {}
        for i, txt in enumerate(d["text"]):
            t = (txt or "").strip()
            if not t:
                continue
            conf = float(d["conf"][i])
            if conf < 0:
                continue
            k = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
            groups.setdefault(k, []).append((d["left"][i], d["top"][i], d["width"][i], d["height"][i], t, conf))
        lines = []
        for ws in groups.values():
            ws.sort(key=lambda x: x[0])
            x0 = min(x[0] for x in ws)
            y0 = min(x[1] for x in ws)
            x1 = max(x[0] + x[2] for x in ws)
            y1 = max(x[1] + x[3] for x in ws)
            text = _join(ws)
            conf = sum(x[5] for x in ws) / len(ws)
            box = (int(x0 * sx), int(y0 * sy), int(x1 * sx), int(y1 * sy))
            lines.append(OcrLine(text, conf, box, (box[1] + box[3]) / 2 / H, (box[0] + box[2]) / 2 / W))
        score = sum(l.conf * len(l.text) for l in lines)
        if score > best_score:
            best, best_score = lines, score
    best.sort(key=lambda l: (round(l.cy, 2), l.cx))
    for ln in best:
        if "の" in ln.text or "!" in ln.text or "！" in ln.text:
            x0, y0, x1, y1 = ln.box
            pad = max(4, (y1 - y0) // 3)
            crop = img[max(0, y0 - pad):min(H, y1 + pad), max(0, x0 - pad):min(W, x1 + pad)]
            if crop.size:
                # Japanese-only model reads short hiragana far better than jpn+eng
                txt, conf = _ocr_single_line(crop, "jpn")
                if txt:
                    ln.alts.append((txt, conf))
    return best


def _ocr_single_line(crop: np.ndarray, lang: str) -> tuple[str, float]:
    v = preprocess(crop)[0]
    d = pytesseract.image_to_data(v, lang=lang, config="--psm 7", output_type=pytesseract.Output.DICT)
    ws = [(d["left"][i], d["top"][i], d["width"][i], d["height"][i], t.strip(), float(d["conf"][i]))
          for i, t in enumerate(d["text"]) if t.strip() and float(d["conf"][i]) >= 0]
    if not ws:
        return "", 0.0
    ws.sort(key=lambda x: x[0])
    # keep the spaces between Japanese words: battle messages are "相手の ガブリアスの じしん！"
    return " ".join(x[4] for x in ws), sum(x[5] for x in ws) / len(ws)


def _join(ws) -> str:
    """Join word boxes; Japanese words are joined without spaces, latin/digits with one."""
    out = ""
    for x in ws:
        t = x[4]
        if out and (re.match(r"[A-Za-z0-9]", t[0]) and re.match(r"[A-Za-z0-9.%/]", out[-1])):
            out += " "
        out += t
    return out


# ------------------------------------------------------------------------------ lexicon
class Lexicon:
    """Fuzzy dictionary of game names (Japanese + English)."""

    def __init__(self, gd: GameData):
        self.gd = gd
        self.entries: dict[str, list] = {"species": [], "move": [], "item": [], "ability": []}
        for sp in gd.species.values():
            if sp.battle_only and not sp.is_mega:
                continue
            for n in (sp.name_ja, sp.name_en):
                if n:
                    self.entries["species"].append((_norm(n), sp.id, n))
        for m in gd.moves.values():
            if m.is_legal:
                for n in (m.name_ja, m.name_en):
                    if n:
                        self.entries["move"].append((_norm(n), m.id, n))
        for it in gd.items.values():
            for n in (it.name_ja, it.name_en):
                if n:
                    self.entries["item"].append((_norm(n), it.id, n))
        for a in gd.abilities.values():
            for n in (a.name_ja, a.name_en):
                if n:
                    self.entries["ability"].append((_norm(n), a.id, n))
        self._exact = {k: {e[0]: e for e in v} for k, v in self.entries.items()}

    def match(self, kind: str, text: str, threshold: float = MATCH_THRESHOLD) -> Optional[tuple[str, float, str]]:
        q = _norm(text)
        if not q:
            return None
        e = self._exact[kind].get(q)
        if e:
            return e[1], 1.0, e[2]
        best, score = None, 0.0
        for n, i, disp in self.entries[kind]:
            if abs(len(n) - len(q)) > max(2, len(q) // 2):
                continue
            r = difflib.SequenceMatcher(None, q, n).ratio()
            if r > score:
                best, score = (i, disp), r
        if best and score >= threshold:
            return best[0], round(score, 3), best[1]
        return None

    def find_in(self, kind: str, text: str, threshold: float = MATCH_THRESHOLD) -> Optional[tuple[str, float, str]]:
        """Best name of ``kind`` contained in a longer OCR line (substring or fuzzy window)."""
        q = _norm(text)
        best = None
        for n, i, disp in self.entries[kind]:
            if len(n) >= 2 and n in q:
                if best is None or len(n) > len(_norm(best[2])):
                    best = (i, 1.0, disp)
        if best:
            return best
        for tok in re.split(r"[\s!！?？。、,：:]+", text):
            r = self.match(kind, tok, threshold)
            if r and (best is None or r[1] > best[1]):
                best = r
        return best


# ------------------------------------------------------------------------------ parsing
MSG_RE = re.compile(r"(相手の)?\s*(.+?)の\s*(.+?)\s*[!！]")
HP_ABS_RE = re.compile(r"(\d{1,3})\s*/\s*(\d{1,3})")
HP_PCT_RE = re.compile(r"(\d{1,3})\s*[%％]")


def _side(line: OcrLine, layout: LayoutProfile) -> Optional[str]:
    def inside(r):
        return r and r[0] <= line.cx <= r[2] and r[1] <= line.cy <= r[3]
    if inside(layout.opp_region):
        return "opp"
    if inside(layout.my_region):
        return "me"
    return None


def parse(lines: list[OcrLine], lex: Lexicon, layout: Optional[LayoutProfile] = None) -> tuple[list, list]:
    layout = layout or LayoutProfile()
    fields: list[ReadField] = []
    warnings: list[str] = []
    for ln in lines:
        t = ln.text
        conf = ln.conf / 100
        # battle messages: "相手の ガブリアスの じしん！" (try every reading of the line)
        msg = None
        for cand, cconf in [(t, ln.conf)] + list(ln.alts):
            c2 = re.sub(r"(?<=[^\x00-\x7f])\s+(?=[^\x00-\x7f!])", "", cand)
            mm = MSG_RE.search(c2)
            if not (mm or "相手の" in c2):
                continue
            side_ = "opp" if (mm and mm.group(1)) or "相手の" in c2 else "me"
            sp_txt = mm.group(2) if mm else c2.split("相手の", 1)[1]
            sp_ = lex.match("species", sp_txt) or lex.find_in("species", sp_txt)
            mv_ = lex.match("move", mm.group(3)) if (mm and sp_) else None
            score = (sp_ is not None) + (mv_ is not None)
            if sp_ and (msg is None or score > msg[0]):
                msg = (score, side_, sp_, mv_, cand, cconf / 100, bool(mm))
        if msg:
            _, msg_side, sp, mv, raw, mconf, had_re = msg
            fields.append(ReadField(f"{msg_side}.species", sp[0], round(mconf * sp[1], 3), raw, note="技メッセージ"))
            if mv:
                fields.append(ReadField(f"{msg_side}.move", mv[0], round(mconf * mv[1], 3), raw,
                                        note=f"{sp[2]}の{mv[2]}"))
            elif had_re:
                warnings.append(f"技名を読み取れませんでした: 「{raw}」")
            continue
        m = None
        # weather / terrain messages
        for kw, w in WEATHER_MSG:
            if kw in t:
                fields.append(ReadField("weather", w, round(conf, 3), t))
                break
        for kw, tr in TERRAIN_WORDS.items():
            if kw in t:
                fields.append(ReadField("terrain", tr, round(conf, 3), t))
        side = _side(ln, layout)
        sp = lex.find_in("species", t)
        if sp and side:
            fields.append(ReadField(f"{side}.species", sp[0], round(conf * sp[1], 3), t, note="HUD"))
        ha = HP_ABS_RE.search(t)
        if ha and side:
            cur, mx = int(ha.group(1)), int(ha.group(2))
            if 0 <= cur <= mx and mx > 0:
                fields.append(ReadField(f"{side}.hp_abs", (cur, mx), round(conf, 3), t))
                fields.append(ReadField(f"{side}.hp_pct", round(100 * cur / mx, 1), round(conf, 3), t,
                                        note="実数値から計算"))
            else:
                warnings.append(f"HP表記が不整合のため無視: {t}")
        else:
            hp = HP_PCT_RE.search(t)
            if hp and side:
                v = int(hp.group(1))
                if 0 <= v <= 100:
                    fields.append(ReadField(f"{side}.hp_pct", float(v), round(conf, 3), t))
                else:
                    warnings.append(f"HP%が範囲外のため無視: {t}")
        for kw, stt in STATUS_WORDS.items():
            if kw in t and side and not m:
                fields.append(ReadField(f"{side}.status", stt, round(conf * 0.8, 3), t))
                break
        if "Lv" in t and side:
            lv = re.search(r"Lv\.?\s*(\d{1,3})", t)
            if lv and int(lv.group(1)) != 50:
                warnings.append(f"レベル表示が {lv.group(1)} と読めました（誤読の可能性あり：レベル50固定ルール）")
    fields = _dedupe(fields)
    for f in fields:
        if f.confidence < 0.5:
            f.note = (f.note + " / " if f.note else "") + "信頼度低：要確認"
    return fields, warnings


def _dedupe(fields: list[ReadField]) -> list[ReadField]:
    best: dict = {}
    for f in fields:
        k = (f.key, str(f.value))
        if k not in best or f.confidence > best[k].confidence:
            best[k] = f
    return list(best.values())


def recognize(gd: GameData, image, layout: Optional[LayoutProfile] = None, lex: Optional[Lexicon] = None,
              force: bool = False) -> Recognition:
    """Read a battle screenshot. Returns unconfirmed candidates; refuses low-quality images
    unless ``force`` (the refusal reasons are still reported)."""
    img = load_image(image)
    q = assess_quality(img)
    if not q.ok and not force:
        return Recognition(q, [], [], ["画像品質が不十分なため読み取りを中止しました。手動入力してください。"] + q.reasons)
    lex = lex or Lexicon(gd)
    lines = ocr_lines(img)
    fields, warnings = parse(lines, lex, layout)
    if not fields:
        warnings.append("読み取れた項目がありません（手動入力してください）")
    keys = {}
    for f in fields:
        keys.setdefault(f.key, set()).add(str(f.value))
    for k, vs in keys.items():
        if len(vs) > 1 and k.endswith(("species", "hp_pct")):
            warnings.append(f"{k} の候補が複数あります（{', '.join(sorted(vs))}）：正しいものを選択してください")
    if not q.ok:
        warnings = q.reasons + warnings
    return Recognition(q, fields, lines, warnings)


# ------------------------------------------------------------------------------ apply
def apply_confirmed(state, confirmed: list[ReadField]) -> list[str]:
    """Apply user-confirmed fields to a BattleState. Fields not present keep their previous
    value. Returns a log of the changes."""
    log = []
    for f in confirmed:
        if f.status != "確定":
            continue
        if f.key in ("weather", "terrain"):
            setattr(state, f.key, f.value)
            log.append(f"{f.key} = {f.value}")
            continue
        side_name, attr = f.key.split(".", 1)
        side = state.opp if side_name == "opp" else state.me
        if attr == "species":
            if side_name == "opp":
                state.set_opp_active(f.value)
            else:
                idx = next((i for i, m in enumerate(side.team) if m.species == f.value), None)
                if idx is None:
                    log.append(f"自分のチームに {f.value} がいないため無視")
                    continue
                state.set_my_active(idx)
            log.append(f"{side_name} 場: {f.value}")
            continue
        mon = side.active_mon()
        if mon is None:
            log.append(f"{side_name} の場のポケモンが未設定のため {attr} を無視")
            continue
        if attr == "hp_pct":
            mon.set_hp(pct=float(f.value))
        elif attr == "hp_abs":
            cur, mx = f.value
            if mon.max_hp and mon.max_hp != mx:
                log.append(f"最大HP不一致（登録 {mon.max_hp} / 画像 {mx}）：型の登録を確認してください")
            mon.max_hp = mon.max_hp or mx
            mon.set_hp(abs_hp=cur)
        elif attr == "status":
            mon.status = f.value
        elif attr == "move":
            state.reveal(side_name, move=f.value)
        log.append(f"{side_name}.{attr} = {f.value}")
    return log
