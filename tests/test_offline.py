"""Offline tests for parsers and the prefilter (no network, no ledger writes).

Run: python3 -m pytest tests -q   (or: python3 tests/test_offline.py)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobagent.fetchers import github_list, hn, json_api, pagewatch, rss  # noqa: E402
from jobagent import prefilter  # noqa: E402


def test_hn_comment():
    c = {"id": 123, "created_at": "2026-12-01T10:00:00Z",
         "text": "Acme Robotics | Backend Engineer (Rust/C++) | REMOTE (Worldwide) | $90k-$120k<p>We build things. "
                 "Apply: <a href=\"https://acme.example/jobs\">here</a>"}
    it = hn.parse_comment(c)
    assert it["company"] == "Acme Robotics"
    assert "Backend Engineer" in it["title"]
    assert "REMOTE" in it["location"]
    assert it["pay_text"] and "$90k" in it["pay_text"]
    assert it["apply_url"] == "https://acme.example/jobs"
    assert it["remote"] == "yes"


def test_github_markdown_table():
    md = """
| Company | Role | Location | Application/Link | Date Posted |
| ------- | ---- | -------- | ---------------- | ----------- |
| **[Foo](https://foo.com)** | Software Engineer Intern | Remote | <a href="https://foo.com/apply">Apply</a> | Dec 01 |
| ↳ | ML Intern | New York, NY | <a href="https://foo.com/ml">Apply</a> | Dec 02 |
| Bar | Quant Dev Intern | Chicago, IL | 🔒 | Nov 20 |
"""
    items = github_list.parse(md, "x/y")
    assert len(items) == 2
    assert items[0]["company"] == "Foo" and items[0]["url"] == "https://foo.com/apply"
    assert items[1]["company"] == "Foo" and items[1]["title"] == "ML Intern"


def test_github_html_table():
    html = """<table><thead><tr><th>Company</th><th>Role</th><th>Location</th><th>Application</th><th>Age</th></tr></thead>
<tbody><tr><td><strong><a href="https://z.com">Zeta</a></strong></td><td>SWE Intern (Winter 2027)</td>
<td>Remote in India</td><td><a href="https://z.com/apply?utm=1"><img alt="Apply"></a></td><td>3d</td></tr></tbody></table>"""
    items = github_list.parse(html, "x/y")
    assert len(items) == 1 and items[0]["company"] == "Zeta"
    assert items[0]["location"] == "Remote in India" and items[0]["posted_at"] == "3d"


def test_rss():
    xml = """<?xml version="1.0"?><rss><channel><item><title>Widgets Inc: Senior Go Engineer</title>
<link>https://weworkremotely.com/remote-jobs/widgets-go</link><guid>wwr-1</guid><region>Anywhere in the World</region>
<description>&lt;p&gt;Build widgets&lt;/p&gt;</description><pubDate>Mon, 30 Nov 2026 10:00:00 +0000</pubDate></item></channel></rss>"""
    items = rss.parse(xml)
    assert items[0]["company"] == "Widgets Inc" and items[0]["title"] == "Senior Go Engineer"
    assert items[0]["description"] == "Build widgets"


def test_pagewatch():
    page = '<a href="/jobs/list_ABC/perf-engineer">Performance Engineer (C++)</a><a href="/about">About</a>'
    items = pagewatch.parse(page, "https://work.example.com/jobs", r"/jobs/list_")
    assert len(items) == 1 and items[0]["url"] == "https://work.example.com/jobs/list_ABC/perf-engineer"


def test_json_api(monkeypatch=None):
    data = {"jobs": [{"id": 7, "title": "Platform Engineer", "company_name": "Q",
                      "candidate_required_location": "Worldwide", "url": "https://q.example/7",
                      "description": "<b>Go</b>", "publication_date": "2026-12-01"}]}
    orig = json_api.http_json
    json_api.http_json = lambda url, **kw: data
    try:
        items = json_api.fetch({"url": "x", "items_path": "jobs", "map": {
            "id": "id", "title": "title", "company": "company_name", "location": "candidate_required_location",
            "url": "url", "description": "description", "posted_at": "publication_date"}})
    finally:
        json_api.http_json = orig
    assert items[0]["title"] == "Platform Engineer" and items[0]["remote"] == "yes"
    assert items[0]["description"] == "Go"


def _row(**kw):
    base = {"source": "x", "channel": "job", "title": "", "location": "", "description": "",
            "remote": "unknown", "posted_at": None}
    base.update(kw)
    return base


PROF = {"targets": {"roles": ["software engineer", "intern", "c++"], "exclude_title": ["senior", "staff"],
                    "remote_ok_tokens": ["remote", "anywhere", "worldwide", "india"], "india_city_tokens": ["delhi"],
                    "remote_restricted_regions": ["usa", "us", "canada"], "onsite_india_ok": True}}


def test_prefilter():
    assert prefilter.decide(_row(title="Senior Software Engineer"), PROF, 45)
    assert prefilter.decide(_row(title="Accountant"), PROF, 45)
    assert prefilter.decide(_row(title="Software Engineer Intern", location="San Francisco, CA"), PROF, 45)
    assert prefilter.decide(_row(title="Software Engineer Intern", location="Remote"), PROF, 45) is None
    assert prefilter.decide(_row(title="C++ Developer", location="New Delhi"), PROF, 45) is None
    assert prefilter.decide(_row(title="Software Engineer", location=""), PROF, 45) is None
    assert prefilter.decide(_row(title="Software Engineer", posted_at="2020-01-01T00:00:00Z"), PROF, 45)
    assert prefilter.decide(_row(title="anything", source="manual"), PROF, 45) is None
    assert prefilter.decide(_row(title="Software Engineer Intern", location="Remote in USA"), PROF, 45)
    assert prefilter.decide(_row(title="Software Engineer Intern", location="Remote in Canada"), PROF, 45)
    assert prefilter.decide(_row(title="Software Engineer Intern", location="Remote (US or Worldwide)"), PROF, 45) is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
