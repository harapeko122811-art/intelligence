"""関連情報の統合（同一事象のクラスタリング）と、情報源間の一致点・相違点の抽出。

- 同一言語: 見出しのトークン（漢字・カタカナ語・英単語）＋エンティティの TF-IDF コサイン類似度
- 言語間: 正規化エンティティ（例: NVIDIA, CN）と分類の一致による厳格な結合
- いずれも公開日時が近い（既定72時間以内）ことを条件とする
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from datetime import datetime

from .analysis import normalize

EN_STOP = set("""the a an and or of to in on for with by from at as is are was were be been has have had it its this that
these those after before over into amid about says said say new will would can could may might not no but than then
also more most up out off his her their our we they he she you your who what when where which how why us u.s amp
news update live latest report reports press release statement says regular conference spokesperson ministry
foreign minister nhk world japan reuters bloomberg via day days week year years powered abema jnn nnn yahoo dig
times online""".split())
JA_STOP = set("日本 政府 発表 会見 記者 報道 関係 問題 今回 方針 ニュース 速報 動画 写真 発言 対応 について 時事 ドットコム エキスパートトピ 日掲載 掲載 ヤフー".split())

GENERIC_ENTS = {"JP", "CN", "US", "MISSILE", "NUCLEAR", "TARIFF", "SANCTION", "UN", "CYBER"}
HIGHLY_SPECIFIC = {"NVIDIA", "TSMC", "RAPIDUS", "SENKAKU", "SCS", "ELECTION_TW", "CARRIER", "LAI", "KIM", "ZELENSKY",
                   "RAREEARTH", "LNG"}
# 言語間結合の決め手にしない（多数の無関係な記事に出現する）エンティティ
CROSS_LINGUAL_WEAK = GENERIC_ENTS | {"TAKAICHI", "TRUMP", "XI", "PUTIN", "EU", "NATO", "KR", "RU", "G7", "ASEAN"}


def tokens(title: str, lang: str) -> set[str]:
    t = normalize(title)
    t = re.sub(r"\s[-|｜]\s[^-|｜]{1,40}$", "", t)
    out: set[str] = set()
    for w in re.findall(r"[a-z][a-z0-9\-']{2,}", t):
        w = w.strip("-'")
        if w.endswith("'s"):
            w = w[:-2]
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        if w not in EN_STOP:
            out.add(w)
    for w in re.findall(r"[ァ-ヶー]{2,}", t):
        if w not in JA_STOP:
            out.add(w)
    for run in re.findall(r"[一-龥々]{2,}", t):
        if run not in JA_STOP:
            out.add(run)
        if len(run) >= 3:
            for i in range(len(run) - 1):
                bg = run[i:i + 2]
                if bg not in JA_STOP:
                    out.add(bg)
    for num in re.findall(r"\d+(?:\.\d+)?(?:機|隻|発|人|%|億|兆)", t):
        out.add(num)
    return out


def _vec(feats: set[str], idf: dict[str, float]) -> dict[str, float]:
    v = {f: idf.get(f, 1.0) for f in feats}
    n = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {k: x / n for k, x in v.items()}


def _cos(a: dict[str, float], b: dict[str, float]) -> float:
    """コサイン類似度（重心ベクトルは正規化されていないため、ここで両方を正規化する）。"""
    na = math.sqrt(sum(x * x for x in a.values())) or 1.0
    nb = math.sqrt(sum(x * x for x in b.values())) or 1.0
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(k, 0.0) for k, x in a.items()) / (na * nb)


def _ts(a: dict) -> float:
    try:
        return datetime.fromisoformat(a.get("published_at") or a["fetched_at"]).timestamp()
    except Exception:
        return 0.0


def cluster_articles(arts: list[dict], window_hours: float = 72, threshold: float = 0.45,
                     merge_threshold: float = 0.45) -> list[list[int]]:
    """arts: id, title, lang, entities, categories, published_at, publisher を持つ dict。戻り値は index のリスト群。"""
    feats = []
    for a in arts:
        f = tokens(a["title"], a.get("lang", "ja"))
        f |= {"E:" + e for e in a.get("entities", [])}
        feats.append(f)
    df = Counter(x for f in feats for x in f)
    n = len(arts) or 1
    idf = {k: math.log((n + 1) / (c + 0.5)) for k, c in df.items()}
    for k in idf:
        if k.startswith("E:") and k[2:] in GENERIC_ENTS:
            idf[k] *= 0.3
    vecs = [_vec(f, idf) for f in feats]
    order = sorted(range(len(arts)), key=lambda i: _ts(arts[i]))
    clusters: list[dict] = []  # {"members": [...], "centroid": {}, "t": float, "ents": Counter, "cats": Counter, "langs": set}
    for i in order:
        a = arts[i]
        t = _ts(a)
        best, best_sim = None, 0.0
        ents_i = set(a.get("entities", []))
        cats_i = set(a.get("categories", []))
        for c in clusters:
            if abs(t - c["t"]) > window_hours * 3600:
                continue
            # 重心との類似度と、個々の構成記事との最大類似度（やや割引）の大きい方
            sim = max(_cos(vecs[i], c["centroid"]),
                      0.95 * max(_cos(vecs[i], vecs[j]) for j in c["members"]))
            if a.get("lang") not in c["langs"]:
                # 言語間結合: 固有エンティティ一致＋分類一致が条件
                specific = (ents_i & set(c["ents"])) - CROSS_LINGUAL_WEAK
                cat_overlap = cats_i & set(c["cats"])
                ent_j = len(ents_i & set(c["ents"])) / max(1, len(ents_i | set(c["ents"])))
                strong = len(specific) >= 2 or bool(specific & HIGHLY_SPECIFIC)
                if strong and cat_overlap and ent_j >= 0.5 and abs(t - c["t"]) <= 48 * 3600:
                    sim = max(sim, 0.5)
                else:
                    sim = 0.0
            if sim > best_sim:
                best, best_sim = c, sim
        if best is not None and best_sim >= threshold:
            best["members"].append(i)
            m = len(best["members"])
            cen = defaultdict(float, {k: v * (m - 1) / m for k, v in best["centroid"].items()})
            for k, v in vecs[i].items():
                cen[k] += v / m
            best["centroid"] = dict(cen)
            best["t"] = max(best["t"], t)
            best["ents"].update(ents_i)
            best["cats"].update(cats_i)
            best["langs"].add(a.get("lang"))
        else:
            clusters.append({"members": [i], "centroid": dict(vecs[i]), "t": t, "ents": Counter(ents_i),
                             "cats": Counter(cats_i), "langs": {a.get("lang")}})
    # 第2段: 重心が近いクラスタ同士を統合（同一事象の続報・反応を束ねる）
    merged = True
    while merged:
        merged = False
        for x in range(len(clusters)):
            for y in range(x + 1, len(clusters)):
                cx, cy = clusters[x], clusters[y]
                if cx is None or cy is None or abs(cx["t"] - cy["t"]) > window_hours * 3600:
                    continue
                if not (cx["langs"] & cy["langs"]):
                    continue
                if _cos(cx["centroid"], cy["centroid"]) >= merge_threshold:
                    mx, my = len(cx["members"]), len(cy["members"])
                    cen = defaultdict(float)
                    for k, v in cx["centroid"].items():
                        cen[k] += v * mx / (mx + my)
                    for k, v in cy["centroid"].items():
                        cen[k] += v * my / (mx + my)
                    cx.update({"members": cx["members"] + cy["members"], "centroid": dict(cen),
                               "t": max(cx["t"], cy["t"]), "ents": cx["ents"] + cy["ents"],
                               "cats": cx["cats"] + cy["cats"], "langs": cx["langs"] | cy["langs"]})
                    clusters[y] = None
                    merged = True
        clusters = [c for c in clusters if c is not None]
    return [c["members"] for c in clusters]


NUM_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(機|隻|発|人|%|％|億円|兆円|億ドル|万人|件|カ国|か国|日間|キロ|km|aircraft|ships|vessels|missiles|people|percent)")


def _clean_title(t: str) -> str:
    t = normalize(t)
    t = re.sub(r"^\[写真\]|\(\d+ページ目\)", "", t)
    return re.sub(r"\s[-|｜]\s[^-|｜]{1,40}$", "", t)


def _display_terms(title: str) -> set[str]:
    t = _clean_title(title)
    out = set()
    for w in re.findall(r"[a-z][a-z0-9\-]{3,}", t):
        if w not in EN_STOP:
            out.add(w)
    out |= {w for w in re.findall(r"[ァ-ヶー]{2,}", t) if w not in JA_STOP}
    out |= {w for w in re.findall(r"[一-龥々]{2,8}", t) if w not in JA_STOP}
    out |= set(re.findall(r"\d+(?:\.\d+)?[%％]", t))
    return out


def _bigrams(t: str) -> set[str]:
    t = re.sub(r"\W+", "", _clean_title(t))
    return {t[i:i + 2] for i in range(len(t) - 1)}


def independent_origins(members: list[dict]) -> list[list[dict]]:
    """転載・配信記事（見出しがほぼ同一）を1つの「起源」にまとめる。"""
    groups: list[tuple[set, list[dict]]] = []
    for m in members:
        bg = _bigrams(m["title"])
        for g in groups:
            j = len(bg & g[0]) / max(1, len(bg | g[0]))
            if j >= 0.6:
                g[1].append(m)
                break
        else:
            groups.append((bg, [m]))
    return [g[1] for g in groups]


def consensus(members: list[dict]) -> dict:
    """クラスタ内の情報源間で一致する点・相違する点を抽出する。"""
    by_pub: dict[str, list[str]] = defaultdict(list)
    for a in members:
        by_pub[a.get("publisher") or a["source_name"]].append(_clean_title(a["title"]))
    pubs = list(by_pub)
    origins = independent_origins(members)
    res: dict = {"n_publishers": len(pubs), "n_independent": min(len(origins), len(pubs)), "publishers": pubs}
    if len(pubs) < 2:
        res.update({"agree": [], "differ": [], "numbers": {}, "note": "単一の発行元のみ（比較不可）",
                    "perspectives": sorted({a.get("perspective", "OTHER") for a in members})})
        return res
    joined = {p: " ".join(ts) for p, ts in by_pub.items()}
    cand = set().union(*(_display_terms(a["title"]) for a in members))
    support = {w: sum(1 for txt in joined.values() if w in txt) for w in cand}
    need = max(2, math.ceil(len(pubs) * 0.5))
    agree = sorted([w for w, c in support.items() if c >= need], key=lambda w: (-support[w], -len(w)))
    agree = [w for w in agree if not any(w != o and w in o and support[o] >= support[w] for o in agree)][:8]
    differ = []
    for p, txt in joined.items():
        uniq = [w for w in _display_terms(txt) if support.get(w, 0) == 1 and len(w) >= 3]
        if uniq:
            differ.append({"publisher": p, "only_here": sorted(uniq, key=len, reverse=True)[:4]})
    nums: dict[str, set[str]] = defaultdict(set)
    num_src: dict[str, list[str]] = defaultdict(list)
    for a in members:
        for v, u in NUM_RE.findall(normalize(a["title"] + " " + (a.get("summary") or "")[:400])):
            nums[u].add(v)
            num_src[u].append(f"{v}{u}（{a.get('publisher')}）")
    num_diff = {u: sorted(set(num_src[u]))[:6] for u, vs in nums.items() if len(vs) > 1}
    hedged = [a.get("publisher") for a in members if (a.get("credibility_detail") or {}).get("hedges")]
    res.update({
        "agree": agree,
        "differ": differ[:6],
        "numbers": num_diff,
        "perspectives": sorted({a.get("perspective", "OTHER") for a in members}),
        "hedged_publishers": sorted(set(hedged)),
        "official_sides": sorted({a.get("perspective") for a in members if a.get("tier") == "A"}),
    })
    return res
