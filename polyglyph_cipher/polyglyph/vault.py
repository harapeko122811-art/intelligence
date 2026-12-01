"""Encrypted local store for work records (作業記録の暗号化保管庫).

Layout::

    <vault>/vault.json        public metadata + master key wrapped twice
    <vault>/index.pge         encrypted index (titles, tags, hashes, generation)
    <vault>/records/<id>.pgr  one file per record, each with its own random DEK

Key hierarchy::

    passphrase --Argon2id--> KEK_pass --wrap--> master (32 random bytes)
    recovery code ---HKDF--> KEK_rec  --wrap--> master
    master --HKDF "record-wrap"--> K_wrap --wrap--> DEK_record (random per write)
    master --HKDF "index" + fresh salt per write --> K_index_write
    master --HKDF "backup" + fresh salt per backup --> K_backup

Tamper detection:
* each record: AEAD with AAD binding vault_id + record_id (swap/edit detected)
* vault: index stores SHA-256 of every record file and a generation counter
  (deletion, replacement, single-record rollback, unindexed files detected).
* NOT detectable locally: rolling back the *whole* vault to an older
  consistent state. Compare the generation number with an external note.

Concurrency: a single writer is assumed (no file locking).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

from . import padding, recovery
from .crypto import (DEFAULT_ARGON2, DEFAULT_SUITE, SUITE_NAMES, SUITES, Argon2Params, aead_decrypt,
                     aead_encrypt, argon2id, check_suite, hkdf_expand, hkdf_extract)
from .errors import DecryptionError, FormatError, VaultError, VaultIntegrityError
from .identity import _canonical, write_private_file
from .secrets_util import wipe

REC_MAGIC = b"PGR"
IDX_MAGIC = b"PGI"
BAK_FORMAT = "polyglyph-vault-backup"
VERSION = 1
_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def _unb64(s: str) -> bytes:
    return base64.b64decode(s, validate=True)


@dataclass
class RecordMeta:
    id: str
    title: str
    tags: list[str]
    category: str
    created: int
    updated: int
    size: int
    sha256: str


class Vault:
    def __init__(self, path: Path, meta: dict, master: bytearray) -> None:
        self.path = Path(path)
        self.meta = meta
        self.vault_id = bytes.fromhex(meta["vault_id"])
        self.suite = SUITES[meta["suite"]]
        self._master = master
        self._index: dict | None = None

    # ================================================================ keys
    def _sub(self, label: str) -> bytes:
        return hkdf_expand(bytes(self._master), b"polyglyph/v1/vault/" + label.encode() + self.vault_id, 32)

    def close(self) -> None:
        wipe(self._master)
        self._index = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ======================================================= wrap helpers
    @staticmethod
    def _wrap_aad(meta: dict, purpose: str) -> bytes:
        aad = {"vault_id": meta["vault_id"], "suite": meta["suite"], "purpose": purpose}
        if purpose == "passphrase":
            # KDF params bind only the passphrase wrap, so a passphrase change
            # (new salt/params) leaves the recovery wrap valid.
            aad["kdf"] = meta["kdf"]
        return _canonical(aad)

    @staticmethod
    def _pass_key(meta: dict, passphrase: str) -> bytearray:
        k = meta["kdf"]
        params = Argon2Params(k["m_kib"], k["t"], k["p"])
        kek = argon2id(passphrase, _unb64(k["salt"]), params)
        key = bytearray(hkdf_expand(bytes(kek), b"polyglyph/v1/vault/pass-wrap", 32))
        wipe(kek)
        return key

    @staticmethod
    def _recovery_key(meta: dict, rkey: bytes) -> bytearray:
        prk = hkdf_extract(bytes.fromhex(meta["vault_id"]), rkey)
        return bytearray(hkdf_expand(prk, b"polyglyph/v1/vault/recovery-wrap", 32))

    @classmethod
    def _wrap(cls, meta: dict, kek: bytearray, master: bytearray, purpose: str) -> dict:
        nonce = os.urandom(12)
        ct = aead_encrypt(SUITES[meta["suite"]], bytes(kek), nonce, bytes(master), cls._wrap_aad(meta, purpose))
        wipe(kek)
        return {"nonce": _b64(nonce), "ct": _b64(ct)}

    @classmethod
    def _unwrap(cls, meta: dict, kek: bytearray, purpose: str) -> bytearray:
        w = meta[f"wrap_{purpose}"]
        try:
            return bytearray(aead_decrypt(SUITES[meta["suite"]], bytes(kek), _unb64(w["nonce"]),
                                          _unb64(w["ct"]), cls._wrap_aad(meta, purpose)))
        finally:
            wipe(kek)

    # ======================================================== lifecycle
    @classmethod
    def init(cls, path: Path, passphrase: str, params: Argon2Params = DEFAULT_ARGON2,
             suite: int = DEFAULT_SUITE) -> tuple["Vault", str]:
        """Create a vault. Returns (vault, recovery_code). Show the code ONCE."""
        path = Path(path)
        if (path / "vault.json").exists():
            raise VaultError(f"既に保管庫があります: {path}")
        check_suite(suite)
        params.check()
        master = bytearray(os.urandom(32))
        rkey, rcode = recovery.generate()
        meta = {
            "format": "polyglyph-vault", "version": VERSION, "vault_id": os.urandom(16).hex(),
            "suite": SUITE_NAMES[suite], "created": int(time.time()),
            "kdf": {"alg": "argon2id", "m_kib": params.memory_kib, "t": params.iterations,
                    "p": params.lanes, "salt": _b64(os.urandom(32))},
        }
        meta["wrap_passphrase"] = cls._wrap(meta, cls._pass_key(meta, passphrase), master, "passphrase")
        meta["wrap_recovery"] = cls._wrap(meta, cls._recovery_key(meta, rkey), master, "recovery")
        (path / "records").mkdir(parents=True, exist_ok=True)
        write_private_file(path / "vault.json", json.dumps(meta, indent=2).encode())
        v = cls(path, meta, master)
        v._index = {"generation": 0, "records": {}}
        v._save_index()
        return v, rcode

    @staticmethod
    def _read_meta(path: Path) -> dict:
        try:
            meta = json.loads((Path(path) / "vault.json").read_text("utf-8"))
        except FileNotFoundError:
            raise VaultError(f"保管庫が見つかりません: {path}") from None
        except ValueError as e:
            raise VaultError("vault.json の形式が不正です") from e
        if meta.get("format") != "polyglyph-vault" or meta.get("version") != VERSION:
            raise VaultError("保管庫の形式・版が不正です")
        return meta

    @classmethod
    def open(cls, path: Path, passphrase: str) -> "Vault":
        meta = cls._read_meta(path)
        try:
            master = cls._unwrap(meta, cls._pass_key(meta, passphrase), "passphrase")
        except DecryptionError:
            raise DecryptionError("保管庫を開けません（パスフレーズが違うか、vault.json が改ざんされています）") from None
        v = cls(path, meta, master)
        v._load_index()
        return v

    @classmethod
    def open_with_recovery(cls, path: Path, code: str) -> "Vault":
        meta = cls._read_meta(path)
        try:
            master = cls._unwrap(meta, cls._recovery_key(meta, recovery.decode(code)), "recovery")
        except DecryptionError:
            raise DecryptionError("回復コードで保管庫を開けません") from None
        v = cls(path, meta, master)
        v._load_index()
        return v

    def change_passphrase(self, new_passphrase: str, params: Argon2Params | None = None) -> None:
        meta = dict(self.meta)
        if params is not None:
            params.check()
            meta["kdf"] = {"alg": "argon2id", "m_kib": params.memory_kib, "t": params.iterations,
                           "p": params.lanes, "salt": _b64(os.urandom(32))}
        else:
            meta["kdf"] = dict(meta["kdf"], salt=_b64(os.urandom(32)))
        meta["wrap_passphrase"] = self._wrap(meta, self._pass_key(meta, new_passphrase), self._master, "passphrase")
        self._commit_meta(meta)  # wrap_recovery is unchanged and stays valid

    def rotate_recovery_code(self) -> str:
        rkey, rcode = recovery.generate()
        meta = dict(self.meta)
        meta["wrap_recovery"] = self._wrap(meta, self._recovery_key(meta, rkey), self._master, "recovery")
        self._commit_meta(meta)
        return rcode

    def _commit_meta(self, meta: dict) -> None:
        write_private_file(self.path / "vault.json", json.dumps(meta, indent=2).encode())
        self.meta = meta

    # ============================================================ index
    def _index_aad(self) -> bytes:
        return IDX_MAGIC + bytes([VERSION, self.suite]) + self.vault_id

    def _save_index(self) -> None:
        assert self._index is not None
        self._index["generation"] = int(self._index.get("generation", 0)) + 1
        self._index["updated"] = int(time.time())
        salt, nonce = os.urandom(32), os.urandom(12)
        key = bytearray(hkdf_expand(hkdf_extract(salt, self._sub("index")), b"index-write", 32))
        aad = self._index_aad() + salt
        pt = padding.pad(_canonical(self._index), padding.CT_JSON)
        try:
            ct = aead_encrypt(self.suite, bytes(key), nonce, pt, aad)
        finally:
            wipe(key)
        write_private_file(self.path / "index.pge", aad + nonce + ct)

    def _load_index(self) -> None:
        try:
            raw = (self.path / "index.pge").read_bytes()
        except FileNotFoundError:
            raise VaultIntegrityError("索引ファイル index.pge がありません") from None
        hl = len(self._index_aad())
        if raw[:hl] != self._index_aad():
            raise VaultIntegrityError("索引ファイルのヘッダが不正です")
        salt, nonce, ct = raw[hl:hl + 32], raw[hl + 32:hl + 44], raw[hl + 44:]
        key = bytearray(hkdf_expand(hkdf_extract(salt, self._sub("index")), b"index-write", 32))
        try:
            pt = aead_decrypt(self.suite, bytes(key), nonce, ct, raw[:hl + 32])
        except DecryptionError:
            raise VaultIntegrityError("索引ファイルが改ざんされています") from None
        finally:
            wipe(key)
        self._index = json.loads(padding.unpad(pt)[1])

    @property
    def generation(self) -> int:
        return int(self._index["generation"])

    # ========================================================== records
    def _record_path(self, rid: str) -> Path:
        if not _ID_RE.match(rid):
            raise VaultError("記録IDの形式が不正です")
        return self.path / "records" / f"{rid}.pgr"

    def _encrypt_record(self, rid: str, record: dict) -> bytes:
        dek = bytearray(os.urandom(32))
        wrap_key = bytearray(self._sub("record-wrap"))
        rid_b = bytes.fromhex(rid)
        wrap_nonce = os.urandom(12)
        try:
            wrapped = aead_encrypt(self.suite, bytes(wrap_key), wrap_nonce, bytes(dek),
                                   b"PGR-wrap" + self.vault_id + rid_b)
            header = REC_MAGIC + bytes([VERSION, self.suite]) + rid_b + wrap_nonce + wrapped
            nonce = os.urandom(12)
            pt = padding.pad(_canonical(record), padding.CT_JSON)
            ct = aead_encrypt(self.suite, bytes(dek), nonce, pt, header + nonce + self.vault_id)
        finally:
            wipe(dek)
            wipe(wrap_key)
        return header + nonce + ct

    def _decrypt_record_bytes(self, rid: str, raw: bytes) -> dict:
        hl = 3 + 2 + 16 + 12 + 48
        if len(raw) < hl + 12 + 16 or raw[:3] != REC_MAGIC or raw[3] != VERSION:
            raise VaultIntegrityError(f"記録 {rid} の形式が不正です")
        suite, rid_b = raw[4], raw[5:21]
        if suite != self.suite or rid_b.hex() != rid:
            raise VaultIntegrityError(f"記録 {rid} のヘッダが一致しません（入れ替えの可能性）")
        wrap_nonce, wrapped = raw[21:33], raw[33:81]
        nonce, ct = raw[81:93], raw[93:]
        wrap_key = bytearray(self._sub("record-wrap"))
        try:
            dek = bytearray(aead_decrypt(suite, bytes(wrap_key), wrap_nonce, wrapped,
                                         b"PGR-wrap" + self.vault_id + rid_b))
            pt = aead_decrypt(suite, bytes(dek), nonce, ct, raw[:81] + nonce + self.vault_id)
        except DecryptionError:
            raise VaultIntegrityError(f"記録 {rid} は改ざんされているか、別の保管庫のものです") from None
        finally:
            wipe(wrap_key)
            if "dek" in locals():
                wipe(dek)
        return json.loads(padding.unpad(pt)[1])

    def _write(self, rid: str, record: dict) -> None:
        blob = self._encrypt_record(rid, record)
        write_private_file(self._record_path(rid), blob)
        self._index["records"][rid] = {
            "title": record["title"], "tags": record["tags"], "category": record["category"],
            "created": record["created"], "updated": record["updated"],
            "size": len(record["body"].encode("utf-8")), "sha256": hashlib.sha256(blob).hexdigest(),
        }
        self._save_index()

    def add(self, title: str, body: str, tags: list[str] | None = None, category: str = "") -> str:
        body.encode("utf-8")  # reject unencodable text early
        rid = os.urandom(16).hex()
        now = int(time.time())
        rec = {"id": rid, "title": title, "body": body, "tags": sorted(set(tags or [])),
               "category": category, "created": now, "updated": now}
        self._write(rid, rec)
        return rid

    def resolve_id(self, prefix: str) -> str:
        prefix = prefix.lower()
        hits = [r for r in self._index["records"] if r.startswith(prefix)]
        if not prefix or len(hits) != 1:
            raise VaultError("記録IDが見つからないか、一意に決まりません" if not hits or not prefix
                             else f"ID の前方一致が {len(hits)} 件あります。もっと長く指定してください")
        return hits[0]

    def get(self, rid: str) -> dict:
        rid = self.resolve_id(rid)
        entry = self._index["records"][rid]
        try:
            raw = self._record_path(rid).read_bytes()
        except FileNotFoundError:
            raise VaultIntegrityError(f"記録ファイル {rid} がありません（削除された可能性）") from None
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise VaultIntegrityError(f"記録 {rid} が索引と一致しません（改ざん・差し替え・巻き戻しの可能性）")
        rec = self._decrypt_record_bytes(rid, raw)
        if rec.get("id") != rid:
            raise VaultIntegrityError(f"記録 {rid} の内容IDが一致しません")
        return rec

    def update(self, rid: str, *, title: str | None = None, body: str | None = None,
               tags: list[str] | None = None, category: str | None = None) -> None:
        rec = self.get(rid)
        if title is not None:
            rec["title"] = title
        if body is not None:
            rec["body"] = body
        if tags is not None:
            rec["tags"] = sorted(set(tags))
        if category is not None:
            rec["category"] = category
        rec["updated"] = int(time.time())
        self._write(rec["id"], rec)  # new random DEK on every write

    def delete(self, rid: str) -> None:
        rid = self.resolve_id(rid)
        del self._index["records"][rid]
        self._save_index()
        self._record_path(rid).unlink(missing_ok=True)

    # ===================================================== organisation
    def list(self, *, category: str | None = None, tag: str | None = None) -> list[RecordMeta]:
        out = []
        for rid, e in self._index["records"].items():
            if category is not None and e["category"] != category:
                continue
            if tag is not None and tag not in e["tags"]:
                continue
            out.append(RecordMeta(rid, e["title"], e["tags"], e["category"], e["created"], e["updated"],
                                  e["size"], e["sha256"]))
        return sorted(out, key=lambda m: (m.created, m.id))

    def categories(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for e in self._index["records"].values():
            c[e["category"]] = c.get(e["category"], 0) + 1
        return dict(sorted(c.items()))

    def tags(self) -> dict[str, int]:
        c: dict[str, int] = {}
        for e in self._index["records"].values():
            for t in e["tags"]:
                c[t] = c.get(t, 0) + 1
        return dict(sorted(c.items()))

    def search(self, query: str, *, fulltext: bool = False) -> list[RecordMeta]:
        """Case-insensitive substring search, performed locally in memory."""
        q = query.casefold()
        hits = []
        for m in self.list():
            hay = " ".join([m.title, m.category, *m.tags]).casefold()
            if q in hay or (fulltext and q in self.get(m.id)["body"].casefold()):
                hits.append(m)
        return hits

    # ======================================================== integrity
    def verify(self) -> list[str]:
        """Return a list of problems (empty list = vault is intact)."""
        problems = []
        for rid in list(self._index["records"]):
            try:
                self.get(rid)
            except VaultIntegrityError as e:
                problems.append(str(e))
        indexed = set(self._index["records"])
        for f in sorted((self.path / "records").glob("*")):
            if f.suffix != ".pgr" or f.stem not in indexed:
                problems.append(f"索引に無いファイルがあります: records/{f.name}")
        return problems

    # =========================================================== backup
    def _backup_header(self, salt: bytes) -> dict:
        return {"format": BAK_FORMAT, "version": VERSION, "vault_json": json.dumps(self.meta, sort_keys=True),
                "salt": _b64(salt), "created": int(time.time()), "generation": self.generation}

    def backup(self, out: Path) -> Path:
        files = {"index.pge": (self.path / "index.pge").read_bytes()}
        for rid in self._index["records"]:
            files[f"records/{rid}.pgr"] = self._record_path(rid).read_bytes()
        salt, nonce = os.urandom(32), os.urandom(12)
        header = self._backup_header(salt)
        key = bytearray(hkdf_expand(hkdf_extract(salt, self._sub("backup")), b"backup", 32))
        payload = padding.pad(_canonical({k: _b64(v) for k, v in files.items()}), padding.CT_JSON)
        try:
            ct = aead_encrypt(self.suite, bytes(key), nonce, payload, _canonical(header))
        finally:
            wipe(key)
        doc = dict(header, nonce=_b64(nonce), ciphertext=_b64(ct))
        write_private_file(Path(out), json.dumps(doc).encode())
        return Path(out)

    @classmethod
    def restore(cls, backup_file: Path, dest: Path, *, passphrase: str | None = None,
                recovery_code: str | None = None) -> "Vault":
        dest = Path(dest)
        if (dest / "vault.json").exists():
            raise VaultError(f"復元先に既に保管庫があります: {dest}")
        try:
            doc = json.loads(Path(backup_file).read_text("utf-8"))
            header = {k: doc[k] for k in ("format", "version", "vault_json", "salt", "created", "generation")}
            meta = json.loads(header["vault_json"])
            if header["format"] != BAK_FORMAT or header["version"] != VERSION:
                raise FormatError("バックアップの形式が不正です")
        except (KeyError, ValueError) as e:
            raise FormatError("バックアップの形式が不正です") from e
        if passphrase is not None:
            master = cls._unwrap(meta, cls._pass_key(meta, passphrase), "passphrase")
        elif recovery_code is not None:
            master = cls._unwrap(meta, cls._recovery_key(meta, recovery.decode(recovery_code)), "recovery")
        else:
            raise ValueError("passphrase or recovery_code required")
        tmp = cls(dest, meta, master)
        key = bytearray(hkdf_expand(hkdf_extract(_unb64(header["salt"]), tmp._sub("backup")), b"backup", 32))
        try:
            payload = aead_decrypt(tmp.suite, bytes(key), _unb64(doc["nonce"]), _unb64(doc["ciphertext"]),
                                   _canonical(header))
        except DecryptionError:
            tmp.close()
            raise VaultIntegrityError("バックアップが改ざんされています") from None
        finally:
            wipe(key)
        files = json.loads(padding.unpad(payload)[1])
        for rel in files:  # validate every path before writing anything
            if rel != "index.pge" and not re.match(r"^records/[0-9a-f]{32}\.pgr$", rel):
                tmp.close()
                raise VaultIntegrityError(f"バックアップに不正なパスがあります: {rel!r}")
        (dest / "records").mkdir(parents=True, exist_ok=True)
        for rel, b64 in files.items():
            write_private_file(dest / rel, _unb64(b64))
        write_private_file(dest / "vault.json", json.dumps(meta, indent=2).encode())
        tmp._load_index()
        problems = tmp.verify()
        if problems:
            raise VaultIntegrityError("復元後の検証に失敗しました: " + "; ".join(problems))
        return tmp

    # =========================================================== export
    def export_markdown(self, ids: list[str]) -> str:
        """Plaintext export of user-selected records (for selective disclosure)."""
        parts = []
        for rid in ids:
            r = self.get(rid)
            parts.append(
                f"## {r['title']}\n\n- ID: {r['id']}\n- 分類: {r['category'] or '(なし)'}\n"
                f"- タグ: {', '.join(r['tags']) or '(なし)'}\n"
                f"- 作成: {time.strftime('%Y-%m-%d %H:%M', time.localtime(r['created']))}\n\n{r['body']}\n")
        return "\n".join(parts)
