"""Command line for humans and agents: python3 -m jobagent <command> -h"""
from __future__ import annotations

import argparse
import json
import secrets
import shutil
import subprocess
import sys
from datetime import datetime

from . import db
from .config import APPS, INBOX, PROFILE, ROOT, STATUSES, ensure_dirs, load_env, now_iso, slug, to_local


# ---------- helpers ----------

def ensure_appdir(con, row):
    if row["app_dir"]:
        d = ROOT / row["app_dir"]
    else:
        d = APPS / f"{row['id']}_{slug(row['company'], 24)}_{slug(row['title'], 40)}"
        db.update(con, row["id"], actor="system", fields={"app_dir": str(d.relative_to(ROOT))})
    d.mkdir(parents=True, exist_ok=True)
    return d


def _parse_sets(pairs):
    out = {}
    for p in pairs or []:
        if "=" not in p:
            raise SystemExit(f"--set needs key=value, got '{p}'")
        k, v = p.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def _print_row(row, compact=False, hist=None):
    keys = ["id", "status", "channel", "source", "company", "title", "location", "remote", "india_ok",
            "pay_text", "employment_type", "posted_at", "deadline", "fit_score", "url", "apply_url",
            "app_dir", "cv_variant", "cover_letter", "applied_at", "stage", "next_action",
            "next_action_date", "last_note"]
    for k in keys:
        if row[k] not in (None, ""):
            print(f"{k}: {row[k]}")
    desc = row["description"] or ""
    if desc:
        if compact:
            print("description:", desc[:1500] + (" ..." if len(desc) > 1500 else ""))
        else:
            print("description:\n" + desc)
    if hist:
        print("history:")
        for e in hist:
            print(f"  {to_local(e['ts'])} {e['actor']}: {e['from_status']} -> {e['to_status']} {e['note'] or ''}")


# ---------- commands ----------

def cmd_init(a):
    ensure_dirs()
    db.init()
    env = ROOT / ".env"
    existing = load_env()
    if not existing.get("NTFY_TOPIC"):
        topic = "jobagent-" + secrets.token_urlsafe(12).replace("_", "").replace("-", "")[:16].lower()
        with open(env, "a", encoding="utf-8") as f:
            f.write(f"NTFY_TOPIC={topic}\n")
        print(f"Created .env with NTFY_TOPIC={topic}")
    else:
        topic = existing["NTFY_TOPIC"]
    (INBOX / "urls.txt").touch()
    print(f"Ledger ready at state/ledger.sqlite.\nSubscribe in the ntfy phone app to topic: {topic}\n"
          f"(server https://ntfy.sh, free, no account). Anyone who knows the topic name can read it: keep it private.")


def cmd_doctor(a):
    ok = True

    def line(good, msg):
        nonlocal ok
        ok &= bool(good)
        print(("  ok   " if good else "  FIX  ") + msg)

    print("Python packages:")
    for mod in ("yaml", "openpyxl", "pypdf"):
        try:
            __import__(mod)
            line(True, mod)
        except ImportError:
            line(False, f"{mod} missing: pip install -r requirements.txt")
    print("Tools:")
    tex = shutil.which("latexmk") or shutil.which("pdflatex") or shutil.which("tectonic")
    line(tex, f"LaTeX: {tex or 'not found (install TeX Live / MacTeX / MiKTeX, or tectonic)'}")
    line(shutil.which("pdftotext"), "pdftotext (poppler-utils) " + ("" if shutil.which("pdftotext") else "missing; pypdf fallback works"))
    claude = shutil.which("claude")
    if claude:
        v = subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip()
        line(True, f"claude CLI {v}")
    else:
        line(False, "claude CLI not on PATH (install Claude Code and log in with your Max account)")
    print("Config:")
    env = load_env()
    line(env.get("NTFY_TOPIC"), "NTFY_TOPIC in .env" if env.get("NTFY_TOPIC") else "no NTFY_TOPIC: run init")
    from .build import load_facts, master_path
    m = master_path()
    line(m, f"master resume: {m.relative_to(ROOT) if m else 'none in profile/resume/'}")
    facts = load_facts()
    approved = sum(1 for f in facts.values() if f.get("approved"))
    line(approved, f"facts.yaml: {len(facts)} facts, {approved} approved" + ("" if approved else " (run /setup)"))
    psets = sorted((PROFILE / "resume" / "sections").glob("project*.tex"))
    line(psets, f"project sets: {', '.join(p.stem for p in psets) or 'none in profile/resume/sections/'}")
    if env.get("NTFY_TOPIC") and not a.no_ntfy:
        from . import notify
        line(notify.send("job-agent test", "If you see this, notifications work.", tags=["white_check_mark"]),
             "ntfy test message sent: check your phone")
    print("\nAll good." if ok else "\nFix the items marked FIX.")


def cmd_fetch(a):
    from . import fetch
    st = fetch.run(name=a.source, force=a.force, verbose=True)
    print(f"fetched {st['fetched']}, new {st['new']}")


def cmd_prefilter(a):
    from . import prefilter
    r = prefilter.run()
    print(f"prefilter: kept {r['kept']}, dropped {r['dropped']}")


def cmd_counts(a):
    with db.connect() as con:
        c = db.counts(con)
    if a.json:
        print(json.dumps(c))
        return
    for s in STATUSES:
        if c.get(s):
            print(f"{s:16} {c[s]}")
    print(f"{'pipeline backlog':16} {sum(c.get(s, 0) for s in ('new','shortlisted','enriched','tailored','needs_fix'))}")


def cmd_queue(a):
    statuses = [s.strip() for s in a.status.split(",")]
    q = f"SELECT * FROM listings WHERE status IN ({','.join('?'*len(statuses))})"
    args = list(statuses)
    if a.channel:
        q += " AND channel=?"
        args.append(a.channel)
    order = {
        "priority": "CASE channel WHEN 'expert_platform' THEN 0 ELSE 1 END, "
                    "CASE WHEN deadline IS NULL OR deadline='' THEN 1 ELSE 0 END, deadline, "
                    "COALESCE(fit_score,0) DESC, found_at",
        "fit": "COALESCE(fit_score,0) DESC",
        "found": "found_at",
    }[a.order]
    q += f" ORDER BY {order} LIMIT ?"
    args.append(a.limit)
    with db.connect() as con:
        rows = con.execute(q, args).fetchall()
    if a.ids:
        print(" ".join(r["id"] for r in rows))
    elif a.json:
        print(json.dumps([{k: r[k] for k in ("id", "status", "channel", "company", "title", "location",
                                              "pay_text", "fit_score", "deadline", "url")} for r in rows], indent=1))
    else:
        for r in rows:
            print(f"{r['id']}  {r['status']:11} {str(r['fit_score'] or ''):>3}  {(r['company'] or '')[:20]:20}  "
                  f"{(r['title'] or '')[:60]}")


def cmd_get(a):
    with db.connect() as con:
        row = db.get(con, a.id)
        if row is None:
            raise SystemExit(f"no listing {a.id}")
        if a.json:
            d = dict(row)
            d["history"] = [dict(h) for h in db.history(con, a.id)]
            print(json.dumps(d, indent=1))
        else:
            _print_row(row, compact=a.compact, hist=None if a.compact else db.history(con, a.id))


def cmd_update(a):
    with db.connect() as con:
        db.update(con, a.id, status=a.status, actor=a.actor, note=a.note, fields=_parse_sets(a.set))
    print(f"{a.id}: updated" + (f" -> {a.status}" if a.status else ""))


def cmd_mark(a):
    fields = {}
    if a.next:
        fields["next_action"] = a.next
    if a.next_date:
        fields["next_action_date"] = a.next_date
    if a.stage:
        fields["stage"] = a.stage
    with db.connect() as con:
        db.update(con, a.id, status=a.status, actor="human", note=a.note, fields=fields)
    print(f"{a.id} -> {a.status}")


def cmd_appdir(a):
    with db.connect() as con:
        row = db.get(con, a.id)
        if row is None:
            raise SystemExit(f"no listing {a.id}")
        print(ensure_appdir(con, row).relative_to(ROOT))


def cmd_add(a):
    import hashlib
    item = {"source": "manual", "source_id": hashlib.sha1(a.url.encode()).hexdigest()[:16],
            "channel": a.channel, "url": a.url, "company": a.company, "title": a.title or "(manual)",
            "description": a.notes or ""}
    db.init()
    with db.connect() as con:
        lid, inserted = db.insert_listing(con, item)
    print(f"{lid}: {'added' if inserted else 'already in ledger'}")


def cmd_quickready(a):
    from . import reports
    print(reports.quickready(a.id))


def cmd_apply_email(a):
    from . import apply
    res = apply.send_one(a.id, dry=a.dry, force=a.force, to_override=a.to,
                         verify=not a.no_verify)
    if not a.dry:
        print(json.dumps(res))
    sys.exit(0 if (res.get("sent") or res.get("dry")) else 1)


def cmd_verify_email(a):
    from . import emailcheck
    res = emailcheck.check(a.address, probe=not a.no_probe, from_addr=a.sender or "")
    print(json.dumps(res))
    sys.exit(0 if res.get("ok") else 1)


def cmd_autoapply(a):
    from . import apply
    res = apply.scan(dry=a.dry, force=a.force, verify=not a.no_verify)
    summary = {k: res[k] for k in ("enabled", "candidates", "sent", "postings", "outreach") if k in res}
    print(json.dumps(summary))
    for r in res.get("results", []):
        if not (r.get("sent") or r.get("dry")):
            print(f"  skip {r['id']}: {r.get('reason')}")


def cmd_assist_apply(a):
    from . import assist
    if a.inspect:
        assist.inspect(a.id)
    else:
        assist.assist_apply(a.id)


def cmd_import_outreach(a):
    from . import outreach
    res = outreach.import_targets(path=a.file, dry=a.dry)
    print(f"created {len(res['created'])}{' (dry)' if a.dry else ''}:")
    for company, lid, email in res["created"]:
        print(f"  {lid}  {company} -> {email}")
    if res["skipped"]:
        print("skipped:")
        for company, why in res["skipped"]:
            print(f"  {company}: {why}")


def cmd_build(a):
    from . import build
    if a.master:
        m = build.master_path()
        if not m:
            raise SystemExit("no master .tex in profile/resume/")
        print(build.compile_tex(m).relative_to(ROOT))
    elif a.file:
        print(build.compile_tex(ROOT / a.file))
    else:
        for p in build.build_app(a.id):
            print(p)


def cmd_check(a):
    from . import build
    from pathlib import Path
    if a.file:
        res = build.check_tex(ROOT / a.file)
        res["passed"] = not res["fails"]
    else:
        res = build.check_app(a.id)
    print(json.dumps(res, indent=1))
    sys.exit(0 if res["passed"] else 1)


def cmd_export(a):
    from . import export
    print(export.run())


def cmd_manual_today(a):
    from . import reports
    print(reports.manual_today())


def cmd_summary(a):
    from . import reports
    print(reports.send_summary(dry=a.dry))


def cmd_digest(a):
    from . import reports
    print(reports.send_digest(dry=a.dry))


def cmd_notify(a):
    from . import notify
    print("sent" if notify.send(a.title, a.message, priority=a.priority, click=a.click) else "failed")


def cmd_sources(a):
    if a.test:
        from . import fetch
        st = fetch.run(name=a.name, force=True, dry=True, verbose=True)
        print(f"test fetched {st['fetched']} items (nothing written)")
        return
    with db.connect() as con:
        q = "SELECT * FROM source_status" + (" WHERE consecutive_failures>0" if a.failing else "") + " ORDER BY name"
        rows = con.execute(q).fetchall()
    for r in rows:
        print(f"{r['name']:28} last {to_local(r['last_run'])}  fails {r['consecutive_failures']}  "
              f"items {r['last_count']}  total_new {r['total_new']}  {(r['last_error'] or '')[:90]}")
    if not rows:
        print("no source runs recorded yet" if not a.failing else "no failing sources")


def cmd_runlog(a):
    with db.connect() as con:
        db.log_run(con, "cycle", a.note)
    print("logged")


def cmd_lastrun(a):
    key = f"lastrun:{a.name}"
    with db.connect() as con:
        if a.touch:
            db.kv_set(con, key, now_iso())
            print(f"{a.name}: touched")
            return
        v = db.kv_get(con, key)
    if not v:
        print(f"{a.name}: never")
    else:
        days = (datetime.fromisoformat(now_iso()) - datetime.fromisoformat(v)).days
        print(f"{a.name}: {to_local(v)} ({days} days ago)")


def cmd_daemon(a):
    from . import daemon
    daemon.run(once=a.once)


def cmd_pause(a):
    from .daemon import LOCK, PAUSE, _alive
    PAUSE.parent.mkdir(parents=True, exist_ok=True)
    PAUSE.write_text(f"{now_iso()} {a.reason or ''}".strip())
    running = ""
    if LOCK.exists():
        try:
            if _alive(int(LOCK.read_text().strip())):
                running = " A cycle is still running; wait for it before editing code (check: python3 -m jobagent pause --status)."
        except ValueError:
            pass
    print("paused: the scheduler will skip every tick until `python3 -m jobagent resume`." + running)


def cmd_pause_status(a):
    from .daemon import LOCK, PAUSE, _alive
    busy = False
    if LOCK.exists():
        try:
            busy = _alive(int(LOCK.read_text().strip()))
        except ValueError:
            pass
    print(f"paused: {PAUSE.exists()}  cycle running: {busy}")


def cmd_resume(a):
    from .daemon import PAUSE
    if PAUSE.exists():
        PAUSE.unlink()
    print("resumed")


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobagent", description="job-agent ledger and pipeline tools")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_):
        sp = sub.add_parser(name, help=help_)
        sp.set_defaults(fn=fn)
        return sp

    add("init", cmd_init, "create folders, ledger and a private ntfy topic")
    sp = add("doctor", cmd_doctor, "check tools, config and notifications")
    sp.add_argument("--no-ntfy", action="store_true")
    sp = add("fetch", cmd_fetch, "fetch due sources")
    sp.add_argument("--source")
    sp.add_argument("--force", action="store_true", help="ignore cadence")
    add("prefilter", cmd_prefilter, "keyword/location/age filter on new listings")
    sp = add("counts", cmd_counts, "listings per status")
    sp.add_argument("--json", action="store_true")
    sp = add("queue", cmd_queue, "list listings by status")
    sp.add_argument("--status", required=True, help="comma-separated")
    sp.add_argument("--channel", choices=["job", "expert_platform"])
    sp.add_argument("--limit", type=int, default=50)
    sp.add_argument("--order", choices=["priority", "fit", "found"], default="priority")
    sp.add_argument("--ids", action="store_true", help="print ids only")
    sp.add_argument("--json", action="store_true")
    sp = add("get", cmd_get, "show one listing")
    sp.add_argument("id")
    sp.add_argument("--compact", action="store_true")
    sp.add_argument("--json", action="store_true")
    sp = add("update", cmd_update, "change status/fields (agents)")
    sp.add_argument("id")
    sp.add_argument("--status", choices=STATUSES)
    sp.add_argument("--actor", default="human")
    sp.add_argument("--note")
    sp.add_argument("--set", action="append", metavar="key=value")
    sp = add("mark", cmd_mark, "record your progress (applied, interview, ...)")
    sp.add_argument("id")
    sp.add_argument("status", choices=STATUSES)
    sp.add_argument("--note")
    sp.add_argument("--next", help="next action text")
    sp.add_argument("--next-date", help="YYYY-MM-DD")
    sp.add_argument("--stage")
    sp = add("appdir", cmd_appdir, "create/print the application folder")
    sp.add_argument("id")
    sp = add("add", cmd_add, "add a listing by hand (or paste URLs into inbox/urls.txt)")
    sp.add_argument("--url", required=True)
    sp.add_argument("--company", default="")
    sp.add_argument("--title", default="")
    sp.add_argument("--notes", default="")
    sp.add_argument("--channel", choices=["job", "expert_platform"], default="job")
    sp = add("quickready", cmd_quickready, "expert-platform listing: apply.md + ready + alert")
    sp.add_argument("id")
    sp = add("apply-email", cmd_apply_email, "send one ready email application (auto-apply)")
    sp.add_argument("id")
    sp.add_argument("--dry", action="store_true", help="preview the email, send nothing")
    sp.add_argument("--force", action="store_true", help="send even if not 'ready' / already applied")
    sp.add_argument("--to", help="TEST: send to this address instead; leaves the ledger untouched")
    sp.add_argument("--no-verify", action="store_true", help="skip recipient deliverability check")
    sp = add("verify-email", cmd_verify_email, "check whether an address is deliverable (MX + SMTP probe)")
    sp.add_argument("address")
    sp.add_argument("--no-probe", action="store_true", help="MX check only, skip the SMTP RCPT probe")
    sp.add_argument("--sender", help="MAIL FROM to use for the probe (default postmaster@localhost)")
    sp = add("autoapply", cmd_autoapply, "send every ready email application (respects auto_apply.enabled)")
    sp.add_argument("--dry", action="store_true", help="preview only, send nothing")
    sp.add_argument("--force", action="store_true", help="ignore the enabled flag (manual run)")
    sp.add_argument("--no-verify", action="store_true", help="skip recipient deliverability check")
    sp = add("import-outreach", cmd_import_outreach, "load funded-company email targets into the cold lane")
    sp.add_argument("--file", default="proposals/funded_outreach.yaml")
    sp.add_argument("--dry", action="store_true", help="show what would be imported, write nothing")
    sp = add("assist-apply", cmd_assist_apply, "open an ATS form in Chrome, pre-fill it, you submit (needs a display)")
    sp.add_argument("id")
    sp.add_argument("--inspect", action="store_true", help="headless: list the form's fields + fill/gap coverage")
    sp = add("build", cmd_build, "compile PDFs")
    sp.add_argument("id", nargs="?")
    sp.add_argument("--master", action="store_true")
    sp.add_argument("--file")
    sp = add("check", cmd_check, "automatic checks on a tailored CV")
    sp.add_argument("id", nargs="?")
    sp.add_argument("--file")
    add("export", cmd_export, "write tracker.xlsx and tracker.csv")
    add("manual-today", cmd_manual_today, "write MANUAL_TODAY.md")
    sp = add("summary", cmd_summary, "send the periodic ntfy summary")
    sp.add_argument("--dry", action="store_true")
    sp = add("digest", cmd_digest, "send the evening digest")
    sp.add_argument("--dry", action="store_true")
    sp = add("notify", cmd_notify, "send a custom notification")
    sp.add_argument("--title", required=True)
    sp.add_argument("--message", required=True)
    sp.add_argument("--priority", type=int, default=3)
    sp.add_argument("--click")
    sp = add("sources", cmd_sources, "source health, or --test")
    sp.add_argument("--failing", action="store_true")
    sp.add_argument("--test", action="store_true")
    sp.add_argument("--name")
    sp = add("runlog", cmd_runlog, "record a cycle note")
    sp.add_argument("--note", required=True)
    sp = add("lastrun", cmd_lastrun, "read/touch a named timestamp")
    sp.add_argument("name")
    sp.add_argument("--touch", action="store_true")
    sp = add("daemon", cmd_daemon, "run the scheduler loop")
    sp.add_argument("--once", action="store_true", help="one tick then exit (for cron)")
    sp = add("pause", lambda a: cmd_pause_status(a) if a.status else cmd_pause(a),
             "pause the scheduler (before changing code/config)")
    sp.add_argument("--reason", default="")
    sp.add_argument("--status", action="store_true", help="show paused / cycle-running state")
    add("resume", cmd_resume, "resume the scheduler")

    a = p.parse_args(argv)
    if a.cmd not in ("init",):
        db.init()
    a.fn(a)


if __name__ == "__main__":
    main()
