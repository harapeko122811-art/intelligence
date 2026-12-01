"""Polyglyph representation layer: bytes <-> mixed-script text.

THIS IS AN ENCODING, NOT ENCRYPTION. Every step is public and keyless; its
purpose is a distinctive, normalisation-safe, smartphone-typeable text form.
Confidentiality and integrity come exclusively from crypto.py.

Text layout::

    "PG1:" <header chars> <body chars>

* header = 8-byte public *style seed*, encoded with the fixed (seed = b"")
  tables and schedule.
* body = frame encoded with tables/schedule derived from the style seed::

      frame = len(data) (4) | data | CRC32(len|data) (4) | zero pad to 16n

  1. 配列変換: the 16-byte blocks of the frame are reordered by a
     seed-derived permutation (inverse applied on decode).
  2. 複合変換: each block is read as a big-endian integer and written in
     *mixed radix*: character position i uses script group S(i) (one of the
     seven groups, chosen by the seed stream) and that group's
     seed-permuted table, so the radix varies 8..231 from position to
     position. The number of characters per block depends only on the
     schedule, never on the data, so decoding is unambiguous.

Because the seed is fresh per message, the same bytes produce a different
looking text each time; and because the AEAD output is itself random, the
same plaintext never repeats anyway.
"""

from __future__ import annotations

import os
import unicodedata
import zlib

from . import charset
from .drbg import SeedStream
from .errors import EncodingError

PREFIX = "PG1" + charset.HEADER_SEPARATOR
SEED_LEN = 8
BLOCK = 16
MAX_TEXT_CHARS = 64 * 1024 * 1024
_GROUPS = charset.GROUPS


class _Codec:
    """Tables and schedule for one style seed."""

    def __init__(self, seed: bytes) -> None:
        tstream = SeedStream(seed, "polyglyph/armor/tables/v1")
        self.tables: list[str] = []
        self.lookup: list[dict[str, int]] = []
        for g in _GROUPS:
            perm = tstream.permutation(g.radix)
            table = "".join(g.chars[k] for k in perm)
            self.tables.append(table)
            self.lookup.append({ch: d for d, ch in enumerate(table)})
        self._sstream = SeedStream(seed, "polyglyph/armor/schedule/v1")
        self._schedule: list[int] = []

    def group_at(self, pos: int) -> int:
        while len(self._schedule) <= pos:
            self._schedule.append(self._sstream.randbelow(len(_GROUPS)))
        return self._schedule[pos]

    def digits_for(self, nbytes: int, pos: int) -> int:
        bound = 1 << (8 * nbytes)
        prod, count = 1, 0
        while prod < bound:
            prod *= _GROUPS[self.group_at(pos + count)].radix
            count += 1
        return count

    def encode_block(self, block: bytes, pos: int) -> tuple[str, int]:
        n = int.from_bytes(block, "big")
        count = self.digits_for(len(block), pos)
        out = []
        for k in range(count):
            g = self.group_at(pos + k)
            n, d = divmod(n, _GROUPS[g].radix)
            out.append(self.tables[g][d])
        assert n == 0
        return "".join(out), pos + count

    def decode_block(self, text: str, start: int, nbytes: int) -> tuple[bytes, int]:
        count = self.digits_for(nbytes, start)
        if start + count > len(text):
            raise EncodingError("暗号文が途中で切れています（文字数が不足）")
        n, mult = 0, 1
        for k in range(count):
            pos = start + k
            g = self.group_at(pos)
            ch = text[pos]
            d = self.lookup[g].get(ch)
            if d is None:
                expected = _GROUPS[g].name_ja
                raise EncodingError(
                    f"{pos + 1}文字目の {ch!r} が不正です（この位置は{expected}である必要があります）。"
                    "コピー時の欠落・挿入・変換を確認してください")
            n += d * mult
            mult *= _GROUPS[g].radix
        if n >> (8 * nbytes):
            raise EncodingError(f"{start + 1}文字目付近のブロック値が範囲外です（文字の破損）")
        return n.to_bytes(nbytes, "big"), start + count


_HEADER_CODEC = _Codec(b"")


def normalize_input(text: str) -> str:
    """NFKC-fold (full-width ASCII etc.) and drop all whitespace / zero-width
    characters. Safe because every repertoire character is NFKC-invariant."""
    text = unicodedata.normalize("NFKC", text)
    return "".join(ch for ch in text if not ch.isspace() and ch not in charset.WHITESPACE_IGNORED)


def encode(data: bytes, *, seed: bytes | None = None) -> str:
    if seed is None:
        seed = os.urandom(SEED_LEN)  # appearance only; not a secret
    if len(seed) != SEED_LEN:
        raise ValueError("seed must be 8 bytes")
    if len(data) > 2**32 - 1:
        raise ValueError("data too large")
    head = len(data).to_bytes(4, "big") + data
    frame = head + zlib.crc32(head).to_bytes(4, "big")
    frame += b"\x00" * (-len(frame) % BLOCK)
    blocks = [frame[i:i + BLOCK] for i in range(0, len(frame), BLOCK)]
    perm = SeedStream(seed, "polyglyph/armor/transpose/v1").permutation(len(blocks))
    shuffled = [blocks[perm[i]] for i in range(len(blocks))]

    header, _ = _HEADER_CODEC.encode_block(seed, 0)
    codec = _Codec(seed)
    parts, pos = [], 0
    for b in shuffled:
        s, pos = codec.encode_block(b, pos)
        parts.append(s)
    return PREFIX + header + "".join(parts)


def decode(text: str) -> bytes:
    text = normalize_input(text)
    if len(text) > MAX_TEXT_CHARS:
        raise EncodingError("暗号文が長すぎます")
    if not text.startswith(PREFIX):
        raise EncodingError(f"Polyglyph 暗号文ではありません（先頭が {PREFIX!r} ではありません）")
    text = text[len(PREFIX):]
    seed, pos = _HEADER_CODEC.decode_block(text, 0, SEED_LEN)
    body = text[pos:]
    codec = _Codec(seed)
    shuffled, p = [], 0
    while p < len(body):
        b, p = codec.decode_block(body, p, BLOCK)
        shuffled.append(b)
    if not shuffled:
        raise EncodingError("本文がありません")
    perm = SeedStream(seed, "polyglyph/armor/transpose/v1").permutation(len(shuffled))
    blocks: list[bytes] = [b""] * len(shuffled)
    for i, b in enumerate(shuffled):
        blocks[perm[i]] = b
    frame = b"".join(blocks)
    n = int.from_bytes(frame[:4], "big")
    if 4 + n + 4 > len(frame):
        raise EncodingError("長さ情報が不正です（文字の破損）")
    head = frame[:4 + n]
    crc = int.from_bytes(frame[4 + n:8 + n], "big")
    if zlib.crc32(head) != crc:
        raise EncodingError("チェックサム不一致：コピー・転送中に暗号文が破損しています")
    if any(frame[8 + n:]) or len(frame) - (8 + n) >= BLOCK:
        raise EncodingError("末尾の詰め物が不正です（文字の破損）")
    return frame[4:4 + n]


def wrap(text: str, width: int = 40) -> str:
    """Insert line breaks for display; decode() ignores them."""
    if width <= 0:
        return text
    return "\n".join(text[i:i + width] for i in range(0, len(text), width))


def group_histogram(text: str) -> dict[str, int]:
    """Count characters per script group (for tests / display)."""
    text = normalize_input(text)
    if text.startswith(PREFIX):
        text = text[len(PREFIX):]
    owner = {ch: g.key for g in _GROUPS for ch in g.chars}
    hist = {g.key: 0 for g in _GROUPS}
    for ch in text:
        if ch in owner:
            hist[owner[ch]] += 1
    return hist
