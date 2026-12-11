"""Generic JSON job API, configured entirely in sources.yaml (url, items_path, map)."""
from __future__ import annotations

import hashlib

from .base import detect_remote, dig, http_json, strip_html


def fetch(src: dict) -> list[dict]:
    data = http_json(src["url"])
    items = dig(data, src.get("items_path", ""))
    if not isinstance(items, list):
        raise RuntimeError(f"items_path '{src.get('items_path', '')}' did not point to a list")
    items = items[int(src.get("skip_first", 0)):]
    m = src.get("map", {})
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        g = lambda key: dig(it, m[key]) if key in m else None
        title, url = g("title"), g("url")
        if not title or not url:
            continue
        sid = g("id") or hashlib.sha1(str(url).encode()).hexdigest()[:16]
        pay = g("pay_text")
        if not pay and (g("pay_min") or g("pay_max")):
            pay = f"{g('pay_min') or ''}-{g('pay_max') or ''}"
        loc = g("location")
        if isinstance(loc, list):
            loc = ", ".join(map(str, loc))
        emp = g("employment_type")
        if isinstance(emp, list):
            emp = ", ".join(map(str, emp))
        tags = g("tags")
        out.append({
            "source_id": str(sid), "title": str(title), "company": g("company"),
            "location": loc, "url": url, "apply_url": g("apply_url"),
            "description": strip_html(g("description")), "posted_at": str(g("posted_at") or "") or None,
            "pay_text": str(pay) if pay else None,
            "employment_type": str(emp) if emp else None,
            "tags": tags if isinstance(tags, list) else None,
            "remote": "yes" if g("remote") is True else detect_remote(str(loc or ""), str(title)),
        })
    return out
