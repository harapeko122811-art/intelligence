"""作業記録の暗号化保管庫（追加要件B 1〜7）."""

import json
import shutil

import pytest

from polyglyph import crypto, recovery
from polyglyph.errors import DecryptionError, FormatError, VaultError, VaultIntegrityError
from polyglyph.vault import Vault

from conftest import FAST, SAMPLES


@pytest.fixture
def vault(tmp_path):
    v, code = Vault.init(tmp_path / "v", "pw", FAST)
    v.recovery_code_for_test = code
    yield v
    v.close()


def _fill(v):
    ids = {}
    ids["design"] = v.add("暗号設計書 v1", "X25519 と HKDF を採用する。", ["設計", "暗号"], "設計書")
    ids["log"] = v.add("Claude との会話記録", "鍵管理について相談した。", ["会話", "暗号"], "会話記録")
    ids["dev"] = v.add("開発履歴 2026-12", "armor.py を実装。テスト 100 件通過。", ["開発"], "開発履歴")
    return ids


# 1, 2 -----------------------------------------------------------------------------

def test_store_and_restore_records(vault):
    for name, text in SAMPLES.items():
        rid = vault.add(name, text, ["sample"], "テスト")
        assert vault.get(rid)["body"] == text


def test_files_on_disk_contain_no_plaintext(vault):
    _fill(vault)
    for f in [*vault.path.rglob("*")]:
        if f.is_file():
            data = f.read_bytes()
            for word in ["暗号設計書", "HKDF", "会話記録", "相談", "設計書", "開発"]:
                assert word.encode() not in data, (f, word)


def test_reopen_and_wrong_passphrase(vault):
    ids = _fill(vault)
    with Vault.open(vault.path, "pw") as v2:
        assert v2.get(ids["design"])["title"] == "暗号設計書 v1"
    with pytest.raises(DecryptionError):
        Vault.open(vault.path, "wrong")


# 3. 記録ごとに独立した鍵 ---------------------------------------------------------------

def test_independent_record_keys(monkeypatch, vault):
    import polyglyph.vault as vm
    deks = []
    real = vm.aead_encrypt

    def spy(suite, key, nonce, pt, aad):
        if aad.startswith(b"PGR-wrap"):
            deks.append(bytes(pt))
        return real(suite, key, nonce, pt, aad)

    monkeypatch.setattr(vm, "aead_encrypt", spy)
    rid = vault.add("a", "same body")
    vault.add("b", "same body")
    vault.update(rid, body="same body")  # rewrite gets a fresh key too
    assert len(deks) == 3 and len(set(deks)) == 3


# 4. 改ざん検知 ------------------------------------------------------------------------

def test_record_bit_flip_detected(vault):
    ids = _fill(vault)
    p = vault.path / "records" / f"{ids['design']}.pgr"
    raw = bytearray(p.read_bytes())
    raw[-5] ^= 1
    p.write_bytes(raw)
    with pytest.raises(VaultIntegrityError):
        vault.get(ids["design"])
    assert vault.verify()


def test_record_swap_detected_even_with_index_bypass(vault):
    ids = _fill(vault)
    a = vault.path / "records" / f"{ids['design']}.pgr"
    b = vault.path / "records" / f"{ids['log']}.pgr"
    ra, rb = a.read_bytes(), b.read_bytes()
    a.write_bytes(rb)
    b.write_bytes(ra)
    with pytest.raises(VaultIntegrityError):
        vault.get(ids["design"])
    # even if the hash check is bypassed, AEAD binding to the record id rejects it
    with pytest.raises(VaultIntegrityError):
        vault._decrypt_record_bytes(ids["design"], rb)


def test_single_record_rollback_detected(vault):
    ids = _fill(vault)
    p = vault.path / "records" / f"{ids['dev']}.pgr"
    old = p.read_bytes()
    vault.update(ids["dev"], body="新しい内容")
    p.write_bytes(old)
    with pytest.raises(VaultIntegrityError):
        vault.get(ids["dev"])


def test_deleted_and_extra_files_reported(vault):
    ids = _fill(vault)
    (vault.path / "records" / f"{ids['log']}.pgr").unlink()
    (vault.path / "records" / ("ab" * 16 + ".pgr")).write_bytes(b"junk")
    problems = vault.verify()
    assert any("ありません" in p for p in problems)
    assert any("索引に無い" in p for p in problems)


def test_index_tamper_detected(vault):
    _fill(vault)
    p = vault.path / "index.pge"
    raw = bytearray(p.read_bytes())
    raw[-1] ^= 1
    p.write_bytes(raw)
    with pytest.raises(VaultIntegrityError):
        Vault.open(vault.path, "pw")


def test_vault_json_tamper_detected(vault):
    meta = json.loads((vault.path / "vault.json").read_text())
    meta["kdf"]["t"] = 2
    (vault.path / "vault.json").write_text(json.dumps(meta))
    with pytest.raises(DecryptionError):
        Vault.open(vault.path, "pw")


def test_generation_counter_increases(vault):
    g0 = vault.generation
    rid = vault.add("x", "y")
    vault.update(rid, body="z")
    vault.delete(rid)
    assert vault.generation == g0 + 3


# 5. 検索・分類・整理 ------------------------------------------------------------------

def test_search_and_classification(vault):
    ids = _fill(vault)
    assert {m.id for m in vault.search("暗号")} == {ids["design"], ids["log"]}  # title/tag
    assert [m.id for m in vault.search("hkdf", fulltext=True)] == [ids["design"]]
    assert vault.search("hkdf") == []  # body not searched without fulltext
    assert [m.id for m in vault.list(category="開発履歴")] == [ids["dev"]]
    assert {m.id for m in vault.list(tag="暗号")} == {ids["design"], ids["log"]}
    assert vault.categories() == {"会話記録": 1, "開発履歴": 1, "設計書": 1}
    assert vault.tags()["暗号"] == 2
    vault.update(ids["dev"], tags=["開発", "完了"], category="完了")
    assert vault.categories()["完了"] == 1
    assert vault.resolve_id(ids["dev"][:10]) == ids["dev"]
    vault.delete(ids["log"])
    assert len(vault.list()) == 2


# 6. 暗号化バックアップ ----------------------------------------------------------------

def test_backup_and_restore(vault, tmp_path):
    ids = _fill(vault)
    bak = vault.backup(tmp_path / "backup.pgb")
    raw = bak.read_bytes()
    assert "暗号設計書".encode() not in raw and b"HKDF" not in raw
    with Vault.restore(bak, tmp_path / "r1", passphrase="pw") as r:
        assert r.get(ids["design"])["body"] == "X25519 と HKDF を採用する。"
        assert r.verify() == []
    with Vault.restore(bak, tmp_path / "r2", recovery_code=vault.recovery_code_for_test) as r:
        assert len(r.list()) == 3
    with pytest.raises(DecryptionError):
        Vault.restore(bak, tmp_path / "r3", passphrase="wrong")


def test_tampered_backup_rejected(vault, tmp_path):
    _fill(vault)
    bak = vault.backup(tmp_path / "b.pgb")
    doc = json.loads(bak.read_text())
    doc["generation"] = 999  # header is authenticated
    bak.write_text(json.dumps(doc))
    with pytest.raises(VaultIntegrityError):
        Vault.restore(bak, tmp_path / "r", passphrase="pw")


# 7. 鍵のバックアップと復旧 --------------------------------------------------------------

def test_recovery_code_opens_vault_and_resets_passphrase(vault):
    ids = _fill(vault)
    code = vault.recovery_code_for_test
    with Vault.open_with_recovery(vault.path, code.lower()) as v:  # case-insensitive
        v.change_passphrase("新しいパスフレーズ", FAST)
    with pytest.raises(DecryptionError):
        Vault.open(vault.path, "pw")
    with Vault.open(vault.path, "新しいパスフレーズ") as v:
        assert v.get(ids["dev"])["title"] == "開発履歴 2026-12"
    with Vault.open_with_recovery(vault.path, code) as v:  # still valid after passwd
        assert len(v.list()) == 3


def test_rotate_recovery_invalidates_old_code(vault):
    old = vault.recovery_code_for_test
    new = vault.rotate_recovery_code()
    with pytest.raises(DecryptionError):
        Vault.open_with_recovery(vault.path, old)
    Vault.open_with_recovery(vault.path, new).close()


def test_recovery_code_format_and_typo_detection():
    key, code = recovery.generate()
    assert recovery.decode(code) == key
    assert code.isascii() and len(code.replace("-", "")) == 58
    assert recovery.decode(code.replace("0", "O").lower()) == key  # Crockford folding
    i = code.index("-") - 1
    typo = code[:i] + ("A" if code[i] != "A" else "B") + code[i + 1:]
    with pytest.raises(FormatError):
        recovery.decode(typo)
    with pytest.raises(FormatError):
        recovery.decode(code[:-1])


def test_cannot_init_twice_and_bad_ids(vault):
    with pytest.raises(VaultError):
        Vault.init(vault.path, "pw", FAST)
    with pytest.raises(VaultError):
        vault.get("../../etc/passwd")


# C. 選択的開示 ---------------------------------------------------------------------------

def test_export_only_selected_records(vault):
    ids = _fill(vault)
    md = vault.export_markdown([ids["design"]])
    assert "暗号設計書 v1" in md and "会話記録" not in md


def test_aes_suite_vault(tmp_path):
    v, _ = Vault.init(tmp_path / "aes", "pw", FAST, crypto.SUITE_AES256GCM)
    rid = v.add("t", "本文")
    v.close()
    with Vault.open(tmp_path / "aes", "pw") as v:
        assert v.get(rid)["body"] == "本文"
    shutil.rmtree(tmp_path / "aes")
