"""情報収集: RSS / 公開検索RSS / 公式サイトの報道発表一覧（HTML）。

方針
- 公開されている RSS・一覧ページのみを取得する。認証・有料・アクセス制限の回避は行わない。
- User-Agent は本ツールであることを明示する（偽装しない）。
- 直接取得できない組織は、公開検索索引（Google ニュース RSS）の site: 検索で見出しを取得し、
  via='gnews' として区別して保存する。
- 取得日時と公開日時を区別して保存する。鮮度の古い項目は除外し件数を記録する。
"""
from __future__ import annotations

import html
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup

from . import db
from .sources import (PUBLISHER_NAME_TIERS, PUBLISHER_TIERS, SOURCE_BY_ID, SOURCES,
                      Source)

USER_AGENT = "Mozilla/5.0 (compatible; JIO-RSSReader/1.0; personal research use)"
TIMEOUT = 25
JST = timezone(timedelta(hours=9))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds") if dt else None


def clean_text(s: str | None, limit: int = 600) -> str:
    if not s:
        return ""
    s = BeautifulSoup(s, "lxml").get_text(" ", strip=True) if "<" in s else s
    s = html.unescape(re.sub(r"\s+", " ", s)).strip()
    return s[:limit]


def title_key(title: str) -> str:
    t = unicodedata.normalize("NFKC", title).lower()
    t = re.sub(r"\s[-|｜]\s[^-|｜]{1,40}$", "", t)  # 末尾の媒体名
    t = re.sub(r"[\s\W_]+", "", t)
    return t[:80]


def parse_date(entry) -> datetime | None:
    for k in ("published_parsed", "updated_parsed"):
        v = entry.get(k)
        if v:
            return datetime(*v[:6], tzinfo=timezone.utc)
    for k in ("published", "updated", "dc_date"):
        v = entry.get(k)
        if v:
            try:
                d = parsedate_to_datetime(v)
                return d if d.tzinfo else d.replace(tzinfo=JST)
            except Exception:
                try:
                    d = datetime.fromisoformat(v)
                    return d if d.tzinfo else d.replace(tzinfo=JST)
                except Exception:
                    pass
    return None


def domain_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def tier_for_domain(domain: str, fallback: tuple[str, str]) -> tuple[str, str]:
    best = None
    for suf, val in PUBLISHER_TIERS.items():
        if domain == suf or domain.endswith("." + suf):
            if best is None or len(suf) > len(best[0]):
                best = (suf, val)
    return best[1] if best else fallback


def tier_for_publisher(domain: str, name: str, title: str, default: tuple[str, str]) -> tuple[str, str]:
    t = tier_for_domain(domain, ("", ""))
    if domain.endswith("yahoo.co.jp") or not t[0]:
        # 転載の場合、媒体名で判定
        for k, v in PUBLISHER_NAME_TIERS.items():
            if k in name or re.search(r"[（(]" + re.escape(k), title):
                return v
    return t if t[0] else default


# ---------------------------------------------------------------- fetch

class FetchResult:
    def __init__(self, source: Source):
        self.source = source
        self.items: list[dict] = []
        self.ok = False
        self.status: int | None = None
        self.error = ""
        self.stale = 0


def http_get(url: str) -> requests.Response:
    last = None
    for attempt in range(2):
        try:
            r = requests.get(url, timeout=TIMEOUT, headers={
                "User-Agent": USER_AGENT, "Accept-Language": "ja,en;q=0.8"})
            if r.status_code == 429 and attempt == 0:  # 混雑時は間隔を空けて1回だけ再試行
                time.sleep(10)
                continue
            return r
        except requests.RequestException as e:  # ネットワークエラーは1回だけ再試行
            last = e
            time.sleep(2)
    raise last  # type: ignore[misc]


def _feed_items(src: Source, content: bytes) -> list[dict]:
    f = feedparser.parse(content)
    out = []
    for e in f.entries[: src.max_items]:
        title = clean_text(e.get("title"), 300)
        link = e.get("link") or ""
        if not title or not link:
            continue
        item = {
            "url": link, "title": title, "summary": clean_text(e.get("summary") or e.get("description")),
            "published": parse_date(e), "lang": src.lang,
            "publisher": src.org, "publisher_domain": domain_of(link),
            "tier": src.tier, "perspective": src.perspective, "via": "direct",
        }
        if src.kind == "gnews":
            pub_name = (e.get("source") or {}).get("title", "") if isinstance(e.get("source"), dict) else ""
            pub_href = (e.get("source") or {}).get("href", "") if isinstance(e.get("source"), dict) else ""
            pdom = domain_of(pub_href)
            # Google ニュースの見出し末尾の " - 媒体名" を外す
            if pub_name and title.endswith(" - " + pub_name):
                item["title"] = title[: -len(" - " + pub_name)].strip()
            tier, persp = tier_for_publisher(pdom, pub_name, item["title"],
                                             (src.tier, src.perspective) if src.fallback_for else ("E", "OTHER"))
            item.update({"publisher": pub_name or pdom, "publisher_domain": pdom,
                         "tier": tier, "perspective": persp, "via": "gnews",
                         "summary": ""})  # gnews の summary は見出しの繰り返しのため使わない
        out.append(item)
    return out


def _html_items(src: Source, content: bytes, base: str) -> list[dict]:
    soup = BeautifulSoup(content, "lxml")
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        text = a.get_text(" ", strip=True)
        href = urljoin(base, a["href"])
        if len(text) < 12 or href in seen:
            continue
        dt = None
        if src.parser == "mod":
            m = re.search(r"/j/press/news/(\d{4})/(\d{2})/(\d{2})[a-z]?\.html", href)
            if m:
                dt = datetime(int(m[1]), int(m[2]), int(m[3]), 12, tzinfo=JST)
        elif src.parser == "meti":
            m = re.search(r"/press/\d{4}/\d{2}/(\d{4})(\d{2})(\d{2})\d+\.html", href)
            if m:
                dt = datetime(int(m[1]), int(m[2]), int(m[3]), 12, tzinfo=JST)
        elif src.parser == "fmprc":
            m = re.search(r"/t(\d{4})(\d{2})(\d{2})_\d+\.html", href)
            if m:
                dt = datetime(int(m[1]), int(m[2]), int(m[3]), 12, tzinfo=timezone(timedelta(hours=8)))
        if not dt:
            continue
        seen.add(href)
        out.append({"url": href, "title": clean_text(text, 300), "summary": "", "published": dt,
                    "lang": src.lang, "publisher": src.org, "publisher_domain": domain_of(href),
                    "tier": src.tier, "perspective": src.perspective, "via": "html"})
        if len(out) >= src.max_items:
            break
    return out


def fetch_source(src: Source, max_age_days: int = 14) -> FetchResult:
    res = FetchResult(src)
    try:
        r = http_get(src.url)
        res.status = r.status_code
        if r.status_code != 200:
            res.error = f"HTTP {r.status_code}"
            return res
        items = _html_items(src, r.content, src.url) if src.kind == "html" else _feed_items(src, r.content)
        cutoff = now_utc() - timedelta(days=max_age_days)
        fresh = []
        for it in items:
            if it["published"] and it["published"] < cutoff:
                res.stale += 1
                continue
            fresh.append(it)
        res.items = fresh
        res.ok = True
        if not items:
            res.error = "0 items parsed"
    except Exception as e:  # noqa: BLE001 収集は個別の失敗で止めない
        res.error = f"{type(e).__name__}: {str(e)[:200]}"
    return res


def store(conn, run_id: int, res: FetchResult) -> int:
    new = 0
    fetched = iso(now_utc())
    for it in res.items:
        tk = title_key(it["title"])
        # 同一見出しが別の検索クエリ経由で重複するのを防ぐ（同一発行元のみ）
        dup = conn.execute("SELECT 1 FROM articles WHERE title_key=? AND publisher=? LIMIT 1",
                           (tk, it["publisher"])).fetchone()
        if dup:
            continue
        cur = conn.execute(
            """INSERT OR IGNORE INTO articles (url,title,summary,lang,source_id,source_name,publisher,
               publisher_domain,via,tier,perspective,published_at,fetched_at,first_run_id,title_key)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (it["url"], it["title"], it["summary"], it["lang"], res.source.id, res.source.name,
             it["publisher"], it["publisher_domain"], it["via"], it["tier"], it["perspective"],
             iso(it["published"]), fetched, run_id, tk))
        new += cur.rowcount
    return new


def run_collection(db_path=None, source_ids: list[str] | None = None, max_age_days: int = 14,
                   workers: int = 6, log=print) -> dict:
    srcs = [SOURCE_BY_ID[i] for i in source_ids] if source_ids else SOURCES
    with db.session(db_path) as conn:
        run_id = conn.execute("INSERT INTO fetch_runs (started_at) VALUES (?)", (iso(now_utc()),)).lastrowid
        conn.commit()
        with ThreadPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(lambda s: fetch_source(s, max_age_days), srcs))
        total_new = total_seen = 0
        summary = []
        for res in results:
            new = store(conn, run_id, res) if res.ok else 0
            total_new += new
            total_seen += len(res.items)
            conn.execute(
                "INSERT INTO fetch_log (run_id,source_id,ok,http_status,items,new_items,stale_skipped,error,at)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (run_id, res.source.id, int(res.ok and bool(res.items)), res.status, len(res.items), new,
                 res.stale, res.error, iso(now_utc())))
            mark = "OK " if res.ok and res.items else "NG "
            log(f"  {mark}{res.source.id:22s} items={len(res.items):3d} new={new:3d} "
                f"stale={res.stale:3d} {res.error}")
            summary.append({"source": res.source.id, "ok": res.ok, "items": len(res.items), "new": new,
                            "stale": res.stale, "error": res.error})
        conn.execute("UPDATE fetch_runs SET finished_at=?, total_new=?, total_seen=?, status='done' WHERE id=?",
                     (iso(now_utc()), total_new, total_seen, run_id))
    return {"run_id": run_id, "total_new": total_new, "total_seen": total_seen, "sources": summary}


# ---------------------------------------------------------------- 中国外交部 定例会見の質疑応答抽出

SPOKES_RE = re.compile(r"^(Guo Jiakun|Lin Jian|Mao Ning|Wang Wenbin|Wang Yi|Spokesperson)\s*:", re.I)
ASKER_RE = re.compile(r"^([A-Z][A-Za-z0-9 .'’&\-/()]{1,60}):\s")


def parse_presser(content: bytes) -> list[dict]:
    soup = BeautifulSoup(content, "lxml")
    paras = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
    paras = [p for p in paras if p]
    blocks, cur = [], None
    for p in paras:
        if SPOKES_RE.match(p):
            if cur is not None:
                cur["a"].append(SPOKES_RE.sub("", p).strip())
            continue
        m = ASKER_RE.match(p)
        if m and "?" in p[:600] + "?" and not SPOKES_RE.match(p) and len(m.group(1)) < 40:
            cur = {"asker": m.group(1).strip(), "q": p[m.end():].strip(), "a": []}
            blocks.append(cur)
        elif cur is not None:
            cur["a"].append(p)
    return [b for b in blocks if b["a"]]


def enrich_fmprc(db_path=None, limit: int = 12, log=print) -> int:
    """未処理の定例会見ページを取得し、質疑応答を派生記事として保存する。"""
    from .sources import FMPRC_QA
    added = 0
    with db.session(db_path) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS enriched (url TEXT PRIMARY KEY, at TEXT, n INTEGER)")
        rows = conn.execute(
            "SELECT url, published_at, first_run_id FROM articles WHERE source_id='fmprc_presser' "
            "AND url NOT IN (SELECT url FROM enriched) ORDER BY published_at DESC LIMIT ?", (limit,)).fetchall()
        for r in rows:
            try:
                resp = http_get(r["url"])
                if resp.status_code != 200:
                    log(f"  presser HTTP {resp.status_code} {r['url']}")
                    continue
                blocks = parse_presser(resp.content)
            except Exception as e:  # noqa: BLE001
                log(f"  presser error {e}")
                continue
            d = (r["published_at"] or "")[:10]
            n = 0
            for i, b in enumerate(blocks, 1):
                q = b["q"]
                qm = q.find("?")
                if 30 <= qm <= 220:
                    q = q[: qm + 1]
                elif len(q) > 180:
                    q = q[:180].rsplit(" ", 1)[0] + " …"
                title = f"[中国外交部会見 {d[5:]}] {q}"
                answer = " ".join(b["a"])[:1500]
                cur = conn.execute(
                    """INSERT OR IGNORE INTO articles (url,title,summary,lang,source_id,source_name,publisher,
                       publisher_domain,via,tier,perspective,published_at,fetched_at,first_run_id,title_key)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (f"{r['url']}#qa{i}", title, f"質問者: {b['asker']}／回答（中国政府の立場）: {answer}", "en",
                     FMPRC_QA.id, FMPRC_QA.name, FMPRC_QA.org, "www.fmprc.gov.cn", "html", "A", "CN",
                     r["published_at"], iso(now_utc()), r["first_run_id"], title_key(title)))
                n += cur.rowcount
            conn.execute("INSERT OR REPLACE INTO enriched VALUES (?,?,?)", (r["url"], iso(now_utc()), n))
            conn.commit()
            added += n
            log(f"  presser {d}: {n} Q&A")
            time.sleep(1)  # 相手サーバへの配慮
    return added
