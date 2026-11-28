"""分析ロジックの単体テスト（テスト用の固定見出し。実データではない）。"""
from datetime import datetime, timezone

from jio import analysis as A


def art(title, summary="", tier="D", lang="ja", perspective="JP", hours_ago=1):
    now = datetime.now(timezone.utc)
    return {"title": title, "summary": summary, "tier": tier, "lang": lang, "perspective": perspective,
            "published_at": now.replace(microsecond=0).isoformat()}


def test_word_boundary_english():
    assert A.find_terms("toil and soil", ["oil"]) == []
    assert A.find_terms("oil prices rise", ["oil"]) == ["oil"]
    assert A.find_terms("ukrainian forces", ["ukrain"]) == ["ukrain"]
    assert A.find_terms("new tariffs on japan", ["tariff"]) == ["tariff"]


def test_classify_multi_domain():
    cats, domains, ev = A.classify(art("中国がレアアースの輸出規制を強化、日本の自動車産業に影響"))
    assert "critical_minerals" in cats and "sanctions" in cats
    assert "economic" in domains


def test_classify_irrelevant():
    cats, _, _ = A.classify(art("プロ野球 日本シリーズ第3戦の結果"))
    assert cats == []


def test_entities_crosslingual():
    e1 = A.extract_entities(art("Nvidia chips found in China data center", lang="en"))
    e2 = A.extract_entities(art("エヌビディア半導体 中国で確認"))
    assert {"NVIDIA", "CN"} <= set(e1) and {"NVIDIA", "CN"} <= set(e2)


def test_importance_high_vs_ceremonial():
    hi = art("北朝鮮が弾道ミサイル発射、日本のEEZ内に落下 防衛省が警告")
    cats, _, _ = A.classify(hi)
    ents = A.extract_entities(hi)
    lvl_hi, det = A.score_importance(hi, cats, ents, n_sources=4)
    low = art("外務大臣が○○国のナショナルデーに祝賀メッセージ")
    cats2, _, _ = A.classify(low)
    lvl_low, det2 = A.score_importance(low, cats2, A.extract_entities(low))
    assert lvl_hi >= 4
    assert lvl_low <= 2
    assert det["japan_security"]["score"] == 3


def test_old_year_penalty():
    a = art("NATO Allies demonstrate deterrence during Dragon 2024 exercise", lang="en", perspective="NATO")
    cats, _, _ = A.classify(a)
    _, det = A.score_importance(a, cats, A.extract_entities(a), now=datetime(2026, 11, 28, tzinfo=timezone.utc))
    assert det.get("penalty", {}).get("score", 0) <= -2


def test_credibility_separates_source_and_content():
    official = art("防衛省 報道発表 護衛艦の派遣について", tier="A")
    s1, _ = A.assess_credibility(official, {"n_publishers": 1, "has_primary": True})
    rumor = art("北朝鮮がロシア支援停止か 関係者によると", tier="E")
    s2, d2 = A.assess_credibility(rumor, {"n_publishers": 1, "has_primary": False})
    corroborated = art("米、日本に15%の新関税案", tier="D")
    s3, _ = A.assess_credibility(corroborated, {"n_publishers": 4, "has_primary": True})
    assert s1 == 2
    assert s2 == 5 and d2["hedges"]
    assert s3 == 1


def test_hedge_title_ka():
    assert any("推量" in h for h in A.detect_hedges(art("北朝鮮が露軍事支援停止か ウ発表")))
    assert not A.detect_hedges(art("防衛費5年60兆円で調整"))


def test_japan_impact_specific():
    a = art("中国海警船が尖閣周辺の領海に侵入、海上保安庁が警告")
    cats, _, _ = A.classify(a)
    imp = A.japan_impact(a, cats, A.extract_entities(a))
    assert imp["direct_mention"]
    assert any("尖閣" in p["text"] for p in imp["points"])
    assert "確認済み事実ではない" in imp["basis"]
