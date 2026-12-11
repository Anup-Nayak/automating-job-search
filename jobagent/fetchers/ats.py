"""Public job-board APIs of Greenhouse, Lever and Ashby (no login needed)."""
from __future__ import annotations

from datetime import datetime, timezone

from ..config import load_yaml
from .base import detect_remote, http_json, strip_html

GH = "https://boards-api.greenhouse.io/v1/boards/{t}/jobs?content=true"
LEVER = "https://api.lever.co/v0/postings/{t}?mode=json"
ASHBY = "https://api.ashbyhq.com/posting-api/job-board/{t}?includeCompensation=true"


def greenhouse(token: str) -> list[dict]:
    out = []
    for j in http_json(GH.format(t=token)).get("jobs", []):
        loc = (j.get("location") or {}).get("name", "")
        desc = strip_html(j.get("content"))
        out.append({
            "source_id": f"gh:{token}:{j['id']}", "company": token, "title": j.get("title"),
            "location": loc, "url": j.get("absolute_url"), "description": desc,
            "posted_at": j.get("updated_at"), "remote": detect_remote(loc, j.get("title", "")),
        })
    return out


def lever(token: str) -> list[dict]:
    out = []
    for j in http_json(LEVER.format(t=token)):
        cats = j.get("categories") or {}
        loc = cats.get("location") or ""
        sal = j.get("salaryRange") or {}
        pay = f"{sal.get('min')}-{sal.get('max')} {sal.get('currency', '')} {sal.get('interval', '')}".strip() if sal else None
        created = j.get("createdAt")
        posted = datetime.fromtimestamp(created / 1000, timezone.utc).isoformat() if created else None
        out.append({
            "source_id": f"lever:{token}:{j['id']}", "company": token, "title": j.get("text"),
            "location": loc, "url": j.get("hostedUrl"), "apply_url": j.get("applyUrl"),
            "description": j.get("descriptionPlain") or strip_html(j.get("description")),
            "employment_type": cats.get("commitment"), "pay_text": pay, "posted_at": posted,
            "remote": "yes" if j.get("workplaceType") == "remote" else detect_remote(loc),
        })
    return out


def ashby(token: str) -> list[dict]:
    out = []
    for j in http_json(ASHBY.format(t=token)).get("jobs", []):
        loc = j.get("location") or ""
        comp = (j.get("compensation") or {}).get("compensationTierSummary")
        out.append({
            "source_id": f"ashby:{token}:{j['id']}", "company": token, "title": j.get("title"),
            "location": loc, "url": j.get("jobUrl"), "apply_url": j.get("applyUrl"),
            "description": j.get("descriptionPlain") or strip_html(j.get("descriptionHtml")),
            "employment_type": j.get("employmentType"), "pay_text": comp,
            "posted_at": j.get("publishedAt"),
            "remote": "yes" if j.get("isRemote") else detect_remote(loc),
        })
    return out


def fetch(src: dict) -> list[dict]:
    """Fetch every board in companies.yaml in parallel. Per-company failures are collected, not fatal."""
    from concurrent.futures import ThreadPoolExecutor
    companies = load_yaml("companies.yaml")
    jobs = [(kind, fn, str(t)) for kind, fn in (("greenhouse", greenhouse), ("lever", lever), ("ashby", ashby))
            for t in companies.get(kind) or []]

    def one(job):
        kind, fn, token = job
        try:
            return fn(token), None
        except Exception as e:
            return [], f"{kind}:{token}: {e}"

    out, errors = [], []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for items, err in pool.map(one, jobs):
            out.extend(items)
            if err:
                errors.append(err)
    if errors and not out:
        raise RuntimeError("; ".join(errors)[:500])
    src["_warnings"] = errors
    return out
