"""SQLite ストレージ。過去の収集情報をすべて保存する。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "data" / "jio.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    summary TEXT DEFAULT '',
    lang TEXT DEFAULT 'ja',
    source_id TEXT NOT NULL,
    source_name TEXT NOT NULL,
    publisher TEXT DEFAULT '',
    publisher_domain TEXT DEFAULT '',
    via TEXT DEFAULT 'direct',          -- direct | gnews | html
    tier TEXT DEFAULT 'E',              -- 情報源の信頼性 A-E
    perspective TEXT DEFAULT 'OTHER',
    published_at TEXT,                  -- ISO8601 UTC
    fetched_at TEXT NOT NULL,           -- ISO8601 UTC
    first_run_id INTEGER,
    title_key TEXT,                     -- 重複判定用の正規化タイトル
    -- 分析結果
    analyzed_at TEXT,
    relevant INTEGER DEFAULT 0,         -- 調査対象分野に該当するか
    domains TEXT DEFAULT '[]',          -- ["international","economic","domestic"]
    categories TEXT DEFAULT '[]',       -- サブカテゴリID
    entities TEXT DEFAULT '[]',
    importance INTEGER DEFAULT 1,       -- 1-5
    importance_detail TEXT DEFAULT '{}',
    credibility INTEGER DEFAULT 6,      -- 1-6 (Admiralty 情報の確からしさ; 6=判定不能)
    credibility_detail TEXT DEFAULT '{}',
    japan_impact TEXT DEFAULT '{}',
    cluster_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_articles_pub ON articles(published_at);
CREATE INDEX IF NOT EXISTS idx_articles_cluster ON articles(cluster_id);
CREATE INDEX IF NOT EXISTS idx_articles_titlekey ON articles(title_key);

CREATE TABLE IF NOT EXISTS fetch_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    total_new INTEGER DEFAULT 0,
    total_seen INTEGER DEFAULT 0,
    status TEXT DEFAULT 'running'
);

CREATE TABLE IF NOT EXISTS fetch_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    source_id TEXT NOT NULL,
    ok INTEGER NOT NULL,
    http_status INTEGER,
    items INTEGER DEFAULT 0,
    new_items INTEGER DEFAULT 0,
    stale_skipped INTEGER DEFAULT 0,
    error TEXT DEFAULT '',
    at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clusters (
    id INTEGER PRIMARY KEY,
    label TEXT,
    categories TEXT DEFAULT '[]',
    entities TEXT DEFAULT '[]',
    article_ids TEXT DEFAULT '[]',
    n_sources INTEGER DEFAULT 1,
    n_perspectives INTEGER DEFAULT 1,
    importance INTEGER DEFAULT 1,
    consensus TEXT DEFAULT '{}',
    first_seen TEXT,
    last_seen TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_date TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    n_articles INTEGER DEFAULT 0
);
"""

JSON_COLS = {"domains", "categories", "entities", "importance_detail",
             "credibility_detail", "japan_impact", "consensus", "article_ids"}


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    p = Path(path) if path else DEFAULT_DB
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.executescript(SCHEMA)
    return conn


@contextmanager
def session(path: str | Path | None = None):
    conn = connect(path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    for k in JSON_COLS:
        if k in d and isinstance(d[k], str):
            try:
                d[k] = json.loads(d[k])
            except json.JSONDecodeError:
                pass
    return d


def dumps(v) -> str:
    return json.dumps(v, ensure_ascii=False)
