"""Trusted contacts (verified public cards), signed by the owner's Ed25519 key.

A card is added only after the user confirms its fingerprint over an
independent channel. The whole list is signed, so silently swapping a
contact's key on disk is detected when the list is loaded.
"""

from __future__ import annotations

import base64
import json
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature

from .errors import TrustError
from .identity import Identity, PublicCard, _canonical, normalize_fingerprint, write_private_file

_DOMAIN = b"polyglyph/v1/contacts"


class ContactBook:
    def __init__(self, owner: Identity, entries: list[dict] | None = None) -> None:
        self.owner = owner
        self.entries: list[dict] = entries or []

    # -------------------------------------------------------------- queries
    def cards(self) -> list[tuple[str, PublicCard]]:
        return [(e["name"], PublicCard.from_text(e["card"])) for e in self.entries]

    def get(self, name: str) -> PublicCard:
        for e in self.entries:
            if e["name"] == name:
                return PublicCard.from_text(e["card"])
        raise TrustError(f"信頼済み連絡先に {name!r} はありません")

    # ------------------------------------------------------------- mutation
    def add(self, name: str, card: PublicCard, confirmed_fingerprint: str) -> None:
        card.verify_self_signature()
        if normalize_fingerprint(confirmed_fingerprint) != normalize_fingerprint(card.fingerprint):
            raise TrustError("フィンガープリントが一致しません。登録を中止しました（中間者攻撃の可能性）")
        if any(e["name"] == name for e in self.entries):
            raise TrustError(f"{name!r} は既に登録されています（先に削除してください）")
        if any(normalize_fingerprint(e["fingerprint"]) == normalize_fingerprint(card.fingerprint)
               for e in self.entries):
            raise TrustError("同じ鍵が別名で既に登録されています")
        self.entries.append({"name": name, "card": card.to_text(), "fingerprint": card.fingerprint,
                             "verified_at": int(time.time())})

    def remove(self, name: str) -> None:
        before = len(self.entries)
        self.entries = [e for e in self.entries if e["name"] != name]
        if len(self.entries) == before:
            raise TrustError(f"{name!r} は登録されていません")

    # ------------------------------------------------------------ persistence
    def _body(self) -> dict:
        return {"format": "polyglyph-contacts", "version": 1,
                "owner_fingerprint": self.owner.fingerprint, "contacts": self.entries}

    def save(self, path: Path) -> None:
        body = self._body()
        sig = self.owner.sign(_DOMAIN, _canonical(body))
        doc = dict(body, signature=base64.b64encode(sig).decode())
        write_private_file(path, json.dumps(doc, ensure_ascii=False, indent=2).encode("utf-8"))

    @classmethod
    def load(cls, path: Path, owner: Identity) -> "ContactBook":
        path = Path(path)
        if not path.exists():
            return cls(owner)
        try:
            doc = json.loads(path.read_text("utf-8"))
            sig = base64.b64decode(doc.pop("signature"))
        except (ValueError, KeyError) as e:
            raise TrustError("連絡先ファイルの形式が不正です") from e
        try:
            owner.ed.public_key().verify(sig, _DOMAIN + _canonical(doc))
        except InvalidSignature:
            raise TrustError("連絡先ファイルの署名が不正です（改ざんされた可能性があります）") from None
        if doc.get("owner_fingerprint") != owner.fingerprint:
            raise TrustError("連絡先ファイルの所有者が一致しません")
        book = cls(owner, doc["contacts"])
        for e in book.entries:  # re-validate each card and stored fingerprint
            card = PublicCard.from_text(e["card"])
            if card.fingerprint != e["fingerprint"]:
                raise TrustError("連絡先の鍵とフィンガープリントが一致しません")
        return book
