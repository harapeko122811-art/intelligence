# 進捗・未完了事項（再開用メモ）

最終更新: 2026-11-29 06:40 JST（朝の再収集後）

## 完了
- [x] STEP1 環境確認（Python 3.13, streamlit/feedparser 導入, ネットワーク許可ホスト追加）
- [x] STEP2 設計（`docs/DESIGN.md`）
- [x] STEP3 収集: RSS / 公開検索RSS（Googleニュース）/ 公式一覧HTML（防衛省・経産省・中国外交部）/ 中国外交部定例会見の質疑応答抽出
- [x] STEP4 分析: 分類18分野, 重要度5段階（4基準）, 情報源信頼性(A-E)と内容確からしさ(1-6)の分離, クラスタリング＋一致/相違抽出, 日本への影響, シナリオ
- [x] STEP5 ダッシュボード（`app.py`, 8タブ）
- [x] STEP6 日次レポート（`reports/daily_report_YYYYMMDD.md`）
- [x] STEP7 テスト（pytest 25件、実データ検証22項目、`docs/TEST_RESULTS.md`）
- [x] STEP8 改善（不具合10件修正）
- [x] 最終報告 `FINAL_REPORT.md`

## 再開手順
```
cd japan_intelligence_observatory
pip install -r requirements.txt
python -m jio all          # 収集→分析→レポート
python -m pytest -q        # テスト
streamlit run app.py       # ダッシュボード
```

## 未完了・既知の課題
- 外務省（mofa.go.jp）は自動取得を403で拒否 → 公開検索索引経由（見出しのみ）
- 防衛省の報道発表一覧ページは10月分までしか掲載されておらず（11月分は別ページ構成の可能性）、鮮度フィルタで除外される
- NHKの旧RSS・CSISのRSSは更新停止
- 公開検索RSSの記事は本文を取得していない（見出しベースの分析）
- 日英の言語間クラスタリングは厳格条件のため、同一事象が別クラスタになる場合がある
- LLM による要約・翻訳は未実装（APIキーを使わない方針。`docs/IMPROVEMENTS.md` 参照）
