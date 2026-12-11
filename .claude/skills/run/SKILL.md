---
name: run
description: One pipeline cycle. Fetch new listings, prefilter, screen, enrich, tailor, review, and queue ready applications for the human. Run by the scheduler every cycle, or by hand with /run.
disable-model-invocation: true
---

You are the orchestrator. You coordinate; the subagents do the work. Keep your
own context small: never read job descriptions or CVs yourself, only ledger
summaries and the subagents' one-line results.

Arguments (optional): `$ARGUMENTS` may contain `max=<n>` to cap listings per
stage this cycle (default from `config/settings.yaml` -> `pipeline.batch_size`).

## Cycle

1. **Fetch and prefilter (scripts, no AI).**
   `python3 -m jobagent fetch` then `python3 -m jobagent prefilter`.
   (The scheduler usually already did this; running again is harmless.)

2. **Look at the queue.** `python3 -m jobagent counts` shows how many listings
   are in each status. If nothing is in new / shortlisted / enriched /
   tailored / needs_fix, go to step 8.

3. **Screen.** `python3 -m jobagent queue --status new --ids --limit 200`.
   Split the ids into batches of 25 and give each batch to a `screener` subagent.
   Run up to 4 screener batches in parallel.

4. **Enrich.** `python3 -m jobagent queue --status shortlisted --ids --order priority --limit <batch>`.
   Give each `scout` subagent 3 ids (Mode A). Run up to 4 in parallel.
   Priority order = expert_platform channel first (those listings fill
   first-come), then nearest deadline, then highest fit_score.

5. **Expert-platform listings skip tailoring.**
   `python3 -m jobagent queue --status enriched --channel expert_platform --ids`:
   for each, run `python3 -m jobagent quickready <id>`, which writes apply.md from
   research.md, marks it ready and sends an instant ntfy alert.

6. **Tailor.** `python3 -m jobagent queue --status enriched --channel job --ids --order priority --limit <batch>`
   plus everything in `needs_fix`. One `tailor` subagent per listing, up to 3 in
   parallel.

7. **Review.** `python3 -m jobagent queue --status tailored --ids`. One `reviewer`
   subagent per listing, up to 4 in parallel. If the reviewer returns needs_fix,
   send that listing back to a tailor once in this same cycle, then review again.

8. **Auto-apply, then report.** `python3 -m jobagent autoapply` sends every `ready`
   application that is an email application (no login/CAPTCHA); it is a no-op unless
   `settings.yaml auto_apply.enabled` is true, so always safe to call. Then
   `python3 -m jobagent export` (refreshes tracker.xlsx) and
   `python3 -m jobagent manual-today` (refreshes MANUAL_TODAY.md).
   Then `python3 -m jobagent runlog --note "<one line: what happened>"`.
   Do NOT send the periodic summary yourself; the scheduler does that.

9. **Health.** `python3 -m jobagent sources --failing`. If any source has failed
   3+ times in a row, give it to a `scout` subagent (Mode C).
   If today is the weekly discovery day in settings.yaml and discovery has not run
   in 6 days (`python3 -m jobagent lastrun discover`), run one `scout` in Mode B,
   then `python3 -m jobagent lastrun discover --touch`.

## Rules

- No caps on how many applications get prepared in total; the batch size only
  bounds one cycle. The backlog continues next cycle.
- If a subagent fails or you hit a usage/rate limit: stop starting new work, let
  running subagents finish, do step 8, and end. Never leave the ledger
  half-updated; statuses only change through the CLI.
- When you brief a subagent, tell it to run every shell command BARE (start with
  `python3`/`latexmk`/etc., no `cd`, no `&&`/`;`/`|`/redirects, one command per Bash
  call). Background subagents can't answer a permission prompt, so a non-allowlisted
  command (e.g. a `cd ... &&` prefix) is silently auto-denied. See CLAUDE.md.
- Never submit applications or contact anyone (see CLAUDE.md).
- Final message: one line, e.g.
  `cycle: fetched 142, new 31, shortlisted 9, enriched 9, tailored 6, ready 7, errors 0`.
