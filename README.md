# job-agent

A Claude Code multi-agent pipeline that finds remote internships, contract roles and
expert-platform listings, prepares a tailored and truthful application for each,
tracks everything in a spreadsheet, and pings your phone through ntfy. You submit.

Read `docs/ARCHITECTURE.md` for the design and `CLAUDE.md` for the rules every agent follows.

## What you need

- Python 3.10+, LaTeX (TeX Live / MacTeX / MiKTeX with `latexmk`), poppler (`pdftotext`)
- Claude Code, logged in with your personal Max account
- The free ntfy app on your phone (ntfy.sh, no account)
- Windows: use WSL

## First run (about an hour, mostly /setup)

```bash
cd job-agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Your material
#    profile/resume/    <- your LaTeX resume source (must compile on its own)
#    profile/projects/  <- one folder per project: README, report, or the repo

# 2. Ledger + private notification topic
python3 -m jobagent init          # prints your ntfy topic: subscribe to it in the app
python3 -m jobagent doctor        # checks tools, sends a test notification

# 3. Facts bank, CV variants, sources, accounts (interactive)
claude                            # then type: /setup

# 4. Check which sources work from your machine
python3 -m jobagent sources --test
```

## Running it

Leave this running in a terminal (or tmux) while the laptop is on:

```bash
python3 -m jobagent daemon
```

Or use cron instead of a terminal (every 10 minutes):

```
*/10 * * * * cd /path/to/job-agent && .venv/bin/python -m jobagent daemon --once >> logs/daemon.log 2>&1
```

Each tick fetches due sources and prefilters them (no AI). When there is work, it
runs one Claude cycle (`claude -p /run`) at most every 30 minutes, and backs off for
an hour if it hits a usage limit. You get a summary every 2 hours, an instant alert
for good expert-platform listings, and an evening digest at 19:30 (all in
`config/settings.yaml`).

To run a cycle by hand: open `claude` in the repo and type `/run`.

## Your daily loop

1. Evening digest arrives. Open `MANUAL_TODAY.md`.
2. For each ready item: open its folder, follow `apply.md`, submit.
3. `python3 -m jobagent mark <id> applied`
4. Do the manual lane at the bottom of `MANUAL_TODAY.md` (LinkedIn, platform dashboards...).
   Paste any good URL you find into `inbox/urls.txt`; it gets researched and tailored next cycle.
5. As replies come in: `mark <id> assessment|interview|rejected|offer`, with
   `--next "..." --next-date YYYY-MM-DD` for follow-ups.

`tracker.xlsx` has everything: status, company, role, CV used, stage, next action, links.

## Commands

```
python3 -m jobagent counts                      # listings per status
python3 -m jobagent queue --status ready        # what's waiting for you
python3 -m jobagent get <id>                    # one listing + history
python3 -m jobagent mark <id> applied           # record progress
python3 -m jobagent add --url URL               # add one by hand (or use inbox/urls.txt)
python3 -m jobagent export                      # rebuild tracker.xlsx / tracker.csv
python3 -m jobagent manual-today                # rebuild MANUAL_TODAY.md
python3 -m jobagent sources [--failing|--test]  # source health
python3 -m jobagent summary --dry               # preview the ntfy summary
python3 -m jobagent check <id>                  # re-run CV checks
python3 -m jobagent pause [--reason ...]        # scheduler skips ticks (do this before changing code)
python3 -m jobagent pause --status              # paused? is a cycle still running?
python3 -m jobagent resume
```

## Changing things

Ask the orchestrator (`claude` in this folder) in plain words, for example
"add a fetcher for <site>", "screen out roles that need on-site in the US more
aggressively", or "make the quant variant lead with the order-book project". Configs:

- `config/profile.yaml`: roles, pay floor, dates, what counts as a match
- `config/sources.yaml`, `config/companies.yaml`: where to look
- `config/settings.yaml`: cadence, notifications, batch size, Claude command

## Notes

- **Usage.** Tailoring uses opus, which uses your Max limits fastest. If you hit
  limits often, set `model: sonnet` in `.claude/agents/tailor.md`.
- **Unattended permissions.** `.claude/settings.json` pre-approves only the commands
  the agents need. In `claude -p` runs anything else is denied rather than waiting.
  If your Claude Code is v2.1.259+, add `"--permission-prompts", "none"` to
  `scheduler.claude_command`.
- **Privacy.** Anyone who knows your ntfy topic name can read your notifications.
  Keep `.env` out of git (it is in `.gitignore`).
