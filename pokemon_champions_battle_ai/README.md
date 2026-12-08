# Pokémon Champions AI Battle Intelligence（PCBI）

Pokémon Champions のシングルバトル（6体登録・3体選出・Lv50）向けの対戦分析ツールです。
パーティ構築、選出、対戦中の判断、対戦後の振り返りを、**計算できるものは計算で、推定は推定と明示して**支援します。

> 本ツールは非公式のファンメイドツールです。ゲームデータは Pokémon Showdown の champions mod（コミュニティ整備）、
> 使用率は公開されているランクマッチ統計（順位のみ）に基づきます。出典・信頼度は [DATA_SOURCES.md](DATA_SOURCES.md)。
> Battle data provided by Pokémon Champions Battle Data.

## できること

| 機能 | 画面 | 中身 |
|---|---|---|
| ポケモン・技・特性・持ち物の検索 | 図鑑・検索 | レギュレーション準拠のフィルタ、実数値・素早さライン、使用率上位の型 |
| レギュレーション管理 | データ状況 / サイドバー | M-B / M-C / M-D を収録、差分表示、ルール違反チェック、新レギュの登録（コード変更不要） |
| 環境分析 | 環境分析 | 使用率順位と推移、型の変化、タイプ・物理/特殊の構造、素早さライン、同居・対策候補、ソース間照合 |
| パーティ構築 | パーティ構築 | 6体の編集とルール検証、6観点の評価、苦手な相手、自動構築（スタイル・軸・好み指定）、保存・読込 |
| 技・持ち物・SPの比較 | パーティ構築 › 比較 | 型の代替案を環境上位20体との対面勝率（推定）で比較 |
| ダメージ計算 | ダメージ計算 | チャンピオンズ仕様、乱数16段階、急所、命中、確定数、ランク・天候・フィールド・壁 |
| 3体選出 | 選出 | 20通りの選出を3対3推定勝率で評価（期待値＋最悪ケース）、先発、相手の選出予測 |
| 対戦中の判断支援 | 対戦サポート | 手入力の局面から行動を比較し【推奨行動】【推奨理由】【相手の想定行動】【別の選択肢】【危険性】【次ターンの展望】を表示 |
| スクリーンショット読み取り | 対戦サポート › 読み取り | OCRで読み取り、**未確定として表示し、確認・修正してから反映** |
| 履歴保存・振り返り | 対戦サポート / 履歴・振り返り | ターン記録、勝率統計、**結果ではなく判断の質**で評価し、運要素は別に集計 |

## スマホアプリ版（Web アプリ）

インストール不要で、リンクから開いてホーム画面に置けるアプリ版があります: <https://claude.ai/artifact/HQrRAPrxCk7WtZreXWLo16>

- iPhone: Safari で開き、共有ボタン →「ホーム画面に追加」。Android: Chrome のメニュー →「ホーム画面に追加」。パソコンでは Claude のデスクトップアプリからアプリとしてインストールできます。
- 画面: 構築 / 選出 / 対戦 / ダメ計 / その他（図鑑・環境・履歴・データ）。Streamlit 版と同じ計算エンジン（`pcbi`）を **ブラウザ内の Python（Pyodide）** で動かしているので、結果は同じです。
- 初回は Python 実行環境とデータで約 25 MB を読み込みます（2回目以降はキャッシュ）。局面分析は端末により数秒〜十数秒ほどかかります（計算中も画面は操作できます。結果の下にかかった時間を表示）。
- 保存した構築・対戦記録は、Claude にサインインしていればアカウントごとの非公開領域に、そうでなければその端末のブラウザ内に保存されます。
- スクリーンショット読み取りは Claude の画像読み取りを使い、結果は必ず「未確定」として表示し、確認・修正してから反映します（Streamlit 版は Tesseract OCR）。

作り直し方: `python scripts/build_webapp.py --pyodide <Pyodide 0.27.7 を展開したフォルダ>` で `webapp/pcbi_db.json`（DB を JSON にしたもの）、`webapp/pcbi_src.json`（エンジンのソース）、`webapp/py/`（Pyodide 本体。アーティファクトの中からは CDN へのデータ取得が遮断されるため、自前で配信）を生成し、`webapp/` 以下を公開します。
ローカル確認: `python scripts/serve_webapp.py 8765` → `node scripts/check_webapp_ui.js`（ローカルの Python を計算に使い、全タブを操作して検証）。

## セットアップ

必要なもの: Python 3.11 以上（3.13 で確認済み）。画像読み取りを使う場合は Tesseract OCR（日本語データ `jpn`）。

```bash
cd pokemon_champions_battle_ai
pip install -r requirements.txt
# 画像読み取りを使う場合（Debian/Ubuntu）
sudo apt-get install tesseract-ocr tesseract-ocr-jpn

# ゲームデータDBを作成（同梱の生データから data/pcbi.sqlite を生成、数秒）
python scripts/build_database.py

# 起動
streamlit run app.py
```

ブラウザで `http://localhost:8501` を開きます。最初のページは「データ状況」です。

### データの更新

```bash
python scripts/fetch_usage.py          # 最新の使用率データを取得（data/raw/usage/）
python scripts/build_database.py       # DBを作り直す（対戦履歴は別ファイルなので消えません）
```

Showdown のデータ（技・特性・持ち物・ポケモン・合法リスト）を更新する手順は
[TECHNICAL_NOTES.md](TECHNICAL_NOTES.md#データ抽出) を参照してください。取得から14日を超えたデータは画面で警告されます。

### テスト

```bash
python -m pytest -q        # 794件（約30秒）
```

## 使い方の流れ

1. **パーティ構築**: 6体を登録。「使用率上位の型を入力」で環境の代表的な型を入れて調整できます。「チームを評価」で課題と苦手な相手を確認し、保存します。
2. **選出**: 相手の6体を入力して「選出を分析」。推奨の3体と先発、その理由とリスクが出ます。
3. **対戦サポート**: 選出と相手の先発を入れて開始。HP・状態・ランク・判明した技などを入力し（またはスクショから読み取って確認し）、「この局面を分析」。行動後に「このターンを記録」します。
4. **履歴・振り返り**: 対戦終了後に「振り返り分析」。各ターンの判断を、その時点の情報での推定勝率の差で評価します。

**スクショから自動入力**: 構築（パーティ・ボックス画面）、選出と対戦開始（見せ合い画面）、対戦中（対戦画面）で、スクショを「画像を選ぶ」か貼り付けると読み取り、確認画面で直してから反映します。画像読み取りは Claude の機能を使うため、Claude 上で開いたときだけ表示されます。

## 推定値についての注意

- **確定している計算**: 能力値、ダメージ乱数、確定数、命中、素早さ。@smogon/calc と 713 ケースで完全一致を確認済み。
- **推定**: 相手の型（使用率から推定）、対面勝率・3対3勝率（ダメージレースモデル）、相手の選出・行動の予測。画面上は「推定」と表示し、前提を併記します。
- 変化技・積み・交代読みはモデルが単純化されています（詳細は [TECHNICAL_NOTES.md](TECHNICAL_NOTES.md)）。推定勝率は**選択肢の比較用**であり、絶対値をそのまま信じないでください。
- 画像読み取りは合成画像でのみ検証済みです。実機スクリーンショットのレイアウトには未対応の部分があります（[TECHNICAL_NOTES.md](TECHNICAL_NOTES.md#画像認識)）。

## ドキュメント

- [PROJECT_PLAN.md](PROJECT_PLAN.md) — フェーズ別の進捗、最終確認項目
- [DATA_SOURCES.md](DATA_SOURCES.md) — 出典、取得日、信頼度、利用条件
- [TECHNICAL_NOTES.md](TECHNICAL_NOTES.md) — 計算式、モデル、仮定、既知の制限
- [TEST_REPORT.md](TEST_REPORT.md) — テスト内容と結果
- [CHANGELOG.md](CHANGELOG.md) — 変更履歴

## 構成

```
app.py                     Streamlit 起動スクリプト
pcbi/
  config.py, data_manager.py, importers.py, gamedata.py      データ層（SQLite）
  pokemon_database.py, move_database.py, ability_database.py, item_database.py   検索
  regulation_manager.py    レギュレーション
  stat_calculator.py, damage_calculator.py, type_analyzer.py  計算エンジン
  meta_analyzer.py         環境分析・型推定
  battle_predictor.py      1対1／3対3推定モデル
  team_evaluator.py, team_builder.py, selection_optimizer.py  構築・選出
  battle_state_manager.py, action_analyzer.py                 対戦中
  image_recognition.py     スクリーンショット読み取り
  battle_history.py, result_analyzer.py                       履歴・振り返り
  user_interface.py        画面（Streamlit）
  webapi.py                Web アプリ用の JSON API（Pyodide から呼ぶ）
webapp/                    スマホ向け Web アプリ（index.html, app.js, worker.js）
scripts/                   データ取得・DB構築・テスト用データ生成
tests/                     pytest
data/raw/                  取得済み生データ（DBはここから再生成）
```
