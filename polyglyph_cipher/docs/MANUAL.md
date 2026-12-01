# Polyglyph 操作マニュアル

## 1. インストール

必要なもの：Python 3.10 以上、`cryptography` 44.0 以上（Argon2id を含む版）。

```bash
cd polyglyph_cipher
python3 -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m polyglyph --help
python -m pytest -q               # 自己検証（任意）
```

ネットワーク接続はインストール時以外は不要です。本ソフトウェアは通信を一切行いません。

スマートフォンで使う場合：暗号化・復号は PC（または Pythonista / Termux などの Python 実行環境）で行い、
スマートフォンでは暗号文（`PG1:` で始まる文字列）をコピー・貼り付け・共有するだけで扱えます。
暗号文は標準キーボードで入力可能な文字のみで構成されています。

## 2. 基本概念

| 用語 | 意味 |
|---|---|
| 身元鍵 | 自分の秘密鍵（`~/.polyglyph/identity.key`、パスフレーズで暗号化） |
| 公開鍵カード | 相手に渡す公開情報（`~/.polyglyph/identity.pub`） |
| フィンガープリント | 公開鍵カードの照合用 40 桁の 16 進数。**必ず別経路で照合** |
| 方式A | 公開鍵方式。相手の公開鍵カードを登録して送る |
| 方式B | 事前に決めた共有パスフレーズで暗号化 |
| 保管庫 | 作業記録をローカルで暗号化保存する場所（`~/.polyglyph/vault/`） |
| 回復コード | 保管庫のパスフレーズを忘れたときの復旧用コード（紙に保管） |

`--home DIR` または環境変数 `POLYGLYPH_HOME` で保存場所を変更できます。

## 3. 方式A：公開鍵方式で送受信する

### 3-1. 鍵ペアを作る（各自1回）

```bash
python -m polyglyph id init --name "山田"
# 新しいパスフレーズを2回入力（画面には表示されません）
# → フィンガープリント: 44E4 BEDD A973 96A1 ...
```

### 3-2. 公開鍵カードを交換し、フィンガープリントを照合する

1. `~/.polyglyph/identity.pub` の内容（`PG1:...`）を相手に送る（チャット・メールで可）。
2. **電話・対面など別の経路で**、お互いのフィンガープリントを読み上げる。
3. 受け取ったカードを登録：

```bash
python -m polyglyph contact add sato --card-file sato.pub
# 相手から別経路で聞いたフィンガープリントを入力してください: 9F2C 11AB ...
```

一致しない場合は登録されません（すり替え＝中間者攻撃の可能性）。

### 3-3. 暗号化

```bash
python -m polyglyph encrypt --to sato --text "明日10時に集合"
python -m polyglyph encrypt --to sato --in 報告書.txt --out 報告書.pg --wrap 40
python -m polyglyph encrypt --to sato --binary --in 図面.pdf --out 図面.pg
python -m polyglyph encrypt --to sato --suite aes-256-gcm --text "..."
```

出力された `PG1:` で始まる文字列をそのまま送ります。途中の改行・空白は復号時に無視されます。

### 3-4. 復号

```bash
python -m polyglyph decrypt --in 受信.pg
pbpaste | python -m polyglyph decrypt          # クリップボードから（macOS）
python -m polyglyph decrypt --in 図面.pg --out 図面.pdf
```

方式A / B は自動判別します。送信者は信頼済み連絡先から自動で特定され、標準エラーに表示されます。

## 4. 方式B：共有パスフレーズ

```bash
python -m polyglyph encrypt --psk --text "会議資料は共有フォルダ"
python -m polyglyph decrypt --in msg.pg       # パスフレーズを入力
```

- パスフレーズは暗号文と**別の経路**で事前に共有してください。
- 推奨：ランダムに選んだ 6 単語以上（例：「みかん 電車 青い 鉛筆 北 雪」）。
- 古いスマートフォン相当の環境で復号する場合は `--kdf mobile`（19MiB）を指定。

## 5. エラー表示

| 表示 | 意味 | 対処 |
|---|---|---|
| `N文字目の 'x' が不正です` / `チェックサム不一致` | コピー時の欠落・追加・変換（伝送上の破損） | 暗号文を再送してもらう |
| `復号に失敗しました（鍵・パスフレーズが違うか、暗号文が改ざんされています）` | 認証失敗。原文は一切出力されません | パスフレーズ・宛先・送信者の登録を確認。改ざんの可能性も考慮 |
| `フィンガープリントが一致しません` | カードがすり替えられている可能性 | 相手と再度別経路で確認 |
| `連絡先ファイルの署名が不正です` | `contacts.json` が改ざんされた | バックアップから戻すか、再登録 |

## 6. 作業記録の暗号化保管庫

### 6-1. 作成

```bash
python -m polyglyph vault init
# → 回復コード: 5H65A-26YW4-ZT4J9-...   ← 紙に書いて保管（一度しか表示されません）
```

### 6-2. 記録の追加・閲覧・編集・削除

```bash
python -m polyglyph vault add --title "暗号設計 第1版" --category 設計書 --tag 暗号 --tag 設計 --in design.md
python -m polyglyph vault add --title "Claude との相談メモ" --category 会話記録 --text "鍵管理方式を比較した"
python -m polyglyph vault list                      # 一覧（作成日順）
python -m polyglyph vault list --category 設計書
python -m polyglyph vault list --tag 暗号
python -m polyglyph vault search 暗号               # タイトル・分類・タグ
python -m polyglyph vault search HKDF --fulltext    # 本文も（全記録をローカルで復号して検索）
python -m polyglyph vault classes                   # 分類・タグの集計
python -m polyglyph vault show 1a2b3c               # ID は前方一致で指定可
python -m polyglyph vault edit 1a2b3c --in design_v2.md --tag 改訂
python -m polyglyph vault delete 1a2b3c
```

各記録は書き込みのたびに新しい独立した鍵で暗号化されます。

### 6-3. 完全性の検証

```bash
python -m polyglyph vault verify
# 世代番号: 42  記録数: 17
# OK: すべての記録の完全性を確認しました
```

世代番号を手帳など保管庫と別の場所に控えておくと、保管庫全体の巻き戻しにも気付けます。

### 6-4. バックアップと復元

```bash
python -m polyglyph vault backup ~/外部ドライブ/vault-2026-12-01.pgb
python -m polyglyph vault --vault ~/新しい場所 restore ~/外部ドライブ/vault-2026-12-01.pgb
```

バックアップファイルは暗号化済みなので外部ドライブやクラウドストレージに置けます。復元にはパスフレーズまたは回復コードが必要です。

### 6-5. パスフレーズ変更・忘れたとき

```bash
python -m polyglyph vault passwd              # 変更（回復コードは引き続き有効）
python -m polyglyph vault recover             # 回復コードで開いて新しいパスフレーズを設定
python -m polyglyph vault rotate-recovery     # 回復コードを作り直す（紛失・漏洩の疑いがあるとき）
```

注意：`rotate-recovery` 後も、**それ以前に作ったバックアップ**は古い回復コードで開けます。

### 6-6. Claude などに一部だけ見せる（選択的開示）

```bash
python -m polyglyph vault export 1a2b3c 4d5e6f --out 共有用.md
```

書き出されたのは**平文**です。共有前に内容を確認し、鍵・パスワード・個人情報などを削除してください。
一度送信した内容は、本システムでは取り消し・暗号化できません（[SPEC.md §9](SPEC.md)）。

### 6-7. 身元鍵のバックアップ

`~/.polyglyph/identity.key` はパスフレーズで暗号化済みです。このファイルを外部媒体にコピーしてください。
パスフレーズを忘れると身元鍵は復旧できません。その場合は新しい鍵を作り、相手にフィンガープリントを再照合してもらいます。

## 7. スクリプトからの利用

パスフレーズは通常、端末から非表示で入力します。自動化する場合のみ、環境変数名を明示的に指定できます：

```bash
python -m polyglyph encrypt --psk --pass-env MY_PSK --text "..."
python -m polyglyph vault list --pass-env VAULT_PASS
python -m polyglyph vault recover --recovery-env RC --new-pass-env NEWPASS
```

環境変数は同じユーザーの他プロセスやシェル履歴から読まれる可能性があります。対話利用では使わないでください。

## 8. Python API

```python
from polyglyph.identity import Identity
from polyglyph import messages

alice, bob = Identity.generate("Alice"), Identity.generate("Bob")
ct = messages.encrypt_pk("こんにちは", alice, bob.public_card())
print(messages.decrypt_pk(ct, bob, [("alice", alice.public_card())]).text)

ct = messages.encrypt_psk("合言葉方式", "強いパスフレーズ")
print(messages.decrypt_psk(ct, "強いパスフレーズ").text)
```
