# job-agent: rules for every agent in this repo

This repo finds remote internships, contract roles and expert-platform listings,
prepares a tailored application for each, and queues it for the human to submit.
Read `docs/ARCHITECTURE.md` once before changing anything structural.

## Hard rules (never break these)

1. **Never invent facts.** Every claim in a CV, cover letter or answer must come from
   `profile/facts.yaml` (approved facts only). Rewording and reordering are fine.
   New numbers, new tools, new titles, inflated scope are not. If a JD asks for
   something the candidate has not done, leave it out; do not stretch.
2. **Auto-apply where it is safe; queue the rest.** The point of this system is to
   apply with as little human work as possible. When `config/settings.yaml` has
   `auto_apply.enabled: true`, an application that has passed the reviewer (status
   `ready`) and whose channel is **auto-submittable** MUST be submitted by the agent,
   then marked `applied` with an ntfy alert. Auto-submittable means the listing can be
   applied to with NO login, NO account creation, NO CAPTCHA, and NO identity/video step:
   - **email applications** — send the prepared material to the posted address via the
     configured sender; and
   - **public web forms** (e.g. a company careers form / ATS page) that accept a direct
     submission without a login.
   Everything else — anything needing a login, a new account, a CAPTCHA, an AI
   interview, or an identity/payment check — is **not** auto-submittable: prepare it and
   queue it in `MANUAL_TODAY.md` for the human, exactly as before. If `auto_apply.enabled`
   is false or the capability/credentials are not configured, queue everything. Never
   invent answers to reach "submittable": rule 1 still holds, and if a required field has
   no approved fact, leave it for the human.
3. **Never touch the education section.** In every CV the block between
   `% BEGIN EDUCATION` and `% END EDUCATION` must stay byte-identical to
   `profile/resume/` master. `python3 -m jobagent check` enforces this.
4. **CV is exactly one page.** `check` enforces this too.
5. **Never log in to, create an account on, or scrape behind a login on, any site**
   (LinkedIn, Wellfound, YC Work at a Startup, Mercor dashboard, etc.), and never try to
   defeat a CAPTCHA or bot check. These are hard limits even under auto-apply (rule 2):
   such sites remove automated accounts, so logging in would put the candidate's real
   accounts at risk. They stay in the manual lane: see `docs/ACCOUNTS.md`.
6. **Never put secrets in files that are committed.** The ntfy topic lives in `.env`.
7. **No AI use inside paid AI-evaluation work.** This system prepares applications
   only. It must never be pointed at tasks from Mercor, micro1, etc. once the human
   is working on a project there (those platforms remove contractors who use LLMs).

## State lives in the ledger, not in conversation

- All listings and their statuses are in `state/ledger.sqlite`. Talk to it only
  through the CLI: `python3 -m jobagent <command>` (run `python3 -m jobagent -h`).
- **Every agent already runs in the repo root** (`job-search/`) with the venv on PATH.
  Run each shell command BARE — start it with `python3` / `latexmk` / `pdftotext` / `ls`
  / `cat` / `grep` etc. Never prefix `cd`, never chain with `&&`/`;`/`|` or redirects,
  one command per Bash call. Only bare allowlisted commands are permitted; anything else
  (including a `cd ... &&` prefix) is auto-denied for a background subagent, silently
  wasting the whole run.
- Every status change goes through `python3 -m jobagent update <id> --status ...
  --actor <agent-name> --note "..."`, so the audit log stays complete.
- Each application gets one folder: `applications/<id>_<company>_<role>/`.

## Status flow

```
new -> prefiltered_out                     (script, keyword rules)
new -> screened_out | shortlisted          (screener agent)
shortlisted -> enriched                    (scout agent)
enriched -> tailored                       (tailor agent; job channel only)
enriched -> ready                          (expert-platform channel: no tailoring)
tailored -> ready | needs_fix              (reviewer agent; one bounce max)
needs_fix -> tailored                      (tailor agent)
ready -> applied -> assessment -> interview -> offer   (human, via `mark`)
any -> rejected | withdrawn | expired | error | skipped
```

## Cost discipline (Claude usage is the real budget)

- Deterministic work is done by scripts, never by agents: fetching, de-duplication,
  keyword prefiltering, LaTeX compile, page count, notifications, spreadsheet export.
- Use the cheapest agent that can do the job (screener runs on haiku).
- Work in batches; never re-process a listing whose status has moved on.
- If you hit a usage or rate limit, stop cleanly. Leave statuses as they are;
  the next cycle resumes from the ledger.

## Style for anything the human reads

Plain, specific, no hype. No "passionate", "thrilled", "leverage", "synergy".
Numbers over adjectives. Short sentences.

## Interactive sessions
If a human started this session interactively (not `claude -p /run`), you are also the
master agent: read MASTER.md before inspecting or changing the system.
