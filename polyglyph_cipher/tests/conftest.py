import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from polyglyph.crypto import FAST_ARGON2_FOR_TESTS  # noqa: E402
from polyglyph.identity import Identity  # noqa: E402

FAST = FAST_ARGON2_FOR_TESTS


@pytest.fixture
def alice():
    return Identity.generate("Alice")


@pytest.fixture
def bob():
    return Identity.generate("ボブ")


@pytest.fixture
def mallory():
    return Identity.generate("Mallory")


SAMPLES = {
    "kanji_kana": "暗号化された作業記録を、ひらがな・カタカナ・漢字で検証します。",
    "digits_symbols": "電話 090-1234-5678 / 価格 ¥1,980（税込）！？・「」『』【】〜…",
    "halfwidth_kana": "ﾊﾝｶｸｶﾀｶﾅ ｶﾞｷﾞｸﾞ ﾊﾟﾋﾟﾌﾟ",
    "nfd_dakuten": "がぎぐ",                 # decomposed が ぎ ぐ (must stay decomposed)
    "nfc_dakuten": "がぎぐパピプ",
    "long_vowel_variants": "コーヒー ｰ 〜 ～ ― ‐",
    "ivs_itaiji": "葛\U000E0100城 辻\U000E0101 髙橋 﨑",          # variation selectors / itaiji
    "compat_ideograph": "塚豈",                        # CJK compatibility ideographs (NFC would change them)
    "emoji_zwj": "👨‍👩‍👧‍👦 🏳️‍🌈 👍🏽 🇯🇵",
    "whitespace": " 先頭空白\t タブ\r\nCRLF\n\n空行　全角空白 末尾空白  ",
    "control": "NUL\x00BEL\x07 RTL‮ ZWSP​ BOM﻿",
    "cyrillic_latin": "Привет, мир! йЙёЁ Hello Ωμέγα",
    "empty": "",
}
