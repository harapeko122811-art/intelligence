"""鍵生成・公開鍵の真正性確認（4-2, 4-4）."""

import json

import pytest

from polyglyph import armor, messages
from polyglyph.contacts import ContactBook
from polyglyph.errors import FormatError, KeyStoreError, TrustError
from polyglyph.identity import Identity, PublicCard

from conftest import FAST


def test_card_roundtrip_and_fingerprint_format(alice):
    card = alice.public_card()
    again = PublicCard.from_text(card.to_text())
    assert again == card and again.name == "Alice"
    fp = card.fingerprint
    assert len(fp.replace(" ", "")) == 40 and fp.count(" ") == 9
    assert all(c in "0123456789ABCDEF " for c in fp)


def test_independent_keys_generated(alice, bob):
    assert alice.fingerprint != bob.fingerprint
    a2 = Identity.generate("Alice")
    assert a2.fingerprint != alice.fingerprint  # same name, new random keys


def test_tampered_card_rejected(alice, mallory):
    card = alice.public_card()
    raw = bytearray(card.to_bytes())
    raw[-80] ^= 1  # inside x25519 key
    with pytest.raises((TrustError, FormatError)):
        PublicCard.from_bytes(bytes(raw))
    # MITM: Mallory's key with Alice's name -> valid self-signature, but different fingerprint
    fake = Identity(name="Alice", ed=mallory.ed, x=mallory.x, created=card.created).public_card()
    assert fake.fingerprint != card.fingerprint


def test_keystore_roundtrip_and_wrong_passphrase(alice, tmp_path):
    p = tmp_path / "id.key"
    alice.save(p, "pw", FAST)
    assert Identity.load(p, "pw").fingerprint == alice.fingerprint
    with pytest.raises(KeyStoreError):
        Identity.load(p, "wrong")
    assert (p.stat().st_mode & 0o777) == 0o600


def test_keystore_tamper_detected(alice, tmp_path):
    p = tmp_path / "id.key"
    alice.save(p, "pw", FAST)
    doc = json.loads(p.read_text())
    doc["fingerprint"] = "0000 " * 10
    p.write_text(json.dumps(doc))
    with pytest.raises(KeyStoreError):
        Identity.load(p, "pw")


def test_contact_requires_matching_fingerprint(alice, bob, mallory):
    book = ContactBook(bob)
    with pytest.raises(TrustError):
        book.add("alice", alice.public_card(), mallory.fingerprint)
    book.add("alice", alice.public_card(), alice.fingerprint.lower().replace(" ", "-"))
    assert book.get("alice") == alice.public_card()
    with pytest.raises(TrustError):
        book.add("alice2", alice.public_card(), alice.fingerprint)  # same key twice


def test_contacts_file_signed(alice, bob, mallory, tmp_path):
    path = tmp_path / "contacts.json"
    book = ContactBook(bob)
    book.add("alice", alice.public_card(), alice.fingerprint)
    book.save(path)
    assert ContactBook.load(path, bob).get("alice") == alice.public_card()
    # Attacker swaps Alice's card for Mallory's on disk
    doc = json.loads(path.read_text())
    doc["contacts"][0]["card"] = Identity("Alice", mallory.ed, mallory.x, 0).public_card().to_text()
    doc["contacts"][0]["fingerprint"] = mallory.fingerprint
    path.write_text(json.dumps(doc))
    with pytest.raises(TrustError):
        ContactBook.load(path, bob)
    # Another identity cannot load it
    book.save(path)
    with pytest.raises(TrustError):
        ContactBook.load(path, alice)


def test_end_to_end_with_contact_book(alice, bob):
    a_book, b_book = ContactBook(alice), ContactBook(bob)
    a_book.add("bob", PublicCard.from_text(bob.public_card().to_text()), bob.fingerprint)
    b_book.add("alice", PublicCard.from_text(alice.public_card().to_text()), alice.fingerprint)
    ct = messages.encrypt_pk("こんにちは、ボブ", alice, a_book.get("bob"))
    out = messages.decrypt_pk(ct, bob, b_book.cards())
    assert out.text == "こんにちは、ボブ" and out.sender_name == "alice"
    assert armor.PREFIX in ct
