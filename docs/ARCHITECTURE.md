# Architecture

## Goal

Find every remote internship, contract role and expert-platform listing the candidate
(see `config/profile.yaml`) could plausibly get, prepare a tailored, truthful
application for each, and either auto-submit the safe ones or hand them to the human in
one daily batch. See CLAUDE.md for the auto-apply rules.

## The one design rule

**Agents only where judgment is needed; scripts for everything else.**
Claude usage (Max plan limits) is the real budget, so fetching, de-duplication,
keyword filtering, LaTeX builds, page counts, notifications and the spreadsheet
are plain Python. An agent never reads a listing that a keyword rule could have
dropped, and never re-reads one whose status has moved on.

## Flow

```
 every 10 min (daemon tick, no AI)
 ┌──────────────────────────────────────────────────────────────────────────┐
 │ fetch due sources ──> ledger (sqlite, dedup) ──> prefilter (keywords,    │
 │   HN, ATS boards, remote boards, GitHub lists,     location, age)       │
 │   platform pages, inbox/urls.txt                                        │
 └──────────────────────────────────────────────────────────────────────────┘
          │ if backlog > 0 and no usage-limit backoff and >=30 min since last cycle
          ▼
 claude -p "/run"   (orchestrator = main session running .claude/skills/run)
 ┌──────────────────────────────────────────────────────────────────────────┐
 │ screener (haiku) x4 parallel, 25 ids each ──> shortlisted / screened_out │
 │ scout (sonnet) x4 parallel, 3 ids each ──> jd.md, research.md, keywords  │
 │   ├─ expert_platform channel ──> quickready (script) ──> ready + ALERT   │
 │   └─ job channel ──> tailor (opus) x3 ──> resume.tex/pdf, cover letter,  │
 │                       answers.md, apply.md, prep.md, check.json          │
 │                       reviewer (sonnet) x4 ──> ready | needs_fix (1x)    │
 │ export tracker.xlsx, write MANUAL_TODAY.md, fix failing sources (scout)  │
 └──────────────────────────────────────────────────────────────────────────┘
          │
          ▼
 ntfy (free ntfy.sh, private random topic)
   - every 2 h: searched / new / filtered / ready / applied / backlog / failures
   - instantly: new expert-platform listing with fit >= 60 (first-come roles)
   - 19:30: evening digest of everything ready to submit
          │
          ▼
 Human, once each evening: MANUAL_TODAY.md -> open apply.md per folder -> submit
   -> `python3 -m jobagent mark <id> applied` -> manual lane (1-2 h)
```

## Components

| Piece | File(s) | AI? | Job |
|---|---|---|---|
| Orchestrator | `.claude/skills/run/SKILL.md` | main session | Runs one cycle: dispatches subagents in batches, never reads JDs itself, stops cleanly on limits |
| Screener | `.claude/agents/screener.md` | haiku | Hard eligibility checks + 0-100 fit score |
| Scout | `.claude/agents/scout.md` | sonnet | Enrich listings (full JD, pay, eligibility, how to apply); discover new sources weekly; fix broken sources |
| Tailor | `.claude/agents/tailor.md` | opus | One-page CV by selecting the best project set (never rewriting wording), cover letter/email if useful, answers, apply checklist, interview prep |
| Reviewer | `.claude/agents/reviewer.md` | sonnet | Light truth + fit gate; bounces only for a real problem (won't compile, >1 page, false prose, wrong URL) |
| Setup | `.claude/skills/setup/SKILL.md` | interactive | Facts bank, 4 base CV variants, source checks, account walkthrough |
| Discover | `.claude/skills/discover/SKILL.md` | interactive | On-demand source discovery with human approval |
| Ledger | `jobagent/db.py`, `state/ledger.sqlite` | no | listings, events (audit log), source health, runs, key-value |
| Fetchers | `jobagent/fetchers/*.py` | no | hn, ats (Greenhouse/Lever/Ashby), json_api, rss, github_list, pagewatch, inbox |
| Prefilter | `jobagent/prefilter.py` | no | title include/exclude, remote/India location, max age |
| Build + check | `jobagent/build.py` | no | LaTeX compile + 1 page + education block unchanged (hard); text layer, placeholders, keyword coverage (advisory warnings) |
| Reports | `jobagent/reports.py`, `jobagent/export.py` | no | ntfy summary/digest, MANUAL_TODAY.md, tracker.xlsx (Pipeline / Summary / Filtered out) |
| Scheduler | `jobagent/daemon.py` | no | tick loop, usage-limit backoff, quiet hours, lock file |

## Why the summaries are a script, not an agent

You asked for one agent to own notifications. The orchestrator owns the state
(it moves every listing through the ledger), and the summary is a pure read of
that state, so a script sends it. That costs zero Claude usage, so the summary
can go out every two hours without eating into the budget for tailoring.

## Truthfulness, by construction

1. `/setup` extracts every claim into `profile/facts.yaml` with evidence; the human
   approves each (all current facts are pre-approved).
2. CV tailoring never rewrites resume wording: it only selects which project entries
   appear (copied verbatim from the approved master into `<app_dir>/projects.tex`), so
   every bullet shown is already an approved fact. No per-bullet `% facts:` tag needed.
3. `jobagent check` still fails a CV that does not compile, spills past one page, or
   changes the education block; other findings (ATS text, placeholders, keyword
   coverage) are advisory warnings, never blockers. We would rather apply and clarify
   a gap with the recruiter than hold an application back.
4. The reviewer (a different agent that didn't write it) checks that the cover letter
   and answers - the only newly written prose - do not exceed the facts.

## Statuses

See CLAUDE.md. Human statuses (`applied`, `assessment`, `interview`, `offer`,
`rejected`, `withdrawn`) are set with `jobagent mark`.

## Channels

- `job`: one application per listing, fully tailored.
- `expert_platform`: Mercor-style. One profile per platform, so no per-listing CV;
  speed matters (listings fill first-come), so new matches trigger an instant alert
  and a short apply.md.

## Known gaps to refine with the orchestrator

- **What was tested before handover:** the ledger, prefilter, CV checks (one page,
  education block, fact ids, placeholders), spreadsheet, MANUAL_TODAY.md, summaries
  and one scheduler tick, on a dummy resume. The four GitHub internship lists were
  fetched live and parsed (about 4,400 rows). Almost all of them were US/Canada-only
  and were filtered out without using any AI. Expect India-eligible remote roles to
  come mainly from HN, the remote boards, expert platforms and your manual lane.
- HN, remote boards, ATS boards and ntfy could not be reached from the build
  environment, so they are untested. Most source URLs and formats are marked `verified: false`; run
  `python3 -m jobagent sources --test` on your machine first and let the scout fix
  the failures.
- Platform listing pages (Mercor, micro1) may be rendered by JavaScript; if so the
  pagewatch fetcher sees 0 links. Options: the scout finds the JSON endpoint the page
  calls, or add a Playwright-based fetcher, or keep them in the manual lane.
- No form auto-fill, by design (account bans, and AI interviews must be you).
- Gemini Ultra is not wired in. Possible later use: long-context checks of many JDs
  at once, or a second opinion in review. Not needed for v1.
- tracker.xlsx is local. If you want it on your phone, sync the repo folder with
  Google Drive / OneDrive, or add a Google Sheets export later.
