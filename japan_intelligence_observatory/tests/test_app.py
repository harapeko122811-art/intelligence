"""ダッシュボードのスモークテスト（Streamlit AppTest でヘッドレス実行）。

一時DBにテスト用記事を投入し、全タブが例外なく描画されることを確認する。
"""
from pathlib import Path

import pytest

from jio import db
from jio.pipeline import run_analysis
from jio.report import generate_report

st_testing = pytest.importorskip("streamlit.testing.v1")
APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_dashboard_renders(tmp_path, monkeypatch):
    from test_pipeline import FILLER, FIXTURE, NOW, timedelta  # 同じテスト用入力を再利用
    p = tmp_path / "app.db"
    with db.session(p) as conn:
        for i, (u, t, tier, persp, lang) in enumerate(FIXTURE + [(f"https://t.example/f{j}", x, "D", "JP", "ja")
                                                                for j, x in enumerate(FILLER)]):
            ts = (NOW - timedelta(hours=i)).isoformat(timespec="seconds")
            conn.execute("""INSERT INTO articles (url,title,lang,source_id,source_name,publisher,tier,perspective,
                            published_at,fetched_at,via) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                         (u, t, lang, "kantei", "テスト", f"pub{i}", tier, persp, ts, ts, "direct"))
        conn.execute("INSERT INTO fetch_runs (started_at, finished_at, status) VALUES (?,?, 'done')",
                     (NOW.isoformat(), NOW.isoformat()))
    run_analysis(p, log=lambda *_: None)
    generate_report(p, hours=48, out_dir=tmp_path)
    monkeypatch.setenv("JIO_DB", str(p))
    at = st_testing.AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception, at.exception
    assert len(at.tabs) == 8
    assert any("Japan Intelligence Observatory" in m.value for m in at.markdown)
    # キーワード検索・重要度の絞り込みでも例外が出ないこと
    at.text_input[0].set_value("尖閣").run()
    assert not at.exception
    at.slider[0].set_value(3).run()
    assert not at.exception
