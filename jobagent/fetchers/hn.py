"""Hacker News monthly threads via the public Algolia API (no login).

"Ask HN: Who is hiring?" and "Ask HN: Freelancer? Seeking freelancer?" are posted
monthly by the account `whoishiring`. Each top-level comment is one listing.
"""
from __future__ import annotations

import re

from .base import detect_remote, http_json, strip_html

SEARCH = "https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&hitsPerPage=20"
ITEM = "https://hn.algolia.com/api/v1/items/{id}"


def latest_thread_id(title_prefix: str) -> tuple[str, str]:
    data = http_json(SEARCH)
    for hit in data.get("hits", []):
        if (hit.get("title") or "").startswith(title_prefix):
            return str(hit["objectID"]), hit["title"]
    raise RuntimeError(f"no recent thread starting with '{title_prefix}'")


def parse_comment(c: dict) -> dict | None:
    text_html = c.get("text") or ""
    if not text_html.strip():
        return None
    text = strip_html(text_html)
    first = text.split("\n", 1)[0].strip()
    parts = [p.strip() for p in re.split(r"\s+\|\s+|\s+\|\s*|\s*\|\s+", first) if p.strip()]
    company = parts[0] if parts else ""
    rest = parts[1:]
    loc_bits = [p for p in rest if re.search(
        r"remote|onsite|on-site|hybrid|\b[A-Z]{2}\b|london|berlin|new york|nyc|sf|san francisco|india|europe|eu|us\b|usa|canada",
        p, re.I)]
    pay_bits = [p for p in rest if re.search(r"[$€£₹]\s?\d|\d+\s?k\b|salary|equity", p, re.I)]
    role_bits = [p for p in rest if p not in loc_bits and p not in pay_bits]
    links = re.findall(r'href="([^"]+)"', text_html)
    return {
        "source_id": str(c["id"]),
        "company": company[:120],
        "title": (" / ".join(role_bits) or first)[:200],
        "location": "; ".join(loc_bits)[:200],
        "pay_text": "; ".join(pay_bits)[:200] or None,
        "url": f"https://news.ycombinator.com/item?id={c['id']}",
        "apply_url": links[0] if links else None,
        "description": text[:12000],
        "posted_at": c.get("created_at"),
        "remote": detect_remote(first),
    }


def fetch(src: dict) -> list[dict]:
    thread_id, _title = latest_thread_id(src.get("thread_title", "Ask HN: Who is hiring?"))
    data = http_json(ITEM.format(id=thread_id))
    only_prefix = (src.get("only_prefix") or "").lower()
    out = []
    for c in data.get("children", []):
        item = parse_comment(c)
        if not item:
            continue
        if only_prefix and not item["description"].lower().startswith(only_prefix):
            continue
        out.append(item)
    return out
