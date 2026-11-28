"""今後の展開（シナリオ）。

【重要】ここで生成するのは「予測」であり確認済み事実ではない。
シナリオの枠組み（条件・展開・影響・兆候）は分析者が定義したテンプレートで、
収集データからは (1) テーマの活動量, (2) 根拠となる事象クラスタ, (3) 各兆候の観測件数 を算出して添える。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .analysis import find_terms, normalize

TOPICS: list[dict] = [
    {
        "id": "china_japan",
        "title": "日中関係の緊張（台湾有事答弁以降の対日圧力）",
        "match": {"entities_all": ["CN", "JP"], "categories_any": ["alliance_diplomacy", "indo_pacific", "taiwan",
                                                                    "security_policy", "defense_policy"]},
        "scenarios": [
            {"name": "A. 緊張の長期化（基本シナリオ）",
             "conditions": "双方が主要な立場を変えず、首脳・閣僚級の対話が限定的なまま推移する。",
             "development": "中国外交部・国防部の対日批判、尖閣周辺での海警活動、民間（有識者・経済）交流の選別的継続が並行する。",
             "japan_impact": "外交: 首脳会談の実現が遅れる。経済: 対中ビジネスで選別的な不利益措置や渡航・輸入面の圧力リスクが残る。防衛: 南西方面の警戒監視負担が高止まり。",
             "indicators": [("中国外交部の対日批判", ["japan", "日本"], ["中国外交部会見"]),
                            ("尖閣周辺の海警活動", ["尖閣", "senkaku", "diaoyu"], []),
                            ("民間対話の継続", ["有識者", "言論npo", "直接対話"], [])]},
            {"name": "B. 対日圧力の強化（悪化シナリオ）",
             "conditions": "日本側の台湾関連発言・防衛政策の具体化、または偶発的な海空での接触事案が契機となる。",
             "development": "中国が経済的措置（レアアース等の輸出管理運用、日本産品の輸入規制、渡航自粛呼びかけ）や軍事的示威を強める。",
             "japan_impact": "産業: 重要鉱物の調達に直結。貿易: 水産・農産品の輸出に影響。防衛: 艦艇・航空機の活動活発化で偶発的衝突リスクが上昇。",
             "indicators": [("対日経済措置への言及", ["対抗措置", "輸入停止", "渡航", "countermeasure", "export control"], []),
                            ("中国軍の日本周辺活動", ["空母", "aircraft carrier", "宮古", "スクランブル", "共同飛行"], []),
                            ("国防部の対日批判", ["japan disrupts", "militarism", "軍国主義", "再軍事化"], [])]},
            {"name": "C. 対話による部分的緩和（改善シナリオ）",
             "conditions": "多国間会合（APEC/G20等）を機会とした首脳・外相接触、経済界・有識者の対話の積み重ね。",
             "development": "ハイレベル対話の再開、経済分野での協力案件（決済・投資）の前進。",
             "japan_impact": "外交: 危機管理メカニズム（ホットライン等）の運用改善。経済: 日本企業の対中事業の予見可能性が改善。",
             "indicators": [("首脳・外相会談の調整", ["日中首脳", "日中外相", "首脳会談", "外相会談"], []),
                            ("経済協力の動き", ["digital payment", "決済", "出店", "投資"], []),
                            ("有識者・民間対話", ["有識者", "対話"], [])]},
        ],
    },
    {
        "id": "us_tariff",
        "title": "米国の新関税と日米・米中通商",
        "match": {"entities_any": ["TARIFF"], "categories_any": ["tech_industrial", "us_china", "sanctions", "alliance_diplomacy"]},
        "scenarios": [
            {"name": "A. 交渉による税率の部分調整（基本シナリオ）",
             "conditions": "日本政府が既存の日米合意（対米投資枠組み等）の順守を前面に交渉し、米側が個別品目で譲歩余地を残す。",
             "development": "公表された関税案に対し意見公募・協議期間を経て、品目・税率が部分修正される。",
             "japan_impact": "貿易: 自動車・機械等の対米輸出の採算悪化は限定的に抑えられるが不確実性は続く。外交: 日米関係の議題が通商に偏る。",
             "indicators": [("日本政府の申し入れ・協議", ["申し入れ", "遺憾", "協議", "合意の順守"], []),
                            ("米国側の追加説明・修正", ["301", "section 301", "comment period", "意見公募"], [])]},
            {"name": "B. 関税の全面発動と報復の連鎖（悪化シナリオ）",
             "conditions": "米国が案通り発動し、中国等が対抗措置を取る。",
             "development": "米中の報復関税・輸出管理の応酬が再燃し、第三国経由の迂回・供給網再編が加速。",
             "japan_impact": "産業: 日本企業の中国・ASEAN拠点からの対米輸出に打撃。金融: 円相場・株価の変動を通じ国内経済に波及。",
             "indicators": [("中国の対抗措置表明", ["必要な措置", "countermeasure", "retaliat", "報復"], []),
                            ("米中交渉の停滞", ["trade talks", "通商協議", "truce", "休戦"], [])]},
            {"name": "C. 米中合意の進展による緩和（改善シナリオ）",
             "conditions": "米中首脳・閣僚協議で関税・半導体・レアアースのパッケージ合意。",
             "development": "関税の一部見送り、輸出管理の運用緩和。",
             "japan_impact": "貿易: 不確実性低下。ただし米中が日本の頭越しに合意する場合、半導体・鉱物分野で日本の交渉余地が狭まる。",
             "indicators": [("米中協議の前向きな報道", ["agreement", "deal", "合意", "truce"], []),
                            ("関税の延期", ["delay", "延期", "pause", "見送り"], [])]},
        ],
    },
    {
        "id": "taiwan",
        "title": "台湾海峡情勢",
        "match": {"categories_any": ["taiwan"]},
        "scenarios": [
            {"name": "A. グレーゾーン圧力の継続（基本シナリオ）",
             "conditions": "中国が武力行使に至らない範囲で軍事演習・航空機/艦船の活動を継続。",
             "development": "台湾の選挙・政治日程に合わせた示威行動、上陸演習の常態化。",
             "japan_impact": "防衛: 与那国・石垣周辺の警戒監視強化。外交: 台湾関連発言をめぐる日中摩擦の継続。",
             "indicators": [("中国軍機・艦船の台湾周辺活動", ["軍用機", "艦船", "aircraft", "vessels", "上陸演習"], []),
                            ("台湾の選挙結果", ["統一地方選", "local election", "bellwether"], [])]},
            {"name": "B. 大規模演習・封鎖的行動（悪化シナリオ）",
             "conditions": "台湾の政治的イベントや米台関係の進展を口実に、包囲型演習・臨検的行動を実施。",
             "development": "海上交通の一時的阻害、周辺海空域での危険接近。",
             "japan_impact": "貿易: バシー海峡・台湾周辺航路の迂回によるエネルギー輸送コスト増。防衛: 重要影響事態等の法的判断が政治課題化。",
             "indicators": [("包囲・封鎖型演習", ["包囲", "封鎖", "blockade", "joint sword", "strait thunder"], []),
                            ("米国の対台湾武器売却", ["arms sale", "武器売却"], [])]},
            {"name": "C. 両岸対話の兆し（緩和シナリオ）",
             "conditions": "台湾の選挙結果で対中融和的勢力が伸長、または米中関係が安定。",
             "development": "交流の再開・軍事活動の頻度低下。",
             "japan_impact": "防衛負担の短期的軽減。ただし中国の長期的な軍備拡張は不変。",
             "indicators": [("両岸交流", ["両岸", "cross-strait", "交流"], []), ("国民党の伸長", ["国民党", "kuomintang", "kmt"], [])]},
        ],
    },
    {
        "id": "north_korea",
        "title": "北朝鮮の軍事・外交動向",
        "match": {"categories_any": ["north_korea"]},
        "scenarios": [
            {"name": "A. 露朝協力の継続と挑発の周期的発生（基本シナリオ）",
             "conditions": "露朝の軍事協力が形を変えて続き、北朝鮮は外交日程に合わせ発射を行う。",
             "development": "短距離・巡航ミサイル試射、ロシアからの技術・資金流入。",
             "japan_impact": "防衛: ミサイル防衛態勢の常時維持。外交: 日米韓の連携と安保理での対応。",
             "indicators": [("ミサイル発射", ["発射", "launch", "ミサイル", "missile"], []),
                            ("露朝の軍事協力", ["武器輸送", "軍事支援", "派兵", "military support"], [])]},
            {"name": "B. 核実験・ICBM級発射（悪化シナリオ）",
             "conditions": "米朝対話の不在、ロシアからの技術支援の進展。",
             "development": "7回目の核実験、ICBM級の発射や日本上空通過。",
             "japan_impact": "防衛: Jアラート発出・迎撃態勢。経済: 市場の急変。外交: 追加制裁の調整。",
             "indicators": [("核関連活動", ["核実験", "nuclear test", "寧辺", "豊渓里"], []), ("ICBM", ["icbm", "火星"], [])]},
            {"name": "C. 対話局面（改善シナリオ）",
             "conditions": "米朝首脳の接触、中国の仲介（訪中等）。",
             "development": "挑発の一時停止、首脳外交。",
             "japan_impact": "外交: 拉致問題の扱いが焦点。日本が頭越しにされるリスク。",
             "indicators": [("訪中・首脳外交", ["訪中", "visit china", "首脳会談", "summit"], []),
                            ("米朝接触", ["米朝", "us-north korea", "trump kim"], [])]},
        ],
    },
    {
        "id": "russia_ukraine",
        "title": "ロシア・ウクライナ情勢",
        "match": {"categories_any": ["russia_ukraine"]},
        "scenarios": [
            {"name": "A. 消耗戦と断続的な和平協議（基本シナリオ）",
             "conditions": "前線の膠着が続き、停戦条件で双方が合意できない。",
             "development": "電力網・黒海航路への攻撃継続、和平案をめぐる外交が断続的に行われる。",
             "japan_impact": "エネルギー: LNG・穀物価格の変動。外交: G7の対露制裁維持とウクライナ復興支援の継続。",
             "indicators": [("インフラ攻撃", ["power grid", "電力網", "black sea", "黒海", "drone"], []),
                            ("和平協議", ["停戦", "ceasefire", "peace", "和平"], [])]},
            {"name": "B. 停戦合意と制裁緩和論議（転換シナリオ）",
             "conditions": "米国主導の和平案で停戦が成立。",
             "development": "対露制裁の段階的緩和を巡りG7内で温度差。",
             "japan_impact": "外交: 北方領土・漁業を含む日露関係の再設計と、G7協調との両立。エネルギー: サハリン案件の扱い。",
             "indicators": [("停戦合意", ["停戦合意", "ceasefire agreement", "peace deal"], []),
                            ("制裁緩和の議論", ["制裁緩和", "sanctions relief", "lift sanctions"], [])]},
            {"name": "C. 戦線拡大・NATOとの緊張（悪化シナリオ）",
             "conditions": "欧州でのハイブリッド攻撃・領空侵犯の増加。",
             "development": "NATOの抑止態勢強化、露中・露朝の連携深化。",
             "japan_impact": "防衛: 極東の露軍（原潜配備等）の活動活発化。安保: 欧州とインド太平洋の連動が強まる。",
             "indicators": [("NATOとの緊張", ["nato", "airspace", "領空", "sabotage", "破壊工作"], []),
                            ("極東の露軍", ["原子力潜水艦", "極東", "pacific fleet", "太平洋艦隊"], [])]},
        ],
    },
    {
        "id": "chips_minerals",
        "title": "半導体輸出管理と重要鉱物の供給網",
        "match": {"categories_any": ["semiconductors", "critical_minerals"]},
        "scenarios": [
            {"name": "A. 輸出管理の抜け穴対策の強化（基本シナリオ）",
             "conditions": "先端GPUの対中流出（第三国経由）が問題化し、米国が執行を強化。",
             "development": "東南アジア向け出荷の審査強化、日本・オランダ等への同調要求。",
             "japan_impact": "産業: 日本の装置・素材メーカーの対中売上に影響。貿易: 外為法の運用見直し論議。",
             "indicators": [("GPU流出・迂回", ["nvidia", "エヌビディア", "迂回", "smuggl", "出荷停止"], []),
                            ("同調要求", ["日本 オランダ", "allies", "同盟国", "asml"], [])]},
            {"name": "B. 中国の鉱物輸出規制の強化（悪化シナリオ）",
             "conditions": "米中・日中の緊張激化に対し中国が重要鉱物を交渉カードとして使用。",
             "development": "レアアース・ガリウム等の輸出許可の遅延・停止。",
             "japan_impact": "産業: 磁石・EV・防衛装備の生産に影響。政府備蓄の放出・調達先多角化を加速。",
             "indicators": [("中国の輸出規制", ["レアアース", "rare earth", "輸出規制", "ガリウム"], []),
                            ("備蓄放出・代替調達", ["備蓄", "stockpile", "南鳥島", "鉱床"], [])]},
            {"name": "C. 供給網の多角化進展（改善シナリオ）",
             "conditions": "日米欧豪の重要鉱物協力・国内生産投資が具体化。",
             "development": "非中国サプライチェーン構築、国内先端半導体の量産準備。",
             "japan_impact": "産業: 中長期的な依存低下。財政: 補助金負担の増大。",
             "indicators": [("多国間鉱物協力", ["critical minerals", "重要鉱物", "協力"], []),
                            ("国内半導体投資", ["ラピダス", "rapidus", "tsmc", "熊本"], [])]},
        ],
    },
]


def _match(a: dict, m: dict) -> bool:
    """指定された条件（entities_all / entities_any / categories_any）をすべて満たすか。"""
    ents, cats = set(a.get("entities", [])), set(a.get("categories", []))
    if "entities_all" in m and not set(m["entities_all"]) <= ents:
        return False
    if "entities_any" in m and not ents & set(m["entities_any"]):
        return False
    if "categories_any" in m and not cats & set(m["categories_any"]):
        return False
    return True


def build_scenarios(articles: list[dict], clusters: dict[int, dict], days: int = 7, now=None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(days=days)).isoformat()
    recent = [a for a in articles if a.get("relevant") and (a.get("published_at") or a["fetched_at"]) >= since]
    out = []
    for t in TOPICS:
        hits = [a for a in recent if _match(a, t["match"])]
        if not hits:
            continue
        cids = {}
        for a in hits:
            if a.get("cluster_id"):
                cids.setdefault(a["cluster_id"], []).append(a)
        top_clusters = sorted(cids.items(), key=lambda kv: (-max(x["importance"] for x in kv[1]), -len(kv[1])))[:4]
        evidence = [{"cluster_id": cid, "label": clusters.get(cid, {}).get("label", arts[0]["title"]),
                     "n": len(arts), "importance": max(x["importance"] for x in arts),
                     "url": arts[0]["url"]} for cid, arts in top_clusters]
        scen_out = []
        for s in t["scenarios"]:
            inds = []
            for name, terms, title_prefixes in s["indicators"]:
                n = 0
                examples = []
                for a in hits if not title_prefixes else recent:
                    txt = normalize(a["title"] + " " + (a.get("summary") or "")[:300])
                    if title_prefixes and not any(p.lower() in txt for p in title_prefixes):
                        continue
                    if find_terms(txt, terms):
                        n += 1
                        if len(examples) < 2:
                            examples.append({"title": a["title"], "url": a["url"], "publisher": a.get("publisher")})
                inds.append({"name": name, "observed": n, "examples": examples})
            observed = sum(1 for i in inds if i["observed"] > 0)
            scen_out.append({**{k: v for k, v in s.items() if k != "indicators"}, "indicators": inds,
                             "signal": f"兆候 {observed}/{len(inds)} 項目で関連報道を観測"})
        out.append({"id": t["id"], "title": t["title"], "n_articles": len(hits),
                    "avg_importance": round(sum(a["importance"] for a in hits) / len(hits), 2),
                    "max_importance": max(a["importance"] for a in hits),
                    "evidence": evidence, "scenarios": scen_out})
    out.sort(key=lambda x: (-x["max_importance"], -x["n_articles"]))
    return out
