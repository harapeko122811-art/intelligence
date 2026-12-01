"""第5段階: 安全性検証 1〜10（メッセージ暗号化）."""

import logging
import os

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey

from polyglyph import armor, crypto, messages, padding
from polyglyph.errors import DecryptionError, EncodingError, FormatError, PolyglyphError

from conftest import FAST, SAMPLES

SUITES = [crypto.SUITE_CHACHA20, crypto.SUITE_AES256GCM]


def pk_roundtrip(text, alice, bob, suite=crypto.DEFAULT_SUITE):
    ct = messages.encrypt_pk(text, alice, bob.public_card(), suite)
    return ct, messages.decrypt_pk(ct, bob, [("alice", alice.public_card())])


# --- 1. 同じ文章 → 毎回異なる暗号文 -----------------------------------------------

@pytest.mark.parametrize("suite", SUITES)
def test_1_same_plaintext_different_ciphertexts(alice, bob, suite):
    pk = {messages.encrypt_pk("同じ文章", alice, bob.public_card(), suite) for _ in range(15)}
    psk = {messages.encrypt_psk("同じ文章", "pw", suite, FAST) for _ in range(15)}
    assert len(pk) == 15 and len(psk) == 15
    envs = {armor.decode(c) for c in pk | psk}
    assert len(envs) == 30  # differ at the binary level, not only in appearance
    parsed = [crypto.parse_envelope(e) for e in envs]
    assert len({p.fields[-crypto.SALT_LEN:] for p in parsed}) == 30           # fresh salt each time
    assert len({p.fields[:32] for p in parsed if p.mode == crypto.MODE_PK}) == 15  # fresh ephemeral key


# --- 2. 正しい鍵で完全復元 ---------------------------------------------------------

@pytest.mark.parametrize("suite", SUITES)
@pytest.mark.parametrize("name", list(SAMPLES))
def test_2_correct_key_restores_exactly(alice, bob, suite, name):
    text = SAMPLES[name]
    _, out = pk_roundtrip(text, alice, bob, suite)
    assert out.text == text and out.sender_name == "alice"
    assert messages.decrypt_psk(messages.encrypt_psk(text, "合言葉", suite, FAST), "合言葉").text == text


def test_2_binary_roundtrip(alice, bob):
    data = os.urandom(5000)
    ct = messages.encrypt_pk(data, alice, bob.public_card())
    out = messages.decrypt_pk(ct, bob, [("a", alice.public_card())])
    assert out.data == data and out.content_type == padding.CT_BINARY


# --- 3. 間違った鍵では復号できない ----------------------------------------------------

def test_3_wrong_recipient(alice, bob, mallory):
    ct = messages.encrypt_pk("秘密", alice, bob.public_card())
    with pytest.raises(DecryptionError):
        messages.decrypt_pk(ct, mallory, [("alice", alice.public_card())])


def test_3_wrong_or_unknown_sender(alice, bob, mallory):
    ct = messages.encrypt_pk("秘密", alice, bob.public_card())
    with pytest.raises(DecryptionError):
        messages.decrypt_pk(ct, bob, [("mallory", mallory.public_card())])
    with pytest.raises(DecryptionError):
        messages.decrypt_pk(ct, bob, [])


def test_3_impersonation_fails(alice, bob, mallory):
    """Mallory knows Alice's public card but not her private key."""
    ct = messages.encrypt_pk("Aliceです（嘘）", mallory, bob.public_card())
    with pytest.raises(DecryptionError):
        messages.decrypt_pk(ct, bob, [("alice", alice.public_card())])


def test_3_wrong_passphrase():
    ct = messages.encrypt_psk("秘密", "正しい合言葉", params=FAST)
    for wrong in ["正しい合言葉 ", "正しい合言", "ただしい合言葉", "x"]:
        with pytest.raises(DecryptionError):
            messages.decrypt_psk(ct, wrong)


def test_3_passphrase_nfc_equivalence():
    ct = messages.encrypt_psk("本文", "がぎ", params=FAST)       # NFD input
    assert messages.decrypt_psk(ct, "がぎ").text == "本文"            # NFC input


# --- 4. 改ざん検知 -------------------------------------------------------------------

def _reencode(env: bytes) -> str:
    """Re-armor modified bytes, so the CRC is valid: only the AEAD/commitment can catch it."""
    return armor.encode(env)


@pytest.mark.parametrize("mode", ["pk", "psk"])
def test_4_every_byte_flip_detected(alice, bob, mode):
    if mode == "pk":
        ct = messages.encrypt_pk("改ざん検知テスト", alice, bob.public_card())
        open_ = lambda t: messages.decrypt_pk(t, bob, [("a", alice.public_card())])  # noqa: E731
    else:
        ct = messages.encrypt_psk("改ざん検知テスト", "pw", params=FAST)
        open_ = lambda t: messages.decrypt_psk(t, "pw")  # noqa: E731
    env = armor.decode(ct)
    for i in range(len(env)):
        tampered = bytearray(env)
        tampered[i] ^= 0x01
        with pytest.raises(PolyglyphError):
            open_(_reencode(bytes(tampered)))


def test_4_truncation_and_extension(alice, bob):
    env = armor.decode(messages.encrypt_pk("本文", alice, bob.public_card()))
    for bad in [env[:-1], env[:-16], env + b"\x00", env[:80]]:
        with pytest.raises(PolyglyphError):
            messages.decrypt_pk(_reencode(bad), bob, [("a", alice.public_card())])


def test_4_suite_downgrade_detected():
    env = bytearray(armor.decode(messages.encrypt_psk("本文", "pw", crypto.SUITE_CHACHA20, FAST)))
    env[5] = crypto.SUITE_AES256GCM
    with pytest.raises(DecryptionError):
        messages.decrypt_psk(_reencode(bytes(env)), "pw")


def test_4_text_level_damage_reported_separately(alice, bob):
    ct = messages.encrypt_pk("本文", alice, bob.public_card())
    with pytest.raises(EncodingError):
        messages.decrypt_pk(ct[:-1], bob, [("a", alice.public_card())])


# --- 5. セッション鍵の独立性 -----------------------------------------------------------

def test_5_session_keys_independent(monkeypatch, alice, bob):
    seen = []
    real = crypto.aead_encrypt

    def spy(suite, key, nonce, pt, aad):
        seen.append((bytes(key), bytes(nonce)))
        return real(suite, key, nonce, pt, aad)

    monkeypatch.setattr(crypto, "aead_encrypt", spy)
    for _ in range(25):
        messages.encrypt_pk("同じ", alice, bob.public_card())
        messages.encrypt_pk("同じ", bob, alice.public_card())
        messages.encrypt_psk("同じ", "同じ合言葉", params=FAST)
    keys = [k for k, _ in seen]
    nonces = [n for _, n in seen]
    assert len(keys) == 75 and len(set(keys)) == 75 and len(set(nonces)) == 75
    assert all(len(k) == 32 and len(n) == 12 for k, n in seen)


def test_5_key_separation_labels():
    keys = crypto.derive_message_keys(b"i" * 32, b"s" * 32, b"ctx")
    k2 = crypto.derive_message_keys(b"i" * 32, b"s" * 32, b"ctx2")
    parts = {bytes(keys.enc_key), keys.commit, bytes(k2.enc_key), k2.commit}
    assert len(parts) == 4


# --- 6, 7. 文字種・空白・絵文字 --------------------------------------------------------

def test_6_7_all_samples_byte_exact(alice, bob):
    for text in SAMPLES.values():
        _, out = pk_roundtrip(text, alice, bob)
        assert out.data == text.encode("utf-8")  # code-point exact, no normalisation


def test_6_lone_surrogate_rejected(alice, bob):
    with pytest.raises(ValueError):
        messages.encrypt_pk("bad\ud800", alice, bob.public_card())


# --- 8. 長文 -----------------------------------------------------------------------

def test_8_long_text(alice, bob):
    text = ("吾輩は猫である。名前はまだ無い。🐈\n" * 30000)  # ~1.1 MB UTF-8
    ct, out = pk_roundtrip(text, alice, bob)
    assert out.text == text
    assert messages.decrypt_psk(messages.encrypt_psk(text, "pw", params=FAST), "pw").text == text


# --- 3-4. 長さの秘匿 --------------------------------------------------------------------

def test_length_padding_buckets(alice, bob):
    lens = {len(armor.decode(messages.encrypt_pk("あ" * n, alice, bob.public_card()))) for n in range(0, 15)}
    assert len(lens) == 1  # 0..44 bytes of text all produce the same envelope length
    sizes = [padding.padme(n) for n in range(1, 100000)]
    assert all(s >= n for n, s in zip(range(1, 100000), sizes))
    assert max(s / n for n, s in zip(range(1, 100000), sizes)) < 1.13


# --- 9. 秘密情報がログ・暗号文に漏洩しない -------------------------------------------------

def test_9_no_secret_leakage(caplog, alice, bob, tmp_path):
    caplog.set_level(logging.DEBUG)
    passphrase = "漏洩検査用パスフレーズ-XYZZY-9137"
    from cryptography.hazmat.primitives import serialization as s
    raw = lambda k: k.private_bytes(s.Encoding.Raw, s.PrivateFormat.Raw, s.NoEncryption())  # noqa: E731
    priv = [raw(alice.x), raw(alice.ed), raw(bob.x), raw(bob.ed)]

    ct1 = messages.encrypt_psk("本文", passphrase, params=FAST)
    ct2 = messages.encrypt_pk("本文", alice, bob.public_card())
    alice.save(tmp_path / "a.key", passphrase, FAST)
    keyfile = (tmp_path / "a.key").read_bytes()
    try:
        messages.decrypt_psk(ct1, passphrase + "x")
    except DecryptionError as e:
        err = str(e)
    blobs = [armor.decode(ct1), armor.decode(ct2), keyfile, caplog.text.encode(), err.encode(),
             ct1.encode(), ct2.encode()]
    needles = [passphrase.encode(), passphrase.encode("utf-16-le")] + priv + [p.hex().encode() for p in priv]
    for blob in blobs:
        for n in needles:
            assert n not in blob


# --- 10. 標準ライブラリの安全な使い方 -----------------------------------------------------

def test_10_low_order_point_rejected(bob, alice):
    env = bytearray(armor.decode(messages.encrypt_pk("x", alice, bob.public_card())))
    env[6:38] = b"\x00" * 32  # small-order X25519 point -> all-zero shared secret
    with pytest.raises(PolyglyphError):
        messages.decrypt_pk(_reencode(bytes(env)), bob, [("a", alice.public_card())])


def test_10_argon2_params_bounds_enforced():
    env = bytearray(armor.decode(messages.encrypt_psk("x", "pw", params=FAST)))
    env[6:10] = (64 * 1024 * 1024).to_bytes(4, "big")  # 64 GiB -> DoS attempt
    with pytest.raises(FormatError):
        messages.decrypt_psk(_reencode(bytes(env)), "pw")
    with pytest.raises(FormatError):
        crypto.Argon2Params(1024, 1, 1).check()


def test_10_key_commitment_checked_before_aead(monkeypatch):
    ct = messages.encrypt_psk("x", "pw", params=FAST)
    called = []
    monkeypatch.setattr(crypto, "aead_decrypt", lambda *a: called.append(1))
    with pytest.raises(DecryptionError):
        messages.decrypt_psk(ct, "wrong")
    assert not called  # rejected by the commitment, AEAD never attempted


def test_10_empty_passphrase_rejected():
    with pytest.raises(ValueError):
        messages.encrypt_psk("x", "", params=FAST)


def test_10_unknown_version_and_mode_rejected():
    env = bytearray(armor.decode(messages.encrypt_psk("x", "pw", params=FAST)))
    for idx, val in [(3, 9), (4, 9), (5, 9), (0, ord("X"))]:
        bad = bytearray(env)
        bad[idx] = val
        with pytest.raises(FormatError):
            messages.decrypt_psk(_reencode(bytes(bad)), "pw")


def test_inspect_reveals_only_public_metadata(alice, bob):
    info = messages.inspect(messages.encrypt_psk("秘密の本文", "pw", params=FAST))
    assert info["mode"].startswith("psk") and info["argon2id"]["m_kib"] == FAST.memory_kib
    assert "秘密" not in str(info)


def test_x25519_public_key_type_check():
    with pytest.raises(ValueError):
        X25519PublicKey.from_public_bytes(b"short")
