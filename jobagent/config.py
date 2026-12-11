"""Paths, config loading and small helpers shared by every module."""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
STATE = ROOT / "state"
APPS = ROOT / "applications"
PROFILE = ROOT / "profile"
INBOX = ROOT / "inbox"
LOGS = ROOT / "logs"
DB_PATH = STATE / "ledger.sqlite"

STATUSES = [
    "new", "prefiltered_out", "screened_out", "shortlisted", "enriched",
    "tailored", "needs_fix", "ready", "applied", "assessment", "interview",
    "offer", "rejected", "withdrawn", "expired", "skipped", "error",
]
PIPELINE_STATUSES = ["new", "shortlisted", "enriched", "tailored", "needs_fix"]
HUMAN_STATUSES = ["applied", "assessment", "interview", "offer", "rejected", "withdrawn"]


def load_yaml(name: str) -> dict:
    path = CONFIG / name
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def settings() -> dict:
    return load_yaml("settings.yaml")


def profile() -> dict:
    return load_yaml("profile.yaml")


def load_env() -> dict:
    """Read KEY=VALUE pairs from .env (no external dependency)."""
    env = {}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    env.update({k: v for k, v in os.environ.items() if k.startswith(("NTFY_", "JOBAGENT_"))})
    return env


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_iso() -> str:
    return now_utc().replace(microsecond=0).isoformat()


def local_tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(settings().get("timezone", "Asia/Kolkata"))
    except Exception:
        return None


def to_local(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        tz = local_tz()
        if tz and dt.tzinfo:
            dt = dt.astimezone(tz)
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso


def slug(text: str, n: int = 40) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", (text or "").strip()).strip("-").lower()
    return s[:n].strip("-") or "x"


def ensure_dirs() -> None:
    for d in (STATE, APPS, INBOX, LOGS, ROOT / "proposals", PROFILE / "variants",
              PROFILE / "resume", PROFILE / "projects", PROFILE / "writing_samples"):
        d.mkdir(parents=True, exist_ok=True)
