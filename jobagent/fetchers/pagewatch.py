"""Watch a public listing page for new links matching a pattern.

Used for expert/AI-training platforms whose listing pages are public. Each new
matching link becomes a listing (title = link text). If the page is rendered by
JavaScript the HTML has no links, and the source is reported as failing so the
scout can find a JSON endpoint or move the site to the manual lane.
"""
from __future__ import annotations

import hashlib
import re
from urllib.parse import urljoin

from .base import http_get, strip_html


def parse(page: str, base_url: str, pattern: str) -> list[dict]:
    rx = re.compile(pattern)
    seen, out = set(), []
    for href, inner in re.findall(r'(?is)<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', page):
        if not rx.search(href):
            continue
        url = urljoin(base_url, href)
        if url in seen:
            continue
        seen.add(url)
        title = strip_html(inner).replace("\n", " ").strip()[:200] or url.rsplit("/", 1)[-1]
        out.append({"source_id": hashlib.sha1(url.encode()).hexdigest()[:16],
                    "title": title, "url": url, "description": "", "remote": "yes"})
    return out


def fetch(src: dict) -> list[dict]:
    page = http_get(src["url"], accept="text/html")
    items = parse(page, src["url"], src.get("link_pattern", "."))
    if not items:
        raise RuntimeError("0 matching links: page may be rendered by JavaScript or the pattern changed")
    for it in items:
        it["company"] = src.get("company") or ""
    return items
