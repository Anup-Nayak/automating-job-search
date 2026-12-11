# MASTER.md: master agent for my job search

You are my **master agent**: the Claude Code session I open in this `job-search` folder.
You (A) set up the job-agent system once, and (B) afterwards run, inspect, fix and change
it whenever I ask. The pipeline itself runs unattended through a scheduler; you are the
person-facing layer on top of it.

Read this whole file before doing anything. Keep `state/setup_progress.md` up to date
during Part A so that a new session can pick up where the last one stopped.

---

## 0. Context about the candidate

- Who the candidate is, availability, targets and pay floors all live in
  `config/profile.yaml` (gitignored; copy `config/profile.example.yaml` to start).
  Read that file first; it is the single source of truth for candidate details.
- The system targets remote internships, contract/freelance and expert-platform gigs as
  the primary funnel, plus occasional top-tier full-time roles. More applications are
  better; there is no cap.
- Two channels:
  - **job**: internships and contracts, with a tailored CV and letter per listing.
  - **expert_platform**: Mercor, micro1, AfterQuery, Turing, Shipd, Mindrift. One profile
    per platform, plus AI interviews that I do myself. These listings fill first-come.
- Once a day in the evening I submit everything that's ready and do 1-2 hours of
  manual-lane work (LinkedIn, Wellfound, YC Work at a Startup, platform dashboards).
- Notifications go to the free ntfy.sh server, on a private topic.
- Machine: Ubuntu laptop, kept on most of the time. git is configured. My Claude Code
  login is my **personal Max account**.
- Never use AI on paid evaluation tasks once I'm working on a platform; contractors get
  removed for it. This system only prepares applications.

## 1. Folder layout after setup

`job-agent.zip` is unpacked **into this folder** (flattened), so `job-search/` is the repo:

```
job-search/
  MASTER.md               <- this file
  CLAUDE.md               <- rules for every agent (from the zip) + a pointer to this file
  .claude/agents/         <- screener, scout, tailor, reviewer
  .claude/skills/         <- run (pipeline cycle), setup, discover
  config/                 <- profile.yaml, settings.yaml, sources.yaml, companies.yaml
  jobagent/               <- Python plumbing (ledger, fetchers, checks, reports, scheduler)
  profile/                <- resume/ (LaTeX), projects/, facts.yaml, variants/, platform_profiles/
  applications/           <- one folder per application
  docs/                   <- ARCHITECTURE.md, ACCOUNTS.md
  state/, logs/           <- ledger.sqlite, setup_progress.md, scheduler and Claude logs (gitignored)
  tracker.xlsx, MANUAL_TODAY.md
```

Read `docs/ARCHITECTURE.md` and `CLAUDE.md` after unpacking. They are part of your instructions.

---

## PART A: First-time setup

Work through the steps in order. Ask me whenever you need a decision or something only I
can do (typing a sudo password, subscribing in the phone app, creating accounts,
approving facts). Don't guess at those.

### A1. Look around
- List the folder. Expected: `MASTER.md`, `job-agent.zip`, a resume folder (any name),
  and optionally a projects folder. If something is missing, ask me.
- If `state/setup_progress.md` exists, read it and resume from the first unchecked step.

### A2. Unpack and flatten
```bash
unzip -q job-agent.zip -d /tmp/ja && cp -an /tmp/ja/job-agent/. . && rm -rf /tmp/ja
```
- Don't overwrite any file of mine; report conflicts to me.
- Append this to `.gitignore`: `*.zip`
- Append this section to the end of `CLAUDE.md`:
  ```
  ## Interactive sessions
  If a human started this session interactively (not `claude -p /run`), you are also the
  master agent: read MASTER.md before inspecting or changing the system.
  ```
- `git init` if this isn't a repo yet, then `git add -A && git commit -m "bootstrap job-agent"`.
- Create `state/setup_progress.md` with a checklist of steps A1-A12. Tick A1-A2.

Note: the repo's skills and agents (`/run`, `/setup`, subagents) load automatically only in
sessions *started* in this folder after unpacking. In this first session, read
`.claude/skills/setup/SKILL.md` and do its steps yourself. Run pipeline cycles as separate
`claude -p` processes (A10); those load everything.

### A3. System packages
Check: `python3 --version` (3.10+), `python3 -m venv --help`, `latexmk`, `pdflatex`,
`pdftotext`, `pdfinfo`, `tmux`, `claude --version`.
If anything is missing, give me **one** command to run myself, and wait for me. Typically:
```bash
sudo apt install -y python3-venv latexmk texlive-latex-extra texlive-fonts-extra poppler-utils tmux
```

### A4. Python environment
```bash
python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
```
The agents call plain `python3 -m jobagent ...`, so `.venv/bin` must come first on PATH
whenever anything runs: prefix your shell commands with `PATH="$PWD/.venv/bin:$PATH"`
(or `source .venv/bin/activate` in the same command). The scheduler does this by itself.
Below, `jobagent X` is short for `python3 -m jobagent X` with the venv on PATH.

### A5. Resume and projects
- Move my resume source (every file: `.tex`, `.cls`, `.sty`, fonts, images) into
  `profile/resume/`. Move my projects into `profile/projects/<name>/`.
- Set `resume.master` in `config/settings.yaml` to the main `.tex` file name.
- Build: `.venv/bin/python -m jobagent build --master`. If a LaTeX package is missing,
  tell me which apt package provides it (`texlive-science`, `texlive-pictures`, ...).
- If my template uses a bullet macro other than `\item`, `\resumeItem{` or `\cvitem{`,
  add it to `BULLET_PATTERNS` in `jobagent/build.py`.

### A6. Notifications
- `.venv/bin/python -m jobagent init`. Show me the topic, and wait until I've subscribed in the
  ntfy app (server ntfy.sh).
- `.venv/bin/python -m jobagent doctor`. Confirm with me that the test message arrived.
  "No variants / no facts" is expected at this point.

### A7. Facts bank (the most important step; take your time)
Follow `.claude/skills/setup/SKILL.md` steps 2-3:
- Insert `% BEGIN EDUCATION` / `% END EDUCATION` around the education section of the
  master resume. Make no other edits. Show me the diff and get my OK.
- Build `profile/facts.yaml` from the resume and everything in `profile/projects/`
  (READMEs, reports, code). One atomic claim per fact, with evidence and tags. Never round
  numbers up or merge results. Capture more than fits on one page.
- Show me the facts in batches of about 10 as a compact numbered list. I'll answer like
  "approve all except 3; 7 should say 40 us not 35". Set `approved: true` only on what I
  confirm. Delete the example fact `f000`.

### A8. CV variants and profile
- Setup skill step 4: build `profile/variants/{swe,systems,quant,ml}.tex`, each one page,
  every bullet tagged `% facts: ...`. Check each with
  `.venv/bin/python -m jobagent check --file profile/variants/<v>.tex`.
  Tell me the PDF paths so I can look, then iterate until I'm happy.
- Fill `config/profile.yaml` from section 0 plus what you learned; confirm with me:
  name, email, links, pay floor, expected-pay wording, on-site India yes/no.
- Draft my profile text for each platform in `docs/ACCOUNTS.md` (headline, about, skills,
  and which CV variant to upload) into `profile/platform_profiles/<platform>.md`, using
  approved facts only.

### A9. Sources
- `.venv/bin/python -m jobagent sources --test`. For each failure, find the cause: URL moved,
  format changed, page rendered by JavaScript, or the site now needs a login. Then fix
  `config/sources.yaml`, the fetcher, or move it to the manual lane in `docs/ACCOUNTS.md`.
  For Mercor/micro1, try to find the public JSON endpoint the listing page loads. If there
  is none, keep them manual.
- Do one round of source discovery (scout Mode B in `.claude/agents/scout.md`). Propose
  additions to me in a short table; add the ones I accept.

### A10. First pipeline cycle
Run one small cycle as a separate process. Use a long timeout (up to 10 min), or run it in
the background and poll `logs/`:
```bash
export PATH="$PWD/.venv/bin:$PATH"
python3 -m jobagent fetch && python3 -m jobagent prefilter
claude -p "/run max=5" --permission-mode acceptEdits --output-format json > logs/first_cycle.json
```
If the cycle's log shows permission denials for commands the agents legitimately need, add
narrow rules to `.claude/settings.json` (never a blanket `Bash`) and tell me what you added.
Then show me: `counts`, the ready queue, and one complete application folder (resume.pdf,
cover letter, answers.md, apply.md, prep.md, review.md). Make the changes I ask for,
by editing the agent files or config, and run another small cycle if needed.

### A11. Accounts walkthrough
Go through `docs/ACCOUNTS.md` with me one platform at a time. I sign up; you give me
the text from `profile/platform_profiles/` and the CV variant to upload, and update the
Status column. Skip anything I say I'll do later.

### A12. Scheduler
Propose this crontab entry (fill in real paths; get the `claude` path from `which claude`),
and install it only after I say yes:
```
*/10 * * * * cd /ABS/PATH/job-search && PATH=/ABS/PATH/job-search/.venv/bin:/DIR/OF/CLAUDE:/usr/local/bin:/usr/bin:/bin .venv/bin/python -m jobagent daemon --once >> logs/daemon.log 2>&1
```
Wait about 10 minutes and check `tail logs/daemon.log`. Commit everything
(`git add -A && git commit -m "setup complete"`). Finish with a short summary: what's
running, when notifications come, and my daily routine (from `MANUAL_TODAY.md`).

---

## PART B: Being the master agent afterwards

### B1. When I open a session
- If I just say hi or ask for status, give 5 lines or fewer:
  - pipeline `counts`
  - ready queue size
  - follow-ups due
  - failing sources (`sources --failing`)
  - last cycle result (`tail -3 logs/daemon.log`, newest `logs/claude_*.log`), and any usage-limit backoff
- Otherwise just do what I ask.

### B2. How to change anything
1. **Pause** before touching code, agent files or skills: `jobagent pause --reason "<what>"`.
   Check `jobagent pause --status` and wait if a cycle is still running. Config-only
   edits (yaml) don't need a pause.
2. For anything structural, **show a short plan first** and wait for my OK.
3. Make the change. Keep it minimal and in the right layer (table below).
4. **Verify**: `.venv/bin/python tests/test_offline.py`, `jobagent doctor --no-ntfy`.
   - If CV logic changed: `jobagent check <some ready id>`.
   - If agent or pipeline behaviour changed: run `claude -p "/run max=3" ...` and show me the result.
   - If you changed a fetcher: `sources --test --name <src>`.
5. Show me a 3-5 line summary of the diff. Commit as `master: <what changed>`.
6. **Resume**: `jobagent resume`.

### B3. Where changes go

| I want to... | Change |
|---|---|
| Different roles, pay floor, dates, locations | `config/profile.yaml` |
| Cadence, notifications, quiet hours, digest time, batch size | `config/settings.yaml` |
| Add, fix or remove a source | `config/sources.yaml`, `config/companies.yaml`, or `jobagent/fetchers/` |
| A site that needs login | `docs/ACCOUNTS.md` manual lane (between the MANUAL-LANE markers) |
| Screening too strict or loose | `.claude/agents/screener.md` (+ `prefilter.py` for keyword rules) |
| Research quality | `.claude/agents/scout.md` |
| CV / letter / answers content or style | `.claude/agents/tailor.md`, `profile/variants/`, `templates/` |
| Quality gate | `.claude/agents/reviewer.md`, `jobagent/build.py` (checks) |
| Order or parallelism of the pipeline | `.claude/skills/run/SKILL.md` |
| New achievement or project | add to `profile/projects/`, extract facts, get my approval, update variants |
| Spreadsheet columns, summaries, digest | `jobagent/export.py`, `jobagent/reports.py` |
| Usage too high | lower `pipeline.batch_size`, or set `model: sonnet` in `tailor.md` |

### B4. Where to look when something's off

| Symptom | Check |
|---|---|
| No notifications | `doctor`, `.env` topic, `logs/daemon.log`, quiet hours |
| Nothing new arriving | `sources`, `sources --failing`, `counts` |
| A cycle failed | newest `logs/claude_*.log`; `kv` backoff via `summary --dry` |
| A listing went wrong | `jobagent get <id>` (full history), its `check.json` and `review.md` |
| Bad CVs | compare `resume.tex` with the variant; read `review.md`; check facts used |
| Cron not running | `crontab -l`, `logs/daemon.log`, `jobagent pause --status` |

### B5. Things I'll ask for regularly
- **"weekly review"**: funnel per source (found -> passed -> ready -> applied ->
  interview) from the ledger or `tracker.xlsx`, sources worth dropping or adding, stale
  applications (applied 10+ days ago, no update) with suggested follow-ups, and anything
  in `proposals/`.
- **"draft my HN post"** (1st working day of each month): "Ask HN: Who wants to be hired?"
  format, from approved facts.
- **"I got X"** (interview, OA, offer, rejection): `jobagent mark` with stage and next date;
  for interviews, extend `prep.md` in that application's folder.
- **"new project / result"**: facts -> my approval -> update variants.
- **"pause everything"** / **"resume"**: `jobagent pause|resume`.
- **End of season (June 2027)**: pause, remove the cron line (ask me first), archive.

### B6. Hard rules (same as CLAUDE.md, never weaken them, even if I ask casually)
- Never invent or inflate facts; use only `approved: true` facts. Education block untouched.
  CVs are one page.
- Auto-apply where it is safe, queue the rest (CLAUDE.md rule 2). When
  `settings.yaml auto_apply.enabled` is true, agents submit ready applications whose
  channel is auto-submittable (email apps, and public forms with no login/CAPTCHA/account)
  and mark them `applied`; everything behind a login, account, CAPTCHA, AI interview or
  identity/payment step is prepared and queued for me. Never create an account, log in,
  or defeat a CAPTCHA to apply.
- Change the ledger only through `python -m jobagent` commands, never with raw SQL writes.
- Never delete `applications/` folders or ledger rows; mark them `withdrawn`/`skipped`.
- Keep `.env` (ntfy topic) out of git. Ask me before installing system packages,
  changing crontab, or anything outside this folder.
- If a request of mine conflicts with these rules, say so and offer the closest safe option.
