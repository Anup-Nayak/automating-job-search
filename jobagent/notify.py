"""ntfy notifications (free public server by default, no account needed)."""
from __future__ import annotations

import json
import urllib.request

from .config import load_env, settings


def send(title: str, message: str, priority: int = 3, tags: list[str] | None = None,
         click: str | None = None, dry: bool = False) -> bool:
    env = load_env()
    topic = env.get("NTFY_TOPIC")
    server = (env.get("NTFY_SERVER") or settings().get("notify", {}).get("server") or "https://ntfy.sh").rstrip("/")
    if not topic:
        print("NTFY_TOPIC missing in .env (run: python3 -m jobagent init)")
        return False
    payload = {"topic": topic, "title": title[:250], "message": message[:3900],
               "priority": int(priority), "tags": tags or []}
    if click:
        payload["click"] = click
    if dry:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return True
    req = urllib.request.Request(server, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    headers_token = env.get("NTFY_TOKEN")
    if headers_token:
        req.add_header("Authorization", f"Bearer {headers_token}")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return 200 <= r.status < 300
    except Exception as e:
        print(f"ntfy send failed: {e}")
        return False
