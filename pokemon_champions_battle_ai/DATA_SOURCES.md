# DATA_SOURCES — 出典・取得日・信頼度

すべてのデータは DB の `data_sources` テーブルに **キー・種別・信頼度・取得日時・元データ更新日・レギュレーション・検証状態** とともに記録され、
画面「データ状況」で確認できます。推測値をデータとして登録することはありません。

## 信頼度の基準（`pcbi/config.py: SOURCE_KINDS`）

| 種別 | 信頼度 | 意味 |
|---|---|---|
| official | 1.00 | 株式会社ポケモン等の公式情報・ゲーム内テキスト |
| game_verified | 0.95 | ゲーム内で実測・照合済み |
| community_curated | 0.85 | レビューのあるコミュニティ整備データ |
| community_stats | 0.75 | ゲーム内統計のコミュニティ収集 |
| unverified | 0.40 | 未検証（手入力の新レギュ等） |

取得から 14 日（`STALE_AFTER_DAYS`）を超えたデータは画面で警告されます。

## 1. ゲームデータ（ポケモン・技・特性・持ち物・タイプ相性・性格・覚える技・合法リスト）

| 項目 | 内容 |
|---|---|
| 出典 | Pokémon Showdown（https://github.com/smogon/pokemon-showdown）`data/mods/champions`, `data/mods/championsregmb`, `data/text/ja`, `config/formats.ts` |
| リビジョン | `20923d4372e949f82e4ab10fd94eb45238ecf42d`（コミット日時 2026-12-07T04:50:06-08:00、`data/raw/showdown/REVISION`） |
| 取得日 | 2026-12-07 |
| DBキー | `showdown-champions@20923d4372e9` |
| 種別・信頼度 | community_curated・0.85 |
| ライセンス | MIT |
| 取得方法 | `scripts/extract_showdown.js`。TypeScript の**構文解析のみ**でリテラル値を取り出し、ダウンロードしたコードは実行しない。mod の継承（欠落＝継承、`null`＝削除、`inherit: true`＝浅いマージ）を Showdown と同じ規則で再現 |
| 日本語名 | 同リポジトリ `data/text/ja`。欠けている名称（一部のフォルム、メガストーン）は `importers.JA_SPECIES_OVERRIDES` で補完し、メガストーンは「〈ポケモン〉のメガストーン」という説明的な表示名 |

**注意**: Showdown の champions mod はコミュニティによる再現であり公式データではありません。チャンピオンズ固有の変更（技の威力・命中・PP上限20、新特性、メガシンカ等）は mod の記述に従います。ゲーム内で差異を見つけた場合は TECHNICAL_NOTES.md の「既知の差異」に記録してください。

### レギュレーション

| ID | 内容 | 出典 | 検証 |
|---|---|---|---|
| M-D（現行） | 使用可能 382 種。期間 2026-12-02 〜 2027-03-03（UTC） | Showdown `[Gen 9 Champions] BSS Reg M-D` の合法リスト。期間は公開ニュース | 期間はゲーム内未照合 |
| M-C | M-D から `config/formats.ts` の M-C 禁止リスト（種・持ち物）を除いたもの（350 種） | Showdown `config/formats.ts` | 未照合 |
| M-B | `championsregmb` mod の合法リスト（315 種） | Showdown | 持ち物の合法性は個別検証なし |

共通ルール: 種族重複不可、持ち物重複不可、Lv50、幻・禁止伝説不可、メガシンカは1試合1回。

## 2. 使用率データ（ランクマッチ・シングル）

公開されているのは **順位のみ**（使用率%は非公開）で、技・持ち物・特性・性格・SP配分・同居・倒した/倒された相手は各ポケモン内の採用率%。

| 出典 | 内容 | DBキー | 種別・信頼度 |
|---|---|---|---|
| OP.GG のゲーム内ランクデータ（https://github.com/Tinyyysky/pokemon-champions-data 経由） | シーズン M-9 の最新集計（2026-12-07 10:24 +08:00） | `opgg-via-tinyyysky:m-9:singles` | community_stats・0.75 |
| Pokémon Champions Battle Data（championsbattledata.com、https://github.com/Gheist23/pokemonbattledata） | M1〜M9 の日次スナップショット（現行シーズンは最大7日分、過去シーズンは各1日分のみ保存） | `cbd:M1:singles` 〜 `cbd:M9:singles` | community_stats・0.75 |

- **Battle data provided by Pokémon Champions Battle Data**（同サイトの利用条件に基づく表記。アプリのサイドバーにも表示）。
- 同サイトの「ミラーを作らない・合理的なキャッシュ」の条件に従い、取得は必要最小限（上記の範囲）で gzip 保存し、画像URLは除去しています。
- 2つのソースの一致度（順位のスピアマン相関 0.999、技採用率の平均差 0.23pt）は `meta_analyzer.cross_check_sources` で毎回確認できます。
- 名称の対応（中国語の性格名、持ち物キーの差異など）は `importers.NameResolver` で変換し、未対応の名前は `unmapped_names` テーブルに記録します（現時点 0 件）。

## 3. 検証用の参照実装

| 出典 | 用途 |
|---|---|
| @smogon/calc 0.12.0（npm、MIT） | ダメージ計算の参照値。`scripts/gen_reference_vectors.js` で生成した 1500 ケースのうち参照実装が対応する 713 ケースを `tests/fixtures/reference_vectors.json` に保存し、全件一致をテスト |

## 4. ユーザーデータ

対戦履歴・保存チームは `data/battle_history.sqlite`（ゲームデータDBとは別ファイル、git管理外）に保存され、外部には送信しません。
