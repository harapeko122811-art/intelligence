# PROJECT_PLAN — Pokémon Champions AI Battle Intelligence

再開用の進捗メモ（最新状態を上に追記）。

## 進捗
| Phase | 内容 | 状態 |
|---|---|---|
| 1 | 事前調査（仕様・レギュ・データ源・SP・ダメ計式） | 完了 |
| 2 | 基礎DB（Showdown champions mod → SQLite、使用率取込） | 完了 |
| 3 | 計算エンジン（能力値・ダメージ・タイプ） | 完了（@smogon/calc 参照ベクトル 712件一致） |
| 4 | 環境分析 | 作業中 |
| 5 | パーティ構築 | 未着手 |
| 6 | 選出分析 | 未着手 |
| 7 | 実戦分析 | 未着手 |
| 8 | 画像認識 | 未着手 |
| 9 | 対戦履歴 | 未着手 |
| 10 | 統合・検証 | 未着手 |

## 再開手順
1. `python scripts/build_database.py`（data/pcbi.sqlite を再生成）
2. `python -m pytest -q`
