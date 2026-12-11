"""Manual inbox: URLs the human pasted into inbox/urls.txt (one per line).

Optional extras on the same line after a tab or ' | ': company | title | notes.
Processed lines move to inbox/processed.txt. The scout fetches the page later.
"""
from __future__ import annotations

import hashlib

from ..config import INBOX, now_iso


def fetch(src: dict) -> list[dict]:
    path = INBOX / "urls.txt"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# Paste job URLs here, one per line. Optional: URL | company | title | notes\n")
        return []
    keep, out = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            keep.append(line)
            continue
        parts = [p.strip() for p in s.replace("\t", " | ").split(" | ")]
        url = parts[0]
        out.append({
            "source_id": hashlib.sha1(url.encode()).hexdigest()[:16], "url": url,
            "company": parts[1] if len(parts) > 1 else "",
            "title": parts[2] if len(parts) > 2 else "(manual: title to be filled by scout)",
            "description": parts[3] if len(parts) > 3 else "",
        })
    if out:
        with open(INBOX / "processed.txt", "a", encoding="utf-8") as f:
            for o in out:
                f.write(f"{now_iso()}\t{o['url']}\n")
        path.write_text("\n".join(keep) + "\n", encoding="utf-8")
    return out
