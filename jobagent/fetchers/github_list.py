"""GitHub README internship lists (markdown or HTML tables).

Handles the common layouts: columns named Company / Role (Position) / Location /
Application (Apply, Link) / Date (Age, Posted). '↳' in the company column means
"same company as the row above". Closed roles (🔒) are skipped.
"""
from __future__ import annotations

import hashlib
import html
import re

from .base import detect_remote, http_get, strip_html

RAW = "https://raw.githubusercontent.com/{repo}/HEAD/{path}"


def _cell_text(cell: str) -> str:
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", cell)       # [text](url) -> text
    text = re.sub(r"(\*\*|__|`)", "", text)                     # markdown emphasis
    return strip_html(text).replace("\n", " ").strip()


def _links(cell: str) -> list[str]:
    return re.findall(r'href="([^"]+)"', cell) + re.findall(r"\]\((https?://[^)\s]+)\)", cell)


def _rows_markdown(text: str):
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("|") and line.count("|") >= 3:
            cells = [c.strip() for c in line.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            yield cells


def _rows_html(text: str):
    for tr in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", text):
        cells = re.findall(r"(?is)<t[hd][^>]*>(.*?)</t[hd]>", tr)
        if cells:
            yield cells


def _col(header: list[str], *names) -> int | None:
    for i, h in enumerate(header):
        h = _cell_text(h).lower()
        if any(n in h for n in names):
            return i
    return None


def parse(text: str, source_key: str) -> list[dict]:
    out, header, idx = [], None, {}
    rows = list(_rows_html(text)) + list(_rows_markdown(text))
    last_company = ""
    for cells in rows:
        low = [_cell_text(c).lower() for c in cells]
        if "company" in low and any(k in " ".join(low) for k in ("role", "position", "title")):
            header = cells
            idx = {
                "company": _col(header, "company"),
                "title": _col(header, "role", "position", "title"),
                "location": _col(header, "location"),
                "apply": _col(header, "application", "apply", "link"),
                "date": _col(header, "date", "age", "posted"),
                "salary": _col(header, "salary", "pay"),
            }
            continue
        if header is None or idx.get("company") is None or idx.get("title") is None:
            continue
        if len(cells) <= max(v for v in idx.values() if v is not None):
            continue
        raw_row = " ".join(cells)
        if "🔒" in raw_row or "closed" in raw_row.lower():
            continue
        company = re.sub(r"^[^\w↳(]+", "", _cell_text(cells[idx["company"]])).strip()   # drop leading emoji
        if company.startswith("↳") or not company:
            company = last_company
        else:
            last_company = company
        title = _cell_text(cells[idx["title"]])
        location = _cell_text(cells[idx["location"]]) if idx.get("location") is not None else ""
        links = _links(cells[idx["apply"]]) if idx.get("apply") is not None else _links(raw_row)
        links = [html.unescape(l) for l in links if "simplify.jobs/p/" not in l] or links
        if not title or not links:
            continue
        url = links[0]
        out.append({
            "source_id": hashlib.sha1(f"{source_key}|{company}|{title}|{url}".encode()).hexdigest()[:16],
            "company": company, "title": title, "location": location, "url": url,
            "posted_at": _cell_text(cells[idx["date"]]) if idx.get("date") is not None else None,
            "pay_text": _cell_text(cells[idx["salary"]]) if idx.get("salary") is not None else None,
            "description": "", "remote": detect_remote(location),
        })
    return out


def fetch(src: dict) -> list[dict]:
    text = http_get(RAW.format(repo=src["repo"], path=src.get("path", "README.md")))
    items = parse(text, src["repo"] + "/" + src.get("path", ""))
    if not items:
        raise RuntimeError("no table rows parsed (layout changed?)")
    return items
