"""収集処理の単体テスト（テスト用の固定入力を使用。実データではない）。"""
from datetime import datetime, timedelta, timezone

from jio import collect
from jio.sources import SOURCE_BY_ID, Source

NOW = datetime.now(timezone.utc)
RSS = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Test item A</title><link>https://example.org/a</link><description>&lt;p&gt;Body A&lt;/p&gt;</description>
<pubDate>{(NOW - timedelta(hours=2)).strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate></item>
<item><title>Old item</title><link>https://example.org/old</link>
<pubDate>{(NOW - timedelta(days=60)).strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate></item>
</channel></rss>""".encode()

GNEWS = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>g</title>
<item><title>木原官房長官、米新関税に遺憾 - 時事ドットコム</title><link>https://news.google.com/rss/articles/x</link>
<source url="https://www.jiji.com">時事ドットコム</source>
<pubDate>{NOW.strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate></item>
<item><title>何かのまとめ - 謎のブログ</title><link>https://news.google.com/rss/articles/y</link>
<source url="https://unknown-blog.example">謎のブログ</source>
<pubDate>{NOW.strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate></item>
</channel></rss>""".encode()


def test_feed_items_and_cleaning():
    src = Source("t", "テスト", "Test", "rss", "https://example.org/feed", "D", "INTL", "en")
    items = collect._feed_items(src, RSS)
    assert len(items) == 2
    assert items[0]["summary"] == "Body A"
    assert items[0]["published"].tzinfo is not None


def test_gnews_publisher_and_tier():
    src = SOURCE_BY_ID["gn_econsec"]
    items = collect._feed_items(src, GNEWS)
    assert items[0]["title"] == "木原官房長官、米新関税に遺憾"  # 媒体名サフィックスを除去
    assert items[0]["publisher"] == "時事ドットコム"
    assert items[0]["tier"] == "D" and items[0]["via"] == "gnews"
    assert items[1]["tier"] == "E"  # 未知の発行元は E


def test_gnews_fallback_keeps_official_tier():
    src = SOURCE_BY_ID["mofa_via_gnews"]
    feed = GNEWS.replace(b"https://www.jiji.com", b"https://www.mofa.go.jp")
    items = collect._feed_items(src, feed)
    assert items[0]["tier"] == "A" and items[0]["perspective"] == "JP"


def test_yahoo_reprint_resolved_by_name():
    t = collect.tier_for_publisher("news.yahoo.co.jp", "Yahoo!ニュース", "中国、日本側に申し入れ（時事通信）", ("E", "OTHER"))
    assert t == ("D", "JP")


def test_html_parsers():
    mod = b'<a href="/j/press/news/2026/11/20a.html">' + "防衛大臣の出張の予定について（テスト）".encode() + b"</a>"
    meti = b'<a href="/press/2026/11/20261127007.html">' + "日ASEAN 政策提言書を手交しました（テスト）".encode() + b"</a>"
    fm = b"<a href='./lxjzh/202611/t20261126_12067809.html'>Foreign Ministry Spokesperson Regular Press Conference</a>"
    for parser, html, base, y in (("mod", mod, "https://www.mod.go.jp/j/press/news/index.html", 2026),
                                  ("meti", meti, "https://www.meti.go.jp/press/index.html", 2026),
                                  ("fmprc", fm, "https://www.fmprc.gov.cn/eng/xw/fyrbt/", 2026)):
        src = Source("x", "x", "x", "html", base, "A", "JP", "ja", parser=parser)
        items = collect._html_items(src, html, base)
        assert len(items) == 1, parser
        assert items[0]["published"].year == y
        assert items[0]["url"].startswith("https://")


def test_parse_presser():
    html = """<p>AFP: Japan's coast guard warned two Chinese ships near the Senkaku Islands. Any comment?</p>
    <p>Guo Jiakun: Diaoyu Dao has always been part of China's territory.</p>
    <p>China has lodged stern representations.</p>
    <p>Bloomberg: The U.S. announced new tariffs. What is China's response?</p>
    <p>Guo Jiakun: Tariff wars have no winners.</p>""".encode()
    blocks = collect.parse_presser(html)
    assert len(blocks) == 2
    assert blocks[0]["asker"] == "AFP"
    assert len(blocks[0]["a"]) == 2


def test_title_key_normalizes():
    assert collect.title_key("米新関税、必要な措置取ると中国外務省 - 47NEWS") == collect.title_key("米新関税、必要な措置取ると中国外務省")


def test_fetch_source_stale_filter(monkeypatch):
    class R:
        status_code = 200
        content = RSS
    monkeypatch.setattr(collect, "http_get", lambda url: R())
    src = Source("t", "テスト", "Test", "rss", "https://example.org/feed", "D", "INTL", "en")
    res = collect.fetch_source(src, max_age_days=14)
    assert res.ok and len(res.items) == 1 and res.stale == 1


def test_fetch_source_http_error(monkeypatch):
    class R:
        status_code = 403
        content = b""
    monkeypatch.setattr(collect, "http_get", lambda url: R())
    res = collect.fetch_source(SOURCE_BY_ID["kantei"])
    assert not res.ok and "403" in res.error
