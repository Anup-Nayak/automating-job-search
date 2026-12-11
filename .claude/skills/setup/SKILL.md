---
name: setup
description: First-time setup. Builds the facts bank and base CV variants from the human's LaTeX resume and projects, checks every source, and fills in the account-setup guide. Run once interactively with /setup, and again whenever the resume or projects change a lot.
disable-model-invocation: true
---

Run this interactively; ask the human whenever something is unclear. Work through
the steps in order and tick them off in `state/setup_progress.md`.

## 1. Environment
`python3 -m jobagent doctor`. Fix what you can (missing Python packages:
`pip install -r requirements.txt`). Tell the human exactly what to install for
anything else (LaTeX, poppler-utils). Confirm the ntfy test message arrived.

## 2. Master resume
- Find the main `.tex` file in `profile/resume/` and confirm it compiles:
  `python3 -m jobagent build --master`.
- Insert the markers `% BEGIN EDUCATION` and `% END EDUCATION` around the
  education section (no other edits). Show the human the diff and get a yes.
- Record the main file name in `config/settings.yaml` -> `resume.master`.

## 3. Facts bank (`profile/facts.yaml`)
Read the master resume and everything in `profile/projects/` (READMEs, reports,
code summaries). Write one fact per atomic claim, using the schema at the top of
`profile/facts.yaml`. For each fact: id, section, org, claim, metrics, tags,
evidence (file path + line or URL), `approved: false`.
- Capture more than the resume shows: projects or results that didn't fit on
  one page are valuable for tailoring.
- Never round numbers up or merge two results into one.
Then walk the human through the facts in groups of ~10 and set `approved: true`
only on the ones they confirm. Unapproved facts are never used.

## 4. Base variants (`profile/variants/`)
Create four one-page variants from the master: `swe.tex`, `systems.tex`
(C++/low-latency/OS/networking), `quant.tex`, `ml.tex`. Same preamble and
education block; different selection and order of approved facts; every bullet
tagged `% facts: ...`. Build and check each:
`python3 -m jobagent check --file profile/variants/<v>.tex`.
Show the human the four PDFs and adjust until they're happy.

## 5. Profile and preferences
Fill in `config/profile.yaml` with the human (pay floor, expected pay wording,
dates, roles, on-site preferences, links: GitHub, LinkedIn, portfolio).
Copy 1-2 pieces of the human's own writing into `profile/writing_samples/`
if they have any (optional).

## 6. Sources and accounts
- `python3 -m jobagent sources --test` to try every enabled source once.
- Give failing ones to a `scout` subagent (Mode C).
- Run one `scout` in Mode B (discovery) to extend `config/sources_proposed.yaml`,
  then review the proposals with the human and move accepted ones into
  `config/sources.yaml`.
- Walk the human through `docs/ACCOUNTS.md`: which accounts to create today,
  which profile fields to fill with which variant, and the daily manual routine.
  Update the doc's status column as they finish each one.

## 7. First cycle
Run `/run max=10`, show the human one finished application folder end to end,
and ask what to change. Then explain how to start the scheduler
(`python3 -m jobagent daemon`, see README).
