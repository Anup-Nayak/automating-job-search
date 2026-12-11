"""RSS/Atom job feeds (e.g. We Work Remotely)."""
from __future__ import annotations

import xml.etree.ElementTree as ET

from .base import detect_remote, http_get, strip_html


def _text(el, *names):
    for n in names:
        found = el.find(n)
        if found is not None and (found.text or "").strip():
            return found.text.strip()
    return None


def parse(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    out = []
    items = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
    for it in items:
        title = _text(it, "title", "{http://www.w3.org/2005/Atom}title") or ""
        link = _text(it, "link", "guid")
        if link is None:
            le = it.find("{http://www.w3.org/2005/Atom}link")
            link = le.get("href") if le is not None else None
        desc = _text(it, "description", "{http://www.w3.org/2005/Atom}summary",
                     "{http://www.w3.org/2005/Atom}content") or ""
        region = _text(it, "region") or ""
        company, role = "", title
        if ":" in title:                       # WWR titles look like "Company: Role"
            company, role = [s.strip() for s in title.split(":", 1)]
        out.append({
            "source_id": _text(it, "guid") or link, "company": company, "title": role,
            "location": region, "url": link, "description": strip_html(desc),
            "posted_at": _text(it, "pubDate", "{http://www.w3.org/2005/Atom}updated"),
            "remote": "yes" if "remote" in (link or "") else detect_remote(region, title),
        })
    return [o for o in out if o["url"]]


def fetch(src: dict) -> list[dict]:
    return parse(http_get(src["url"], accept="application/rss+xml, application/xml, text/xml"))
