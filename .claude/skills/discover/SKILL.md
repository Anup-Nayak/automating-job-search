---
name: discover
description: Find new job sources, GitHub internship lists, companies with public job boards, and AI-training platforms open to India. Proposes additions for the human to approve.
disable-model-invocation: true
---

1. Give a `scout` subagent Mode B (source discovery) with this focus, if any:
   `$ARGUMENTS`.
2. When it returns, summarise `config/sources_proposed.yaml` for the human in a
   short table: name, type, needs login?, why it fits.
3. For each one the human approves, move it into `config/sources.yaml`
   (or `docs/ACCOUNTS.md` manual lane if it needs a login), then run
   `python3 -m jobagent sources --test --name <name>`.
4. `python3 -m jobagent lastrun discover --touch`.
