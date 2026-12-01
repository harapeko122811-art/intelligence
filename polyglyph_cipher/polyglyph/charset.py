"""Character repertoire of the Polyglyph representation layer.

Every character used in Polyglyph text must satisfy, and :func:`validate`
checks at import time:

* it is a single code point that is unchanged by NFC, NFD, NFKC and NFKD
  (so normalisation by an OS, IME, messenger or file system cannot corrupt it);
* it is typeable with the standard iOS / Android keyboards
  (ASCII, Japanese IME kana/kanji, standard Russian layout);
* it appears in exactly one script group (no duplicates);
* visually confusable pairs across scripts have one member removed
  (see EXCLUDED for the reasons).

The *order* of characters in each group below is the canonical order. The
per-message appearance changes by permuting these tables with a public seed;
see armor.py. None of this is secret and none of it provides security.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

# --- F. Digits ---------------------------------------------------------------
DIGITS = "23456789"

# --- B. Latin -----------------------------------------------------------------
LATIN = "ABCDEFGHJKLMNPQRSTUVWXYZ" "abcdefghijkmnpqrstuvwxyz"

# --- A. Cyrillic (upper case only; letters that look like Latin removed) -------
CYRILLIC = "БГДЖИЛПФЦЧШЩЫЭЮЯ"

# --- C. Hiragana (basic seion only) --------------------------------------------
HIRAGANA = (
    "あいうえお" "かきくけこ" "さしすせそ" "たちつてと" "なにぬねの"
    "はひふほ" "まみむめも" "やゆよ" "らるれろ" "わをん"
)

# --- E. Katakana (basic seion only) ---------------------------------------------
KATAKANA = (
    "アイウオ" "キクケコ" "サシスセソ" "テ" "ナヌネノ"
    "ヒフホ" "マミムメモ" "ヤユヨ" "ラリルレ" "ワヲ"
)

# --- D. Kanji (Japanese school grade 1 and 2 kanji, all Joyo kanji) ------------
_KANJI_G1 = (
    "右雨円王音下火花貝学気九休金空月犬見五口校左三山子四糸字耳七車手出女小上森人水正"
    "生青夕石赤川先早草足村大男竹中虫町天田土二日年白八百文木本名目立力林六"
)
_KANJI_G2 = (
    "引羽雲園遠何科夏家歌画回会海絵外角楽活間丸岩顔汽記帰弓牛魚京強教近兄形計元言原戸古"
    "後語工公広交光考行高黄合谷国黒今才細作算止市矢姉思紙寺自時室社弱首秋週春書少場色食"
    "心新親図数西声星晴切雪船線前組走多体台地池知茶昼長鳥朝直通弟店点電冬当東答頭同道読"
    "内南肉馬売買麦半番父風分聞米歩母方北毎妹明鳴毛門夜野友用曜来里理話"
)
KANJI = _KANJI_G1 + _KANJI_G2

# --- G. ASCII symbols (safe in chat apps, URLs-in-text, HTML, smart punctuation)
SYMBOLS = "!$();=?[]^{}"

# Characters considered and deliberately excluded, with reasons.
EXCLUDED: dict[str, str] = {
    "0 1": "O/o/о・l/I/ー/一 と紛らわしい",
    "I O l o": "1/0/ー と紛らわしい",
    "й Й ё Ё": "NFD で基底文字＋結合記号に分解される（正規化で破損）",
    "А В Е К М Н О Р С Т Х У": "ラテン文字と同形",
    "З": "数字 3 と紛らわしい",
    "Ъ Ь": "互いに・b と紛らわしい",
    "キリル小文字": "大文字と大きさしか違わない字形が多く手書き転記で誤る",
    "が等の濁音・半濁音": "NFD で分解される",
    "ぁ ッ 等の小書き文字": "スマートフォンで入力しにくく、通常字と紛らわしい",
    "へ ヘ": "ひらがな・カタカナが同形",
    "り": "リ と紛らわしい",
    "ツ ン": "シ・ソ と紛らわしい",
    "カ エ ニ ロ タ ハ ト": "漢字 力 工 二 口 夕 八 卜 と同形",
    "チ": "漢字 千 と紛らわしい（千も除外済みだが念のため）",
    "一 十 千 入 玉 太 刀 万 午": "ー/+/チ/人/王/大/力/方/牛 と紛らわしい",
    "' \" `": "iOS のスマート句読点で別文字に変換される",
    "- .": "-- が — に、... が … に自動変換される／長音・文末と紛らわしい",
    "\\": "日本語環境で ¥ と表示される",
    "< > &": "HTML でエスケープ対象",
    "# @": "SNS・チャットでハッシュタグ・メンションとして解釈される",
    "* _ ~ |": "Markdown 装飾として消える／| は l と紛らわしい",
    "+ %": "URL エンコードで変化する",
    ": , /": "区切り文字として予約（: はヘッダ区切り）／チャットでのコマンド解釈",
    "空白・改行": "折り返しで挿入されるため復号時に無視する",
}


@dataclass(frozen=True)
class ScriptGroup:
    key: str          # short identifier
    name_ja: str      # Japanese display name
    chars: str        # canonical order

    @property
    def radix(self) -> int:
        return len(self.chars)


GROUPS: tuple[ScriptGroup, ...] = (
    ScriptGroup("cyr", "キリル文字", CYRILLIC),
    ScriptGroup("lat", "ラテン文字", LATIN),
    ScriptGroup("hira", "ひらがな", HIRAGANA),
    ScriptGroup("kanji", "漢字", KANJI),
    ScriptGroup("kata", "カタカナ", KATAKANA),
    ScriptGroup("digit", "数字", DIGITS),
    ScriptGroup("sym", "記号", SYMBOLS),
)

ALL_CHARS: str = "".join(g.chars for g in GROUPS)
ALL_CHAR_SET: frozenset[str] = frozenset(ALL_CHARS)

# Header separator; never part of any group.
HEADER_SEPARATOR = ":"
WHITESPACE_IGNORED = frozenset(" \t\r\n　 ​﻿")

_NORMAL_FORMS = ("NFC", "NFD", "NFKC", "NFKD")


def is_normalization_stable(ch: str) -> bool:
    return all(unicodedata.normalize(f, ch) == ch for f in _NORMAL_FORMS)


def validate() -> None:
    """Raise AssertionError if the repertoire violates any invariant."""
    seen: set[str] = set()
    for g in GROUPS:
        assert g.radix >= 2, g.key
        for ch in g.chars:
            assert len(ch) == 1, (g.key, ch)
            assert ch not in seen, f"duplicate character {ch!r}"
            seen.add(ch)
            assert is_normalization_stable(ch), f"{ch!r} (U+{ord(ch):04X}) not normalization-stable"
            assert unicodedata.category(ch)[0] in "LNPS", ch  # no marks, controls, format chars
    assert HEADER_SEPARATOR not in seen
    assert not (seen & WHITESPACE_IGNORED)
    # Script membership checks (by Unicode name) to guard against typos.
    for ch in CYRILLIC:
        assert unicodedata.name(ch).startswith("CYRILLIC CAPITAL LETTER"), ch
    for ch in LATIN:
        assert unicodedata.name(ch).startswith("LATIN "), ch
    for ch in HIRAGANA:
        assert unicodedata.name(ch).startswith("HIRAGANA LETTER "), ch
        assert "SMALL" not in unicodedata.name(ch), ch
    for ch in KATAKANA:
        assert unicodedata.name(ch).startswith("KATAKANA LETTER "), ch
        assert "SMALL" not in unicodedata.name(ch), ch
    for ch in KANJI:
        assert 0x4E00 <= ord(ch) <= 0x9FFF, ch  # CJK Unified Ideographs (no compatibility ideographs)
    for ch in DIGITS:
        assert ch.isascii() and ch.isdigit(), ch
    for ch in SYMBOLS:
        assert ch.isascii() and not ch.isalnum(), ch


validate()
