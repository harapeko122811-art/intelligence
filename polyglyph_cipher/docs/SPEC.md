# Polyglyph 技術仕様書（鍵生成・鍵共有・形式・保護範囲）

版: 1.0（実装 `polyglyph` 1.0.0 に対応）。整数はすべてビッグエンディアン。`|` は連結。

## 1. 使用する暗号プリミティブ

すべて `cryptography` ライブラリ（OpenSSL / Rust 実装）を使用し、独自実装はありません。

| 用途 | アルゴリズム | 規格 |
|---|---|---|
| 鍵共有 | X25519 | RFC 7748 |
| 署名（公開鍵カード・連絡先一覧） | Ed25519 | RFC 8032 |
| 鍵導出 | HKDF-SHA256（Extract は HMAC-SHA256、Expand は `HKDFExpand`） | RFC 5869 |
| パスワード鍵導出 | Argon2id | RFC 9106 |
| 認証付き暗号（既定） | ChaCha20-Poly1305 | RFC 8439 |
| 認証付き暗号（選択可） | AES-256-GCM | NIST SP 800-38D |
| 乱数 | OS の CSPRNG（`os.urandom` / ライブラリ内部） | — |

表現層の `SeedStream`（SHA-256 カウンタモード）は**公開シードからの決定的な並べ替え専用**で、秘密値の生成には使いません。

## 2. 方式A：自動生成鍵（公開鍵方式）

### 2-1. 身元鍵

`id init` で Ed25519 鍵と X25519 鍵を独立に CSPRNG で生成します。

### 2-2. 公開鍵カード

```
card = "PGC" | 0x01 | name_len:1 | name(UTF-8, ≤64B) | ed_pub:32 | x_pub:32 | created:8 | sig:64
sig  = Ed25519.sign(ed_priv, "polyglyph/v1/card" | card[0 .. created])
```

カードは Polyglyph 表現（`PG1:...`）でテキスト化して受け渡します。

### 2-3. フィンガープリントと真正性確認（中間者攻撃対策）

```
fingerprint = HEX( SHA-256("polyglyph/v1/fp" | ed_pub | x_pub)[0:20] )  → "XXXX XXXX ... XXXX"（4桁×10組）
```

1. 相手のカードをチャット・メール等で受け取る。
2. 相手から**別経路**（対面・電話・既に信頼している別の通信路）でフィンガープリントを聞く。
3. `contact add` にそのフィンガープリントを入力。計算値と一致しなければ登録を拒否します。
4. 連絡先一覧 `contacts.json` は自分の Ed25519 鍵で署名（ドメイン `polyglyph/v1/contacts`）し、読み込み時に検証します。

自己署名は「名前と X25519 鍵が同じ持ち主のものである」ことしか保証しません。**本人性は手順2でのみ保証されます。**

### 2-4. メッセージごとの鍵導出（HPKE Auth モード相当）

送信者 S（静的鍵 s）、受信者 R（静的鍵 r）。メッセージごとに一時鍵 e と 32 バイト塩 salt を生成：

```
common = "PGE" | 0x01 | mode=0x01 | suite
ikm    = X25519(e, R) | X25519(s, R)            受信側: X25519(r, E) | X25519(r, S)
info   = "polyglyph/v1/pk" | common | E | S | R
prk    = HMAC-SHA256(key=salt, msg=ikm)        (HKDF-Extract)
enc_key= HKDF-Expand(prk, info | "|aead-key",   32)
nonce  = HKDF-Expand(prk, info | "|aead-nonce", 12)
commit = HKDF-Expand(prk, info | "|key-commit", 32)
```

- 双方の秘密（送信者の一時鍵・静的鍵、受信者の静的鍵）を持ち寄って導出し、秘密鍵そのものは送られません。
- e と salt が毎回新しいため、セッション（メッセージ）鍵は毎回独立します。
- `X25519(s, R)` により、送信者の静的秘密鍵を持つ者しか正しい鍵を導出できない（送信者の暗黙的認証）。
- ヘッダに送信者情報は入れず、受信側は信頼済み連絡先を順に試します（`commit` 照合で高速に判定）。
- 全ゼロ共有秘密（小位数点）は拒否します。

### 2-5. 秘密鍵の保管（鍵ストア `identity.key`）

```
KEK  = Argon2id(NFC(passphrase), salt32, m,t,p)
key  = HKDF-Expand(KEK, "polyglyph/v1/keystore", 32)
file = JSON{format, version, suite, kdf{m_kib,t,p,salt}, fingerprint, nonce, ciphertext}
AAD  = 正準化JSON{format, version, suite, kdf, fingerprint}
```

ファイルは権限 0600 で原子的に書き込みます（POSIX 環境）。

## 3. 方式B：手動入力（事前共有パスフレーズ）

```
common = "PGE" | 0x01 | mode=0x02 | suite
params = m_kib:4 | t:1 | p:1
master = Argon2id(NFC(passphrase), salt, m, t, p)       salt はメッセージごとに 32 バイト乱数
info   = "polyglyph/v1/psk" | common | params
（以下 enc_key / nonce / commit は 2-4 と同じ HKDF 手順）
```

- 入力されたパスフレーズは鍵として直接使わず、必ず Argon2id → HKDF を通します。
- 既定パラメータ `standard` = m=64MiB, t=3, p=4（RFC 9106 第2推奨）。`mobile` = 19MiB, t=2, p=1。`test` は試験専用。
- 復号側はヘッダの値を検査し、範囲外（m<8MiB, m>2GiB, t>16, p>16）を拒否（低強度化・DoS 防止）。
- **限界**：同じパスフレーズを使い続ける限り、パスフレーズ漏洩時にはそれで作った全メッセージが復号されます。
  前方秘匿性はありません。弱いパスフレーズは Argon2id でも総当たりを防ぎきれません（推奨：6単語以上のランダムな語の列）。

## 4. エンベロープ形式

```
PK : "PGE" | 01 | 01 | suite | E:32 | salt:32                     | commit:32 | AEAD(enc_key, nonce, payload, AAD)
PSK: "PGE" | 01 | 02 | suite | m_kib:4 | t:1 | p:1 | salt:32      | commit:32 | AEAD(...)
AAD = AEAD 暗号文より前の全バイト
suite: 0x01 = ChaCha20-Poly1305, 0x02 = AES-256-GCM
```

復号手順：(1) 表現層を復号 → (2) 形式検査 → (3) 鍵導出 → (4) `commit` を定数時間比較 →
(5) AEAD 検証・復号 → (6) パディング除去。**(4)(5) が成功した場合のみ平文を返します。**

### 4-1. 鍵コミットメント

GCM・Poly1305 は鍵コミット性を持たないため、1つの暗号文が複数の鍵で「正しく」復号されうる（分割オラクル攻撃）。
HKDF で導出した `commit` をヘッダに入れて AEAD より先に照合することで、暗号文を1つの鍵に結び付けます。

### 4-2. 鍵素材の分離

AEAD 鍵・ナンス・コミット値は異なる HKDF ラベルで導出します。保管庫では記録鍵ラップ・索引・バックアップ用の鍵を
それぞれ別ラベルで導出します。AEAD 内部の暗号化と認証の鍵分離は各 AEAD アルゴリズムの設計に委ねます（標準どおり）。

## 5. 平文の内部形式（パディング）

```
payload = content_type:1 | length:4 | data | 0x00 …
content_type: 0x01=UTF-8 テキスト, 0x02=バイナリ, 0x03=JSON
全長 = max(64, Padmé(5 + len(data)))
```

## 6. 表現層

[CHARSET.md](CHARSET.md) を参照。

## 7. 作業記録保管庫（Vault）

```
vault.json : {format, version, vault_id:16B, suite, created, kdf{…}, wrap_passphrase{nonce,ct}, wrap_recovery{nonce,ct}}
             wrap_passphrase = AEAD(HKDF-Expand(Argon2id(pass), "…/pass-wrap"), master, AAD{vault_id,suite,purpose,kdf})
             wrap_recovery   = AEAD(HKDF(salt=vault_id, ikm=回復鍵, "…/recovery-wrap"), master, AAD{vault_id,suite,purpose})
index.pge  : "PGI" | 01 | suite | vault_id | salt:32 | nonce:12 | AEAD(K, JSON{generation, records{id: {title,tags,category,created,updated,size,sha256}}})
             K = HKDF-Expand(HKDF-Extract(salt, K_index), "index-write")   書き込みごとに新しい salt
records/<id>.pgr :
             "PGR" | 01 | suite | id:16 | wrap_nonce:12 | AEAD(K_wrap, DEK, "PGR-wrap"|vault_id|id) (48B)
                   | nonce:12 | AEAD(DEK, JSON{id,title,body,tags,category,created,updated}, AAD=先頭81B|nonce|vault_id)
             DEK = 記録の書き込みごとに 32 バイト乱数
K_* = HKDF-Expand(master, "polyglyph/v1/vault/<label>" | vault_id)
```

回復コード：256 ビット乱数＋4 バイトのチェックサムを Crockford Base32（58文字、5文字ごとに `-`）で表示。
バックアップ：`{format, version, vault_json, salt, created, generation, nonce, ciphertext}`、
暗号文は `K_backup` 由来の鍵で全ファイルを包んだもの。ヘッダ全体が AAD。

## 8. 鍵の独立性・保存・破棄

| 要件 | 実装 |
|---|---|
| セッションごとに異なる鍵 | 方式A：一時鍵＋塩、方式B：塩、保管庫：書き込みごとの DEK / 塩 |
| 鍵の使い回し禁止 | 上記によりメッセージ・記録ごとに一意。ナンスも鍵ごとに一意 |
| 暗号化用と認証用の分離 | 4-1, 4-2 |
| 秘密情報をログ・暗号文に記録しない | ログはモード・スイート・文字数のみ。テスト `test_9_*`, `test_cli_full_flow` で検証 |
| 鍵の保存は最小限 | 保存するのは身元鍵（暗号化）と保管庫マスター鍵（ラップ済み）のみ。メッセージ鍵は保存しない |
| セッション後の破棄 | 可変バッファ（`bytearray`）を使用後にゼロ上書き。**ただし Python では完全な消去を保証できない**（不変 `bytes` のコピー、GC、スワップ、コアダンプ） |

## 9. 保護範囲（実現できること・できないこと）

### 9-1. 実現できる保護

| 対象 | 保護内容 | 条件 |
|---|---|---|
| 方式A のメッセージ | 第三者に対する機密性・完全性、送信者の認証 | 受信者の秘密鍵とパスフレーズが漏れていない／フィンガープリントを別経路で照合済み |
| 方式B のメッセージ | 機密性・完全性 | パスフレーズが十分に強く、漏れていない |
| 保管庫の記録（ディスク上） | 機密性、個々の記録の改ざん・入れ替え・削除・単一記録の巻き戻しの検知 | 保管庫パスフレーズ・回復コードが漏れていない |
| 暗号化バックアップ | 機密性・完全性 | 同上 |
| 暗号文の外観 | 文字数・単語区切り・文の構造は Padmé の丸め単位までしか漏れない | — |
| 転送時の文字化け | Unicode 正規化・全角化・改行挿入に耐える。破損は「鍵違い」と区別して報告 | — |

### 9-2. 実現できない保護（重要）

| 対象 | 理由 |
|---|---|
| **Claude に送信済みの平文** | 送信した時点でサービス側に到達している。本システムで遡って暗号化することはできない |
| **サービス側の会話履歴・処理ログ・バックアップ** | サービス提供者の管理下にあり、利用者のローカル暗号化は及ばない。保持・削除はサービス側の規約と設定に従う |
| Claude が復号結果を見ること | 利用者が平文を貼り付ければ、その平文はサービスに送られる。「暗号化して保存した」ことは「送信していない」ことを意味しない |
| 端末自体の侵害（マルウェア、キーロガー、画面録画） | 平文とパスフレーズが端末上に現れるため防げない |
| メモリ上の秘密の完全消去 | Python の言語仕様上不可能（8 参照） |
| 保管庫全体の一貫した巻き戻し | ローカルだけでは検知不可。世代番号を外部に控えて照合する |
| 方式A の前方秘匿性 | 受信者の静的秘密鍵が漏れると、その鍵宛の過去メッセージは復号可能 |
| 弱いパスフレーズ | Argon2id は総当たりを遅くするだけで不可能にはしない |
| メタデータ | 暗号文の大まかな長さ、通信した事実・時刻、使用モードとスイート（ヘッダは平文） |
| 削除した記録の痕跡 | SSD のウェアレベリング、ファイルシステムのジャーナル、既存バックアップに暗号化済みの旧データが残りうる（復号には鍵が必要） |
| 表現層の秘匿性 | 表現層は公開の符号化で、それ自体には安全性がない |

### 9-3. 情報開示の運用（Claude との関係）

1. 本ソフトウェアはネットワーク通信を行わず、暗号化・復号はすべて利用者の端末上で行う。
2. Claude に鍵・パスフレーズ・回復コード・暗号化済み記録を渡して復号させる運用はしない（設計上その機能はない）。
3. Claude に相談が必要な場合は `vault export <ID>` で**必要な記録だけ**を平文で取り出し、内容を確認・削除・要約してから提供する。
4. 個人情報・認証情報・鍵・機密資料は、提供が本当に必要か検討し、必要最小限に伏せ字化する。
5. 本プロジェクトの開発過程（本書を含む）は Claude との会話で行われたため、その会話内容は 9-2 の制約を受ける。
