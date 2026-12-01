"""Identity keys, public key cards, fingerprints and the encrypted key store.

An identity is a pair of independently generated keys (CSPRNG via
``cryptography``):

* Ed25519 signing key   — signs the public card and the contact list
* X25519 agreement key  — used for per-message key agreement

Public card (binary, then Polyglyph-armored)::

    "PGC" | ver=1 | name_len(1) | name(UTF-8) | ed_pub(32) | x_pub(32) |
    created(8) | Ed25519 signature(64) over "polyglyph/v1/card" + all previous bytes

Fingerprint = SHA-256("polyglyph/v1/fp" | ed_pub | x_pub)[:20], shown as 10
groups of 4 hex digits. It MUST be compared over an independent channel
(in person, by phone) before trusting a card.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

from . import armor
from .crypto import (DEFAULT_ARGON2, DEFAULT_SUITE, SUITE_NAMES, SUITES, Argon2Params, aead_decrypt,
                     aead_encrypt, argon2id, hkdf_expand)
from .errors import DecryptionError, FormatError, KeyStoreError, TrustError
from .secrets_util import wipe

CARD_MAGIC = b"PGC"
CARD_VERSION = 1
MAX_NAME_BYTES = 64
_RAW = serialization.Encoding.Raw


def _pub_raw(k) -> bytes:
    return k.public_bytes(_RAW, serialization.PublicFormat.Raw)


def _priv_raw(k) -> bytes:
    return k.private_bytes(_RAW, serialization.PrivateFormat.Raw, serialization.NoEncryption())


def compute_fingerprint(ed_pub: bytes, x_pub: bytes) -> str:
    h = hashlib.sha256(b"polyglyph/v1/fp" + ed_pub + x_pub).hexdigest()[:40].upper()
    return " ".join(h[i:i + 4] for i in range(0, 40, 4))


def normalize_fingerprint(fp: str) -> str:
    fp = unicodedata.normalize("NFKC", fp).upper()
    return "".join(ch for ch in fp if ch in "0123456789ABCDEF")


@dataclass(frozen=True)
class PublicCard:
    name: str
    ed_pub: bytes
    x_pub: bytes
    created: int
    signature: bytes

    @property
    def fingerprint(self) -> str:
        return compute_fingerprint(self.ed_pub, self.x_pub)

    @property
    def x25519(self) -> X25519PublicKey:
        return X25519PublicKey.from_public_bytes(self.x_pub)

    @property
    def ed25519(self) -> Ed25519PublicKey:
        return Ed25519PublicKey.from_public_bytes(self.ed_pub)

    def _signed_part(self) -> bytes:
        nb = self.name.encode("utf-8")
        return (CARD_MAGIC + bytes([CARD_VERSION, len(nb)]) + nb + self.ed_pub + self.x_pub
                + self.created.to_bytes(8, "big"))

    def to_bytes(self) -> bytes:
        return self._signed_part() + self.signature

    def to_text(self) -> str:
        return armor.encode(self.to_bytes())

    @classmethod
    def from_bytes(cls, b: bytes) -> "PublicCard":
        if len(b) < 5 or b[:3] != CARD_MAGIC or b[3] != CARD_VERSION:
            raise FormatError("公開鍵カードではありません")
        n = b[4]
        if len(b) != 5 + n + 32 + 32 + 8 + 64:
            raise FormatError("公開鍵カードの長さが不正です")
        try:
            name = b[5:5 + n].decode("utf-8")
        except UnicodeDecodeError:
            raise FormatError("公開鍵カードの名前が不正です") from None
        o = 5 + n
        card = cls(name, b[o:o + 32], b[o + 32:o + 64], int.from_bytes(b[o + 64:o + 72], "big"), b[o + 72:])
        card.verify_self_signature()
        return card

    @classmethod
    def from_text(cls, text: str) -> "PublicCard":
        return cls.from_bytes(armor.decode(text))

    def verify_self_signature(self) -> None:
        try:
            self.ed25519.verify(self.signature, b"polyglyph/v1/card" + self._signed_part())
        except InvalidSignature:
            raise TrustError("公開鍵カードの自己署名が不正です（改ざんの可能性）") from None


class Identity:
    """Private identity. Keep in memory only as long as needed."""

    def __init__(self, name: str, ed: Ed25519PrivateKey, x: X25519PrivateKey, created: int) -> None:
        nb = name.encode("utf-8")
        if not name or len(nb) > MAX_NAME_BYTES:
            raise ValueError(f"name must be 1..{MAX_NAME_BYTES} UTF-8 bytes")
        self.name, self.ed, self.x, self.created = name, ed, x, created

    @classmethod
    def generate(cls, name: str) -> "Identity":
        return cls(name, Ed25519PrivateKey.generate(), X25519PrivateKey.generate(), int(time.time()))

    def public_card(self) -> PublicCard:
        unsigned = PublicCard(self.name, _pub_raw(self.ed.public_key()), _pub_raw(self.x.public_key()),
                              self.created, b"")
        sig = self.ed.sign(b"polyglyph/v1/card" + unsigned._signed_part())
        return PublicCard(unsigned.name, unsigned.ed_pub, unsigned.x_pub, unsigned.created, sig)

    @property
    def fingerprint(self) -> str:
        c = self.public_card()
        return c.fingerprint

    def sign(self, domain: bytes, data: bytes) -> bytes:
        return self.ed.sign(domain + data)

    # ------------------------------------------------------------------ store
    def save(self, path: Path, passphrase: str, params: Argon2Params = DEFAULT_ARGON2,
             suite: int = DEFAULT_SUITE) -> None:
        secret = bytearray(json.dumps({
            "name": self.name, "created": self.created,
            "ed25519": _priv_raw(self.ed).hex(), "x25519": _priv_raw(self.x).hex(),
        }).encode("utf-8"))
        salt, nonce = os.urandom(32), os.urandom(12)
        header = {
            "format": "polyglyph-keystore", "version": 1, "suite": SUITE_NAMES[suite],
            "kdf": {"alg": "argon2id", "m_kib": params.memory_kib, "t": params.iterations,
                    "p": params.lanes, "salt": base64.b64encode(salt).decode()},
            "fingerprint": self.fingerprint,
        }
        aad = _canonical(header)
        kek = argon2id(passphrase, salt, params)
        key = bytearray(hkdf_expand(bytes(kek), b"polyglyph/v1/keystore", 32))
        wipe(kek)
        try:
            ct = aead_encrypt(suite, bytes(key), nonce, bytes(secret), aad)
        finally:
            wipe(key)
            wipe(secret)
        doc = dict(header, nonce=base64.b64encode(nonce).decode(), ciphertext=base64.b64encode(ct).decode())
        write_private_file(path, json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8"))

    @classmethod
    def load(cls, path: Path, passphrase: str) -> "Identity":
        try:
            doc = json.loads(Path(path).read_text("utf-8"))
            header = {k: doc[k] for k in ("format", "version", "suite", "kdf", "fingerprint")}
            if header["format"] != "polyglyph-keystore" or header["version"] != 1:
                raise KeyStoreError("鍵ストアの形式が不正です")
            kdf = header["kdf"]
            params = Argon2Params(kdf["m_kib"], kdf["t"], kdf["p"])
            salt = base64.b64decode(kdf["salt"])
            nonce = base64.b64decode(doc["nonce"])
            ct = base64.b64decode(doc["ciphertext"])
            suite = SUITES[header["suite"]]
        except FileNotFoundError:
            raise KeyStoreError(f"鍵ストアが見つかりません: {path}") from None
        except (KeyError, ValueError, TypeError) as e:
            raise KeyStoreError("鍵ストアの形式が不正です") from e
        kek = argon2id(passphrase, salt, params)
        key = bytearray(hkdf_expand(bytes(kek), b"polyglyph/v1/keystore", 32))
        wipe(kek)
        try:
            secret = bytearray(aead_decrypt(suite, bytes(key), nonce, ct, _canonical(header)))
        except DecryptionError:
            raise KeyStoreError("鍵ストアを開けません（パスフレーズが違うか、ファイルが改ざんされています）") from None
        finally:
            wipe(key)
        try:
            d = json.loads(secret.decode("utf-8"))
            ident = cls(d["name"], Ed25519PrivateKey.from_private_bytes(bytes.fromhex(d["ed25519"])),
                        X25519PrivateKey.from_private_bytes(bytes.fromhex(d["x25519"])), d["created"])
        finally:
            wipe(secret)
        if ident.fingerprint != header["fingerprint"]:
            raise KeyStoreError("鍵ストアのフィンガープリントが一致しません")
        return ident


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def write_private_file(path: Path, data: bytes) -> None:
    """Atomic write with mode 0600 (best effort on non-POSIX systems)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, path)
