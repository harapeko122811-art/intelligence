"""Streamlit UI smoke tests (every page renders without exceptions)."""
import os
from pathlib import Path

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
APP = str(Path(__file__).resolve().parent.parent / "app.py")
PAGES = ["データ状況", "図鑑・検索", "環境分析", "パーティ構築", "ダメージ計算", "選出", "対戦サポート", "履歴・振り返り"]


@pytest.fixture(autouse=True)
def _history(tmp_path, monkeypatch):
    from pcbi import config
    monkeypatch.setattr(config, "HISTORY_DB_PATH", tmp_path / "hist.sqlite")


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(page, gd):
    at = AppTest.from_file(APP, default_timeout=120)
    at.session_state["page"] = page
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def test_team_page_with_team(gd, mkset):
    team = [mkset(x) for x in ("garchomp", "primarina", "kingambit", "dragonite", "gholdengo", "rotomwash")]
    at = AppTest.from_file(APP, default_timeout=300)
    at.session_state["page"] = "パーティ構築"
    at.session_state["team"] = team
    at.run()
    assert not at.exception
    assert any("適合" in s.value for s in at.success)
