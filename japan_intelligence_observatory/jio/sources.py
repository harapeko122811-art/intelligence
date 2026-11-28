"""情報源の定義。

情報源の「信頼性」（Source Reliability）をここで定義する。個々の記事内容の
「確からしさ」（Information Credibility）は analysis/credibility.py で別途評価する。

信頼性ランク（NATO Admiralty Code の考え方を簡略化して援用）
  A: 政府・省庁の公式発表（一次情報。ただし発表国の立場を反映する）
  B: 国際機関の公表資料
  C: シンクタンク・専門誌
  D: 主要報道機関
  E: その他・出所不明（集約サービス経由で発行元が特定できないもの等）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import quote

RELIABILITY_LABELS = {
    "A": "A: 政府公式（一次情報・発表国の立場を反映）",
    "B": "B: 国際機関",
    "C": "C: シンクタンク・専門誌",
    "D": "D: 主要報道機関",
    "E": "E: その他・発行元未確認",
}

PERSPECTIVE_LABELS = {
    "JP": "日本", "US": "米国", "CN": "中国", "RU": "ロシア", "EU": "EU",
    "NATO": "NATO", "UN": "国連", "INTL": "国際/第三者", "UK": "英国",
    "KR": "韓国", "TW": "台湾", "OTHER": "その他",
}


@dataclass
class Source:
    id: str
    name: str                 # 表示名（日本語）
    org: str                  # 組織名（対象組織の照合用）
    kind: str                 # rss | html | gnews
    url: str
    tier: str                 # A-E
    perspective: str          # JP/US/CN/...
    lang: str = "ja"
    parser: str | None = None  # html のときのパーサ名
    note: str = ""
    max_items: int = 60
    fallback_for: str | None = None  # 直接取得できない組織の代替経路の場合、その組織名
    tags: list[str] = field(default_factory=list)


def gnews(query: str, lang: str = "ja") -> str:
    """Google ニュース RSS 検索（公開されている検索 RSS）。"""
    if lang == "ja":
        loc = "hl=ja&gl=JP&ceid=JP:ja"
    else:
        loc = "hl=en-US&gl=US&ceid=US:en"
    return f"https://news.google.com/rss/search?q={quote(query)}&{loc}"


SOURCES: list[Source] = [
    # ---------------- 日本政府 ----------------
    Source("kantei", "首相官邸（ニュース）", "内閣官房/首相官邸", "rss",
           "https://www.kantei.go.jp/index-jnews.rdf", "A", "JP", "ja"),
    Source("mod_press", "防衛省 報道発表", "防衛省", "html",
           "https://www.mod.go.jp/j/press/news/index.html", "A", "JP", "ja", parser="mod"),
    Source("meti_press", "経済産業省 報道発表", "経済産業省", "html",
           "https://www.meti.go.jp/press/index.html", "A", "JP", "ja", parser="meti"),
    # 外務省は直接アクセスが 403 で拒否されるため、公開検索 RSS で代替（回避ではなく別経路の公開索引）
    Source("mofa_via_gnews", "外務省（Googleニュース索引経由）", "外務省", "gnews",
           gnews("site:mofa.go.jp when:7d"), "A", "JP", "ja", fallback_for="外務省",
           note="mofa.go.jp は自動取得を403で拒否するため、公開検索索引経由で見出しのみ取得"),
    Source("mod_via_gnews", "防衛省（Googleニュース索引経由）", "防衛省", "gnews",
           gnews("site:mod.go.jp when:7d"), "A", "JP", "ja", fallback_for="防衛省"),
    Source("cas_via_gnews", "内閣官房（Googleニュース索引経由）", "内閣官房", "gnews",
           gnews("site:cas.go.jp when:14d"), "A", "JP", "ja", fallback_for="内閣官房"),
    # ---------------- 米国政府 ----------------
    Source("state_press", "米国務省 プレスリリース", "米国務省", "rss",
           "https://www.state.gov/rss-feed/press-releases/feed/", "A", "US", "en"),
    Source("wh_news", "ホワイトハウス ニュース", "ホワイトハウス", "rss",
           "https://www.whitehouse.gov/news/feed/", "A", "US", "en"),
    Source("wh_actions", "ホワイトハウス 大統領令等", "ホワイトハウス", "rss",
           "https://www.whitehouse.gov/presidential-actions/feed/", "A", "US", "en"),
    Source("dod_via_gnews", "米国防総省（Googleニュース索引経由）", "米国防総省", "gnews",
           gnews("site:defense.gov when:7d", "en"), "A", "US", "en", fallback_for="米国防総省",
           note="defense.gov の RSS はこの環境から接続不可のため索引経由"),
    # ---------------- 中国政府 ----------------
    Source("fmprc_presser", "中国外交部 定例記者会見", "中国外交部", "html",
           "https://www.fmprc.gov.cn/eng/xw/fyrbt/", "A", "CN", "en", parser="fmprc"),
    Source("fmprc_news", "中国外交部 主要ニュース", "中国外交部", "html",
           "https://www.fmprc.gov.cn/eng/xw/zyxw/", "A", "CN", "en", parser="fmprc"),
    Source("cnmod_via_gnews", "中国国防部（Googleニュース索引経由）", "中国国防部", "gnews",
           gnews("site:mod.gov.cn when:14d", "en"), "A", "CN", "en", fallback_for="中国国防部",
           note="eng.mod.gov.cn へ直接接続不可のため索引経由"),
    # ---------------- ロシア政府 ----------------
    Source("mid_ru", "ロシア外務省", "ロシア外務省", "rss",
           "https://mid.ru/en/rss.php", "A", "RU", "en"),
    # ---------------- 国際機関 ----------------
    Source("nato_via_gnews", "NATO（Googleニュース索引経由）", "NATO", "gnews",
           gnews("site:nato.int when:7d", "en"), "B", "NATO", "en", fallback_for="NATO",
           note="nato.int の RSS は廃止（404）のため索引経由"),
    Source("eu_via_gnews", "EU（EEAS/欧州委員会, 索引経由）", "EU", "gnews",
           gnews("(site:eeas.europa.eu OR site:ec.europa.eu) when:7d", "en"), "B", "EU", "en",
           fallback_for="EU"),
    Source("un_peace", "国連ニュース（平和と安全保障）", "国連", "rss",
           "https://news.un.org/feed/subscribe/en/news/topic/peace-and-security/feed/rss.xml",
           "B", "UN", "en"),
    Source("un_asia", "国連ニュース（アジア太平洋）", "国連", "rss",
           "https://news.un.org/feed/subscribe/en/news/region/asia-pacific/feed/rss.xml",
           "B", "UN", "en"),
    # ---------------- シンクタンク・専門誌 ----------------
    Source("diplomat", "The Diplomat", "The Diplomat", "rss",
           "https://thediplomat.com/feed/", "C", "INTL", "en"),
    Source("csis_via_gnews", "CSIS（Googleニュース索引経由）", "CSIS", "gnews",
           gnews("site:csis.org when:14d", "en"), "C", "US", "en", fallback_for="CSIS",
           note="csis.org の RSS は更新停止のため索引経由"),
    # ---------------- 報道機関 ----------------
    Source("bbc_asia", "BBC News（アジア）", "BBC", "rss",
           "https://feeds.bbci.co.uk/news/world/asia/rss.xml", "D", "UK", "en"),
    Source("bbc_world", "BBC News（国際）", "BBC", "rss",
           "https://feeds.bbci.co.uk/news/world/rss.xml", "D", "UK", "en"),
    Source("bbc_business", "BBC News（経済）", "BBC", "rss",
           "https://feeds.bbci.co.uk/news/business/rss.xml", "D", "UK", "en"),
    Source("nhk_intl", "NHK（国際）", "NHK", "rss",
           "https://www3.nhk.or.jp/rss/news/cat6.xml", "D", "JP", "ja",
           note="旧RSS。更新停止の可能性あり（鮮度チェックで除外される）"),
    # ---------------- テーマ別検索（報道を横断） ----------------
    Source("gn_econsec", "検索: 経済安全保障", "Googleニュース検索", "gnews",
           gnews("経済安全保障 when:3d"), "D", "JP", "ja"),
    Source("gn_semis", "検索: 半導体 輸出規制", "Googleニュース検索", "gnews",
           gnews("半導体 (輸出規制 OR 経済安保 OR 補助金) when:3d"), "D", "JP", "ja"),
    Source("gn_rare", "検索: 重要鉱物・レアアース", "Googleニュース検索", "gnews",
           gnews("(レアアース OR 重要鉱物) when:3d"), "D", "JP", "ja"),
    Source("gn_taiwan", "検索: 台湾海峡", "Googleニュース検索", "gnews",
           gnews("台湾 (中国軍 OR 海峡 OR 有事) when:3d"), "D", "JP", "ja"),
    Source("gn_nk", "検索: 北朝鮮", "Googleニュース検索", "gnews",
           gnews("北朝鮮 (ミサイル OR 軍事 OR 核) when:3d"), "D", "JP", "ja"),
    Source("gn_china_japan", "検索: 日中関係", "Googleニュース検索", "gnews",
           gnews("日中関係 OR 中国外務省 日本 when:3d"), "D", "JP", "ja"),
    Source("gn_ukraine", "検索: ロシア・ウクライナ", "Googleニュース検索", "gnews",
           gnews("ウクライナ (ロシア OR 停戦 OR 和平) when:3d"), "D", "JP", "ja"),
    Source("gn_defense", "検索: 防衛政策", "Googleニュース検索", "gnews",
           gnews("(防衛費 OR 防衛装備 OR 自衛隊 OR 安保3文書) when:3d"), "D", "JP", "ja"),
    Source("gn_alliance", "検索: 日米同盟", "Googleニュース検索", "gnews",
           gnews("日米 (同盟 OR 首脳 OR 関税 OR 防衛) when:3d"), "D", "JP", "ja"),
    Source("gn_energy", "検索: エネルギー安全保障", "Googleニュース検索", "gnews",
           gnews("(LNG OR 原油 OR エネルギー安全保障) 日本 when:3d"), "D", "JP", "ja"),
    Source("gn_sanction", "検索: 経済制裁", "Googleニュース検索", "gnews",
           gnews("制裁 (ロシア OR 中国 OR 北朝鮮) when:3d"), "D", "JP", "ja"),
    Source("gn_influence", "検索: 影響工作・サイバー", "Googleニュース検索", "gnews",
           gnews("(影響工作 OR 偽情報 OR サイバー攻撃 OR 能動的サイバー防御 OR 重要インフラ) when:3d"),
           "D", "JP", "ja"),
    Source("gn_invest", "検索: 外資規制・投資審査", "Googleニュース検索", "gnews",
           gnews("(外為法 OR 対内直接投資 OR 外資 買収 審査 OR 対日外国投資委員会) when:7d"), "D", "JP", "ja"),
    Source("gn_intel", "検索: 情報機関・インテリジェンス", "Googleニュース検索", "gnews",
           gnews("(国家情報局 OR インテリジェンス 政府 OR スパイ防止 OR 内閣情報調査室) when:7d"),
           "D", "JP", "ja"),
    Source("gn_en_japan_security", "検索(英): Japan security", "Google News search", "gnews",
           gnews("Japan (defense OR security OR China OR Taiwan) when:3d", "en"), "D", "INTL", "en"),
    Source("gn_en_indopac", "検索(英): Indo-Pacific security", "Google News search", "gnews",
           gnews("(\"South China Sea\" OR Philippines OR AUKUS OR Indo-Pacific) security when:3d", "en"),
           "D", "INTL", "en"),
    Source("gn_en_uschina", "検索(英): US-China", "Google News search", "gnews",
           gnews("US China (tariffs OR chips OR export controls OR talks) when:3d", "en"), "D", "INTL", "en"),
]

SOURCE_BY_ID = {s.id: s for s in SOURCES}

# 集約サービス（Googleニュース）経由の記事は発行元ドメインで信頼性を再判定する
PUBLISHER_TIERS: dict[str, tuple[str, str]] = {
    # domain suffix: (tier, perspective)
    "go.jp": ("A", "JP"), "kantei.go.jp": ("A", "JP"), "mofa.go.jp": ("A", "JP"),
    "mod.go.jp": ("A", "JP"), "meti.go.jp": ("A", "JP"), "cas.go.jp": ("A", "JP"),
    "state.gov": ("A", "US"), "defense.gov": ("A", "US"), "war.gov": ("A", "US"),
    "whitehouse.gov": ("A", "US"), "treasury.gov": ("A", "US"), "commerce.gov": ("A", "US"),
    "bis.gov": ("A", "US"), "ustr.gov": ("A", "US"), "mod.gov.cn": ("A", "CN"),
    "fmprc.gov.cn": ("A", "CN"), "mfa.gov.cn": ("A", "CN"), "mid.ru": ("A", "RU"),
    "kremlin.ru": ("A", "RU"), "gov.uk": ("A", "UK"), "mofa.gov.tw": ("A", "TW"),
    "nato.int": ("B", "NATO"), "europa.eu": ("B", "EU"), "un.org": ("B", "UN"),
    "iaea.org": ("B", "INTL"), "iea.org": ("B", "INTL"), "wto.org": ("B", "INTL"),
    "csis.org": ("C", "US"), "rand.org": ("C", "US"), "brookings.edu": ("C", "US"),
    "cfr.org": ("C", "US"), "iiss.org": ("C", "INTL"), "rusi.org": ("C", "UK"),
    "chathamhouse.org": ("C", "UK"), "thediplomat.com": ("C", "INTL"),
    "warontherocks.com": ("C", "US"), "38north.org": ("C", "US"), "jiia.or.jp": ("C", "JP"),
    "spf.org": ("C", "JP"), "nids.mod.go.jp": ("A", "JP"), "genron-npo.net": ("C", "JP"),
    "carnegieendowment.org": ("C", "US"), "stimson.org": ("C", "US"),
    "nikkei.com": ("D", "JP"), "nhk.or.jp": ("D", "JP"), "news.web.nhk": ("D", "JP"),
    "asahi.com": ("D", "JP"), "yomiuri.co.jp": ("D", "JP"), "mainichi.jp": ("D", "JP"),
    "sankei.com": ("D", "JP"), "kyodonews.jp": ("D", "JP"), "nordot.app": ("D", "JP"),
    "jiji.com": ("D", "JP"), "tokyo-np.co.jp": ("D", "JP"), "nikkan-gendai.com": ("E", "JP"),
    "japantimes.co.jp": ("D", "JP"), "tbs.co.jp": ("D", "JP"), "fnn.jp": ("D", "JP"),
    "tv-asahi.co.jp": ("D", "JP"), "ntv.co.jp": ("D", "JP"), "47news.jp": ("D", "JP"),
    "jiji.com/jc": ("D", "JP"), "toyokeizai.net": ("D", "JP"), "diamond.jp": ("D", "JP"),
    "reuters.com": ("D", "INTL"), "apnews.com": ("D", "US"), "bloomberg.com": ("D", "US"),
    "bloomberg.co.jp": ("D", "US"), "wsj.com": ("D", "US"), "nytimes.com": ("D", "US"),
    "washingtonpost.com": ("D", "US"), "ft.com": ("D", "UK"), "bbc.com": ("D", "UK"),
    "bbc.co.uk": ("D", "UK"), "theguardian.com": ("D", "UK"), "economist.com": ("D", "UK"),
    "cnn.com": ("D", "US"), "politico.com": ("D", "US"), "axios.com": ("D", "US"),
    "aljazeera.com": ("D", "INTL"), "dw.com": ("D", "EU"), "france24.com": ("D", "EU"),
    "scmp.com": ("D", "INTL"), "yna.co.kr": ("D", "KR"), "koreaherald.com": ("D", "KR"),
    "focustaiwan.tw": ("D", "TW"), "taipeitimes.com": ("D", "TW"), "nknews.org": ("D", "INTL"),
    "asia.nikkei.com": ("D", "JP"), "defensenews.com": ("D", "US"), "breakingdefense.com": ("D", "US"),
    "globaltimes.cn": ("E", "CN"), "xinhuanet.com": ("D", "CN"), "news.cn": ("D", "CN"),
    "chinadaily.com.cn": ("D", "CN"), "cgtn.com": ("D", "CN"), "people.com.cn": ("D", "CN"),
    "tass.com": ("D", "RU"), "tass.ru": ("D", "RU"), "rt.com": ("E", "RU"),
    "ukrinform.jp": ("D", "OTHER"), "ukrinform.net": ("D", "OTHER"), "kyivindependent.com": ("D", "OTHER"),
    "okinawatimes.co.jp": ("D", "JP"), "ryukyushimpo.jp": ("D", "JP"), "hokkaido-np.co.jp": ("D", "JP"),
    "chunichi.co.jp": ("D", "JP"), "nishinippon.co.jp": ("D", "JP"), "kahoku.news": ("D", "JP"),
    "sanyonews.jp": ("D", "JP"), "at-s.com": ("D", "JP"), "shimotsuke.co.jp": ("D", "JP"),
    "kobe-np.co.jp": ("D", "JP"), "nippon.com": ("D", "JP"), "afpbb.com": ("D", "INTL"),
    "newsweekjapan.jp": ("D", "US"), "forbesjapan.com": ("D", "US"), "nikkei.co.jp": ("D", "JP"),
    "jbpress.ismedia.jp": ("E", "JP"), "president.jp": ("E", "JP"), "bunshun.jp": ("E", "JP"),
    "yahoo.co.jp": ("E", "JP"),  # 転載。転載元が分かれば別途
}

# Yahoo!ニュースなど転載の見出し末尾 "（共同通信）" 等から転載元を推定
PUBLISHER_NAME_TIERS: dict[str, tuple[str, str]] = {
    "共同通信": ("D", "JP"), "時事通信": ("D", "JP"), "読売新聞": ("D", "JP"),
    "朝日新聞": ("D", "JP"), "毎日新聞": ("D", "JP"), "産経新聞": ("D", "JP"),
    "日本経済新聞": ("D", "JP"), "NHK": ("D", "JP"), "ロイター": ("D", "INTL"),
    "Bloomberg": ("D", "US"), "ブルームバーグ": ("D", "US"), "TBS": ("D", "JP"),
    "FNN": ("D", "JP"), "テレ朝": ("D", "JP"), "日テレ": ("D", "JP"), "AFP": ("D", "INTL"),
    "CNN": ("D", "US"), "聯合ニュース": ("D", "KR"), "NNA": ("D", "JP"), "Reuters": ("D", "INTL"),
}

# 派生ソース（収集ループでは直接取得せず、定例会見ページの本文から質疑応答単位で抽出する）
FMPRC_QA = Source("fmprc_presser_qa", "中国外交部 定例会見（質疑応答）", "中国外交部", "derived",
                  "https://www.fmprc.gov.cn/eng/xw/fyrbt/", "A", "CN", "en",
                  note="定例会見の記録から質疑応答を1件ずつ抽出。質問者の発言は報道機関の質問であり、"
                       "回答部分が中国政府の公式立場。")
SOURCE_BY_ID[FMPRC_QA.id] = FMPRC_QA
