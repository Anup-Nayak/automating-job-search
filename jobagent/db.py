"""SQLite ledger: every listing, every status change, every source run."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager

from .config import DB_PATH, STATUSES, ensure_dirs, now_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    channel TEXT DEFAULT 'job',
    url TEXT, apply_url TEXT,
    company TEXT, title TEXT, location TEXT,
    remote TEXT DEFAULT 'unknown', india_ok TEXT DEFAULT 'unknown',
    pay_text TEXT, employment_type TEXT,
    posted_at TEXT, deadline TEXT,
    description TEXT, tags TEXT,
    found_at TEXT, updated_at TEXT,
    status TEXT DEFAULT 'new',
    fit_score INTEGER,
    app_dir TEXT, cv_variant TEXT, cover_letter TEXT,
    applied_at TEXT, stage TEXT, next_action TEXT, next_action_date TEXT,
    contact TEXT, notes TEXT, last_note TEXT,
    dedup_key TEXT,
    UNIQUE(source, source_id)
);
CREATE INDEX IF NOT EXISTS idx_status ON listings(status);
CREATE INDEX IF NOT EXISTS idx_dedup ON listings(dedup_key);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    listing_id TEXT, ts TEXT, actor TEXT,
    from_status TEXT, to_status TEXT, note TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS source_status (
    name TEXT PRIMARY KEY, last_run TEXT, last_ok TEXT,
    consecutive_failures INTEGER DEFAULT 0, last_error TEXT,
    last_count INTEGER DEFAULT 0, total_new INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, kind TEXT, note TEXT, data TEXT
);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
"""

# Fields agents and the human may set with `update --set k=v`.
SETTABLE = {
    "channel", "url", "apply_url", "company", "title", "location", "remote",
    "india_ok", "pay_text", "employment_type", "posted_at", "deadline",
    "description", "tags", "fit_score", "app_dir", "cv_variant", "cover_letter",
    "applied_at", "stage", "next_action", "next_action_date", "contact", "notes",
}


@contextmanager
def connect():
    ensure_dirs()
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init() -> None:
    with connect() as con:
        con.executescript(SCHEMA)


def make_id(source: str, source_id: str) -> str:
    return hashlib.sha1(f"{source}|{source_id}".encode()).hexdigest()[:8]


def dedup_key(company: str | None, title: str | None) -> str:
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()
    return f"{norm(company)}|{norm(title)}"


def insert_listing(con, item: dict) -> tuple[str, bool]:
    """Insert if unseen. Returns (id, inserted). Cross-source duplicates are stored as skipped."""
    lid = make_id(item["source"], str(item["source_id"]))
    if con.execute("SELECT 1 FROM listings WHERE id=?", (lid,)).fetchone():
        return lid, False
    key = dedup_key(item.get("company"), item.get("title"))
    status, note = "new", None
    if key != "|":
        dup = con.execute(
            "SELECT id FROM listings WHERE dedup_key=? AND id<>? LIMIT 1", (key, lid)
        ).fetchone()
        if dup:
            status, note = "skipped", f"duplicate of {dup['id']}"
    ts = now_iso()
    cols = ["id", "source", "source_id", "channel", "url", "apply_url", "company",
            "title", "location", "remote", "pay_text", "employment_type", "posted_at",
            "deadline", "description", "tags", "found_at", "updated_at", "status",
            "dedup_key", "last_note"]
    vals = [lid, item["source"], str(item["source_id"]), item.get("channel", "job"),
            item.get("url"), item.get("apply_url"), item.get("company"),
            item.get("title"), item.get("location"), item.get("remote", "unknown"),
            item.get("pay_text"), item.get("employment_type"), item.get("posted_at"),
            item.get("deadline"), item.get("description"),
            json.dumps(item["tags"]) if isinstance(item.get("tags"), list) else item.get("tags"),
            ts, ts, status, key, note]
    con.execute(f"INSERT INTO listings ({','.join(cols)}) VALUES ({','.join('?'*len(cols))})", vals)
    con.execute("INSERT INTO events (listing_id, ts, actor, from_status, to_status, note) VALUES (?,?,?,?,?,?)",
                (lid, ts, "fetch:" + item["source"], None, status, note))
    return lid, True


def get(con, lid: str):
    return con.execute("SELECT * FROM listings WHERE id=?", (lid,)).fetchone()


def history(con, lid: str):
    return con.execute("SELECT * FROM events WHERE listing_id=? ORDER BY id", (lid,)).fetchall()


def update(con, lid: str, status: str | None = None, actor: str = "human",
           note: str | None = None, fields: dict | None = None) -> None:
    row = get(con, lid)
    if row is None:
        raise SystemExit(f"no listing with id {lid}")
    if status and status not in STATUSES:
        raise SystemExit(f"unknown status '{status}'. Allowed: {', '.join(STATUSES)}")
    fields = dict(fields or {})
    bad = set(fields) - SETTABLE
    if bad:
        raise SystemExit(f"cannot set {', '.join(sorted(bad))}. Allowed: {', '.join(sorted(SETTABLE))}")
    if status == "applied" and not row["applied_at"] and "applied_at" not in fields:
        fields["applied_at"] = now_iso()
    sets, vals = [], []
    for k, v in fields.items():
        if k == "fit_score" and v not in (None, ""):
            v = int(float(v))
        sets.append(f"{k}=?")
        vals.append(v)
    if status:
        sets.append("status=?")
        vals.append(status)
    if note:
        sets.append("last_note=?")
        vals.append(note)
    sets.append("updated_at=?")
    vals.append(now_iso())
    con.execute(f"UPDATE listings SET {', '.join(sets)} WHERE id=?", (*vals, lid))
    if status or note:
        con.execute(
            "INSERT INTO events (listing_id, ts, actor, from_status, to_status, note) VALUES (?,?,?,?,?,?)",
            (lid, now_iso(), actor, row["status"], status or row["status"], note))


def counts(con) -> dict:
    return {r["status"]: r["n"] for r in
            con.execute("SELECT status, COUNT(*) n FROM listings GROUP BY status")}


def kv_get(con, key: str, default=None):
    r = con.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def kv_set(con, key: str, value) -> None:
    con.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)))


def source_result(con, name: str, ok: bool, count: int = 0, new: int = 0, error: str | None = None) -> None:
    ts = now_iso()
    row = con.execute("SELECT * FROM source_status WHERE name=?", (name,)).fetchone()
    if row is None:
        con.execute("INSERT INTO source_status (name) VALUES (?)", (name,))
        row = con.execute("SELECT * FROM source_status WHERE name=?", (name,)).fetchone()
    if ok:
        con.execute("UPDATE source_status SET last_run=?, last_ok=?, consecutive_failures=0, last_error=NULL, "
                    "last_count=?, total_new=total_new+? WHERE name=?", (ts, ts, count, new, name))
    else:
        con.execute("UPDATE source_status SET last_run=?, consecutive_failures=consecutive_failures+1, "
                    "last_error=? WHERE name=?", (ts, (error or "")[:500], name))


def log_run(con, kind: str, note: str = "", data: dict | None = None) -> None:
    con.execute("INSERT INTO runs (ts, kind, note, data) VALUES (?,?,?,?)",
                (now_iso(), kind, note, json.dumps(data or {})))
