"""High-level message API: text/bytes <-> padded <-> envelope <-> Polyglyph text."""

from __future__ import annotations

from dataclasses import dataclass

from . import armor, crypto, padding
from .errors import FormatError
from .identity import Identity, PublicCard


def _text_bytes(text: str) -> bytes:
    try:
        return text.encode("utf-8")  # no normalisation: exact code points are preserved
    except UnicodeEncodeError:
        raise ValueError("入力に UTF-8 で表現できない文字（孤立サロゲート等）が含まれています") from None


@dataclass(frozen=True)
class Decrypted:
    content_type: int
    data: bytes
    sender: PublicCard | None = None
    sender_name: str | None = None

    @property
    def text(self) -> str:
        if self.content_type != padding.CT_TEXT:
            raise FormatError("内容はテキストではありません")
        return self.data.decode("utf-8")


# ----------------------------------------------------------------- 方式A (PK)

def encrypt_pk(data: bytes | str, sender: Identity, recipient: PublicCard,
               suite: int = crypto.DEFAULT_SUITE) -> str:
    recipient.verify_self_signature()
    if isinstance(data, str):
        payload = padding.pad(_text_bytes(data), padding.CT_TEXT)
    else:
        payload = padding.pad(data, padding.CT_BINARY)
    return armor.encode(crypto.seal_pk(payload, sender.x, recipient.x25519, suite))


def decrypt_pk(text: str, me: Identity, trusted: list[tuple[str, PublicCard]]) -> Decrypted:
    env = armor.decode(text)
    idx, payload = crypto.open_pk(env, me.x, [c.x25519 for _, c in trusted])
    ctype, data = padding.unpad(payload)
    name, card = trusted[idx]
    return Decrypted(ctype, data, card, name)


# ---------------------------------------------------------------- 方式B (PSK)

def encrypt_psk(data: bytes | str, passphrase: str, suite: int = crypto.DEFAULT_SUITE,
                params: crypto.Argon2Params = crypto.DEFAULT_ARGON2) -> str:
    if isinstance(data, str):
        payload = padding.pad(_text_bytes(data), padding.CT_TEXT)
    else:
        payload = padding.pad(data, padding.CT_BINARY)
    return armor.encode(crypto.seal_psk(payload, passphrase, suite, params))


def decrypt_psk(text: str, passphrase: str) -> Decrypted:
    env = armor.decode(text)
    ctype, data = padding.unpad(crypto.open_psk(env, passphrase))
    return Decrypted(ctype, data)


# -------------------------------------------------------------- inspection

def inspect(text: str) -> dict:
    """Public metadata visible to anyone (no key needed)."""
    env = armor.decode(text)
    p = crypto.parse_envelope(env)
    info = {
        "mode": {crypto.MODE_PK: "pk (X25519)", crypto.MODE_PSK: "psk (Argon2id)"}[p.mode],
        "suite": crypto.SUITE_NAMES[p.suite],
        "envelope_bytes": len(env),
        "padded_plaintext_bytes": len(p.ciphertext) - crypto.TAG_LEN,
        "text_chars": len(armor.normalize_input(text)),
        "script_histogram": armor.group_histogram(text),
    }
    if p.mode == crypto.MODE_PSK:
        a = crypto.Argon2Params.from_bytes(p.fields[:6])
        info["argon2id"] = {"m_kib": a.memory_kib, "t": a.iterations, "p": a.lanes}
    return info
