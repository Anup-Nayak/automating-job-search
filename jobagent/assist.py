"""Assisted apply (semi-automatic) for no-login ATS forms.

`jobagent assist-apply <id>` opens the form in Chrome with everything fillable already
filled - standard fields, links, location, "where did you hear", founder, open source,
work authorization, availability, pay, and role-specific free-text matched from the app's
answers.md and the shared profile/answers_bank.md. You review, complete anything in the
"LEFT FOR YOU" line, solve any CAPTCHA, and Submit; it never submits for you.

`jobagent assist-apply <id> --inspect` runs headless and reports every field + coverage.
"""
from __future__ import annotations

import re
import time

from . import db
from .config import PROFILE, ROOT, profile

def _values() -> dict:
    """Candidate values used to pre-fill forms. Identity comes from profile.candidate;
    everything else (location, school, employer, standard answers) from an optional
    profile.apply_defaults block. No personal data is hard-coded here - see
    config/profile.example.yaml for the expected keys."""
    c = profile().get("candidate") or {}
    d = profile().get("apply_defaults") or {}
    name = (c.get("name") or "").strip()
    parts = name.split()
    links = c.get("links") or {}
    targets = profile().get("targets") or {}
    return {
        "first": parts[0] if parts else "",
        "last": parts[-1] if len(parts) > 1 else "",
        "full": name,
        "email": c.get("email") or "",
        "phone": c.get("phone") or "",
        "linkedin": links.get("linkedin") or "",
        "github": links.get("github") or "",
        "website": links.get("website") or links.get("github") or "",
        "country": d.get("country") or "",
        "residence": d.get("residence") or d.get("country") or "",
        "nationality": d.get("nationality") or "",
        "city": d.get("city") or "",
        "state": d.get("state") or "",
        "school": d.get("school") or "",
        "degree": d.get("degree") or "",
        "gpa": d.get("gpa") or "",
        "employer": d.get("employer") or "",
        "job_title": d.get("job_title") or "",
        "where_heard": d.get("where_heard") or "Other online job boards",
        "previous_founder": d.get("previous_founder") or "No",
        "open_source": d.get("open_source") or "",
        "work_authorization": c.get("work_authorization") or d.get("work_authorization") or "",
        "availability": d.get("availability") or "",
        "expected_pay": targets.get("expected_pay") or d.get("expected_pay") or "",
        "notice": d.get("notice") or c.get("notice_period") or "",
    }


# Ordered (label-keywords -> values key). First match wins: specific before generic.
_RULES = [
    (("where did you hear", "how did you hear", "hear about this", "hear about us",
      "how were you referred", "source of application"), "where_heard"),
    (("linkedin",), "linkedin"),
    (("github",), "github"),
    (("portfolio", "personal website", "personal site", "website", "personal url"), "website"),
    (("open source", "open-source", "oss"), "open_source"),
    (("previous founder", "founder"), "previous_founder"),
    (("work authorization", "authorized to work", "right to work", "work permit",
      "require sponsorship", "need sponsorship", "visa", "sponsorship", "eligible to work",
      "legally authorized"), "work_authorization"),
    (("notice period",), "notice"),
    (("current or previous employer", "previous employer", "current employer",
      "most recent employer", "employer name", "name of employer", "your employer"), "employer"),
    (("current or previous job title", "previous job title", "current job title",
      "job title", "current title", "most recent title", "role title"), "job_title"),
    (("gpa", "cgpa", "cpi", "grade point", "grade average"), "gpa"),
    (("school", "university", "college", "institution", "alma mater"), "school"),
    (("degree", "qualification", "level of study", "field of study", "course of study", "major"), "degree"),
    (("salary", "compensation", "expected pay", "desired pay", "pay expectation",
      "hourly rate", "rate expectation", "expected ctc"), "expected_pay"),
    (("start date", "when can you start", "availability", "available to start"), "availability"),
    (("passport",), "country"),
    (("nationality", "citizenship"), "nationality"),
    (("country of residence", "residence", "based in", "current country", "where are you based"), "residence"),
    (("city", "town"), "city"),
    (("state", "province"), "state"),
    (("country", "location"), "country"),
    (("email",), "email"),
    (("phone", "mobile", "contact number", "whatsapp"), "phone"),
    (("first name", "given name"), "first"),
    (("last name", "family name", "surname"), "last"),
]

_STOP = {"experience", "role", "work", "your", "this", "about", "with", "tell",
         "describe", "please", "have", "company", "team", "years", "what", "which",
         "relevant", "working", "like", "would", "most", "there", "share", "whats",
         "anything", "else", "that", "from", "into", "both", "operating", "building"}


def _parse_md(path) -> dict:
    """Split a markdown file into {header_text_lower: body}."""
    if not path or not path.exists():
        return {}
    sections, header, buf = {}, None, []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith("#") or (s.startswith("**") and s.endswith("**")):
            if header and buf:
                sections[header] = "\n".join(buf).strip()
            header = re.sub(r"[*#]", "", s).strip().lower()
            buf = []
        elif header:
            buf.append(line)
    if header and buf:
        sections[header] = "\n".join(buf).strip()
    return {h: b for h, b in sections.items() if b and len(b) > 15}


def _sections(folder) -> dict:
    s = _parse_md(PROFILE / "answers_bank.md")        # shared common answers
    if folder:
        s.update(_parse_md(folder / "answers.md"))     # app-specific override/add
    return s


def _blank_ok(label: str) -> bool:
    t = (label or "").lower()
    return any(k in t for k in ("twitter", "x profile", "x/twitter", "x handle", "referr",
                                "cover letter", "preferred name", "pronoun"))


def _value_for(label: str, vals: dict, sections: dict) -> str | None:
    t = (label or "").lower().strip()
    if not t or _blank_ok(t):
        return None
    for keys, vkey in _RULES:
        if any(k in t for k in keys):
            return vals.get(vkey) or None
    if "name" in t and not any(k in t for k in ("company", "user", "file", "referr")):
        return vals["full"]
    words = {w for w in re.findall(r"[a-z]{4,}", t)} - _STOP
    best, best_body = 0, None
    for header, body in sections.items():
        hw = set(re.findall(r"[a-z]{4,}", header)) - _STOP
        overlap = len(words & hw)
        if overlap > best:
            best, best_body = overlap, body
    return best_body if best >= 1 else None


_LABEL_JS = r"""
  const el = arguments[0]; let t = '';
  try { if (el.labels && el.labels.length) t += el.labels[0].innerText + ' '; } catch(e){}
  t += (el.getAttribute('aria-label')||'') + ' ' + (el.getAttribute('placeholder')||'')
     + ' ' + (el.getAttribute('name')||'') + ' ' + (el.id||'');
  const lb = el.getAttribute('aria-labelledby');
  if (lb) lb.split(' ').forEach(id=>{const e=document.getElementById(id); if(e) t+=' '+e.innerText;});
  let p = el.closest('div,fieldset,section,li'), hops=0;
  while (p && t.trim().length < 4 && hops < 3) { t += ' ' + (p.innerText||''); p = p.parentElement; hops++; }
  return t.slice(0, 300);
"""


def _open(url, headless):
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options
    from selenium.webdriver.common.by import By
    # Ashby renders the form at .../application
    if "ashbyhq.com" in url and not url.rstrip("/").endswith("/application"):
        url = url.rstrip("/") + "/application"
    opts = Options()
    if headless:
        opts.add_argument("--headless=new")
        opts.add_argument("--window-size=1400,2200")
    else:
        opts.add_argument("--start-maximized")
        opts.add_experimental_option("detach", True)
    driver = webdriver.Chrome(options=opts)
    driver.get(url)
    time.sleep(2.5)
    for xp in ("//button[contains(translate(.,'APPLY','apply'),'apply')]",
               "//a[contains(translate(.,'APPLY','apply'),'apply')]"):
        try:
            els = [e for e in driver.find_elements(By.XPATH, xp) if e.is_displayed()]
            if els:
                els[0].click()
                time.sleep(2.5)
                break
        except Exception:
            pass
    return driver, By


def _label(driver, el) -> str:
    return re.sub(r"\s+", " ", driver.execute_script(_LABEL_JS, el) or "").strip()


def _own(driver, el) -> str:
    """The option's own label text (for radios/checkboxes), lowercased."""
    try:
        t = driver.execute_script(
            "return (arguments[0].labels&&arguments[0].labels[0])?arguments[0].labels[0].innerText:'';", el)
    except Exception:
        t = ""
    return (t or el.get_attribute("value") or "").strip().lower()


def _contexts(driver, By):
    """Yield once per browsing context: the main document, then each iframe
    (Greenhouse and some ATS embed the form in an iframe). Caller works in the
    current frame during each yield."""
    driver.switch_to.default_content()
    yield
    try:
        n = len(driver.find_elements(By.CSS_SELECTOR, "iframe"))
    except Exception:
        n = 0
    for i in range(n):
        driver.switch_to.default_content()
        try:
            driver.switch_to.frame(i)
            yield
        except Exception:
            continue
    driver.switch_to.default_content()


def _upload_resume(driver, By, resume, filled):
    if not (resume and resume.exists()):
        return
    files = driver.find_elements(By.CSS_SELECTOR, "input[type=file]")
    # prefer a real resume/CV field over Ashby's "autofill from resume" helper
    best = None
    for fi in files:
        lab = _label(driver, fi).lower()
        if "autofill" in lab:
            continue
        if any(k in lab for k in ("resume", "cv")):
            best = fi
            break
        best = best or fi
    for fi in ([best] if best else files):
        try:
            fi.send_keys(str(resume))
            filled.append("resume.pdf")
            return
        except Exception:
            pass


def inspect(lid: str) -> dict:
    with db.connect() as con:
        row = db.get(con, lid)
    if row is None:
        raise SystemExit(f"no listing {lid}")
    url = row["apply_url"] or row["url"]
    folder = ROOT / row["app_dir"] if row["app_dir"] else None
    vals, sections = _values(), _sections(folder)
    driver, By = _open(url, headless=True)
    fill, needs, blank = [], [], []
    seen = set()
    try:
      for _ctx in _contexts(driver, By):
        for el in driver.find_elements(By.CSS_SELECTOR, "input, textarea, select"):
            try:
                typ = (el.get_attribute("type") or el.tag_name or "").lower()
                if typ in ("hidden", "submit", "button", "password") or not el.is_displayed():
                    continue
                label = _label(driver, el)
                key = (label.lower()[:60], typ)
                if not label or key in seen:
                    continue
                seen.add(key)
                item = f"[{typ}] {label[:85]}"
                if typ == "file":
                    (fill if ("resume" in label.lower() or "cv" in label.lower()) and "autofill" not in label.lower()
                     else blank).append(item + "  (resume upload)" if "resume" in label.lower() else item)
                    continue
                if typ in ("radio", "checkbox", "select"):
                    ll = label.lower()
                    hit = ("hear" in ll or "founder" in ll
                           or (typ == "checkbox" and _own(driver, el) in ("india", "india.")))
                    (fill if hit else needs).append(item)
                    continue
                if _blank_ok(label):
                    blank.append(item)
                elif _value_for(label, vals, sections):
                    fill.append(item)
                else:
                    needs.append(item)
            except Exception:
                pass
    finally:
        driver.quit()
    print(f"=== {lid}  {row['company']} :: {url}")
    print(f"AUTO-FILLS ({len(fill)}):")
    for x in fill:
        print("  +", x)
    print(f"NEEDS YOU ({len(needs)}):")
    for x in needs:
        print("  !", x)
    print(f"blank-ok ({len(blank)}): " + "; ".join(b.split(']')[-1].strip()[:30] for b in blank))
    return {"fill": fill, "needs": needs, "blank": blank}


def assist_apply(lid: str) -> dict:
    with db.connect() as con:
        row = db.get(con, lid)
    if row is None:
        raise SystemExit(f"no listing {lid}")
    url = row["apply_url"] or row["url"]
    if not url:
        raise SystemExit(f"{lid} has no URL to open")
    folder = ROOT / row["app_dir"] if row["app_dir"] else None
    resume = folder / "resume.pdf" if folder else None
    vals, sections = _values(), _sections(folder)
    driver, By = _open(url, headless=False)

    filled, left = [], []

    def process():
        for el in driver.find_elements(By.CSS_SELECTOR, "input, textarea"):
            try:
                typ = (el.get_attribute("type") or "").lower()
                if typ in ("hidden", "submit", "button", "checkbox", "radio", "file", "password"):
                    continue
                if not el.is_displayed() or el.get_attribute("value"):
                    continue
                label = _label(driver, el)
                short = (label or "")[:45]
                if _blank_ok(label):
                    continue
                v = _value_for(label, vals, sections)
                if v:
                    el.clear()
                    el.send_keys(v)
                    filled.append(short or "(field)")
                else:
                    left.append(short or "(unlabeled field)")
            except Exception:
                pass
        for r in driver.find_elements(By.CSS_SELECTOR, "input[type=radio]"):
            try:
                if not r.is_displayed() or r.is_selected():
                    continue
                label = _label(driver, r).lower()
                own = (r.get_attribute("value") or "").lower()
                try:
                    if r.labels:
                        own = (driver.execute_script("return arguments[0].labels[0].innerText;", r) or own).lower()
                except Exception:
                    pass
                if ("hear" in label and ("job board" in own or "other" in own)) or \
                   ("founder" in label and own.strip() in ("no", "no.")):
                    r.click()
                    filled.append("(choice) " + own[:25])
            except Exception:
                pass
        for cb in driver.find_elements(By.CSS_SELECTOR, "input[type=checkbox]"):
            try:
                if not cb.is_displayed() or cb.is_selected():
                    continue
                if _own(driver, cb) in ("india", "india."):   # country residence/eligibility lists
                    cb.click()
                    filled.append("(checkbox) India")
            except Exception:
                pass
        try:
            from selenium.webdriver.support.ui import Select
            for s in driver.find_elements(By.CSS_SELECTOR, "select"):
                try:
                    if not s.is_displayed():
                        continue
                    label = _label(driver, s).lower()
                    if "hear" in label:
                        for opt in s.find_elements(By.TAG_NAME, "option"):
                            if "other" in opt.text.lower() or "job board" in opt.text.lower():
                                Select(s).select_by_visible_text(opt.text)
                                filled.append("(select) " + opt.text[:25])
                                break
                except Exception:
                    pass
        except Exception:
            pass
        _upload_resume(driver, By, resume, filled)

    for _ctx in _contexts(driver, By):
        process()

    print(f"Opened: {url}")
    print(f"Filled {len(filled)}: " + ("; ".join(filled) if filled else "(nothing matched)"))
    if left:
        print(f"LEFT FOR YOU ({len(left)}): " + "; ".join(left))
    print("Review in Chrome, complete anything above, solve any CAPTCHA, then SUBMIT.")
    print(f"After submitting:  jobagent mark {lid} applied")
    return {"id": lid, "url": url, "filled": filled, "left": left}
