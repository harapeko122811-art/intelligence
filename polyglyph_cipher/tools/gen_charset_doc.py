"""Generate docs/CHARSET.md from polyglyph/charset.py (single source of truth).

Usage: python tools/gen_charset_doc.py
"""

import math
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from polyglyph import armor, charset  # noqa: E402


def main() -> None:
    g = charset.GROUPS
    lines = [
        "# Polyglyph 使用文字一覧と変換規則",
        "",
        "> このファイルは `python tools/gen_charset_doc.py` で `polyglyph/charset.py` から自動生成されます。手で編集しないでください。",
        "",
        "## 1. 概要",
        "",
        f"- 使用文字数: **{len(charset.ALL_CHARS)} 字**（7文字体系）",
        "- すべて Unicode 基本多言語面（BMP）の単一符号点。サロゲートペア・結合文字・異体字セレクタ・制御文字・書式文字を含まない",
        "- すべて **NFC / NFD / NFKC / NFKD の4形式で不変**（テスト `test_every_char_is_normalization_stable` で機械検証）",
        "- iOS / Android の標準キーボード（英字・日本語・ロシア語）で入力可能。専用フォント・専用入力アプリ不要",
        f"- 暗号文の先頭は固定文字列 `{armor.PREFIX}`（区切りの `:` は使用文字に含まれない）",
        "",
        "| 体系 | 識別子 | 文字数（基数） | 1文字あたりの情報量 |",
        "|---|---|---|---|",
    ]
    for grp in g:
        lines.append(f"| {grp.name_ja} | `{grp.key}` | {grp.radix} | {math.log2(grp.radix):.2f} ビット |")
    avg = sum(math.log2(x.radix) for x in g) / len(g)
    lines += ["", f"体系を均等確率で選ぶため、平均 {avg:.2f} ビット/文字（約 {8/avg:.2f} 文字/バイト）。", ""]

    lines += ["## 2. 文字一覧（正準順）", ""]
    for grp in g:
        lines += [f"### {grp.name_ja}（{grp.radix}字）", "", "```", grp.chars, "```", "",
                  "| # | 文字 | 符号点 | Unicode 名 |", "|---|---|---|---|"]
        for i, ch in enumerate(grp.chars):
            lines.append(f"| {i} | {ch} | U+{ord(ch):04X} | {unicodedata.name(ch)} |")
        lines.append("")

    lines += ["## 3. 除外した文字と理由", "", "| 文字 | 理由 |", "|---|---|"]
    for k, v in charset.EXCLUDED.items():
        k = k.replace("|", "\\|").replace("`", "\\`")
        lines.append(f"| {k} | {v} |")

    lines += [
        "",
        "## 4. 正規化規則",
        "",
        "| 対象 | 規則 | 理由 |",
        "|---|---|---|",
        "| 暗号文（復号時の入力） | NFKC 正規化 → 空白・改行・ゼロ幅文字（U+200B, U+FEFF, U+3000, U+00A0 等）を除去 | 全角英数・改行折り返し・コピー時の混入に耐えるため。使用文字自体は NFKC 不変なので破損しない |",
        "| 平文（暗号化する本文） | **正規化しない**。UTF-8 にそのまま変換 | 原文を1符号点も変えずに復元するため（異体字セレクタ、互換漢字、結合濁点も保持） |",
        "| パスフレーズ | NFC 正規化してから UTF-8 | 端末・IME の違いで同じ見た目の文字列が別バイト列になるのを防ぐ |",
        "| フィンガープリント・回復コード | NFKC → 大文字化 → 区切り（空白・`-`）除去 | 読み上げ・手書き転記の揺れを吸収 |",
        "",
        "## 5. 変換規則（表現層）",
        "",
        "```",
        "frame  = len(data):4 | data | CRC32(len|data):4 | 0x00 詰め（16の倍数まで）",
        "seed   = 8 バイトの乱数（公開。外観を変えるためだけに使う）",
        "",
        "1. 配列変換   : frame を 16 バイトのブロックに分け、seed 由来の置換 π で並べ替え",
        "               out[i] = block[π(i)]    （復号: block[π(i)] = out[i]）",
        "2. 文字表     : 各体系の文字表を seed 由来の置換でシャッフル",
        "3. 体系予定表 : 文字位置 i ごとに体系 S(i) ∈ {7体系} を seed 由来の乱数で決定",
        "4. 混合基数   : 各ブロックを 128 ビット整数 n とみなし、位置 i で",
        "                 n, d = divmod(n, 基数(S(i)));  文字 = 文字表[S(i)][d]",
        "               を、基数の積が 2^128 以上になるまで繰り返す",
        "               （1ブロックの文字数は予定表だけで決まり、データに依存しない）",
        "5. 出力       : 'PG1:' + 固定表で符号化した seed + 本文",
        "",
        "SeedStream(seed, label) = SHA-256(label | 0x00 | seed | counter) の連結",
        "乱数整数は棄却法（剰余バイアスなし）、置換は Fisher–Yates",
        "```",
        "",
        "**この層に秘密は一切ありません。** 規則・seed・文字表をすべて知られても、機密性と完全性は暗号層",
        "（AEAD）が担保します。CRC32 は転送中の文字化け検出用で、改ざん検知ではありません。",
        "",
        "### 逆変換の存在",
        "",
        "| 変換 | 逆変換 | 検証テスト |",
        "|---|---|---|",
        "| UTF-8 化 | UTF-8 復号（strict） | `test_2_correct_key_restores_exactly`, `test_6_7_all_samples_byte_exact` |",
        "| Padmé パディング | 長さフィールドで切り出し | `test_length_padding_buckets` ほか |",
        "| AEAD 暗号化 | AEAD 復号（認証成功時のみ） | `test_2_*`, `test_4_*` |",
        "| ブロック並べ替え | 逆置換 | `test_permutation_is_bijection`, `test_roundtrip_*` |",
        "| 混合基数符号化 | 混合基数復号（範囲検査付き） | `test_roundtrip_lengths`, `test_long_data_roundtrip` |",
        "| 改行・空白の挿入 | 除去 | `test_survives_wrapping_spaces_and_fullwidth` |",
    ]
    lines += ["", "## 6. 出力例", "", "同じ平文「こんにちは」を2回暗号化した例（方式B）:", ""]
    from polyglyph import crypto, messages
    for _ in range(2):
        lines += ["```", armor.wrap(messages.encrypt_psk("こんにちは", "例", params=crypto.FAST_ARGON2_FOR_TESTS), 40),
                  "```", ""]
    (ROOT / "docs" / "CHARSET.md").write_text("\n".join(lines), "utf-8")
    print("wrote docs/CHARSET.md")


if __name__ == "__main__":
    main()
