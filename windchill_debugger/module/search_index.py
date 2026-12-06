"""
windchill_debugger/module/search_index.py

SQLite FTS5 full-text index over the scraped PTC doc corpus
(module/scraper.py), stored at data/windchill_docs/index.sqlite3. Uses
Python's stdlib sqlite3 — no new dependency (confirmed FTS5 is compiled
into this environment's sqlite3 build).

Rows are upserted (keyed by url, via scraper.py calling upsert_topic()
right after writing each topic JSON) so the index stays in sync with
data/windchill_docs/ as the corpus grows. rebuild_index() does a full
resync from the JSON files on disk — used to recover from a
missing/deleted/stale index file, and to backfill topics scraped before
this module existed.
"""

import glob
import json
import os
import re
import sqlite3

from common.logger import setup_logger

logger = setup_logger("windchill_debugger")

CORPUS_DIR = os.path.join("data", "windchill_docs")
INDEX_PATH = os.path.join(CORPUS_DIR, "index.sqlite3")

# title/breadcrumb/body are tokenized and searchable; version/edition/url
# are stored but excluded from full-text matching — they're used as exact
# WHERE filters (version) or display-only fields (edition, url), never
# free-text searched.
_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS topics USING fts5(
    title, breadcrumb, body,
    version UNINDEXED, edition UNINDEXED, url UNINDEXED,
    tokenize = 'porter unicode61'
);
"""


def _connect():
    os.makedirs(CORPUS_DIR, exist_ok=True)
    conn = sqlite3.connect(INDEX_PATH)
    conn.execute(_SCHEMA)
    return conn


def upsert_topic(record):
    """Insert or replace one topic's row, keyed by url. `record` is the
    same dict shape module/scraper.py writes to each topic JSON file
    ({title, breadcrumb, text, version, edition, url, ...})."""
    conn = _connect()
    try:
        with conn:
            conn.execute("DELETE FROM topics WHERE url = ?", (record["url"],))
            conn.execute(
                "INSERT INTO topics (title, breadcrumb, body, version, edition, url) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (record["title"], record["breadcrumb"], record["text"],
                 record["version"], record["edition"], record["url"]),
            )
    finally:
        conn.close()


def rebuild_index():
    """Full resync from every topic JSON on disk under data/windchill_docs/.
    Returns the number of topics indexed."""
    conn = _connect()
    count = 0
    try:
        with conn:
            conn.execute("DELETE FROM topics")
            for path in glob.glob(os.path.join(CORPUS_DIR, "*", "*.json")):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        record = json.load(f)
                except Exception as e:
                    logger.warning(f"[search_index] Skipping unreadable {path}: {e}")
                    continue
                conn.execute(
                    "INSERT INTO topics (title, breadcrumb, body, version, edition, url) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (record.get("title", ""), record.get("breadcrumb", ""), record.get("text", ""),
                     record.get("version", ""), record.get("edition", ""), record.get("url", "")),
                )
                count += 1
    finally:
        conn.close()
    logger.info(f"[search_index] Rebuilt index: {count} topics")
    return count


def _fts_query(text):
    """Turn free-form issue text (error messages/stack traces routinely
    contain characters FTS5 treats as query syntax — colons, hyphens,
    parens, words like AND/OR/NOT) into a safe MATCH expression: each word
    quoted as a literal token so it can never be parsed as an operator, all
    OR'd together so any matching keyword surfaces a candidate for bm25 to
    rank. Returns None if there's nothing to search on."""
    tokens = re.findall(r"[A-Za-z0-9_]+", text or "")[:32]
    if not tokens:
        return None
    return " OR ".join(f'"{t}"' for t in tokens)


def search(query_text, versions=None, top_k=10):
    """Search the corpus for query_text, optionally restricted to specific
    version strings. Returns a list of {title, breadcrumb, url, version,
    edition, snippet} dicts, best match first (FTS5's bm25 — more negative
    is better, so plain ascending ORDER BY is correct here)."""
    fts_query = _fts_query(query_text)
    if not fts_query:
        return []

    conn = _connect()
    try:
        sql = (
            "SELECT title, breadcrumb, url, version, edition, "
            "snippet(topics, 2, '[', ']', '…', 12) AS snip "
            "FROM topics WHERE topics MATCH ?"
        )
        params = [fts_query]
        if versions:
            sql += f" AND version IN ({','.join('?' for _ in versions)})"
            params += list(versions)
        sql += " ORDER BY bm25(topics) LIMIT ?"
        params.append(top_k)

        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    return [
        {"title": r[0], "breadcrumb": r[1], "url": r[2], "version": r[3], "edition": r[4], "snippet": r[5]}
        for r in rows
    ]


def index_status():
    """Total indexed row count + per-version breakdown, folded into the
    corpus-status route so it's visible alongside scraped page counts."""
    conn = _connect()
    try:
        total = conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
        by_version = conn.execute(
            "SELECT version, edition, COUNT(*) FROM topics GROUP BY version, edition"
        ).fetchall()
    finally:
        conn.close()
    return {
        "total_indexed": total,
        "by_version": [{"version": v, "edition": e, "count": c} for v, e, c in by_version],
    }
