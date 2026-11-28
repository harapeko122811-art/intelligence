"""記事単位の分析: 分類 / エンティティ抽出 / 重要度(5段階) / 内容の確からしさ / 日本への影響。

すべてルールベース（LLM 不使用）。判定根拠（検出語）を必ず保存し、画面・レポートで確認可能にする。
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from functools import lru_cache

from .taxonomy import (CATEGORIES, CEREMONIAL_TERMS, DOMAINS, ENTITIES, HEDGE_TERMS_EN,
                       HEDGE_TERMS_JA, HIGH_IMPACT_TERMS, URGENT_TERMS)

STEMS = {"ukrain", "subsid", "decoupl", "retaliat", "manipulat", "mobiliz", "critical technolog",
         "defense industr", "defense capabilit", "intelligence agenc", "de-risk", "philippine", "warn",
         "condemn", "sanction", "imposes"}


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").lower()


@lru_cache(maxsize=None)
def _pattern(kw: str) -> re.Pattern | None:
    k = kw.strip()
    if not k or not k.isascii():
        return None
    end = "" if kw.strip() in STEMS else r"(?:s|es)?\b"
    return re.compile(r"(?<![a-z0-9])" + re.escape(k) + end)


def find_terms(text: str, terms) -> list[str]:
    """text は normalize 済みを想定。英語は単語境界、日本語は部分一致。"""
    hits = []
    for kw in terms:
        p = _pattern(kw)
        if p is None:
            if kw in text:
                hits.append(kw)
        elif p.search(text):
            hits.append(kw.strip())
    return hits


def article_text(a: dict) -> str:
    return normalize(f"{a.get('title','')} 。 {a.get('summary','')}")


def classify(a: dict) -> tuple[list[str], list[str], dict[str, list[str]]]:
    text = article_text(a)
    cats, evidence = [], {}
    for cid, (_label, _dom, kws) in CATEGORIES.items():
        hits = find_terms(text, kws)
        if hits:
            cats.append(cid)
            evidence[cid] = hits[:6]
    # 「ロシア」単独言及のみ（ウクライナ・戦争文脈なし）の場合は露宇カテゴリを弱める
    if "russia_ukraine" in cats and set(evidence["russia_ukraine"]) <= {"russia", "ロシア", "russian", "lavrov", "ラブロフ"}:
        if not find_terms(text, ["ukrain", "ウクライナ", "war", "戦争", "停戦", "ceasefire", "制裁", "sanction"]):
            evidence["russia_ukraine_weak"] = evidence.pop("russia_ukraine")
            cats.remove("russia_ukraine")
            if "alliance_diplomacy" not in cats:
                cats.append("alliance_diplomacy")
            evidence.setdefault("alliance_diplomacy", []).append("russia(外交)")
    domains = sorted({CATEGORIES[c][1] for c in cats})
    return cats, domains, evidence


def extract_entities(a: dict) -> list[str]:
    text = article_text(a)
    return [eid for eid, (_n, forms) in ENTITIES.items() if find_terms(text, forms)]


# ------------------------------------------------------------ 重要度

def _hours_since(published_at: str | None, now: datetime) -> float | None:
    if not published_at:
        return None
    try:
        return (now - datetime.fromisoformat(published_at)).total_seconds() / 3600
    except ValueError:
        return None


JP_CORE_SECURITY = {"taiwan", "north_korea", "indo_pacific", "defense_policy", "security_policy",
                    "intelligence", "infrastructure", "influence_ops"}
ECON = {"semiconductors", "energy", "critical_minerals", "supply_chain", "sanctions",
        "tech_industrial", "foreign_investment"}


def score_importance(a: dict, cats: list[str], ents: list[str], now: datetime | None = None,
                     n_sources: int = 1) -> tuple[int, dict]:
    """4基準（各0-3点）の合計 0-12 点を5段階に変換する。"""
    now = now or datetime.now(timezone.utc)
    text = article_text(a)
    detail: dict[str, dict] = {}
    jp = "JP" in ents or "SENKAKU" in ents or "TAKAICHI" in ents
    high = find_terms(text, HIGH_IMPACT_TERMS)
    urgent = find_terms(text, URGENT_TERMS)
    cere = find_terms(text, CEREMONIAL_TERMS)

    # 1) 日本の安全保障への影響
    s1, why1 = 0, []
    core = [c for c in cats if c in JP_CORE_SECURITY]
    if core:
        s1 = 1
        why1.append("安保関連分野: " + ",".join(CATEGORIES[c][0] for c in core))
        if jp:
            s1 = 2
            why1.append("日本への直接言及あり")
        if jp and ({"SENKAKU", "MISSILE", "CARRIER"} & set(ents) or high):
            s1 = 3
            why1.append("日本周辺の軍事的要素/高影響語: " + ",".join((list({"SENKAKU", "MISSILE", "CARRIER"} & set(ents)) + high)[:3]))
    elif jp and any(c in cats for c in ("alliance_diplomacy", "us_china", "russia_ukraine")):
        s1 = 1
        why1.append("日本が関与する外交事案")
    detail["japan_security"] = {"score": s1, "why": why1}

    # 2) 経済的影響
    s2, why2 = 0, []
    ec = [c for c in cats if c in ECON]
    if ec:
        s2 = 1
        why2.append("経済安保分野: " + ",".join(CATEGORIES[c][0] for c in ec))
        if jp or len(ec) >= 2:
            s2 = 2
            if jp and find_terms(text, ["関税", "tariff", "輸出規制", "export control", "禁輸", "制裁", "sanction"]):
                s2 = 3
                why2.append("日本を直接対象とする経済措置")
            why2.append("日本関与または複数分野にまたがる")
        if find_terms(text, ["輸出規制", "export control", "禁輸", "embargo", "レアアース", "rare earth",
                             "関税", "tariff", "制裁", "sanction", "供給途絶"]) and (jp or "CN" in ents or "US" in ents):
            s2 = 3
            why2.append("規制・制裁・関税等の措置（主要国関与）")
    if s2 == 0 and find_terms(text, ["防衛費", "防衛予算", "defense budget", "defense spending", "財源", "増税", "国債"]):
        s2 = 1
        why2.append("財政・予算への影響")
    detail["economic"] = {"score": s2, "why": why2}

    # 3) 国際情勢への波及性
    s3, why3 = 0, []
    powers = [e for e in ents if e in {"US", "CN", "RU", "JP", "EU", "NATO", "UN", "KP", "TW", "KR", "IN"}]
    if len(powers) >= 2:
        s3 = 1
        why3.append("複数の主要アクター: " + ",".join(ENTITIES[e][0] for e in powers[:5]))
    if len(powers) >= 3 or ({"US", "CN"} <= set(powers)) or ({"UN", "G7", "NATO"} & set(ents)):
        s3 = 2
        why3.append("大国間/多国間の枠組み")
    if n_sources >= 2:
        s3 = min(3, s3 + (2 if n_sources >= 4 else 1))
        why3.append(f"{n_sources}つの独立した情報源が報道")
    detail["spillover"] = {"score": s3, "why": why3}

    # 4) 緊急性
    s4, why4 = 0, []
    if urgent:
        s4 = 2 if len(urgent) >= 2 or high else 1
        why4.append("緊急性を示す語: " + ",".join(urgent[:4]))
    h = _hours_since(a.get("published_at"), now)
    if h is not None and h <= 24 and s4 > 0:
        s4 = min(3, s4 + 1)
        why4.append("24時間以内の発生")
    detail["urgency"] = {"score": s4, "why": why4}

    total = s1 + s2 + s3 + s4
    penalty = 0
    if cere:
        penalty = 3
        detail["penalty"] = {"score": -penalty, "why": ["儀礼・行事的な内容: " + ",".join(cere[:3])]}
    years = [int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", a.get("title", ""))]
    if years and max(years) <= now.year - 2:
        penalty += 2
        detail.setdefault("penalty", {"score": 0, "why": []})
        detail["penalty"]["why"].append(f"見出しの年（{max(years)}年）が古く、過去の内容の可能性")
        detail["penalty"]["score"] = -penalty
    total = max(0, total - penalty)
    level = 1 if total <= 1 else 2 if total <= 3 else 3 if total <= 5 else 4 if total <= 7 else 5
    detail["total"] = total
    return level, detail


# ------------------------------------------------------------ 内容の確からしさ

CREDIBILITY_LABELS = {
    1: "1: 確認済み（複数の独立情報源＋一次情報）",
    2: "2: ほぼ確実（公式一次発表、または3以上の独立報道）",
    3: "3: おそらく事実（信頼できる単一〜複数報道）",
    4: "4: 要確認（伝聞・推測表現を含む）",
    5: "5: 疑わしい（発行元未確認かつ推測的）",
    6: "6: 判定不能",
}


def detect_hedges(a: dict) -> list[str]:
    title = normalize(a.get("title", ""))
    text = article_text(a)
    hits = find_terms(text, HEDGE_TERMS_JA) + find_terms(text, HEDGE_TERMS_EN)
    # 日本語見出しの疑問・推量の「〜か」終止（例: 「供与中断か」）
    if re.search(r"[一-龥ァ-ヶ]{2,}か(?:[\s　、]|$)", title):
        hits.append("見出し末尾の推量『〜か』")
    return sorted(set(hits))


def assess_credibility(a: dict, cluster_info: dict | None = None) -> tuple[int, dict]:
    tier = a.get("tier", "E")
    hedges = detect_hedges(a)
    ci = cluster_info or {}
    n_pub = ci.get("n_publishers", 1)
    has_primary = ci.get("has_primary", tier in ("A", "B"))
    reasons = [f"情報源の信頼性ランク {tier}"]
    if n_pub >= 2:
        reasons.append(f"同一事象を{n_pub}の独立した情報源が報道（転載を除く）")
    if hedges:
        reasons.append("推測・伝聞表現: " + ",".join(hedges[:4]))

    if tier in ("A", "B") and not hedges:
        score = 1 if n_pub >= 2 else 2
        reasons.append("公式一次発表（発表された事実は確実。主張内容の真偽は別途評価が必要）")
    elif n_pub >= 3 and has_primary and not hedges:
        score = 1
    elif n_pub >= 3 and not hedges:
        score = 2
    elif hedges:
        score = 5 if (tier == "E" and n_pub == 1) else 4
    elif tier in ("C", "D"):
        score = 3
    elif tier == "E":
        score = 3 if n_pub >= 2 else 4
        if n_pub == 1:
            reasons.append("発行元の信頼性が未確認の単一報道")
    else:
        score = 6
    return score, {"reasons": reasons, "hedges": hedges, "n_publishers": n_pub}


# ------------------------------------------------------------ 日本への影響

IMPACT_RULES: dict[str, dict[str, str]] = {
    "us_china": {
        "外交": "米中のどちらに軸足を置くかの判断圧力が高まり、日中・日米の首脳外交日程や対中メッセージの調整が必要になる。",
        "貿易": "米中間の関税・輸出規制の応酬は、中国向け部材・装置輸出や中国生産拠点を持つ日本企業の収益と調達計画に直結する。",
        "防衛": "米国の対中抑止の重点配分（インド太平洋の戦力配置）が在日米軍・日米共同運用に影響する。",
    },
    "taiwan": {
        "防衛": "台湾有事は南西諸島（与那国・石垣・宮古）防衛、在日米軍基地の使用、存立危機事態の認定問題に直結する。",
        "外交": "台湾関連の発言・交流は日中関係の摩擦要因であり、中国側の対日措置（抗議・経済的威圧）を誘発しうる。",
        "産業": "TSMC等台湾の先端半導体への依存（熊本工場を含む）から、海峡の緊張は半導体調達リスクとなる。",
        "貿易": "バシー海峡・台湾周辺はシーレーンの要衝で、封鎖・演習はエネルギー・物流の輸送に影響する。",
    },
    "russia_ukraine": {
        "外交": "対露制裁・対ウクライナ支援でのG7協調と、北方領土・漁業・日露関係の扱いの両立が課題となる。",
        "エネルギー": "サハリン2のLNG等ロシア由来エネルギーの扱いと、制裁の強化/緩和が調達コストに影響する。",
        "防衛": "露朝・中露の軍事協力の進展は、極東での露軍活動や北朝鮮への技術移転を通じ日本の脅威認識に影響する。",
    },
    "north_korea": {
        "防衛": "弾道ミサイル発射・核開発はミサイル防衛（イージス艦・PAC-3）態勢とJアラート運用に直結し、EEZ内落下時は漁業・航行安全に影響。",
        "外交": "日米韓連携、国連安保理での対応、拉致問題の扱いに影響する。",
        "国内治安": "サイバー攻撃（暗号資産窃取等）や工作員活動に関する警戒が必要。",
    },
    "indo_pacific": {
        "防衛": "中国軍・海警の活動拡大は、尖閣周辺の警戒監視や南西方面の部隊配置、同志国（比・豪）との共同訓練の必要性を高める。",
        "外交": "比・豪・印・ASEANとの安全保障協力（OSA、円滑化協定等）の拡大の契機・課題となる。",
        "貿易": "南シナ海・東シナ海は日本の海上輸送路であり、緊張は物流コスト・保険料に波及しうる。",
    },
    "alliance_diplomacy": {
        "外交": "首脳・外相レベルの対話の成否が、日本の対中・対米関係の安定性と国際的な立場に影響する。",
        "防衛": "同盟・同志国との合意事項は、共同訓練、防衛装備協力、在日米軍の運用に反映されうる。",
    },
    "semiconductors": {
        "産業": "日本の製造装置・素材メーカー（露光・洗浄・フォトレジスト等）は米国の対中規制の影響を直接受け、ラピダス・TSMC熊本など国内投資計画にも波及する。",
        "貿易": "輸出管理の強化は日本にも同調要求として及び、外為法上のリスト規制見直しが論点となる。",
        "防衛": "先端半導体の確保は防衛装備・AI開発の基盤であり、供給不安は防衛産業の調達に影響する。",
    },
    "energy": {
        "エネルギー": "日本は一次エネルギーの大半を輸入に依存し、LNG・原油の価格や供給途絶は電力・ガス料金と産業コストに直結する。",
        "貿易": "中東・ロシア・豪州からの調達構成と長期契約の見直しが必要になりうる。",
        "外交": "資源国との関係強化（首脳・閣僚外交）と、制裁との整合が課題となる。",
    },
    "critical_minerals": {
        "産業": "レアアース・ガリウム等は電動車用モーター、半導体、防衛装備に不可欠で、中国の輸出規制は国内製造に直結する。",
        "貿易": "調達先多角化（豪州・東南アジア・アフリカ）と国家備蓄の放出・積み増しの判断を迫る。",
        "防衛": "ミサイル・レーダー・戦闘機部材の重要鉱物依存は防衛生産基盤の脆弱性となる。",
    },
    "supply_chain": {
        "産業": "特定国依存の部材について、企業に調達計画・在庫積み増しを求める政策対応が論点となる。",
        "貿易": "フレンドショアリングの進展は日本企業の生産拠点再編を促す。",
    },
    "sanctions": {
        "貿易": "制裁・輸出管理の強化は日本企業の取引停止リスクや二次制裁リスクを高め、コンプライアンス対応を要する。",
        "外交": "G7としての協調制裁への参加判断と、相手国からの対抗措置への備えが必要。",
        "産業": "対象品目・企業に日本の取引先が含まれる場合、供給網の組み替えが必要になる。",
    },
    "tech_industrial": {
        "産業": "経済安全保障推進法に基づく特定重要物資・基幹インフラ・先端技術支援の運用に影響しうる。",
        "貿易": "関税・通商合意の変更は自動車・機械など主要輸出産業の収益に直結する。",
    },
    "foreign_investment": {
        "産業": "外為法に基づく対内直接投資審査や重要土地等調査法の運用強化が論点となり、重要技術の流出防止に関わる。",
        "外交": "投資審査の強化は相手国との摩擦要因ともなりうる。",
    },
    "defense_policy": {
        "防衛": "防衛力整備計画の進捗（反撃能力、弾薬・継戦能力、南西シフト）と防衛費の水準に関わる。",
        "産業": "防衛装備移転・防衛産業基盤強化策は国内企業の参入・撤退判断に影響する。",
        "外交": "防衛政策の変更は周辺国（特に中国）の反発や同盟国からの評価を通じ外交にも波及する。",
    },
    "security_policy": {
        "防衛": "安全保障政策の基本方針（安保3文書の改定論議、有事対応）の変更は防衛態勢全体に影響する。",
        "外交": "首相・閣僚の安全保障関連発言は、周辺国の対日姿勢を変化させうる。",
    },
    "intelligence": {
        "国内治安": "情報機関の機能強化（国家情報局構想、セキュリティ・クリアランス）や防諜体制の整備に関わる。",
        "外交": "同盟国・同志国との情報共有の深化（ファイブ・アイズ等との連携）の前提条件となる。",
    },
    "infrastructure": {
        "国内治安": "電力・通信・金融・医療等の重要インフラへのサイバー攻撃は社会機能に直結し、能動的サイバー防御の運用に関わる。",
        "産業": "企業のサイバー対策投資・報告義務の強化が求められる。",
    },
    "influence_ops": {
        "国内治安": "選挙・世論への外国の影響工作や偽情報は民主的プロセスへのリスクであり、プラットフォーム対策・政府の発信強化が課題。",
        "外交": "特定国による情報戦は二国間関係の緊張を反映・増幅する。",
    },
}

TRIGGER_RULES: list[tuple[set, list[str], str, str]] = [
    # (必須エンティティ, いずれかの語, 観点, 具体的影響)
    ({"SENKAKU"}, [], "防衛", "尖閣諸島周辺での中国海警・軍の活動は海上保安庁・自衛隊の警戒負担を直接増大させる。"),
    ({"KP", "MISSILE"}, [], "防衛", "北朝鮮ミサイルは日本の上空通過・EEZ落下の可能性があり、迎撃態勢・住民避難（Jアラート）の運用に直結。"),
    ({"RAREEARTH"}, ["輸出規制", "export control", "規制", "禁輸"], "産業",
     "中国のレアアース輸出規制は、ネオジム磁石（重希土類Dy/Tb）を使う自動車・家電・防衛装備の生産に直接影響。政府備蓄の放出判断にも関わる。"),
    ({"NVIDIA", "CN"}, [], "貿易", "先端GPUの対中流出問題は米国の輸出管理強化を招き、日本企業にも同等措置・再輸出規制の順守が求められうる。"),
    ({"CARRIER"}, [], "防衛", "中国空母の活動は太平洋側（宮古海峡等）での航空機運用を伴い、空自のスクランブル・海自の監視負担を増す。"),
    ({"TW", "ELECTION_TW"}, [], "外交", "台湾の選挙結果は両岸関係の方向性と中国の対台湾圧力の強弱を左右し、日本の台湾政策にも影響。"),
    ({"CN", "JP"}, ["抗議", "申し入れ", "protest", "representations", "disrupts", "対抗措置", "渡航", "水産物"],
     "外交", "日中間の抗議・申し入れの応酬は、首脳会談・閣僚往来の停滞や中国側の経済的措置（渡航自粛呼びかけ・輸入規制等）につながりうる。"),
    ({"TARIFF", "JP"}, ["関税", "tariff"], "貿易",
     "日本を対象とする関税引き上げは自動車・部品等の対米輸出採算を直撃し、日米合意の再交渉・対抗策の検討を迫る。"),
    ({"CEASEFIRE", "UA"}, [], "外交", "停戦・和平交渉の進展は対露制裁の維持/緩和の議論を生み、G7の結束と日本の対露政策・復興支援に影響。"),
]


# 分野ごとに「記事中の語」に応じて具体的な影響を選ぶ（一般論の羅列を避けるため）
CONDITIONAL_IMPACT: dict[str, list[tuple[list[str], str, str]]] = {
    "north_korea": [
        (["ミサイル", "missile", "発射", "launch", "icbm"], "防衛",
         "ミサイル発射はイージス艦・PAC-3による迎撃態勢とJアラート運用に直結し、EEZ内落下時は漁業・航行安全に影響。"),
        (["ロシア", "russia", "武器", "派兵", "軍事支援"], "防衛",
         "露朝の軍事協力（武器輸送・派兵）の動向は、北朝鮮の兵器技術向上と極東の安全保障環境の悪化を通じて日本の脅威認識に影響。"),
        (["制裁", "sanction", "外交", "大使館", "事務所", "代表部"], "外交",
         "北朝鮮の対外関係・制裁回避の動きは、安保理制裁の実効性と日米韓の対北協調、拉致問題の交渉環境に影響。"),
        (["サイバー", "cyber", "暗号資産", "crypto", "ハッカー", "it労働者"], "国内治安",
         "北朝鮮系サイバー攻撃・IT労働者による外貨獲得は日本企業・暗号資産事業者への直接の脅威。"),
        (["訪中", "china", "中国", "首脳"], "外交",
         "中朝・露朝の首脳外交の活発化は、北朝鮮問題での日本の発言力が相対的に低下するリスクを伴う。"),
    ],
    "russia_ukraine": [
        (["停戦", "ceasefire", "和平", "peace"], "外交",
         "停戦・和平協議の進展は対露制裁の維持/緩和をめぐるG7の議論を生み、日本の対露政策と復興支援の規模に影響。"),
        (["電力", "power grid", "energy", "エネルギー", "黒海", "black sea", "穀物", "grain"], "エネルギー",
         "ウクライナの電力網・黒海航路への攻撃は穀物・エネルギー価格を通じ日本の輸入コストに波及しうる。"),
        (["北朝鮮", "north korea", "中国", "china"], "防衛",
         "露朝・中露の軍事協力の深化は、日本周辺での共同行動や技術移転を通じ日本の安全保障環境を悪化させうる。"),
        (["原子力潜水艦", "極東", "太平洋艦隊", "pacific fleet", "submarine"], "防衛",
         "極東の露軍戦力強化は日本海・オホーツク海での警戒監視負担を増やす。"),
        (["nato", "欧州", "europe", "airspace", "領空", "drone", "ドローン"], "外交",
         "欧州の安全保障環境の悪化はNATOとインド太平洋パートナー（IP4）の連携強化の議論に影響。"),
    ],
    "tech_industrial": [
        (["関税", "tariff"], "貿易",
         "米国等の関税措置は対米輸出（自動車・部品・機械）の採算と日米合意（対米投資枠組み）の履行に影響。"),
        (["ai", "人工知能", "artificial intelligence"], "産業",
         "AI分野の安全保障上の利用・規制の動向は、国内AI企業の防衛・情報分野参入や輸出管理対象の拡大に関わる。"),
        (["造船", "shipbuilding"], "産業", "日米造船協力・艦艇建造基盤の強化は国内造船業の再編と防衛生産基盤に影響。"),
        (["宇宙", "space", "衛星", "satellite"], "防衛", "宇宙・衛星分野の動向は情報収集・通信・ミサイル警戒の能力に関わる。"),
    ],
    "energy": [
        (["lng", "液化天然ガス", "ガス", "gas"], "エネルギー", "LNG調達条件の変化は電力会社の燃料費と電気・ガス料金に反映される。"),
        (["原油", "oil", "crude", "opec", "ホルムズ", "hormuz"], "エネルギー",
         "原油価格・中東情勢は日本の原油輸入（中東依存度9割超）と国内物価に直結する。"),
        (["原発", "原子力", "nuclear power", "再稼働"], "エネルギー", "原子力発電の稼働状況は電力の安定供給と脱炭素目標、燃料輸入額に影響する。"),
        (["料金", "電気代", "支援", "補助"], "産業", "電気・ガス料金の支援措置は家計・中小企業のコスト負担と財政支出に関わる。"),
    ],
    "indo_pacific": [
        (["尖閣", "senkaku", "diaoyu", "海警", "coast guard"], "防衛",
         "尖閣周辺での中国海警の活動と日本側の対応は、海上保安庁の警戒負担と日中間の外交摩擦に直結する。"),
        (["フィリピン", "philippine", "南シナ海", "south china sea"], "外交",
         "南シナ海での中比対立は日比の円滑化協定・OSA（政府安全保障能力強化支援）など日本の関与拡大の論点となる。"),
        (["空母", "aircraft carrier", "演習", "drill", "exercise"], "防衛",
         "中国軍の空母・演習活動は太平洋側での航空機運用を伴い、空自のスクランブル・海自の監視負担を増やす。"),
        (["india", "インド", "hypersonic", "極超音速"], "防衛", "日印の防衛技術協力は装備移転・共同開発の新たな枠組みとなりうる。"),
        (["asean", "決済", "payment"], "外交", "ASEAN+日中韓の経済協力の枠組みは地域経済秩序における日本の影響力に関わる。"),
    ],
    "semiconductors": [
        (["輸出規制", "export control", "出荷停止", "迂回", "smuggl"], "貿易",
         "米国の対中半導体規制の執行強化は日本の装置・素材メーカーへの同調要求と外為法運用の見直し圧力につながる。"),
        (["ラピダス", "rapidus", "tsmc", "熊本", "補助金"], "産業",
         "国内先端半導体拠点（ラピダス・TSMC熊本）への支援は経済安保政策の中核で、財政負担と供給網の自律性に関わる。"),
        (["データセンター", "data center", "ai"], "産業", "AI向け半導体・データセンター需要は電力需給と国内投資計画に影響。"),
    ],
}


def japan_impact(a: dict, cats: list[str], ents: list[str]) -> dict:
    text = article_text(a)
    points: list[dict] = []

    def add(dim, txt, basis):
        if not any(p["text"] == txt for p in points):
            points.append({"dimension": dim, "text": txt, "basis": basis})

    # 1) 固有エンティティと語の組み合わせによる具体的影響
    for req, words, dim, txt in TRIGGER_RULES:
        if req <= set(ents) and (not words or find_terms(text, words)):
            add(dim, txt, "特定条件: " + "+".join(sorted(req)))
    # 2) 分野ごとの記事内容に応じた影響
    for c in cats:
        for terms, dim, txt in CONDITIONAL_IMPACT.get(c, []):
            hit = find_terms(text, terms)
            if hit:
                add(dim, txt, f"{category_label(c)}: {','.join(hit[:2])}")
    # 3) 該当がない分野は一般的影響を1件だけ補う
    for c in cats:
        if not any(category_label(c) in p["basis"] for p in points):
            rules = IMPACT_RULES.get(c, {})
            if rules:
                dim, txt = next(iter(rules.items()))
                add(dim, txt, f"{category_label(c)}（分野一般）")
    direct = "JP" in ents or "SENKAKU" in ents or "TAKAICHI" in ents
    return {
        "direct_mention": direct,
        "level": "直接" if direct else ("間接" if points else "限定的"),
        "points": points[:4],
        "basis": "ルールベース推論（分類・検出語に基づく）。確認済み事実ではない。",
    }


def category_label(cid: str) -> str:
    return CATEGORIES.get(cid, (cid,))[0]


def domain_label(did: str) -> str:
    return DOMAINS.get(did, did)
