"""Import funded-company outreach targets (cold-email path) into the ledger.

Reads a proposals YAML (scout output). For every company with a usable email, it
creates a listing with source `funded_outreach` (so apply.py routes it through the
throttled cold lane and the dedicated cold sender), writes a research.md stub, and
moves it straight to `enriched` so the normal tailor/review/auto-apply flow picks it
up. ATS-only companies (no email) are skipped here - add their board token to
config/companies.yaml instead so the ats fetcher pulls their real openings.
"""
from __future__ import annotations

import hashlib

import yaml

from . import db
from .config import APPS, ROOT, slug

OUTREACH_SOURCE = "funded_outreach"


def _email_of(entry: dict) -> str | None:
    reach = entry.get("reach") or {}
    if isinstance(reach, dict) and reach.get("email"):
        return reach["email"]          # a real careers/jobs email -> cold outreach
    # Fall back to a generic address (hello@/contact@) ONLY when there is no ATS board:
    # if they have an ATS, apply to the real roles there instead of cold-mailing a catch-all.
    if entry.get("email_alt") and not (isinstance(reach, dict) and reach.get("ats")):
        return entry.get("email_alt")
    return None


def import_targets(path: str = "proposals/funded_outreach.yaml", dry: bool = False) -> dict:
    data = yaml.safe_load((ROOT / path).read_text(encoding="utf-8")) or []
    created, skipped = [], []
    db.init()
    for e in data:
        company = e.get("company") or "?"
        email = _email_of(e)
        if not email:
            skipped.append((company, "no email (ATS-only or no reach)"))
            continue
        sector = e.get("sector") or ""
        funding = e.get("funding") or ""
        careers = e.get("careers_url") or ""
        fit = e.get("fit") or ""
        sid = hashlib.sha1(f"{company}|{email}".encode()).hexdigest()[:16]
        item = {
            "source": OUTREACH_SOURCE, "source_id": sid, "channel": "job",
            "company": company, "title": "Engineering (speculative outreach)",
            "url": careers, "location": e.get("country") or "", "remote": "unknown",
            "description": (f"Speculative outreach to a recently funded company. Sector: {sector}. "
                            f"Funding: {funding}. Fit: {fit}. No specific posting - introduce the "
                            f"candidate briefly and attach the resume. Contact: {email}."),
        }
        lid = db.make_id(OUTREACH_SOURCE, sid)
        with db.connect() as con:
            existing = db.get(con, lid)
            # Only (re)process a fresh/own row; never clobber one already in flight.
            if existing and existing["status"] not in ("new", "skipped"):
                skipped.append((company, f"already in ledger ({lid}, {existing['status']})"))
                continue
            if dry:
                created.append((company, lid, email))
                continue
            if not existing:
                db.insert_listing(con, item)
            d = APPS / f"{lid}_{slug(company, 24)}_outreach"
            d.mkdir(parents=True, exist_ok=True)
            (d / "research.md").write_text(
                f"# {company} - speculative outreach\n\n"
                f"- Country: {e.get('country')}\n- Sector: {sector}\n- Funding: {funding}\n"
                f"- Careers: {careers}\n- Source: {e.get('source_url')}\n"
                f"- Contact (email to): {email}\n- Fit: {fit}\n\n"
                f"No specific job posting. This is a short cold intro to a recently funded company "
                f"that is likely hiring. Tailor: choose the best project set for the sector, then "
                f"write a SHORT speculative email.md addressed `To: {email}` following the email rules "
                f"(no dashes, ~60-120 words, one hook, no restrictive info). Attach the resume.\n",
                encoding="utf-8")
            db.update(con, lid, status="enriched", actor="import:outreach",
                      note=f"funded outreach -> {email}",
                      fields={"app_dir": str(d.relative_to(ROOT)), "contact": email})
        created.append((company, lid, email))
    return {"created": created, "skipped": skipped}
