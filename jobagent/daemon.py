"""The scheduler. Runs on your laptop; keep it in a terminal/tmux, or call `daemon --once` from cron.

Every tick: fetch due sources -> prefilter -> (if there is work and limits allow)
one Claude cycle (`claude -p /run`) -> periodic summary -> evening digest.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta

from . import db, export, fetch, prefilter, reports
from .config import LOGS, ROOT, STATE, local_tz, now_iso, now_utc, settings

LOCK = STATE / "daemon.lock"
LIMIT_WORDS = ("usage limit", "rate limit", "rate_limit", "limit reached", "overloaded", "5-hour limit")


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def _local_now():
    tz = local_tz()
    return datetime.now(tz) if tz else datetime.now()


def _in_quiet(quiet) -> bool:
    if not quiet:
        return False
    now = _local_now().strftime("%H:%M")
    a, b = quiet
    return (a <= now < b) if a < b else (now >= a or now < b)


def _backlog(con) -> int:
    c = db.counts(con)
    return sum(c.get(s, 0) for s in ("new", "shortlisted", "enriched", "tailored", "needs_fix"))


def claude_cycle(cfg: dict) -> str:
    sch = cfg.get("scheduler", {})
    cmd = sch.get("claude_command") or ["claude", "-p", "/run"]
    LOGS.mkdir(exist_ok=True)
    log = LOGS / f"claude_{now_utc().strftime('%Y%m%d_%H%M%S')}.log"
    # Agents call `python3 -m jobagent ...`; make that resolve to this (venv) interpreter.
    env = dict(os.environ)
    env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, env=env,
                           timeout=60 * int(sch.get("claude_timeout_minutes", 90)))
        out = (p.stdout or "") + "\n" + (p.stderr or "")
        code = p.returncode
    except subprocess.TimeoutExpired as e:
        out, code = f"timeout: {e}", 124
    except FileNotFoundError:
        out, code = "claude CLI not found on PATH", 127
    log.write_text(out, encoding="utf-8")
    result = out
    try:
        result = json.loads(p.stdout).get("result", out)  # --output-format json
    except Exception:
        pass
    with db.connect() as con:
        db.kv_set(con, "last_claude_run", now_iso())
        hit_limit = any(w in out.lower() for w in LIMIT_WORDS)
        if code != 0 or hit_limit:
            if hit_limit:
                until = (now_utc() + timedelta(minutes=int(sch.get("backoff_minutes_on_limit", 60)))).replace(microsecond=0)
                db.kv_set(con, "backoff_until", until.isoformat())
            db.log_run(con, "claude", f"exit {code}{' (limit)' if hit_limit else ''}", {"log": log.name})
        else:
            db.log_run(con, "claude", str(result)[:300], {"log": log.name})
    return f"claude exit {code}; log {log.name}"


PAUSE = STATE / "PAUSED"


def tick(verbose: bool = True) -> None:
    if PAUSE.exists():
        if verbose:
            print(f"[{_local_now():%H:%M}] paused ({PAUSE.read_text().strip() or 'no reason given'}); run: python3 -m jobagent resume")
        return
    cfg = settings()
    sch, nt = cfg.get("scheduler", {}), cfg.get("notify", {})
    say = print if verbose else (lambda *a: None)
    st = fetch.run()
    pf = prefilter.run()
    say(f"[{_local_now():%H:%M}] fetched {st['fetched']} (new {st['new']}), prefilter kept {pf['kept']} dropped {pf['dropped']}")

    with db.connect() as con:
        backlog = _backlog(con)
        last = db.kv_get(con, "last_claude_run")
        backoff = db.kv_get(con, "backoff_until")
    gap_ok = not last or (now_utc() - datetime.fromisoformat(last)).total_seconds() >= 60 * int(sch.get("claude_min_gap_minutes", 30))
    limit_ok = not backoff or backoff <= now_iso()
    if backlog and gap_ok and limit_ok:
        say(f"  backlog {backlog}: starting Claude cycle")
        say("  " + claude_cycle(cfg))
        say("  " + export.run())
        say("  " + reports.manual_today())
    elif backlog:
        say(f"  backlog {backlog}: waiting ({'usage-limit backoff' if not limit_ok else 'min gap'})")

    # Auto-apply: send any ready email applications (no-op unless auto_apply.enabled).
    try:
        from . import apply
        aa = apply.scan()
        if aa.get("sent"):
            say(f"  auto-applied by email: {aa['sent']}")
    except Exception as e:
        say(f"  auto-apply error: {e}")

    with db.connect() as con:
        last_sum = db.kv_get(con, "last_summary")
        last_digest = db.kv_get(con, "last_digest_date")
    every = int(nt.get("summary_every_minutes", 120))
    if (not last_sum or (now_utc() - datetime.fromisoformat(last_sum)).total_seconds() >= 60 * every) \
            and not _in_quiet(nt.get("quiet_hours")):
        reports.send_summary()
        say("  summary sent")
    today = _local_now().strftime("%Y-%m-%d")
    if last_digest != today and _local_now().strftime("%H:%M") >= nt.get("digest_time", "19:30"):
        export.run()
        reports.manual_today()
        reports.send_digest()
        say("  evening digest sent")


def run(once: bool = False) -> None:
    db.init()
    if LOCK.exists():
        try:
            pid = int(LOCK.read_text().strip())
        except ValueError:
            pid = -1
        if pid != os.getpid() and _alive(pid):
            raise SystemExit(f"another daemon is running (pid {pid}); remove {LOCK} if not")
    LOCK.write_text(str(os.getpid()))
    try:
        while True:
            try:
                tick()
            except Exception as e:  # keep the loop alive; the summary will show errors
                print(f"tick error: {e}")
            if once:
                break
            time.sleep(60 * int(settings().get("scheduler", {}).get("tick_minutes", 10)))
    finally:
        if LOCK.exists() and LOCK.read_text().strip() == str(os.getpid()):
            LOCK.unlink()
