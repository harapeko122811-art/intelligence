"""Cryptographic layer. Only standard primitives from ``cryptography``:

* X25519 (RFC 7748) key agreement
* HKDF-SHA256 (RFC 5869) key derivation
* ChaCha20-Poly1305 (RFC 8439) or AES-256-GCM AEAD
* Argon2id (RFC 9106) password-based key derivation

Envelope (all integers big endian)::

    common  = "PGE" | version=1 | mode | suite
    PK  mode: common | eph_pub(32) | salt(32)            | commit(32) | AEAD ct
    PSK mode: common | m_kib(4) | t(1) | p(1) | salt(32) | commit(32) | AEAD ct

    AAD = every byte before the AEAD ciphertext.

Per-message key schedule::

    PK : ikm = X25519(eph, R) || X25519(S, R)          (HPKE Auth-mode style)
         info = "polyglyph/v1/pk" | common | eph_pub | S_pub | R_pub
    PSK: ikm = Argon2id(NFC(passphrase), salt, m, t, p)
         info = "polyglyph/v1/psk" | common | m | t | p
    prk     = HKDF-Extract(salt, ikm)
    enc_key = HKDF-Expand(prk, info | "|aead-key", 32)
    nonce   = HKDF-Expand(prk, info | "|aead-nonce", 12)
    commit  = HKDF-Expand(prk, info | "|key-commit", 32)

The commitment value makes the scheme key-committing (defeats partitioning
oracle / multi-key attacks on GCM and Poly1305) and is checked in constant
time before the AEAD is attempted.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import unicodedata
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM, ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id
from cryptography.hazmat.primitives.kdf.hkdf import HKDFExpand

from .errors import DecryptionError, FormatError
from .secrets_util import wipe

MAGIC = b"PGE"
VERSION = 1
MODE_PK = 0x01
MODE_PSK = 0x02
SUITE_CHACHA20 = 0x01
SUITE_AES256GCM = 0x02
SUITES = {"chacha20-poly1305": SUITE_CHACHA20, "aes-256-gcm": SUITE_AES256GCM}
SUITE_NAMES = {v: k for k, v in SUITES.items()}
DEFAULT_SUITE = SUITE_CHACHA20

KEY_LEN = 32
NONCE_LEN = 12
SALT_LEN = 32
COMMIT_LEN = 32
TAG_LEN = 16


@dataclass(frozen=True)
class Argon2Params:
    memory_kib: int = 64 * 1024
    iterations: int = 3
    lanes: int = 4

    # Accepted range when *reading* parameters from untrusted headers
    MIN_MEMORY_KIB = 8 * 1024
    MAX_MEMORY_KIB = 2 * 1024 * 1024
    MAX_ITERATIONS = 16
    MAX_LANES = 16

    def check(self) -> None:
        if not (self.MIN_MEMORY_KIB <= self.memory_kib <= self.MAX_MEMORY_KIB):
            raise FormatError("Argon2id memory parameter out of accepted range")
        if not (1 <= self.iterations <= self.MAX_ITERATIONS):
            raise FormatError("Argon2id iterations out of accepted range")
        if not (1 <= self.lanes <= self.MAX_LANES):
            raise FormatError("Argon2id lanes out of accepted range")
        if self.memory_kib < 8 * self.lanes:
            raise FormatError("Argon2id memory too small for lanes")

    def to_bytes(self) -> bytes:
        return self.memory_kib.to_bytes(4, "big") + bytes([self.iterations, self.lanes])

    @classmethod
    def from_bytes(cls, b: bytes) -> "Argon2Params":
        p = cls(int.from_bytes(b[:4], "big"), b[4], b[5])
        p.check()
        return p


DEFAULT_ARGON2 = Argon2Params()
FAST_ARGON2_FOR_TESTS = Argon2Params(memory_kib=8 * 1024, iterations=1, lanes=1)


# --------------------------------------------------------------------------
# Primitives
# --------------------------------------------------------------------------

def check_suite(suite: int) -> None:
    if suite not in SUITE_NAMES:
        raise FormatError("unknown cipher suite")


def aead_encrypt(suite: int, key: bytes, nonce: bytes, plaintext: bytes, aad: bytes) -> bytes:
    check_suite(suite)
    cipher = ChaCha20Poly1305(key) if suite == SUITE_CHACHA20 else AESGCM(key)
    return cipher.encrypt(nonce, plaintext, aad)


def aead_decrypt(suite: int, key: bytes, nonce: bytes, ciphertext: bytes, aad: bytes) -> bytes:
    check_suite(suite)
    cipher = ChaCha20Poly1305(key) if suite == SUITE_CHACHA20 else AESGCM(key)
    try:
        return cipher.decrypt(nonce, ciphertext, aad)
    except InvalidTag:
        raise DecryptionError() from None


def hkdf_extract(salt: bytes, ikm: bytes) -> bytes:
    return hmac.new(salt, ikm, hashlib.sha256).digest()


def hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    return HKDFExpand(algorithm=hashes.SHA256(), length=length, info=info).derive(prk)


@dataclass
class MessageKeys:
    enc_key: bytearray
    nonce: bytes
    commit: bytes

    def wipe(self) -> None:
        wipe(self.enc_key)


def derive_message_keys(ikm: bytes, salt: bytes, info: bytes) -> MessageKeys:
    prk = bytearray(hkdf_extract(salt, ikm))
    try:
        return MessageKeys(
            enc_key=bytearray(hkdf_expand(bytes(prk), info + b"|aead-key", KEY_LEN)),
            nonce=hkdf_expand(bytes(prk), info + b"|aead-nonce", NONCE_LEN),
            commit=hkdf_expand(bytes(prk), info + b"|key-commit", COMMIT_LEN),
        )
    finally:
        wipe(prk)


def normalize_passphrase(passphrase: str) -> bytes:
    if not passphrase:
        raise ValueError("passphrase must not be empty")
    return unicodedata.normalize("NFC", passphrase).encode("utf-8")


def argon2id(passphrase: str, salt: bytes, params: Argon2Params, length: int = 32) -> bytearray:
    params.check()
    kdf = Argon2id(salt=salt, length=length, iterations=params.iterations,
                   lanes=params.lanes, memory_cost=params.memory_kib)
    pw = bytearray(normalize_passphrase(passphrase))
    try:
        return bytearray(kdf.derive(bytes(pw)))
    finally:
        wipe(pw)


def x25519_public_bytes(pub: X25519PublicKey) -> bytes:
    from cryptography.hazmat.primitives import serialization
    return pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def _dh(priv: X25519PrivateKey, pub: X25519PublicKey) -> bytes:
    try:
        return priv.exchange(pub)
    except ValueError:  # all-zero shared secret (low-order point)
        raise DecryptionError() from None


# --------------------------------------------------------------------------
# Envelope
# --------------------------------------------------------------------------

def _common(mode: int, suite: int) -> bytes:
    return MAGIC + bytes([VERSION, mode, suite])


@dataclass(frozen=True)
class ParsedEnvelope:
    mode: int
    suite: int
    common: bytes
    fields: bytes        # mode-specific header fields (without commit)
    commit: bytes
    aad: bytes
    ciphertext: bytes


def parse_envelope(env: bytes) -> ParsedEnvelope:
    if len(env) < 6 or env[:3] != MAGIC:
        raise FormatError("not a Polyglyph envelope")
    if env[3] != VERSION:
        raise FormatError(f"unsupported envelope version {env[3]}")
    mode, suite = env[4], env[5]
    check_suite(suite)
    if mode == MODE_PK:
        flen = 32 + SALT_LEN
    elif mode == MODE_PSK:
        flen = 6 + SALT_LEN
    else:
        raise FormatError("unknown envelope mode")
    hdr_end = 6 + flen + COMMIT_LEN
    if len(env) < hdr_end + TAG_LEN:
        raise FormatError("envelope too short")
    return ParsedEnvelope(mode, suite, env[:6], env[6:6 + flen], env[6 + flen:hdr_end],
                          env[:hdr_end], env[hdr_end:])


def _open_with(keys: MessageKeys, p: ParsedEnvelope) -> bytes:
    try:
        if not hmac.compare_digest(keys.commit, p.commit):
            raise DecryptionError()
        return aead_decrypt(p.suite, bytes(keys.enc_key), keys.nonce, p.ciphertext, p.aad)
    finally:
        keys.wipe()


def seal_pk(plaintext: bytes, sender_priv: X25519PrivateKey, recipient_pub: X25519PublicKey,
            suite: int = DEFAULT_SUITE) -> bytes:
    common = _common(MODE_PK, suite)
    check_suite(suite)
    eph = X25519PrivateKey.generate()
    eph_pub = x25519_public_bytes(eph.public_key())
    salt = os.urandom(SALT_LEN)
    s_pub = x25519_public_bytes(sender_priv.public_key())
    r_pub = x25519_public_bytes(recipient_pub)
    ikm = bytearray(_dh(eph, recipient_pub) + _dh(sender_priv, recipient_pub))
    del eph
    info = b"polyglyph/v1/pk" + common + eph_pub + s_pub + r_pub
    keys = derive_message_keys(bytes(ikm), salt, info)
    wipe(ikm)
    aad = common + eph_pub + salt + keys.commit
    try:
        return aad + aead_encrypt(suite, bytes(keys.enc_key), keys.nonce, plaintext, aad)
    finally:
        keys.wipe()


def open_pk(env: bytes, recipient_priv: X25519PrivateKey,
            candidate_senders: list[X25519PublicKey]) -> tuple[int, bytes]:
    """Try each trusted sender key. Returns (index of matching sender, plaintext)."""
    p = parse_envelope(env)
    if p.mode != MODE_PK:
        raise FormatError("not a public-key envelope")
    eph_pub_b, salt = p.fields[:32], p.fields[32:]
    eph_pub = X25519PublicKey.from_public_bytes(eph_pub_b)
    r_pub = x25519_public_bytes(recipient_priv.public_key())
    dh1 = _dh(recipient_priv, eph_pub)
    for idx, s in enumerate(candidate_senders):
        try:
            dh2 = _dh(recipient_priv, s)
        except DecryptionError:
            continue
        ikm = bytearray(dh1 + dh2)
        info = b"polyglyph/v1/pk" + p.common + eph_pub_b + x25519_public_bytes(s) + r_pub
        keys = derive_message_keys(bytes(ikm), salt, info)
        wipe(ikm)
        if not hmac.compare_digest(keys.commit, p.commit):
            keys.wipe()
            continue
        return idx, _open_with(keys, p)
    raise DecryptionError()


def seal_psk(plaintext: bytes, passphrase: str, suite: int = DEFAULT_SUITE,
             params: Argon2Params = DEFAULT_ARGON2) -> bytes:
    check_suite(suite)
    params.check()
    common = _common(MODE_PSK, suite)
    salt = os.urandom(SALT_LEN)
    pbytes = params.to_bytes()
    master = argon2id(passphrase, salt, params)
    keys = derive_message_keys(bytes(master), salt, b"polyglyph/v1/psk" + common + pbytes)
    wipe(master)
    aad = common + pbytes + salt + keys.commit
    try:
        return aad + aead_encrypt(suite, bytes(keys.enc_key), keys.nonce, plaintext, aad)
    finally:
        keys.wipe()


def open_psk(env: bytes, passphrase: str) -> bytes:
    p = parse_envelope(env)
    if p.mode != MODE_PSK:
        raise FormatError("not a passphrase envelope")
    params = Argon2Params.from_bytes(p.fields[:6])
    salt = p.fields[6:]
    master = argon2id(passphrase, salt, params)
    keys = derive_message_keys(bytes(master), salt, b"polyglyph/v1/psk" + p.common + p.fields[:6])
    wipe(master)
    return _open_with(keys, p)
