"""Cheap deterministic filter on 'new' listings, before any AI sees them."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from . import db
from .config import now_utc, profile, settings


def _has(tokens, text: str) -> str | None:
    for t in tokens:
        if re.search(r"(?<![a-z0-9])" + re.escape(t.lower()) + r"(?![a-z0-9])", text):
            return t
    return None


def _parse_date(s: str | None):
    if not s:
        return None
    s = s.strip()
    m = re.fullmatch(r"(\d+)\s*(d|day|days|w|wk|mo|month|months)", s.lower())
    if m:
        n, unit = int(m.group(1)), m.group(2)
        days = n * (30 if unit.startswith("mo") else 7 if unit.startswith("w") else 1)
        return now_utc() - timedelta(days=days)
    for fn in (lambda x: datetime.fromisoformat(x.replace("Z", "+00:00")), parsedate_to_datetime):
        try:
            dt = fn(s)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            pass
    if s.isdigit() and len(s) >= 9:           # unix seconds
        return datetime.fromtimestamp(int(s), timezone.utc)
    return None


def decide(row, prof: dict, max_age_days: int) -> str | None:
    """Return a reason to filter out, or None to keep."""
    if row["source"] == "manual" or row["channel"] == "expert_platform":
        return None
    t = prof.get("targets", {})
    title = (row["title"] or "").lower()
    hit = _has(t.get("exclude_title", []), title)
    if hit:
        return f"title has '{hit}'"
    if not _has(t.get("roles", []), title):
        return "title not in target roles"
    place = f"{row['location'] or ''} {(row['description'] or '')[:400]}".lower()
    if (row["location"] or "").strip():
        remote_words = ["remote", "distributed", "wfh", "work from home"]
        global_tokens = [x for x in t.get("remote_ok_tokens", []) if x not in remote_words]
        india_tokens = t.get("india_city_tokens", []) if t.get("onsite_india_ok", True) else ["india"]
        if _has(global_tokens + india_tokens, place):
            pass                                   # worldwide / APAC / India: keep
        elif _has(remote_words, place) or row["remote"] == "yes":
            region = _has(t.get("remote_restricted_regions", []), (row["location"] or "").lower())
            if region:
                return f"remote only in {region}"
        else:
            return "location not remote/India"
    posted = _parse_date(row["posted_at"])
    if posted and posted < now_utc() - timedelta(days=max_age_days):
        return f"posted over {max_age_days} days ago"
    return None


def run() -> dict:
    prof = profile()
    max_age = int(settings().get("pipeline", {}).get("max_listing_age_days", 45))
    kept = dropped = 0
    with db.connect() as con:
        rows = con.execute("SELECT * FROM listings WHERE status='new'").fetchall()
        for r in rows:
            reason = decide(r, prof, max_age)
            if reason:
                db.update(con, r["id"], status="prefiltered_out", actor="prefilter", note=reason)
                dropped += 1
            else:
                kept += 1
    return {"kept": kept, "dropped": dropped}
