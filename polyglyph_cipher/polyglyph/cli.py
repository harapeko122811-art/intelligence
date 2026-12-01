"""Command line interface. Run ``python -m polyglyph --help``.

Secrets are read from the terminal without echo. For scripts/tests, the
flags --pass-env / --new-pass-env / --recovery-env name an environment
variable to read instead (explicit opt-in). Secrets are never printed or logged.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path

from . import __version__, armor, crypto, messages
from .contacts import ContactBook
from .errors import PolyglyphError
from .identity import Identity, PublicCard, normalize_fingerprint
from .secrets_util import read_secret
from .vault import Vault

log = logging.getLogger("polyglyph")

KDF_PROFILES = {
    "standard": crypto.DEFAULT_ARGON2,                         # RFC 9106 second recommendation
    "mobile": crypto.Argon2Params(19 * 1024, 2, 1),            # OWASP minimum
    "test": crypto.FAST_ARGON2_FOR_TESTS,                      # INSECURE: tests only
}


# ----------------------------------------------------------------- helpers

def _home(args) -> Path:
    return Path(args.home or os.environ.get("POLYGLYPH_HOME") or Path.home() / ".polyglyph")


def _secret(args, prompt: str, attr: str = "pass_env", confirm: bool = False) -> str:
    return read_secret(prompt, env_var=getattr(args, attr, None), confirm=confirm)


def _kdf(args) -> crypto.Argon2Params:
    if args.kdf == "test":
        print("警告: KDF プロファイル 'test' は試験専用で安全ではありません", file=sys.stderr)
    return KDF_PROFILES[args.kdf]


def _read_input_text(args) -> str:
    if getattr(args, "text", None) is not None:
        return args.text
    if args.infile:
        return Path(args.infile).read_text("utf-8")
    return sys.stdin.read()


def _read_input_bytes(args) -> bytes:
    if args.infile:
        return Path(args.infile).read_bytes()
    return sys.stdin.buffer.read()


def _write_output(args, data: str | bytes) -> None:
    if args.outfile:
        p = Path(args.outfile)
        p.write_bytes(data) if isinstance(data, bytes) else p.write_text(data, "utf-8")
        print(f"書き出しました: {p}", file=sys.stderr)
    elif isinstance(data, bytes):
        raise PolyglyphError("バイナリ内容は --out でファイルに書き出してください")
    else:
        sys.stdout.write(data if data.endswith("\n") else data + "\n")


def _load_identity(args) -> Identity:
    return Identity.load(_home(args) / "identity.key", _secret(args, "身元鍵のパスフレーズ: "))


def _ts(t: int) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))


# ---------------------------------------------------------------- identity

def cmd_id_init(args) -> None:
    home = _home(args)
    if (home / "identity.key").exists():
        raise PolyglyphError(f"既に身元鍵があります: {home / 'identity.key'}")
    ident = Identity.generate(args.name)
    ident.save(home / "identity.key", _secret(args, "新しいパスフレーズ: ", confirm=True), _kdf(args))
    card = ident.public_card()
    (home / "identity.pub").write_text(armor.wrap(card.to_text(), args.wrap) + "\n", "utf-8")
    print(f"身元鍵を作成しました: {home / 'identity.key'}")
    print(f"公開鍵カード: {home / 'identity.pub'}（相手に渡してください）")
    print(f"フィンガープリント: {card.fingerprint}")
    print("※ 相手には、カードとは別の経路（対面・電話）でフィンガープリントを伝えてください。")


def cmd_id_show(args) -> None:
    card = PublicCard.from_text((_home(args) / "identity.pub").read_text("utf-8"))
    print(f"名前: {card.name}\n作成: {_ts(card.created)}\nフィンガープリント: {card.fingerprint}\n")
    print(armor.wrap(card.to_text(), args.wrap))


def cmd_id_passwd(args) -> None:
    ident = _load_identity(args)
    ident.save(_home(args) / "identity.key",
               _secret(args, "新しいパスフレーズ: ", "new_pass_env", confirm=True), _kdf(args))
    print("身元鍵のパスフレーズを変更しました")


def cmd_fingerprint(args) -> None:
    text = Path(args.card_file).read_text("utf-8") if args.card_file else sys.stdin.read()
    card = PublicCard.from_text(text)
    print(f"名前（自己申告）: {card.name}\nフィンガープリント: {card.fingerprint}")


# ---------------------------------------------------------------- contacts

def cmd_contact_add(args) -> None:
    ident = _load_identity(args)
    book = ContactBook.load(_home(args) / "contacts.json", ident)
    text = Path(args.card_file).read_text("utf-8") if args.card_file else args.card
    if not text:
        raise PolyglyphError("--card-file または --card で公開鍵カードを指定してください")
    card = PublicCard.from_text(text)
    print(f"カードの名前（自己申告）: {card.name}")
    print(f"計算したフィンガープリント: {card.fingerprint}")
    fp = args.fingerprint
    if fp is None:
        if not sys.stdin.isatty():
            raise PolyglyphError("非対話では --fingerprint に、別経路で確認した値を指定してください")
        fp = input("相手から別経路で聞いたフィンガープリントを入力してください: ")
    book.add(args.name, card, fp)
    book.save(_home(args) / "contacts.json")
    print(f"信頼済み連絡先に登録しました: {args.name}")


def cmd_contact_list(args) -> None:
    book = ContactBook.load(_home(args) / "contacts.json", _load_identity(args))
    for e in book.entries:
        print(f"{e['name']}\t{e['fingerprint']}\t確認日 {_ts(e['verified_at'])}")
    if not book.entries:
        print("（登録なし）")


def cmd_contact_remove(args) -> None:
    ident = _load_identity(args)
    book = ContactBook.load(_home(args) / "contacts.json", ident)
    book.remove(args.name)
    book.save(_home(args) / "contacts.json")
    print(f"削除しました: {args.name}")


# --------------------------------------------------------- encrypt/decrypt

def cmd_encrypt(args) -> None:
    suite = crypto.SUITES[args.suite]
    data: str | bytes = _read_input_bytes(args) if args.binary else _read_input_text(args)
    if args.psk:
        secret = _secret(args, "共有パスフレーズ: ", confirm=args.pass_env is None)
        out = messages.encrypt_psk(data, secret, suite, _kdf(args))
    else:
        ident = _load_identity(args)
        book = ContactBook.load(_home(args) / "contacts.json", ident)
        out = messages.encrypt_pk(data, ident, book.get(args.to), suite)
    log.debug("encrypted: mode=%s suite=%s chars=%d", "psk" if args.psk else "pk", args.suite, len(out))
    _write_output(args, armor.wrap(out, args.wrap))


def cmd_decrypt(args) -> None:
    text = Path(args.infile).read_text("utf-8") if args.infile else sys.stdin.read()
    mode = messages.inspect(text)["mode"]
    if mode.startswith("psk"):
        result = messages.decrypt_psk(text, _secret(args, "共有パスフレーズ: "))
    else:
        ident = _load_identity(args)
        book = ContactBook.load(_home(args) / "contacts.json", ident)
        result = messages.decrypt_pk(text, ident, book.cards())
        print(f"送信者（検証済み）: {result.sender_name}  [{result.sender.fingerprint}]", file=sys.stderr)
    _write_output(args, result.text if result.content_type == 1 else result.data)


def cmd_inspect(args) -> None:
    text = Path(args.infile).read_text("utf-8") if args.infile else sys.stdin.read()
    print(json.dumps(messages.inspect(text), ensure_ascii=False, indent=2))


# ------------------------------------------------------------------- vault

def _vault_path(args) -> Path:
    return Path(args.vault or _home(args) / "vault")


def _open_vault(args) -> Vault:
    if getattr(args, "recovery_env", None):
        return Vault.open_with_recovery(_vault_path(args), _secret(args, "", "recovery_env"))
    return Vault.open(_vault_path(args), _secret(args, "保管庫のパスフレーズ: "))


def cmd_vault_init(args) -> None:
    v, code = Vault.init(_vault_path(args), _secret(args, "新しいパスフレーズ: ", confirm=True),
                         _kdf(args), crypto.SUITES[args.suite])
    v.close()
    print(f"保管庫を作成しました: {_vault_path(args)}")
    print("\n回復コード（この画面でしか表示されません。紙に書いて安全な場所に保管してください）:")
    print(f"\n    {code}\n")
    print("パスフレーズを忘れた場合、この回復コードが無ければ記録は復号できません。")


def cmd_vault_add(args) -> None:
    body = _read_input_text(args)
    with _open_vault(args) as v:
        rid = v.add(args.title, body, args.tag or [], args.category or "")
        print(f"追加しました: {rid}  (世代 {v.generation})")


def _print_metas(metas) -> None:
    for m in metas:
        tags = ",".join(m.tags)
        print(f"{m.id[:12]}  {_ts(m.created)}  [{m.category}]  {m.title}  {('#' + tags) if tags else ''}")
    if not metas:
        print("（該当なし）")


def cmd_vault_list(args) -> None:
    with _open_vault(args) as v:
        _print_metas(v.list(category=args.category, tag=args.tag))


def cmd_vault_search(args) -> None:
    with _open_vault(args) as v:
        _print_metas(v.search(args.query, fulltext=args.fulltext))


def cmd_vault_show(args) -> None:
    with _open_vault(args) as v:
        r = v.get(args.id)
        print(f"# {r['title']}\nID: {r['id']}\n分類: {r['category']}\nタグ: {', '.join(r['tags'])}\n"
              f"作成: {_ts(r['created'])}  更新: {_ts(r['updated'])}\n")
        print(r["body"])


def cmd_vault_edit(args) -> None:
    body = None
    if args.infile or args.text is not None:
        body = _read_input_text(args)
    with _open_vault(args) as v:
        v.update(args.id, title=args.title, body=body, tags=args.tag, category=args.category)
        print(f"更新しました（新しい記録鍵で再暗号化） 世代 {v.generation}")


def cmd_vault_delete(args) -> None:
    with _open_vault(args) as v:
        v.delete(args.id)
        print("削除しました（注意: ファイルシステム上の痕跡やバックアップ内のコピーは残ります）")


def cmd_vault_classes(args) -> None:
    with _open_vault(args) as v:
        print("分類:")
        for k, n in v.categories().items():
            print(f"  {k or '(なし)'}: {n}")
        print("タグ:")
        for k, n in v.tags().items():
            print(f"  {k}: {n}")


def cmd_vault_verify(args) -> None:
    with _open_vault(args) as v:
        problems = v.verify()
        print(f"世代番号: {v.generation}  記録数: {len(v.list())}")
        if problems:
            for p in problems:
                print("NG: " + p)
            raise SystemExit(3)
        print("OK: すべての記録の完全性を確認しました")
        print("（保管庫全体の巻き戻しは検知できません。世代番号を別の場所に控えて照合してください）")


def cmd_vault_backup(args) -> None:
    with _open_vault(args) as v:
        out = v.backup(Path(args.output))
        print(f"暗号化バックアップを作成しました: {out}  (世代 {v.generation})")


def cmd_vault_restore(args) -> None:
    if args.recovery_env:
        v = Vault.restore(Path(args.backup), _vault_path(args),
                          recovery_code=_secret(args, "", "recovery_env"))
    else:
        v = Vault.restore(Path(args.backup), _vault_path(args), passphrase=_secret(args, "保管庫のパスフレーズ: "))
    with v:
        print(f"復元し、検証しました: {_vault_path(args)}  記録数 {len(v.list())}  世代 {v.generation}")


def cmd_vault_recover(args) -> None:
    code = _secret(args, "回復コード: ", "recovery_env")
    with Vault.open_with_recovery(_vault_path(args), code) as v:
        v.change_passphrase(_secret(args, "新しいパスフレーズ: ", "new_pass_env", confirm=True), _kdf(args))
        print("回復コードで保管庫を開き、新しいパスフレーズを設定しました")


def cmd_vault_passwd(args) -> None:
    with _open_vault(args) as v:
        v.change_passphrase(_secret(args, "新しいパスフレーズ: ", "new_pass_env", confirm=True), _kdf(args))
        print("パスフレーズを変更しました（回復コードは引き続き有効です）")


def cmd_vault_rotate_recovery(args) -> None:
    with _open_vault(args) as v:
        code = v.rotate_recovery_code()
    print("新しい回復コード（古いコードは無効になりました）:\n")
    print(f"    {code}\n")
    print("注意: 古い回復コードは、以前に作成したバックアップに対しては引き続き有効です。")


def cmd_vault_export(args) -> None:
    with _open_vault(args) as v:
        md = v.export_markdown(args.id)
    print("警告: 平文で書き出します。共有前に内容を確認し、不要な秘密情報を削除してください。", file=sys.stderr)
    _write_output(args, md)


# ---------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="polyglyph", description="Polyglyph 暗号表現システム（ローカル専用）")
    p.add_argument("--version", action="version", version=f"polyglyph {__version__}")
    p.add_argument("--home", help="鍵ストアのディレクトリ（既定: $POLYGLYPH_HOME または ~/.polyglyph）")
    p.add_argument("-v", "--verbose", action="store_true", help="デバッグログ（秘密情報は出力されません）")
    sub = p.add_subparsers(dest="cmd", required=True)

    def secrets(sp, new=False, recovery=False):
        sp.add_argument("--pass-env", metavar="VAR", help="パスフレーズを環境変数 VAR から読む（スクリプト用）")
        if new:
            sp.add_argument("--new-pass-env", metavar="VAR", help="新しいパスフレーズを環境変数 VAR から読む")
        if recovery:
            sp.add_argument("--recovery-env", metavar="VAR", help="回復コードを環境変数 VAR から読む")

    def kdf(sp):
        sp.add_argument("--kdf", choices=list(KDF_PROFILES), default="standard",
                        help="Argon2id 設定: standard=64MiB/t3/p4, mobile=19MiB/t2/p1, test=試験専用")

    def io(sp, text=True):
        sp.add_argument("--in", dest="infile", help="入力ファイル（省略時は標準入力）")
        sp.add_argument("--out", dest="outfile", help="出力ファイル（省略時は標準出力）")
        if text:
            sp.add_argument("--text", help="入力文字列を直接指定")

    # identity
    pid = sub.add_parser("id", help="身元鍵（方式A: 自動生成）").add_subparsers(dest="sub", required=True)
    sp = pid.add_parser("init", help="鍵ペアを生成")
    sp.add_argument("--name", required=True)
    sp.add_argument("--wrap", type=int, default=40)
    secrets(sp); kdf(sp); sp.set_defaults(func=cmd_id_init)
    sp = pid.add_parser("show", help="自分の公開鍵カードとフィンガープリント")
    sp.add_argument("--wrap", type=int, default=40); sp.set_defaults(func=cmd_id_show)
    sp = pid.add_parser("passwd", help="身元鍵のパスフレーズ変更")
    secrets(sp, new=True); kdf(sp); sp.set_defaults(func=cmd_id_passwd)

    sp = sub.add_parser("fingerprint", help="公開鍵カードのフィンガープリントを表示")
    sp.add_argument("--card-file"); sp.set_defaults(func=cmd_fingerprint)

    # contacts
    pc = sub.add_parser("contact", help="信頼済み連絡先").add_subparsers(dest="sub", required=True)
    sp = pc.add_parser("add", help="公開鍵カードをフィンガープリント照合のうえ登録")
    sp.add_argument("name"); sp.add_argument("--card-file"); sp.add_argument("--card")
    sp.add_argument("--fingerprint", help="別経路で確認したフィンガープリント")
    secrets(sp); sp.set_defaults(func=cmd_contact_add)
    sp = pc.add_parser("list"); secrets(sp); sp.set_defaults(func=cmd_contact_list)
    sp = pc.add_parser("remove"); sp.add_argument("name"); secrets(sp); sp.set_defaults(func=cmd_contact_remove)

    # encrypt / decrypt
    sp = sub.add_parser("encrypt", help="暗号化")
    g = sp.add_mutually_exclusive_group(required=True)
    g.add_argument("--to", help="宛先（信頼済み連絡先名）: 方式A")
    g.add_argument("--psk", action="store_true", help="共有パスフレーズ: 方式B")
    sp.add_argument("--suite", choices=list(crypto.SUITES), default="chacha20-poly1305")
    sp.add_argument("--binary", action="store_true", help="入力をバイナリファイルとして扱う")
    sp.add_argument("--wrap", type=int, default=0, help="N 文字ごとに改行（復号時は無視される）")
    io(sp); secrets(sp); kdf(sp); sp.set_defaults(func=cmd_encrypt)
    sp = sub.add_parser("decrypt", help="復号（方式は自動判別）")
    io(sp, text=False); secrets(sp); sp.set_defaults(func=cmd_decrypt)
    sp = sub.add_parser("inspect", help="暗号文の公開メタデータを表示（鍵不要）")
    sp.add_argument("--in", dest="infile"); sp.set_defaults(func=cmd_inspect)

    # vault
    pv = sub.add_parser("vault", help="作業記録の暗号化保管庫")
    pv.add_argument("--vault", help="保管庫ディレクトリ（既定: <home>/vault）")
    vs = pv.add_subparsers(dest="sub", required=True)
    sp = vs.add_parser("init"); secrets(sp); kdf(sp)
    sp.add_argument("--suite", choices=list(crypto.SUITES), default="chacha20-poly1305")
    sp.set_defaults(func=cmd_vault_init)
    sp = vs.add_parser("add"); sp.add_argument("--title", required=True)
    sp.add_argument("--tag", action="append"); sp.add_argument("--category")
    io(sp); secrets(sp, recovery=True); sp.set_defaults(func=cmd_vault_add)
    sp = vs.add_parser("list"); sp.add_argument("--tag"); sp.add_argument("--category")
    secrets(sp, recovery=True); sp.set_defaults(func=cmd_vault_list)
    sp = vs.add_parser("search"); sp.add_argument("query"); sp.add_argument("--fulltext", action="store_true")
    secrets(sp, recovery=True); sp.set_defaults(func=cmd_vault_search)
    sp = vs.add_parser("show"); sp.add_argument("id"); secrets(sp, recovery=True); sp.set_defaults(func=cmd_vault_show)
    sp = vs.add_parser("edit"); sp.add_argument("id"); sp.add_argument("--title")
    sp.add_argument("--tag", action="append"); sp.add_argument("--category")
    io(sp); secrets(sp, recovery=True); sp.set_defaults(func=cmd_vault_edit)
    sp = vs.add_parser("delete"); sp.add_argument("id"); secrets(sp, recovery=True); sp.set_defaults(func=cmd_vault_delete)
    sp = vs.add_parser("classes", help="分類・タグの一覧"); secrets(sp, recovery=True)
    sp.set_defaults(func=cmd_vault_classes)
    sp = vs.add_parser("verify"); secrets(sp, recovery=True); sp.set_defaults(func=cmd_vault_verify)
    sp = vs.add_parser("backup"); sp.add_argument("output"); secrets(sp, recovery=True)
    sp.set_defaults(func=cmd_vault_backup)
    sp = vs.add_parser("restore"); sp.add_argument("backup"); secrets(sp, recovery=True)
    sp.set_defaults(func=cmd_vault_restore)
    sp = vs.add_parser("recover", help="回復コードで開き、新しいパスフレーズを設定")
    secrets(sp, new=True, recovery=True); kdf(sp); sp.set_defaults(func=cmd_vault_recover)
    sp = vs.add_parser("passwd"); secrets(sp, new=True, recovery=True); kdf(sp)
    sp.set_defaults(func=cmd_vault_passwd)
    sp = vs.add_parser("rotate-recovery"); secrets(sp, recovery=True); sp.set_defaults(func=cmd_vault_rotate_recovery)
    sp = vs.add_parser("export", help="選択した記録だけを平文で書き出す（選択的開示）")
    sp.add_argument("id", nargs="+"); sp.add_argument("--out", dest="outfile")
    secrets(sp, recovery=True); sp.set_defaults(func=cmd_vault_export)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING,
                        format="%(levelname)s %(name)s: %(message)s")
    try:
        args.func(args)
    except PolyglyphError as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 1
    except (FileNotFoundError, UnicodeDecodeError, ValueError) as e:
        print(f"エラー: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    except BrokenPipeError:  # e.g. output piped into `head`
        sys.stderr.close()
        return 0
    return 0
