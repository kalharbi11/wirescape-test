<!-- SPDX-License-Identifier: GPL-3.0-only -->
# Agent loop (lab Architect ruling A165, 2026-11-30)

wirescape-test work runs without a person driving it. A person or the lab Architect files an issue with a
task block and the label `agent/queued`. The loop builds it, tests it in CI, reviews it in a separate job
(so a separate agent session) and squash-merges it, following `AGENTS.md`. Nothing changes in the lab.

## Pieces
| File | What it does |
|---|---|
| `tools/agent/loop.py` | The tick: a pure `decide(snapshot, config, now)` plus thin REST I/O. Tests: `python -m unittest discover -s tools/agent/tests` |
| `tools/agent/job.py` | `prompt` (prepare job, read token) and `publish` (write token, main's code) steps of `agent-job.yml` |
| `tools/agent/config.json` | `slots`, `max_jobs_per_day`, `max_fix_rounds`, `trusted_logins`, `serial_paths`, model per tier, `paused` |
| `tools/agent/prompts/{build,fix,review}.md` | Builder, fixer and reviewer instructions |
| `.github/workflows/agent-tick.yml` | Every 15 min (minutes 7, 22, 37, 52), on dispatch, `issues: labeled/closed`, `pull_request: closed`. Runs `loop.py` only |
| `.github/workflows/agent-job.yml` | `prepare` → `model` (contents: read, no GitHub token) → `publish` |

## Task block (in the issue body)
```
<!-- agent-task
tier: standard            # light | standard | heavy
paths: modules/delay/**, modules/README.md
depends: #62              # optional; wirescape-test issue numbers
-->
```
An issue without a valid block, or not filed and queued by a `trusted_logins` login, gets one comment
saying why and is otherwise ignored.

## Rules, in order, every tick
1. `paused` in config, or `agent/paused` on the open issue `Agent loop`: only the board is updated.
2. Release: `agent/queued` + valid block + every `depends` closed → `agent/ready`.
3. Start: while running jobs < `slots` and today's jobs < `max_jobs_per_day` (New York date), the oldest
   ready issue whose `paths` overlap no open agent PR and no running job (serial paths: one at a time) is
   dispatched (`mode=build`), labelled `agent/in-progress` and claimed in a comment.
4. CI: an open `agent/*` PR without a T0 or T1 run at its exact head gets one dispatched.
5. Review: T0 and T1 green at the head and no bot review naming it → `mode=review`.
6. Merge: the latest bot review is `Reviewed <sha7>: ok` for the head, T0 and T1 green there → squash-merge
   with the issue's title; the issue is closed with the merge sha. Docs-only PRs (`*.md`) need only the review.
7. Fix: red T0/T1, or `Changes requested <sha7>` for the head → `mode=fix`, counted by `fix-round/N`. After
   `max_fix_rounds`, or when a fix or review job already ran on that head and changed nothing, the PR gets
   `needs/architect` and a link to the first failing job, and the loop stops touching it.
8. A build job that ended without a PR → `agent/blocked` and the run link. Never retried automatically.
9. Board: the issue `Agent loop` (created if missing) lists ready, in progress, PRs, blocked and jobs today.

## Safety
- The model job holds `contents: read` only and no GitHub token in its environment. As in lab
  `agent-build.yml`, Claude Code runs as an unprivileged `agent` user (no sudo) on a copy of the tree,
  with `--permission-mode dontAsk`, no web tools, no `git push`/`gh`/`curl`/`wget`; its transcript is
  never printed or uploaded (public logs). Not yet ported: the lab's shell sandbox and egress limit
  (A153), because local T0 still needs the network for build dependencies.
- Only `publish` holds a write token, and it runs `job.py` from `main`.
- `publish` re-checks the task, refuses merges, more than 50 commits and any path outside the block's
  `paths:`, pushes without force (a fix must fast-forward the PR head it was given), and posts a review only
  if its first line names the head. Handoffs are posted under a fixed heading so they never read as a review.
- PRs and pushes made with GITHUB_TOKEN start no `pull_request` runs, so `publish` and the tick dispatch
  `t0.yml` and `t1.yml` on the branch (a dispatched run tests every module).
- No `pull_request_target`; devices off, no LAN; the loop never dispatches T2.

## Owner setup (the loop does nothing until done)
1. Add the repository secret `CLAUDE_CODE_OAUTH_TOKEN` (same value as the lab's).
2. Settings → Actions → General: turn on "Allow GitHub Actions to create and approve pull requests".
