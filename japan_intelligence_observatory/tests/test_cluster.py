"""クラスタリング・一致/相違抽出のテスト（テスト用の固定見出し）。"""
from datetime import datetime, timedelta, timezone

from jio.analysis import classify, extract_entities
from jio.cluster import cluster_articles, consensus, independent_origins

T0 = datetime(2026, 11, 26, 3, 0, tzinfo=timezone.utc)


def mk(i, title, pub, lang="ja", h=0, tier="D", persp="JP"):
    a = {"id": i, "title": title, "lang": lang, "publisher": pub, "source_name": pub, "tier": tier,
         "perspective": persp, "published_at": (T0 + timedelta(hours=h)).isoformat(), "fetched_at": T0.isoformat(),
         "summary": ""}
    a["categories"], _, _ = classify(a)
    a["entities"] = extract_entities(a)
    return a


ARTS = [
    mk(1, "米新関税 日本最大15％ 官房長官は「遺憾」", "沖縄タイムス"),
    mk(2, "木原官房長官、米新関税に遺憾 「日本に過剰生産ない」", "時事ドットコム", h=1),
    mk(3, "米の対日新関税案に木原官房長官「遺憾」、過剰生産能力の存在を否定", "BigGo", h=1),
    mk(4, "北朝鮮がロシアへの軍事支援を一時停止か ウクライナが分析", "NHK", h=2),
    mk(5, "北朝鮮がロシア軍事支援を一時停止 ウクライナ国防省が分析を公表", "日テレ", h=3),
    mk(6, "Nvidia chips found in data center in China", "NHK WORLD", lang="en", h=2),
    mk(7, "エヌビディア半導体、輸出規制先の中国のデータセンターで確認", "NHK", h=3),
]


def groups():
    return [sorted(ARTS[i]["id"] for i in g) for g in cluster_articles(ARTS)]


def test_same_event_grouped():
    g = groups()
    assert any({4, 5} <= set(x) for x in g)
    assert any({2, 3} <= set(x) for x in g)


def test_unrelated_not_grouped():
    for x in groups():
        assert not ({1, 4} <= set(x))
        assert not ({6, 2} <= set(x))


def test_crosslingual_grouping():
    assert any({6, 7} <= set(x) for x in groups())


def test_independent_origins_detects_reprint():
    a = mk(10, "政府、防衛費５年６０兆円弱で調整", "A紙")
    b = mk(11, "政府、防衛費5年60兆円弱で調整", "B紙")
    c = mk(12, "防衛費5年間で「56.3兆円」、政府が調整 43兆円から増額へ", "C紙")
    assert len(independent_origins([a, b, c])) == 2


def test_consensus_numbers_and_agree():
    a = mk(20, "台湾周辺に中国軍機33機 艦船12隻", "A紙")
    b = mk(21, "台湾周辺に中国軍機30機を確認", "B紙")
    cons = consensus([a, b])
    assert cons["n_publishers"] == 2
    assert "機" in cons["numbers"]
    assert any("台湾" in w for w in cons["agree"])
