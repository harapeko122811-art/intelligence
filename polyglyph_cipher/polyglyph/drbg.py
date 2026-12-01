"""Deterministic pseudo-random stream from a *public* seed.

Used only by the representation layer (table permutation, script schedule,
block transposition) so that encoder and decoder derive the same choices.
It is NOT used for any secret value: all keys, salts and nonces come from
``os.urandom`` / ``secrets`` via the ``cryptography`` library.
"""

from __future__ import annotations

import hashlib


class SeedStream:
    """SHA-256 in counter mode: block_i = SHA256(label || 0x00 || seed || i)."""

    def __init__(self, seed: bytes, label: str) -> None:
        self._prefix = label.encode("ascii") + b"\x00" + bytes(seed)
        self._counter = 0
        self._buf = b""

    def read(self, n: int) -> bytes:
        while len(self._buf) < n:
            block = hashlib.sha256(self._prefix + self._counter.to_bytes(8, "big")).digest()
            self._counter += 1
            self._buf += block
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def randbelow(self, n: int) -> int:
        """Uniform integer in [0, n) by rejection sampling (no modulo bias)."""
        if n <= 0:
            raise ValueError("n must be positive")
        if n == 1:
            return 0
        k = (n - 1).bit_length()
        nbytes = (k + 7) // 8
        mask = (1 << k) - 1
        while True:
            r = int.from_bytes(self.read(nbytes), "big") & mask
            if r < n:
                return r

    def permutation(self, n: int) -> list[int]:
        """Fisher-Yates shuffle of range(n)."""
        p = list(range(n))
        for i in range(n - 1, 0, -1):
            j = self.randbelow(i + 1)
            p[i], p[j] = p[j], p[i]
        return p
