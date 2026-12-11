"""Pre-send recipient validation, so a dead address is caught BEFORE we mail it.

A bounce from the cold-outreach account hurts its sending reputation, and that account
is capped and hard to replace. This checks an address in three layers, cheapest first,
and only ever BLOCKS a send on a conclusive failure - never on an inconclusive probe:

  1. syntax - a regex. A malformed address is `invalid`.
  2. mx     - the domain must have a mail server. No MX and no A record -> `invalid`
              ("domain has no mail server"). This is a DNS lookup via the system `dig`
              (falling back to `host`, then socket for the A record).
  3. smtp   - best-effort `RCPT TO` probe against the domain's MX on port 25. A hard 5xx
              means the mailbox does not exist -> `invalid` (this is the Tensorlake case:
              valid domain, non-existent mailbox). Anything else from the probe - a 250,
              a 4xx greylist, a blocked/timed-out port 25 - is `unknown`, NOT proof of
              validity, so it never blocks and never asserts the address is good.

Verdicts: `invalid` (ok=False, block the send), `unknown` (ok=True, allow), `valid`
(ok=True, probe accepted). Callers block only when `ok` is False. The SMTP probe is
fail-open on purpose: outbound port 25 is often blocked, and many providers accept-all,
so we must not refuse a real address just because we could not confirm it.
"""
from __future__ import annotations

import re
import shutil
import smtplib
import socket
import subprocess

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def _dig_mx(domain: str, timeout: int) -> list[str]:
    """MX hostnames for a domain, lowest-preference first; [] if none/err."""
    if shutil.which("dig"):
        try:
            out = subprocess.run(
                ["dig", "+short", "+time=5", "+tries=1", "MX", domain],
                capture_output=True, text=True, timeout=timeout)
            pairs = []
            for ln in out.stdout.splitlines():
                parts = ln.split()
                if len(parts) >= 2 and parts[0].isdigit():
                    pairs.append((int(parts[0]), parts[1].rstrip(".")))
            pairs.sort()
            return [h for _, h in pairs if h]
        except Exception:
            pass
    if shutil.which("host"):
        try:
            out = subprocess.run(["host", "-t", "MX", domain],
                                 capture_output=True, text=True, timeout=timeout)
            pairs = []
            for ln in out.stdout.splitlines():
                m = re.search(r"mail is handled by (\d+)\s+(\S+?)\.?\s*$", ln)
                if m:
                    pairs.append((int(m.group(1)), m.group(2)))
            pairs.sort()
            return [h for _, h in pairs if h]
        except Exception:
            pass
    return []


def _has_a_record(domain: str) -> bool:
    try:
        socket.getaddrinfo(domain, None)
        return True
    except Exception:
        return False


def _probe(addr: str, hosts: list[str], from_addr: str, timeout: int):
    """RCPT TO probe. Returns (state, code, msg):
    state in {accepted, rejected, deferred, unreachable}."""
    last = "no MX host reachable"
    for host in hosts[:2]:
        try:
            with smtplib.SMTP(host, 25, timeout=timeout) as s:
                s.ehlo_or_helo_if_needed()
                s.mail(from_addr)
                code, msg = s.rcpt(addr)
                text = msg.decode("utf-8", "replace") if isinstance(msg, bytes) else str(msg)
                if code in (250, 251):
                    return ("accepted", code, text)
                if 500 <= code < 600:
                    return ("rejected", code, text)
                return ("deferred", code, text)  # 4xx greylist / temp
        except Exception as e:
            last = str(e)
            continue
    return ("unreachable", None, last)


def check(addr: str, probe: bool = True, from_addr: str = "", timeout: int = 8) -> dict:
    """Validate one recipient address. See module docstring for the verdict contract.

    Returns {"email", "ok", "verdict", "layer", "detail"}.
    """
    addr = (addr or "").strip()
    res = {"email": addr, "ok": True, "verdict": "unknown", "layer": "syntax", "detail": ""}
    if not EMAIL_RE.fullmatch(addr):
        return {**res, "ok": False, "verdict": "invalid", "detail": "malformed address"}

    domain = addr.rsplit("@", 1)[1]
    mx = _dig_mx(domain, timeout)
    res["layer"] = "mx"
    if not mx:
        if _has_a_record(domain):
            mx = [domain]  # RFC 5321 implicit MX: the A record is the mail host
            res["detail"] = "no MX; using A record as implicit mail host"
        else:
            return {**res, "ok": False, "verdict": "invalid",
                    "detail": "domain has no mail server (no MX, no A record)"}

    if not probe:
        return res  # ok / unknown: a mail server exists, mailbox unverified

    res["layer"] = "smtp"
    sender = from_addr.strip() or "postmaster@localhost"
    state, code, msg = _probe(addr, mx, sender, timeout)
    detail = f"{state}" + (f" {code}" if code else "") + (f": {msg}" if msg else "")
    if state == "rejected":
        return {**res, "ok": False, "verdict": "invalid", "detail": detail}
    if state == "accepted":
        return {**res, "ok": True, "verdict": "valid", "detail": detail}
    # deferred / unreachable (port 25 blocked, greylist, etc.) -> allow, unconfirmed
    return {**res, "ok": True, "verdict": "unknown", "detail": detail}
