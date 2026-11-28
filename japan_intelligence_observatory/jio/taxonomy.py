"""分野分類・エンティティ辞書（ルールベース）。

キーワードは日本語・英語の両方を持ち、言語をまたいで同一事象を関連付けられるよう
エンティティは正規化ID（例: TW=台湾/Taiwan）に寄せる。
"""
from __future__ import annotations

DOMAINS = {
    "international": "国際安全保障",
    "economic": "経済安全保障",
    "domestic": "国内安全保障",
}

# id: (label, domain, [keywords])  ※英語は小文字で照合、単語境界を考慮
CATEGORIES: dict[str, tuple[str, str, list[str]]] = {
    "us_china": ("米中関係", "international", [
        "米中", "対中", "中米", "us-china", "u.s.-china", "china-us", "china-u.s.", "washington and beijing",
        "trump-xi", "trump and xi", "xi and trump", "beijing", "トランプ 習", "米中首脳", "米中貿易"]),
    "taiwan": ("台湾海峡情勢", "international", [
        "台湾", "taiwan", "taipei", "頼清徳", "lai ching-te", "台湾海峡", "taiwan strait", "台湾有事",
        "金門", "kinmen", "澎湖", "国民党", "kuomintang", "民進党", "cross-strait", "両岸"]),
    "russia_ukraine": ("ロシア・ウクライナ情勢", "international", [
        "ウクライナ", "ukrain", "kyiv", "キーウ", "zelensky", "ゼレンスキー", "プーチン", "putin",
        "kremlin", "クレムリン", "停戦", "ceasefire", "donbas", "ドンバス", "crimea", "クリミア",
        "zaporizhzhia", "ザポリージャ", "russia", "ロシア", "russian", "lavrov", "ラブロフ"]),
    "north_korea": ("北朝鮮動向", "international", [
        "北朝鮮", "north korea", "dprk", "pyongyang", "平壌", "金正恩", "kim jong un", "kim jong-un",
        "朝鮮労働党", "拉致", "弾道ミサイル", "ballistic missile", "icbm", "金与正", "kim yo jong"]),
    "indo_pacific": ("インド太平洋の安全保障", "international", [
        "南シナ海", "south china sea", "diaoyu", "釣魚", "philippine", "フィリピン", "aukus", "quad", "クアッド", "asean",
        "indo-pacific", "インド太平洋", "尖閣", "senkaku", "東シナ海", "east china sea", "豪州", "オーストラリア",
        "australia", "india", "インド", "韓国", "south korea", "seoul", "太平洋", "pacific", "scarborough",
        "スカボロー", "沖縄", "okinawa", "与那国", "南西諸島", "中国海警", "coast guard", "中国軍", "pla ",
        "people's liberation army", "人民解放軍", "空母", "aircraft carrier", "航空母艦"]),
    "alliance_diplomacy": ("日米同盟・各国外交", "international", [
        "日米", "japan-us", "japan-u.s.", "us-japan", "u.s.-japan", "同盟", "alliance", "首脳会談", "summit",
        "外相会談", "foreign minister", "在日米軍", "us forces japan", "日中", "china-japan", "japan-china",
        "sino-japanese", "日韓", "japan-south korea", "g7", "g20", "外務大臣", "外務省", "foreign ministry",
        "state department", "国務長官", "secretary of state", "rubio", "ルビオ", "大使", "ambassador",
        "日豪", "日比", "日印", "日欧", "nato", "eu ", "european union", "国連", "united nations", "security council",
        "安保理", "外交"]),
    "semiconductors": ("半導体産業", "economic", [
        "半導体", "semiconductor", "chip", "チップ", "nvidia", "エヌビディア", "tsmc", "rapidus", "ラピダス",
        "hbm", "asml", "東京エレクトロン", "tokyo electron", "サムスン", "samsung", "sk hynix", "ファウンドリ",
        "foundry", "lithography", "露光", "wafer", "ウエハー", "gpu", "データセンター", "data center"]),
    "energy": ("エネルギー安全保障", "economic", [
        "エネルギー", "energy", "lng", "液化天然ガス", "原油", "crude", "oil", "天然ガス", "natural gas",
        "原発", "原子力発電", "原子力規制", "nuclear power", "電力", "electricity", "opec", "ホルムズ", "hormuz", "サハリン",
        "sakhalin", "石油", "petroleum", "ガソリン", "電気・ガス料金", "pipeline", "パイプライン", "水素", "hydrogen"]),
    "critical_minerals": ("重要鉱物・レアアース", "economic", [
        "レアアース", "rare earth", "希土類", "重要鉱物", "critical mineral", "lithium", "リチウム", "gallium",
        "ガリウム", "germanium", "ゲルマニウム", "graphite", "黒鉛", "antimony", "アンチモン", "コバルト",
        "cobalt", "ニッケル", "nickel", "磁石", "magnet", "南鳥島", "レアメタル", "rare metal", "鉱物資源",
        "備蓄", "stockpile", "tungsten", "タングステン"]),
    "supply_chain": ("サプライチェーン", "economic", [
        "サプライチェーン", "supply chain", "供給網", "安定調達", "調達", "sourcing", "供給途絶", "shortage",
        "品不足", "物流", "logistics", "shipping", "海運", "reshoring", "国内回帰", "friend-shoring", "依存",
        "dependence", "decoupl", "デカップリング", "デリスキング", "de-risk"]),
    "sanctions": ("経済制裁・輸出管理", "economic", [
        "制裁", "sanction", "禁輸", "embargo", "輸出規制", "輸出管理", "export control", "entity list",
        "エンティティ・リスト", "エンティティーリスト", "資産凍結", "asset freeze", "price cap", "上限価格",
        "secondary sanction", "二次制裁", "輸入禁止", "import ban", "対抗措置", "countermeasure", "報復",
        "retaliat", "不当廉売", "anti-dumping", "ダンピング"]),
    "tech_industrial": ("技術・産業政策／通商", "economic", [
        "経済安全保障", "経済安保", "economic security", "産業政策", "industrial policy", "補助金", "subsid",
        "先端技術", "critical technolog", "ai ", "人工知能", "artificial intelligence", "量子", "quantum",
        "宇宙", "space", "関税", "tariff", "通商", "trade deal", "trade war", "貿易", "trade talks", "経済産業省",
        "meti", "chips act", "技術流出", "technology transfer", "知的財産", "防衛産業", "defense industr",
        "造船", "shipbuilding", "サイバーセキュリティ", "経済対策"]),
    "foreign_investment": ("外国資本・投資審査", "economic", [
        "外資", "外為法", "対内直接投資", "investment screening", "cfius", "買収", "acquisition", "takeover",
        "出資規制", "重要土地", "土地取得", "対日投資", "inbound investment", "foreign investment",
        "外国人による", "株式取得", "日本製鉄", "us steel", "対米投資", "対米投融資"]),
    "defense_policy": ("日本の防衛政策", "domestic", [
        "防衛省", "自衛隊", "self-defense force", "sdf", "jsdf", "防衛費", "defense budget", "defense spending",
        "防衛装備", "defense equipment", "安保3文書", "安保三文書", "反撃能力", "counterstrike", "弾薬",
        "防衛大臣", "defense minister", "小泉防衛", "koizumi", "護衛艦", "destroyer", "戦闘機", "fighter jet",
        "f-35", "トマホーク", "tomahawk", "ミサイル防衛", "missile defense", "防衛力", "defense capabilit",
        "陸自", "海自", "空自", "統合幕僚", "防衛産業", "装備移転", "arms export", "gcap", "次期戦闘機",
        "スタンド・オフ", "stand-off", "military spending"]),
    "security_policy": ("日本政府の安全保障政策", "domestic", [
        "安全保障政策", "国家安全保障", "national security", "安保政策", "国家安全保障戦略", "nsc", "国家安全保障局",
        "存立危機事態", "非核三原則", "憲法改正", "憲法9条", "安保法制", "有事", "抑止", "deterrence",
        "国家防衛戦略", "national defense strategy", "国家安全保障会議", "安保", "security policy",
        "台湾有事答弁", "台湾有事発言"]),
    "intelligence": ("情報機関・インテリジェンス", "domestic", [
        "情報機関", "インテリジェンス", "intelligence agenc", "intelligence service", "国家情報局", "内閣情報調査室",
        "内調", "公安", "スパイ", "spy", "espionage", "諜報", "セキュリティ・クリアランス", "security clearance",
        "情報保全", "特定秘密", "防諜", "counterintelligence", "情報収集衛星", "cia", "mi6", "情報総局",
        "intelligence directorate", "hur", "fbi"]),
    "infrastructure": ("重要インフラ・サイバー", "domestic", [
        "重要インフラ", "critical infrastructure", "サイバー攻撃", "cyberattack", "cyber attack", "cyber-attack",
        "能動的サイバー防御", "active cyber defense", "ランサムウェア", "ransomware", "ハッカー", "hacker",
        "海底ケーブル", "undersea cable", "subsea cable", "送電網", "power grid", "不正アクセス", "unauthorized access",
        "サイバー", "cyber", "ddos", "情報漏えい", "data breach", "nisc", "国家サイバー統括室"]),
    "influence_ops": ("外国による影響工作", "domestic", [
        "影響工作", "influence operation", "偽情報", "disinformation", "misinformation", "誤情報", "認知戦",
        "cognitive warfare", "情報戦", "information warfare", "選挙介入", "election interference", "foreign interference",
        "プロパガンダ", "propaganda", "なりすまし", "bot ", "ボット", "sns 工作", "世論工作", "情報操作",
        "manipulat", "hybrid", "ハイブリッド"]),
}

# 正規化エンティティ: id -> (表示名, [表記ゆれ])
ENTITIES: dict[str, tuple[str, list[str]]] = {
    "JP": ("日本", ["日本", "japan", "japanese", "日米", "日中", "日韓", "東京", "tokyo", "自衛隊", "防衛省", "外務省", "高市", "takaichi", "首相官邸", "経済産業省"]),
    "CN": ("中国", ["中国", "china", "chinese", "beijing", "北京", "中共", "prc", "中華人民共和国", "日中", "米中"]),
    "US": ("米国", ["米国", "アメリカ", "united states", "u.s.", "us ", "washington", "米政府", "米軍", "日米", "米中",
                  "white house", "ホワイトハウス", "pentagon", "国防総省", "国務省", "米側", "米政権", "トランプ政権", "米国防"]),
    "TW": ("台湾", ["台湾", "taiwan", "taipei", "台北"]),
    "RU": ("ロシア", ["ロシア", "russia", "russian", "moscow", "モスクワ", "露軍", "露外務省", "日露", "露高官"]),
    "UA": ("ウクライナ", ["ウクライナ", "ukrain", "kyiv", "キーウ"]),
    "KP": ("北朝鮮", ["北朝鮮", "north korea", "dprk", "pyongyang", "平壌"]),
    "KR": ("韓国", ["韓国", "south korea", "seoul", "ソウル", "日韓"]),
    "PH": ("フィリピン", ["フィリピン", "philippine", "manila", "マニラ", "日比"]),
    "AU": ("豪州", ["豪州", "オーストラリア", "australia", "日豪"]),
    "IN": ("インド", ["インド", "india", "indian", "日印", "new delhi"]),
    "EU": ("EU", ["eu ", "european union", "欧州連合", "欧州委員会", "european commission", "日欧", "eeas"]),
    "NATO": ("NATO", ["nato", "北大西洋条約機構"]),
    "UN": ("国連", ["国連", "united nations", "安保理", "security council", "un "]),
    "ASEAN": ("ASEAN", ["asean", "東南アジア諸国連合"]),
    "G7": ("G7", ["g7", "主要7カ国"]),
    "SENKAKU": ("尖閣諸島", ["尖閣", "senkaku", "diaoyu", "釣魚"]),
    "SCS": ("南シナ海", ["南シナ海", "south china sea", "scarborough", "スカボロー", "spratly", "南沙"]),
    "TAKAICHI": ("高市首相", ["高市", "takaichi"]),
    "TRUMP": ("トランプ大統領", ["トランプ", "trump"]),
    "XI": ("習近平国家主席", ["習近平", "習主席", "xi jinping", "president xi", "xi "]),
    "PUTIN": ("プーチン大統領", ["プーチン", "putin"]),
    "ZELENSKY": ("ゼレンスキー大統領", ["ゼレンスキー", "zelensky"]),
    "KIM": ("金正恩総書記", ["金正恩", "kim jong un", "kim jong-un"]),
    "LAI": ("頼清徳総統", ["頼清徳", "lai ching-te", "president lai"]),
    "NVIDIA": ("NVIDIA", ["nvidia", "エヌビディア"]),
    "TSMC": ("TSMC", ["tsmc", "台湾積体電路"]),
    "RAPIDUS": ("ラピダス", ["rapidus", "ラピダス"]),
    "RAREEARTH": ("レアアース", ["レアアース", "rare earth", "希土類"]),
    "LNG": ("LNG", ["lng", "液化天然ガス"]),
    "MISSILE": ("ミサイル", ["ミサイル", "missile"]),
    "NUCLEAR": ("核", ["核兵器", "核実験", "核ミサイル", "核開発", "核戦力", "核保有", "非核", "核弾頭", "核施設", "核合意", "核の傘", "nuclear"]),
    "TARIFF": ("関税", ["関税", "tariff"]),
    "SANCTION": ("制裁", ["制裁", "sanction"]),
    "EXPORTCTRL": ("輸出規制", ["輸出規制", "輸出管理", "export control", "entity list"]),
    "CARRIER": ("空母", ["空母", "aircraft carrier", "福建", "fujian", "遼寧", "liaoning", "山東"]),
    "CYBER": ("サイバー", ["サイバー", "cyber", "ランサムウェア", "ransomware"]),
    "ELECTION_TW": ("台湾地方選挙", ["統一地方選", "local election", "台湾 選挙", "taiwan election", "bellwether vote",
                               "taiwanese head to polls"]),
    "CEASEFIRE": ("停戦・和平交渉", ["停戦", "ceasefire", "和平", "peace plan", "peace deal", "peace talks", "和平案"]),
}

# 重要度・緊急性評価の手がかり語
URGENT_TERMS = [
    "発射", "launch", "攻撃", "attack", "strike", "侵入", "intrusion", "領海", "領空", "incursion", "緊急",
    "urgent", "速報", "breaking", "警告", "warn", "抗議", "protest", "申し入れ", "lodged", "representations",
    "非難", "condemn", "演習", "drill", "exercise", "live-fire", "実弾", "包囲", "blockade", "封鎖", "撃墜",
    "shoot down", "衝突", "clash", "collision", "スクランブル", "scramble", "砲撃", "爆発", "explosion", "死亡", "killed",
    "禁輸", "embargo", "発動", "imposes", "即時", "immediately", "最後通告", "ultimatum", "動員", "mobiliz",
]
HIGH_IMPACT_TERMS = [
    "核兵器", "核実験", "核ミサイル", "nuclear weapon", "nuclear test", "nuclear warhead", "弾道ミサイル", "ballistic", "icbm", "有事", "存立危機", "武力", "armed", "侵攻", "invasion",
    "戦争", "war ", "輸出規制", "export control", "レアアース", "rare earth", "制裁", "sanction", "関税", "tariff",
    "防衛費", "defense spending", "安保理", "security council", "首脳会談", "summit", "停戦", "ceasefire",
    "国家安全保障戦略", "national security strategy", "国家防衛戦略", "national defense strategy",
    "安保3文書", "安保三文書", "3文書改定", "三文書改定", "防衛力整備計画",
]
CEREMONIAL_TERMS = [
    "表敬", "祝賀", "national day", "congratulat", "誕生日", "birthday", "exhibition", "展示会", "記念式典",
    "ceremony", "greetings", "condolence", "弔意", "お悔やみ", "献花", "スポーツ", "sports", "festival", "祭",
    "入場無料", "シンポジウム参加者", "ユースプログラム", "検定試験", "受検案内", "クマ被害", "thanksgiving",
    "proclamation on", "day of remembrance", "awareness month", "honoring",
]
HEDGE_TERMS_JA = ["関係者によると", "関係者", "とみられる", "見通し", "可能性", "観測", "情報も", "報道によると", "と報じ",
                  "米メディア", "英紙", "米紙", "浮上", "示唆", "との見方", "疑い", "模様", "との情報"]
HEDGE_TERMS_EN = ["reportedly", "report:", "sources say", "sources said", "according to", "may ", "could ", "might ",
                  "alleged", "claims", "claimed", "rumor", "unconfirmed", "expected to", "considering", "mulls",
                  "weighs", "plans to", "said to", "appears to", "bloomberg:", "media say"]
