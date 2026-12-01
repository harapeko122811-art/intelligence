"""Recovery codes: 256-bit random keys written down on paper.

Format: Crockford Base32 of (key(32) | SHA-256("polyglyph/v1/recovery" | key)[:4]),
grouped by 5 characters with "-". ASCII only, case-insensitive, and the
confusable letters I/L/O are folded to 1/1/0 on input (Crockford rules).
"""

from __future__ import annotations

import hashlib
import hmac
import os
import unicodedata

from .errors import FormatError

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_DECODE = {ch: i for i, ch in enumerate(_ALPHABET)}
_DECODE.update({"O": 0, "I": 1, "L": 1})
KEY_LEN = 32
_CHECK_LEN = 4


def _checksum(key: bytes) -> bytes:
    return hashlib.sha256(b"polyglyph/v1/recovery" + key).digest()[:_CHECK_LEN]


def generate() -> tuple[bytes, str]:
    key = os.urandom(KEY_LEN)
    return key, encode(key)


def encode(key: bytes) -> str:
    raw = key + _checksum(key)
    n = int.from_bytes(raw, "big")
    nchars = (len(raw) * 8 + 4) // 5
    chars = []
    for _ in range(nchars):
        n, d = divmod(n, 32)
        chars.append(_ALPHABET[d])
    s = "".join(reversed(chars))
    return "-".join(s[i:i + 5] for i in range(0, len(s), 5))


def decode(code: str) -> bytes:
    code = unicodedata.normalize("NFKC", code).upper()
    digits = [ch for ch in code if ch not in " -\t\r\n"]
    total = KEY_LEN + _CHECK_LEN
    if len(digits) != (total * 8 + 4) // 5:
        raise FormatError("回復コードの文字数が違います")
    n = 0
    for ch in digits:
        if ch not in _DECODE:
            raise FormatError(f"回復コードに使えない文字 {ch!r} があります")
        n = n * 32 + _DECODE[ch]
    if n >> (total * 8):
        raise FormatError("回復コードが不正です")
    raw = n.to_bytes(total, "big")
    key, check = raw[:KEY_LEN], raw[KEY_LEN:]
    if not hmac.compare_digest(_checksum(key), check):
        raise FormatError("回復コードのチェックサムが一致しません（書き写し間違いの可能性）")
    return key
