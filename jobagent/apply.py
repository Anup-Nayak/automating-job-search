"""Auto-apply: submit prepared applications that need NO login and NO CAPTCHA.

Only the email channel is implemented here: an application folder that contains an
`email.md` (To: / Subject: / body, written by the tailor) is sent over SMTP from the
configured sender, the listing is marked `applied`, and an ntfy alert fires.

Login / account / CAPTCHA / AI-interview applications are never touched here - they
stay in the human lane (see CLAUDE.md rule 5). Gated by settings.yaml auto_apply.enabled.
"""
from __future__ import annotations

import re
import smtplib
import ssl
from email.message import EmailMessage

from . import db, notify
from .config import ROOT, load_env, now_iso, now_utc, profile, settings

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def _cfg():
    aa = settings().get("auto_apply") or {}
    env = load_env()
    sender = (aa.get("sender_email") or env.get("APPLY_EMAIL") or "").strip()
    password = (env.get("APPLY_EMAIL_APP_PASSWORD") or env.get("APPLY_EMAIL_PASSWORD") or "").strip()
    host = (env.get("APPLY_SMTP_HOST") or "smtp.gmail.com").strip()
    port = int(env.get("APPLY_SMTP_PORT") or 587)
    return aa, sender, password, host, port


def parse_email_md(text: str):
    """Return (to_list, subject, body) parsed from an email.md file."""
    lines = text.splitlines()
    to_val = subject_val = None
    body_start = 0
    for idx, ln in enumerate(lines):
        s = ln.strip()
        if to_val is None and s.lower().startswith("to:"):
            to_val = s[3:].strip()
            body_start = idx + 1
        elif subject_val is None and s.lower().startswith("subject:"):
            subject_val = s[8:].strip()
            body_start = idx + 1
    body = "\n".join(lines[body_start:]).strip("\n").lstrip("\n").strip()
    to = [a.strip() for a in re.split(r"[,;]", to_val or "") if a.strip()]
    return to, (subject_val or ""), body


def _is_outreach(source: str | None) -> bool:
    """Speculative cold outreach (funded-company path) vs a reply to a real posting."""
    s = (source or "").lower()
    return s.startswith("funded") or s.startswith("outreach")


def send_one(lid: str, dry: bool = False, force: bool = False,
             to_override: str | None = None, verify: bool = True) -> dict:
    """Send one email application. Returns a result dict; never raises on a soft skip.

    to_override makes this a TEST send: the email goes to that address instead of the
    posted one, and the ledger/ntfy are left untouched (nothing is marked applied).

    verify (default on) validates the recipient before sending, so a dead address is
    caught before we spend a send and take a bounce. See emailcheck for the contract.
    """
    test = bool(to_override)
    aa, sender, password, host, port = _cfg()
    with db.connect() as con:
        row = db.get(con, lid)
    if row is None:
        return {"id": lid, "sent": False, "reason": "no such listing"}
    status, app_dir = row["status"], row["app_dir"]
    if not test:
        if status == "applied" and not force:
            return {"id": lid, "sent": False, "reason": "already applied"}
        if status != "ready" and not force:
            return {"id": lid, "sent": False, "reason": f"status is {status}, not ready"}
    if not app_dir:
        return {"id": lid, "sent": False, "reason": "no application folder"}
    folder = ROOT / app_dir
    emd = folder / "email.md"
    if not emd.exists():
        return {"id": lid, "sent": False, "reason": "no email.md (not an email application)"}
    to, subject, body = parse_email_md(emd.read_text(encoding="utf-8"))
    if not to or not all(EMAIL_RE.fullmatch(a) for a in to):
        return {"id": lid, "sent": False, "reason": f"missing/invalid To: address ({to})"}
    if not subject or not body:
        return {"id": lid, "sent": False, "reason": "email.md has no subject or body"}
    if test:
        to = [to_override]
        subject = f"[TEST] {subject}"

    # Pick the sender. Speculative cold outreach must use a SEPARATE dedicated sender,
    # never the personal Gmail - if no dedicated cold sender is configured, refuse to
    # send (the outreach stays queued). Protects the important personal account.
    outreach = _is_outreach(row["source"]) and not test
    if outreach:
        env = load_env()
        cold = aa.get("cold_email") or {}
        from_addr = (cold.get("sender_email") or env.get("APPLY_COLD_EMAIL") or "").strip()
        smtp_pass = (env.get("APPLY_COLD_EMAIL_APP_PASSWORD") or "").strip()
        if not from_addr or not smtp_pass:
            return {"id": lid, "sent": False,
                    "reason": "cold-outreach sender not configured; set cold_email.sender_email "
                              "+ APPLY_COLD_EMAIL_APP_PASSWORD (never the personal Gmail)"}
    else:
        from_addr, smtp_pass = sender, password

    # Validate the recipient(s) before spending a send on them. A bounce - especially
    # from the capped cold-outreach account - hurts sender reputation, so we refuse to
    # mail an address that is conclusively bad (malformed, no mail server, or a mailbox
    # the server rejects). An inconclusive check never blocks. Cold outreach gets the
    # full SMTP RCPT probe; real postings get the cheaper MX-only check.
    if verify and not test and (settings().get("auto_apply") or {}).get("validate_recipients", True):
        from . import emailcheck
        bad = [v for v in (emailcheck.check(a, probe=outreach, from_addr=from_addr or "")
                           for a in to) if not v["ok"]]
        if bad:
            reason = "undeliverable recipient: " + "; ".join(
                f"{b['email']} ({b['detail']})" for b in bad)
            if not dry:
                with db.connect() as con:
                    db.update(con, lid, status="enriched", actor="auto-apply:verify",
                              note=reason + " - needs a valid address before it can send")
            return {"id": lid, "sent": False, "reason": reason, "undeliverable": True}

    full_name = ((profile().get("candidate") or {}).get("name") or "").strip()
    msg = EmailMessage()
    msg["From"] = f"{full_name} <{from_addr}>" if (full_name and from_addr) else (from_addr or full_name)
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    if from_addr:
        msg["Reply-To"] = from_addr
    msg.set_content(body)
    pdf = folder / "resume.pdf"
    if pdf.exists():
        safe = re.sub(r"[^A-Za-z0-9]+", "_", full_name).strip("_") or "candidate"
        msg.add_attachment(pdf.read_bytes(), maintype="application", subtype="pdf",
                           filename=f"{safe}_Resume.pdf")

    if dry:
        print(f"--- DRY RUN {lid} ---")
        print(f"From: {msg['From']}\nTo: {msg['To']}\nSubject: {subject}")
        print(f"Attachment: {'resume.pdf' if pdf.exists() else '(none)'}\n")
        print(body)
        print("--- end ---")
        return {"id": lid, "sent": False, "dry": True, "to": to, "subject": subject}

    if not from_addr or not smtp_pass:
        return {"id": lid, "sent": False,
                "reason": "sender or APPLY_EMAIL_APP_PASSWORD not configured in .env"}
    try:
        ctx = ssl.create_default_context()
        with smtplib.SMTP(host, port, timeout=30) as s:
            s.ehlo()
            s.starttls(context=ctx)
            s.ehlo()
            s.login(from_addr, smtp_pass)
            s.send_message(msg)
    except Exception as e:
        return {"id": lid, "sent": False, "reason": f"SMTP error: {e}"}

    if test:
        return {"id": lid, "sent": True, "test": True, "to": to, "subject": subject}

    actor = "auto-apply:outreach" if outreach else "auto-apply:email"
    (folder / "sent_email.txt").write_text(
        f"{now_iso()}\nTo: {', '.join(to)}\nSubject: {subject}\n", encoding="utf-8")
    with db.connect() as con:
        db.update(con, lid, status="applied", actor=actor,
                  note=f"{'outreach' if outreach else 'emailed'} {', '.join(to)}")
    notify.send("Outreach sent (auto)" if outreach else "Applied (auto, email)",
                f"{row['company'] or ''} - {row['title'] or ''} -> {', '.join(to)}",
                tags=["white_check_mark"], click=row["url"] or None)
    return {"id": lid, "sent": True, "outreach": outreach, "to": to, "subject": subject}


def _sent_today(con, actor: str) -> int:
    day = now_utc().strftime("%Y-%m-%d")
    r = con.execute("SELECT COUNT(*) n FROM events WHERE actor=? "
                    "AND to_status='applied' AND substr(ts,1,10)=?", (actor, day)).fetchone()
    return r["n"] if r else 0


def scan(dry: bool = False, force: bool = False, verify: bool = True) -> dict:
    """Send every `ready` email application.

    Applications to real postings are uncapped (auto_apply.daily_cap, 0=unlimited).
    Speculative cold outreach (funded-company listings) is throttled separately by
    auto_apply.cold_email.daily_cap, to protect the sending account.
    """
    aa, sender, password, host, port = _cfg()
    enabled = bool(aa.get("enabled"))
    channels = aa.get("channels") or ["email"]
    if not force:
        if not enabled:
            return {"enabled": False, "sent": 0, "candidates": 0, "results": []}
        if "email" not in channels:
            return {"email_channel_off": True, "sent": 0, "candidates": 0, "results": []}
    cap = int(aa.get("daily_cap") or 0)  # 0 = no cap, for real postings
    cold_cap = int((aa.get("cold_email") or {}).get("daily_cap") or 0)
    with db.connect() as con:
        rows = con.execute("SELECT id, app_dir, source FROM listings WHERE status='ready'").fetchall()
        posting_today = _sent_today(con, "auto-apply:email")
        outreach_today = _sent_today(con, "auto-apply:outreach")
    results, sent = [], 0
    p_sent = o_sent = 0
    for r in rows:
        if not (r["app_dir"] and (ROOT / r["app_dir"] / "email.md").exists()):
            continue
        if _is_outreach(r["source"]):
            if cold_cap and (outreach_today + o_sent) >= cold_cap:
                results.append({"id": r["id"], "sent": False, "reason": f"cold-email cap {cold_cap} reached"})
                continue
            res = send_one(r["id"], dry=dry, force=force, verify=verify)
            if res.get("sent"):
                o_sent += 1
        else:
            if cap and (posting_today + p_sent) >= cap:
                results.append({"id": r["id"], "sent": False, "reason": f"daily cap {cap} reached"})
                continue
            res = send_one(r["id"], dry=dry, force=force, verify=verify)
            if res.get("sent"):
                p_sent += 1
        results.append(res)
        if res.get("sent"):
            sent += 1
    return {"enabled": enabled, "candidates": sum(1 for _ in results),
            "sent": sent, "postings": p_sent, "outreach": o_sent, "results": results}
