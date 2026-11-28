# テスト結果

実行日時: 2026-11-28 23:51 JST ／ 環境: Linux, Python 3.13, Streamlit 1.67

## 1. 自動テスト（pytest）: 25件すべて合格

```
python -m pytest -v
tests/test_analysis.py::test_word_boundary_english PASSED                [  4%]
tests/test_analysis.py::test_classify_multi_domain PASSED                [  8%]
tests/test_analysis.py::test_classify_irrelevant PASSED                  [ 12%]
tests/test_analysis.py::test_entities_crosslingual PASSED                [ 16%]
tests/test_analysis.py::test_importance_high_vs_ceremonial PASSED        [ 20%]
tests/test_analysis.py::test_old_year_penalty PASSED                     [ 24%]
tests/test_analysis.py::test_credibility_separates_source_and_content PASSED [ 28%]
tests/test_analysis.py::test_hedge_title_ka PASSED                       [ 32%]
tests/test_analysis.py::test_japan_impact_specific PASSED                [ 36%]
tests/test_app.py::test_dashboard_renders PASSED                         [ 40%]
tests/test_cluster.py::test_same_event_grouped PASSED                    [ 44%]
tests/test_cluster.py::test_unrelated_not_grouped PASSED                 [ 48%]
tests/test_cluster.py::test_crosslingual_grouping PASSED                 [ 52%]
tests/test_cluster.py::test_independent_origins_detects_reprint PASSED   [ 56%]
tests/test_cluster.py::test_consensus_numbers_and_agree PASSED           [ 60%]
tests/test_collect.py::test_feed_items_and_cleaning PASSED               [ 64%]
tests/test_collect.py::test_gnews_publisher_and_tier PASSED              [ 68%]
tests/test_collect.py::test_gnews_fallback_keeps_official_tier PASSED    [ 72%]
tests/test_collect.py::test_yahoo_reprint_resolved_by_name PASSED        [ 76%]
tests/test_collect.py::test_html_parsers PASSED                          [ 80%]
tests/test_collect.py::test_parse_presser PASSED                         [ 84%]
tests/test_collect.py::test_title_key_normalizes PASSED                  [ 88%]
tests/test_collect.py::test_fetch_source_stale_filter PASSED             [ 92%]
tests/test_collect.py::test_fetch_source_http_error PASSED               [ 96%]
tests/test_pipeline.py::test_pipeline_and_report PASSED                  [100%]
============================== 25 passed in 1.68s ==============================
```

| ファイル | 内容 |
|---|---|
| `tests/test_collect.py` | RSS解析・HTML一覧解析（防衛省/経産省/中国外交部）・公開検索RSSの発行元判定・転載元推定・鮮度フィルタ・HTTPエラー処理・定例会見の質疑応答抽出 |
| `tests/test_analysis.py` | 英語の単語境界・分類・日英エンティティ正規化・重要度（高/儀礼的/古い年の減点）・情報源信頼性と内容確からしさの分離・推量表現検出・日本への影響の具体性 |
| `tests/test_cluster.py` | 同一事象の統合・無関係記事の分離・日英言語間の統合・転載判定・数値不一致の検出 |
| `tests/test_pipeline.py` | 一時DBでの分析パイプライン〜レポート生成（レポート8章の存在） |
| `tests/test_app.py` | Streamlit AppTest によるダッシュボード描画（8タブ）、キーワード検索・重要度絞り込み |

テスト用の入力はテストコード内の固定文字列で、本番DB（`data/jio.db`）には触れません。

## 2. 実データ検証（`python scripts/verify_data.py`）: 22項目すべて合格

```
PASS  記事が保存されている                1560 件
PASS  収集実行が記録されている              4 回
PASS  必須項目（URL・タイトル・取得日時）の欠落なし  欠落 0 件
PASS  URL の重複なし                 重複 0
PASS  公開日時の取得率                  公開日時なし 0 件 / 1560 件
PASS  重要度が1〜5の範囲                1〜5
PASS  確からしさが1〜6の範囲              1〜5
PASS  直近30日の記事はすべて分析済み          未分析 0 件
PASS  クラスタ参照の整合性                不整合 0
PASS  該当記事すべてに日本への影響（推論根拠つき）    1012/1012
PASS  最終収集で過半の情報源から取得成功         38/41
PASS  政府公式（ランクA）の情報を取得          A=404
PASS  日次レポートが存在                 daily_report_20261128.md
PASS  レポートに「エグゼクティブサマリー」        
PASS  レポートに「重要ニューストップ10」        
PASS  レポートに「国際情勢の分析」            
PASS  レポートに「経済安全保障の分析」          
PASS  レポートに「日本への影響」             
PASS  レポートに「今後の注目点」             
PASS  レポートに「情報源一覧」              
PASS  レポートに「分析上の不確実性」           
PASS  レポートに原文リンク                101 件

22/22 checks passed
```

## 3. 実行検証（実際のネットワーク収集）

`python -m jio all` を計4回実行（初回 2026-11-28 23:28 JST）。最終実行の結果:

```
[1/3] 収集
  NG mod_press              items=  0 new=  0 stale= 60 
  NG cas_via_gnews          items=  0 new=  0 stale=  0 HTTP 429
  NG nhk_intl               items=  0 new=  0 stale= 60 
  新規 30 件 / 取得 1320 件
  中国外交部 定例会見の質疑応答 新規 0 件
[2/3] 分析
  分析対象 1560 件 / 調査分野に該当 1012 件
  クラスタ 751 件（独立した複数情報源が報じた事象 57 件）
  分野別: 日米同盟・各国外交=272, 技術・産業政策／通商=173, ロシア・ウクライナ情勢=137, インド太平洋の安全保障=121, 半導体産業=109, 北朝鮮動向=99, 日本の防衛政策=90, 重要インフラ・サイバー=74, 経済制裁・輸出管理=71, 日本政府の安全保障政策=59, エネルギー安全保障=48, 台湾海峡情勢=45, 米中関係=37, 重要鉱物・レアアース=33, 情報機関・インテリジェンス=29, サプライチェーン=19, 外国による影響工作=10, 外国資本・投資審査=7
[3/3] レポート生成
  出力: /home/user/intelligence/japan_intelligence_observatory/reports/daily_report_20261128.md
```

- 41情報源中38で取得成功。失敗3件の内訳: 防衛省報道発表一覧（10月分までしか掲載がなく鮮度フィルタで全件除外）、NHK旧RSS（2026年8月で更新停止）、内閣官房の索引検索（短時間の連続実行で HTTP 429。再試行処理を追加済み）。

## 4. ダッシュボード表示検証（Playwright による実ブラウザ操作）

`streamlit run app.py` で起動し、Chromium で8タブすべてを順に開いて例外表示（stException）が0件であることを確認。スマートフォン幅（iPhone 13 相当）でも例外なし。画面キャプチャ: `docs/screenshots/1.png`〜`8.png`、`mobile.png`。

## 5. 検証中に見つけて修正した不具合

| 不具合 | 修正 |
|---|---|
| 英語キーワードの部分一致（例: "oil" が "soil" に一致） | 単語境界付き正規表現に変更 |
| 「調整」「検討」「報道発表」が推測表現と誤判定され、政府発表の確からしさが下がる | 推測表現辞書から除外し「報道によると」等に限定 |
| クラスタ重心ベクトルを正規化せず類似度を過小評価（同一事象が分断） | コサイン類似度で両ベクトルを正規化 |
| 重心のみの比較で日英混在クラスタに後続記事が入らない | 構成記事との最大類似度（0.95倍）を併用 |
| 「台湾有事答弁」関連以外の閣僚発言が全て安保政策に分類される（"官房長官"） | 汎用語を安保政策の辞書から削除 |
| 主語が省略された国内防衛記事が「日本への影響」で低評価 | 日本語・日本発の防衛/安保/情報記事は日本関連とみなす |
| 見出しに古い年（例: 2024年の演習）を含む記事が上位に入る | 2年以上前の年を含む見出しを減点 |
| 「原子力潜水艦」がエネルギー分野に分類 | 「原子力発電」等に限定 |
| 多数が「〜か」で報じた未確認情報が独立情報源数のため「ほぼ確実」と表示 | 4割以上が推測表現の事象は「要確認」に引き下げ、理由を表示 |
| 中国外交部会見の見出し抽出が "U.S." の略語で途切れる | 「?」位置で区切る方式に変更 |

## 6. 朝の再実行（2026-11-29 06:31 JST）

最新データで `python -m jio all` → 実データ検証 → pytest を再実行。

```
[1/3] 収集
  NG mod_press              items=  0 new=  0 stale= 60 
  NG nhk_intl               items=  0 new=  0 stale= 60 
  新規 113 件 / 取得 1323 件
  中国外交部 定例会見の質疑応答 新規 0 件
[2/3] 分析
  分析対象 1673 件 / 調査分野に該当 1093 件
  クラスタ 795 件（独立した複数情報源が報じた事象 59 件）
  分野別: 日米同盟・各国外交=288, 技術・産業政策／通商=195, ロシア・ウクライナ情勢=150, インド太平洋の安全保障=125, 半導体産業=115, 日本の防衛政策=109, 北朝鮮動向=106, 重要インフラ・サイバー=80, 経済制裁・輸出管理=74, 日本政府の安全保障政策=68, エネルギー安全保障=51, 台湾海峡情勢=49, 米中関係=38, 重要鉱物・レアアース=33, 情報機関・インテリジェンス=30, サプライチェーン=20, 外国による影響工作=11, 外国資本・投資審査=7
[3/3] レポート生成
  出力: /home/user/intelligence/japan_intelligence_observatory/reports/daily_report_20261129.md

PASS  記事が保存されている                1673 件
PASS  収集実行が記録されている              5 回
PASS  必須項目（URL・タイトル・取得日時）の欠落なし  欠落 0 件
PASS  URL の重複なし                 重複 0
PASS  公開日時の取得率                  公開日時なし 0 件 / 1673 件
PASS  重要度が1〜5の範囲                1〜5
PASS  確からしさが1〜6の範囲              1〜5
PASS  直近30日の記事はすべて分析済み          未分析 0 件
PASS  クラスタ参照の整合性                不整合 0
PASS  該当記事すべてに日本への影響（推論根拠つき）    1093/1093
PASS  最終収集で過半の情報源から取得成功         39/41
PASS  政府公式（ランクA）の情報を取得          A=421
PASS  日次レポートが存在                 daily_report_20261129.md
PASS  レポートに「エグゼクティブサマリー」        
PASS  レポートに「重要ニューストップ10」        
PASS  レポートに「国際情勢の分析」            
PASS  レポートに「経済安全保障の分析」          
PASS  レポートに「日本への影響」             
PASS  レポートに「今後の注目点」             
PASS  レポートに「情報源一覧」              
PASS  レポートに「分析上の不確実性」           
PASS  レポートに原文リンク                112 件

22/22 checks passed

============================== 25 passed in 6.51s ==============================
```
