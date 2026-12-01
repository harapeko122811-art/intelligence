"""Length-hiding padding applied to plaintext *before* encryption.

Payload layout (all inside the AEAD ciphertext)::

    content_type (1) | length (4, big endian) | data | zero bytes

The total is rounded up with the Padmé scheme (Nikitin et al., PURBs, 2019),
which leaks at most O(log log n) bits of the length, with a 64-byte minimum.
"""

from __future__ import annotations

from .errors import FormatError

MIN_PADDED = 64
CT_TEXT = 0x01      # UTF-8 text
CT_BINARY = 0x02    # opaque bytes
CT_JSON = 0x03      # UTF-8 JSON document (vault records, key files)
_VALID_CT = {CT_TEXT, CT_BINARY, CT_JSON}
MAX_DATA = 2**32 - 1


def padme(length: int) -> int:
    if length < 2:
        return length
    e = length.bit_length() - 1          # floor(log2 L)
    s = e.bit_length()                   # floor(log2 E) + 1
    last_bits = e - s
    mask = (1 << last_bits) - 1
    return (length + mask) & ~mask


def pad(data: bytes, content_type: int) -> bytes:
    if content_type not in _VALID_CT:
        raise ValueError("unknown content type")
    if len(data) > MAX_DATA:
        raise ValueError("data too large")
    body = bytes([content_type]) + len(data).to_bytes(4, "big") + data
    target = max(MIN_PADDED, padme(len(body)))
    return body + b"\x00" * (target - len(body))


def unpad(padded: bytes) -> tuple[int, bytes]:
    if len(padded) < 5:
        raise FormatError("padded payload too short")
    ctype = padded[0]
    if ctype not in _VALID_CT:
        raise FormatError("unknown content type")
    n = int.from_bytes(padded[1:5], "big")
    if 5 + n > len(padded):
        raise FormatError("length field exceeds payload")
    if any(padded[5 + n:]):
        raise FormatError("non-zero padding")
    return ctype, padded[5:5 + n]
