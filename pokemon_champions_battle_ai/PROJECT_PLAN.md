# PROJECT_PLAN — Pokémon Champions AI Battle Intelligence

再開用の進捗メモ（最新状態を上に記載）。

## 進捗

| Phase | 内容 | 状態 | 主なファイル |
|---|---|---|---|
| 1 | 事前調査（仕様・レギュ・データ源・SP・ダメージ式） | 完了 | DATA_SOURCES.md, TECHNICAL_NOTES.md |
| 2 | 基礎DB（Showdown champions mod → SQLite、使用率の取り込み） | 完了 | data_manager, importers, gamedata, scripts/* |
| 3 | 計算エンジン（能力値・ダメージ・タイプ） | 完了（@smogon/calc と 713 ケース一致） | stat_calculator, damage_calculator, type_analyzer |
| 4 | 環境分析 | 完了 | meta_analyzer |
| 5 | パーティ構築 | 完了 | team_evaluator, team_builder |
| 6 | 選出分析 | 完了 | battle_predictor, selection_optimizer |
| 7 | 実戦分析（手入力・ダメージ比較・行動分析） | 完了 | battle_state_manager, action_analyzer, 検索モジュール, regulation_manager |
| 8 | 画像認識（確認・修正画面つき） | 完了（合成画像で検証。実機画像は未検証） | image_recognition |
| 9 | 対戦履歴・振り返り | 完了 | battle_history, result_analyzer |
| 10 | 統合・検証 | 完了（784 テスト合格、UI 全画面確認） | user_interface, app.py, tests/* |
| 11 | スマホ向け Web アプリ（リンクから開く・ホーム画面に追加） | 公開済み（ローカルエンジンで全画面確認。ブラウザ内 Pyodide は未検証） | webapp/, webapi, scripts/build_webapp.py |

## 最終確認項目

| # | 項目 | 状態 | 確認方法 |
|---|---|---|---|
| 1 | 起動できる | ✅ | `streamlit run app.py`、ヘルスチェック・ブラウザ表示 |
| 2 | ポケモン検索 | ✅ | 図鑑・検索、`test_lookup_modules` |
| 3 | レギュレーション管理 | ✅ | M-B/C/D、違反チェック・差分・新規登録、`test_regulation_lookup.py` |
| 4 | 環境分析 | ✅ | 環境分析ページ、`test_meta_predictor.py` |
| 5 | パーティ構築 | ✅ | 編集・評価・自動構築・保存、`test_team_selection.py` |
| 6 | 技・持ち物・SP比較 | ✅ | パーティ構築 › 比較、`test_compare_variants` |
| 7 | 6体から3体選出 | ✅ | 選出ページ、`test_selection_analysis` |
| 8 | 対戦中の手入力 | ✅ | 対戦サポート、`test_battle_analysis.py` |
| 9 | スクリーンショット読み取り | ✅（制限あり） | 合成画像で検証。実機の画面配置は未調整・スプライト認識なし |
| 10 | ダメージ計算 | ✅ | ダメージ計算ページ、参照ベクトル 713 件 |
| 11 | 行動比較 | ✅ | 対戦サポート › 分析、`test_obvious_ko_is_recommended` ほか |
| 12 | 履歴保存 | ✅ | 別DB、`test_history_and_review` |
| 13 | 対戦後分析 | ✅ | 履歴・振り返り、判断の質と運要素の分離 |
| 14 | テスト合格 | ✅ | 784 passed |

## 未対応・今後の課題

- 実機スクリーンショットでの画面配置の調整（`LayoutProfile`）、見せ合い画面のスプライト認識。
- ゲーム内実測による能力値・ダメージ・レギュ期間の照合（現在はコミュニティデータとの一致）。
- 対面モデルの拡張（積み技・状態異常の継続ダメージ・交代の連鎖・相手の変化技）。
- 分析の高速化（局面分析 10〜20 秒。スマホのブラウザではさらに遅い）。
- Web アプリのブラウザ内（Pyodide）実行の実機確認。

## 再開手順

1. `pip install -r requirements.txt`（画像読み取りには Tesseract + jpn）
2. `python scripts/build_database.py`（`data/pcbi.sqlite` を再生成）
3. `python -m pytest -q`
4. `streamlit run app.py`
