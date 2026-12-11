"""HTTP and text helpers for fetchers. Standard library only."""
from __future__ import annotations

import gzip
import html
import json
import re
import time
import urllib.error
import urllib.request

USER_AGENT = "job-agent/0.1 (personal job search; contact via repo owner)"


def http_get(url: str, timeout: int = 25, retries: int = 1, accept: str = "*/*") -> str:
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT, "Accept": accept, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                charset = resp.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace")
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404, 410):
                break          # not worth retrying
        except Exception as e:  # network errors, timeouts
            last = e
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


def http_json(url: str, **kw):
    return json.loads(http_get(url, accept="application/json", **kw))


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    text = html.unescape(text)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", text)
    text = re.sub(r"(?i)<li[^>]*>", "- ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def dig(obj, path: str):
    """Follow a dotted path into nested dicts. '' returns obj."""
    if not path:
        return obj
    for part in path.split("."):
        if isinstance(obj, dict):
            obj = obj.get(part)
        else:
            return None
    return obj


def detect_remote(*texts: str) -> str:
    blob = " ".join(t for t in texts if t).lower()
    if re.search(r"\bremote\b|anywhere|worldwide|work from home|wfh", blob):
        return "yes"
    return "unknown"
