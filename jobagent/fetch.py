"""Run due sources (in parallel), insert unseen listings into the ledger."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import db
from .config import load_yaml, now_utc
from .fetchers import FETCHERS


def enabled_sources(name: str | None = None) -> list[dict]:
    allsrc = load_yaml("sources.yaml").get("sources", [])
    if name:
        return [s for s in allsrc if s["name"] == name]
    return [s for s in allsrc if s.get("enabled", True)]


def _due(con, src: dict) -> bool:
    row = con.execute("SELECT last_run FROM source_status WHERE name=?", (src["name"],)).fetchone()
    if not row or not row["last_run"]:
        return True
    last = datetime.fromisoformat(row["last_run"])
    return (now_utc() - last).total_seconds() >= 60 * int(src.get("every_minutes", 120))


def _call(src: dict):
    fn = FETCHERS.get(src.get("type"))
    if fn is None:
        return src, None, f"unknown type {src.get('type')}"
    try:
        return src, fn(src), None
    except Exception as e:
        return src, None, str(e)


def run(name: str | None = None, force: bool = False, dry: bool = False, verbose: bool = False) -> dict:
    stats = {"fetched": 0, "new": 0, "sources": {}}
    db.init()
    with db.connect() as con:
        due = [s for s in enabled_sources(name) if force or _due(con, s)]
    if not due:
        return stats
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_call, due))
    for src, items, err in results:
        with db.connect() as con:                     # commit per source
            if err is not None:
                if not dry:
                    db.source_result(con, src["name"], False, error=err)
                stats["sources"][src["name"]] = {"ok": False, "error": err[:200]}
                if verbose:
                    print(f"  FAIL {src['name']}: {err[:200]}")
                continue
            new = 0
            for it in items:
                it["source"] = src["name"]
                it["channel"] = src.get("channel", it.get("channel", "job"))
                if not it.get("company") and src.get("company"):
                    it["company"] = src["company"]
                if not dry:
                    new += int(db.insert_listing(con, it)[1])
            stats["fetched"] += len(items)
            stats["new"] += new
            warns = src.get("_warnings", [])
            stats["sources"][src["name"]] = {"ok": True, "count": len(items), "new": new, "warnings": warns[:5]}
            if not dry:
                db.source_result(con, src["name"], True, len(items), new)
                if warns:
                    con.execute("UPDATE source_status SET last_error=? WHERE name=?",
                                ("warn: " + "; ".join(warns)[:490], src["name"]))
            if verbose:
                sample = "; ".join((i.get("company") or "?") + " - " + (i.get("title") or "?") for i in items[:3])
                print(f"  ok   {src['name']}: {len(items)} items, {new} new" + (f"  e.g. {sample}" if sample else ""))
    if not dry:
        with db.connect() as con:
            db.log_run(con, "fetch", f"fetched {stats['fetched']}, new {stats['new']}", stats)
    return stats
