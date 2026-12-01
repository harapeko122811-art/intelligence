# Polyglyph — 7文字体系の暗号表現と標準暗号による暗号化システム

日本語の文章を暗号化し、キリル文字・ラテン文字・ひらがな・漢字・カタカナ・数字・記号を混ぜた
独自の文字列（`PG1:Юワ読キ(あCGДろM話…`）として出力し、正しい鍵を持つ相手だけが復元できる
ローカル実行専用の Python プログラムです。作業記録を暗号化して保管する保管庫機能も備えます。

> **独自性と安全性は別物です。** 混合文字の表現は公開・可逆の「符号化」で、安全性はありません。
> 機密性と完全性は X25519 / HKDF-SHA256 / ChaCha20-Poly1305・AES-256-GCM / Argon2id / Ed25519 という
> 標準暗号だけで担保しています。

## すぐ試す

```bash
pip install -r requirements.txt
python -m pytest -q                                   # 117 件の自動テスト
python -m polyglyph encrypt --psk --text "こんにちは"   # パスフレーズを2回入力
python -m polyglyph decrypt --in <暗号文ファイル>
```

## 文書

| 文書 | 内容 |
|---|---|
| [docs/DESIGN.md](docs/DESIGN.md) | 設計書：要求の問題点の指摘、方式比較と採用理由、未確定事項 |
| [docs/CHARSET.md](docs/CHARSET.md) | 使用文字一覧（394字・符号点付き）、除外理由、正規化規則、変換規則（自動生成） |
| [docs/SPEC.md](docs/SPEC.md) | 技術仕様：鍵生成・鍵共有・形式・保管庫、**保護できる範囲／できない範囲** |
| [docs/MANUAL.md](docs/MANUAL.md) | 操作マニュアル（インストール、方式A/B、保管庫、バックアップ、復旧） |
| [docs/TEST_REPORT.md](docs/TEST_REPORT.md) | テスト結果、検証10項目との対応、安全性評価 |
| [docs/ROADMAP.md](docs/ROADMAP.md) | 今後の改善点（未実装機能） |

## 構成

```
polyglyph/   charset.py armor.py drbg.py padding.py crypto.py identity.py contacts.py
             messages.py vault.py recovery.py secrets_util.py errors.py cli.py
tests/       自動テスト
tools/       gen_charset_doc.py（CHARSET.md の生成）
```

## 依存関係

- Python 3.10 以上
- `cryptography` 44.0 以上（Argon2id を含む版。検証は 50.0.1）
- `pytest`（テストのみ）

## 重要な注意

- 暗号化・復号はすべて手元の端末で行い、通信は一切しません。
- Claude などの外部サービスに**送信済み**の文章や、サービス側の会話履歴は、このプログラムでは暗号化できません（[SPEC.md §9](docs/SPEC.md)）。
- 第三者による暗号監査は受けていません。
