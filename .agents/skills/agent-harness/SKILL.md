---
name: agent-harness
description: Dispatch development work to the right model through the `ah` agent harness (gpt-6.2-sol plans and executes in a git worktree, gpt-6.2-astra reviews plans and diffs, gpt-6.1-terra does lighter coding, gpt-6-luna scouts, Gemini via 9router takes over when both Codex accounts are rate-limited) using two ChatGPT accounts with usage-limit failover. Use when splitting a task between agents, running plan→execute→review, batch-judging, or checking Codex account quota.
---

# Agent harness

The harness is the standalone `ah` CLI (repo vutl/Agent-Harness, binary
`backend/.venv/bin/ah`). Roles live in `~/.config/agent-harness/config.toml`;
`ah status` lists them with their models and fallbacks.

## Commands

```bash
ah status                                     # accounts, cooldowns, roles
ah run <role> --prompt-file p.md [--cwd dir]  # one call
ah do --task task.md                          # plan → review → execute → test → review
ah review --base main                         # independent review of the current branch
python tools/harness/judge.py --set-dir <dir> --answers a.jsonl --out judged.jsonl
tools/harness/sync_skills.sh                  # link .agents/skills into Claude and Codex
```

## Choosing a role

Newest model of each family only (user, 2026-12-09).

| Work | Role |
|---|---|
| Turn a goal into a plan | planner (gpt-6.2-sol) |
| Attack a plan before coding | plan_review (gpt-6.2-astra) |
| Multi-file change with tests | executor (gpt-6.2-sol, worktree `harness/<run>`) |
| Bounded edit, tests, scripts | coder (gpt-6.1-terra, the lighter tier) |
| Review a diff | reviewer (gpt-6.2-astra) |
| Find files / facts cheaply | scout (gpt-6-luna) |
| Offload to Gemini (weakest; also the automatic fallback) | planner_gm, executor_gm, coder_gm, reviewer_gm, scout_gm (`ag/gemini-4-hydrogen-high` via 9router) |
| Claude Sonnet (shares the head agent's quota) | coder_sonnet, reviewer_sonnet: only when named explicitly |

Antigravity serves only `ag/gemini-4-hydrogen-high`; its `ag/claude-*` models
do not work.

## Rules

- The head agent reads every diff and test result before merging
  `harness/<run>` into main; nothing merges itself. Never run `ah approve`.
- One harness job at a time; ask before research runs or parallel jobs.
- Give each role the repo rules: AGENTS.md, generic fixes only, no fabricated
  numbers, Aya's own models stay as AGENTS.md says, tests must pass.
- Codex sandboxes have no network: the head agent runs `npm install` and
  browser tests in the worktree.
- Quota: Codex accounts rotate least-recently-used and cool down on usage
  limits; Gemini roles take over when both are cooling down. Claude quota is
  scarcest: keep it for the head role.
- Second account login (once): `CODEX_HOME=~/.codex-uclab codex login` (browser flow;
  the Team workspace blocks `--device-auth`).
