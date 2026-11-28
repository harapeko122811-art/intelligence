"""分析パイプライン〜レポート生成の結合テスト。

一時DBにテスト用記事を投入して実行する（本番DB data/jio.db には触れない）。
"""
from datetime import datetime, timedelta, timezone

from jio import db
from jio.pipeline import run_analysis
from jio.report import generate_report

NOW = datetime.now(timezone.utc)
FIXTURE = [
    ("https://t.example/1", "中国海警船が尖閣周辺の領海に侵入、海上保安庁が警告", "D", "JP", "ja"),
    ("https://t.example/2", "尖閣周辺で中国海警船が領海侵入 海保が退去警告", "D", "JP", "ja"),
    ("https://t.example/3", "China lodges representations with Japan over Diaoyu Islands patrol", "A", "CN", "en"),
    ("https://t.example/4", "米、日本に最大15％の新関税案 官房長官「遺憾」", "D", "JP", "ja"),
    ("https://t.example/5", "中国がレアアース輸出規制を強化", "D", "JP", "ja"),
    ("https://t.example/6", "プロ野球の結果", "E", "JP", "ja"),
]
# IDF（語の希少性）が実運用に近くなるよう、無関係な分野の記事を追加する
FILLER = [
    "北朝鮮が短距離弾道ミサイルを発射", "ウクライナ東部で激しい戦闘続く", "日米首脳が電話会談 同盟強化を確認",
    "半導体工場の建設に補助金 経産省", "LNG価格が上昇 電力各社に影響", "フィリピンと中国の船が南シナ海で接近",
    "サイバー攻撃で病院システム停止", "防衛装備移転の要件を見直し",
]


def test_pipeline_and_report(tmp_path):
    p = tmp_path / "t.db"
    with db.session(p) as conn:
        for i, (u, t, tier, persp, lang) in enumerate(FIXTURE):
            ts = (NOW - timedelta(hours=i)).isoformat(timespec="seconds")
            conn.execute("""INSERT INTO articles (url,title,lang,source_id,source_name,publisher,tier,perspective,
                            published_at,fetched_at,via) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                         (u, t, lang, "kantei", "テスト", f"pub{i}", tier, persp, ts, ts, "direct"))
        for j, t in enumerate(FILLER):
            ts = (NOW - timedelta(hours=10 + j)).isoformat(timespec="seconds")
            conn.execute("""INSERT INTO articles (url,title,lang,source_id,source_name,publisher,tier,perspective,
                            published_at,fetched_at,via) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                         (f"https://t.example/f{j}", t, "ja", "kantei", "テスト", f"f{j}", "D", "JP", ts, ts, "direct"))
        conn.execute("INSERT INTO fetch_runs (started_at, finished_at, status) VALUES (?,?, 'done')",
                     (NOW.isoformat(), NOW.isoformat()))
    r = run_analysis(p, log=lambda *_: None)
    assert r["analyzed"] == 6 + len(FILLER) and r["relevant"] == 5 + len(FILLER)
    with db.session(p) as conn:
        rows = {x["url"]: db.row_to_dict(x) for x in conn.execute("SELECT * FROM articles")}
    assert rows["https://t.example/6"]["relevant"] == 0
    assert rows["https://t.example/1"]["cluster_id"] == rows["https://t.example/2"]["cluster_id"]
    assert all(1 <= x["importance"] <= 5 for x in rows.values())
    out = generate_report(p, hours=48, out_dir=tmp_path)
    txt = out.read_text(encoding="utf-8")
    for h in ["エグゼクティブサマリー", "重要ニューストップ10", "国際情勢の分析", "経済安全保障の分析",
              "日本への影響", "今後の注目点", "情報源一覧", "分析上の不確実性"]:
        assert h in txt, h
    assert "尖閣" in txt
