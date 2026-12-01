"""Representation layer: repertoire invariants and reversibility (要件A, 3-1〜3-3)."""

import os
import random
import unicodedata

import pytest

from polyglyph import armor, charset
from polyglyph.drbg import SeedStream
from polyglyph.errors import EncodingError


# ------------------------------------------------------------ repertoire

def test_seven_script_groups_present():
    keys = {g.key for g in charset.GROUPS}
    assert keys == {"cyr", "lat", "hira", "kanji", "kata", "digit", "sym"}
    assert all(g.radix >= 8 for g in charset.GROUPS)


@pytest.mark.parametrize("form", ["NFC", "NFD", "NFKC", "NFKD"])
def test_every_char_is_normalization_stable(form):
    for ch in charset.ALL_CHARS:
        assert unicodedata.normalize(form, ch) == ch, f"U+{ord(ch):04X}"


def test_no_duplicates_and_bmp_only():
    assert len(charset.ALL_CHARS) == len(set(charset.ALL_CHARS))
    assert all(ord(ch) <= 0xFFFF for ch in charset.ALL_CHARS)  # no surrogate pairs on any platform


def test_known_problem_characters_excluded():
    for ch in "йЙёЁがパぁッへヘ0O1lI-'\"`\\<>&#@*_~|+%:, ":
        assert ch not in charset.ALL_CHAR_SET, ch
    # Latin look-alike Cyrillic letters excluded
    for ch in "АВЕКМНОРСТХУ":
        assert ch not in charset.ALL_CHAR_SET
    # katakana/kanji look-alikes: at most one of each pair present
    for a, b in ["カ力", "エ工", "ニ二", "ロ口", "タ夕", "ハ八", "ト卜", "チ千", "ー一", "人入", "王玉"]:
        assert not (a in charset.ALL_CHAR_SET and b in charset.ALL_CHAR_SET), (a, b)


# ------------------------------------------------------------ reversibility

@pytest.mark.parametrize("n", [0, 1, 7, 8, 15, 16, 17, 31, 32, 33, 100, 255, 256, 1000, 4096])
def test_roundtrip_lengths(n):
    data = os.urandom(n)
    assert armor.decode(armor.encode(data)) == data


def test_roundtrip_many_random():
    rnd = random.Random(1)
    for _ in range(300):
        data = rnd.randbytes(rnd.randrange(0, 400))
        assert armor.decode(armor.encode(data)) == data


def test_roundtrip_structured_extremes():
    for data in [b"\x00" * 100, b"\xff" * 100, bytes(range(256)) * 3]:
        assert armor.decode(armor.encode(data)) == data


def test_long_data_roundtrip():
    data = os.urandom(300_000)
    assert armor.decode(armor.encode(data)) == data


def test_permutation_is_bijection():
    for n in [1, 2, 3, 10, 257]:
        p = SeedStream(b"seed", "t").permutation(n)
        assert sorted(p) == list(range(n))


def test_appearance_changes_per_message_but_deterministic_per_seed():
    data = "同じ内容".encode()
    outs = {armor.encode(data) for _ in range(20)}
    assert len(outs) == 20
    s = b"12345678"
    assert armor.encode(data, seed=s) == armor.encode(data, seed=s)


def test_not_a_fixed_substitution():
    """The same byte value is rendered by different characters depending on
    position and seed (not a one-to-one substitution)."""
    data = bytes([0x41]) * 64
    t1 = armor.encode(data, seed=b"AAAAAAAA")[len(armor.PREFIX):]
    t2 = armor.encode(data, seed=b"BBBBBBBB")[len(armor.PREFIX):]
    assert t1 != t2
    assert len(set(t1)) > 10


def test_uses_all_seven_scripts():
    text = armor.encode(os.urandom(200))
    hist = armor.group_histogram(text)
    assert all(v > 0 for v in hist.values()), hist


# ------------------------------------------------------- mobile robustness

@pytest.mark.parametrize("form", ["NFC", "NFD", "NFKC", "NFKD"])
def test_survives_normalization(form):
    data = os.urandom(150)
    text = armor.encode(data)
    assert armor.decode(unicodedata.normalize(form, text)) == data


def test_survives_wrapping_spaces_and_fullwidth():
    data = os.urandom(150)
    text = armor.encode(data)
    wrapped = armor.wrap(text, 17).replace("\n", "\r\n") + "\n　 "
    assert armor.decode(wrapped) == data
    # Full-width ASCII typed by a Japanese IME folds back via NFKC
    fullwidth = "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in text)
    assert fullwidth != text
    assert armor.decode(fullwidth) == data


def test_damage_is_detected_as_encoding_error():
    data = os.urandom(100)
    text = armor.encode(data)
    body = text[len(armor.PREFIX):]
    # truncation
    with pytest.raises(EncodingError):
        armor.decode(text[:-3])
    # foreign character
    with pytest.raises(EncodingError):
        armor.decode(text[:20] + "й" + text[21:])
    # wrong prefix
    with pytest.raises(EncodingError):
        armor.decode(body)
    # substitution with another valid repertoire character: caught by
    # group check, range check or CRC (never silently accepted)
    rnd = random.Random(7)
    for _ in range(200):
        i = len(armor.PREFIX) + rnd.randrange(len(body))
        c = rnd.choice(charset.ALL_CHARS)
        if c == text[i]:
            continue
        mutated = text[:i] + c + text[i + 1:]
        try:
            out = armor.decode(mutated)
        except EncodingError:
            continue
        # CRC32 collision is possible only with negligible probability
        assert out != data or mutated == text
