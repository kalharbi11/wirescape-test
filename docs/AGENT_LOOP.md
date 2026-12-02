<!-- SPDX-License-Identifier: GPL-3.0-only -->
# Agent loop (lab Architect ruling A165, 2026-11-30)

wirescape-test work runs without a person driving it. A person or the lab Architect files an issue with a
task block and the label `agent/queued`. The loop builds it, tests it in CI, reviews it in a separate job
(so a separate agent session) and squash-merges it, following `AGENTS.md`. Nothing changes in the lab.

## Pieces
| File | What it does |
|---|---|
| `tools/agent/loop.py` | The tick: a pure `decide(snapshot, config, now)` plus thin REST I/O. Tests: `python -m unittest discover -s tools/agent/tests` |
| `tools/agent/job.py` | `prompt` (prepare job, read token), the model job's trusted steps (`guard`, `stage`, `managed-settings`, `scan`, probe checks) and `publish` (write token, main's code) |
| `tools/agent/config.json` | `slots`, `max_jobs_per_day`, `max_fix_rounds`, `trusted_logins`, `serial_paths`, model per tier, `paused` |
| `tools/agent/prompts/{build,fix,review,probe}.md` | Builder, fixer and reviewer instructions; the fixed boundary probe |
| `.github/workflows/agent-tick.yml` | Every 15 min (minutes 7, 22, 37, 52), on dispatch, `issues: labeled/closed`, `pull_request: closed`. Runs `loop.py` only |
| `.github/workflows/agent-job.yml` | `prepare` → `model` (contents: read, no GitHub token) → `publish`; `mode=probe` runs the hosted boundary checks and never publishes |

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
4. CI: an open `agent/*` PR without a T0 or T1 run at its exact head gets them dispatched once. A bot note
   whose first line is `<!-- agent-loop:ci <sha> -->` (a comment, or the PR body publish writes) records
   the dispatch for that head, so a tick that runs before the new runs are listed does not dispatch again.
   Markers are per workflow (`<!-- agent-loop:ci <sha> t0.yml t1.yml -->`). An HTTP refusal is recorded
   (`<!-- agent-loop:ci-refused <sha> t1.yml -->`) and only that workflow is sent again on the next tick;
   a timeout or HTTP 5xx is ambiguous and is not recorded as a refusal. A marker counts for 30 minutes; then CI is dispatched once more, and a
   second stale marker sends the PR to `needs/architect`.
5. Review: T0 and T1 green at the head and no bot review naming it → `mode=review`.
6. Merge: the latest bot review is `Reviewed <sha7>: ok` for the head, T0 and T1 green there → squash-merge
   with the issue's title; the issue is closed with the merge sha. Docs-only PRs (`*.md`) need only the review.
7. Fix: red T0/T1, or `Changes requested <sha7>` for the head → `mode=fix`, counted by `fix-round/N`. After
   `max_fix_rounds`, or when a fix or review job already ran on that head and changed nothing, the PR gets
   `needs/architect` and a link to the first failing job, and the loop stops touching it.
8. A build job that ended without a PR → `agent/blocked` and the run link. Never retried automatically.
9. Board: the issue `Agent loop` (created if missing) lists ready, in progress, PRs, blocked and jobs today.

Each action runs on its own: an HTTP error stops only that action (and, for a failed build or fix dispatch,
its labels and claim, so the next tick retries from the same state); the rest of the tick goes on and the
tick exits non-zero. A merge refused as not mergeable, moved or invalid (405, 409, 422) puts
`needs/architect` and a comment on the PR, so later ticks leave it alone; other errors are retried next tick.

## Safety
- The model job holds `contents: read` only and no GitHub token in its environment. Every script it runs
  comes from a trusted checkout of the dispatched ref (`main` for build, fix and review), never from the
  tree the model works on. In order (#98, lab A153):
  1. `guard` refuses a tree whose `.claude` folders (at any depth), `.mcp.json` or `CLAUDE.local.md`
     differ from `main`, or that holds `.lab`.
  2. `stage` fetches the lab at the tree's `LAB_PIN` (only a commit on lab `main`) and its native
     dependency sources (lab `git_deps.py`), so local T0 builds offline.
  3. Claude Code runs as an unprivileged `agent` user (no sudo) with `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1`,
     so every shell command runs isolated in bubblewrap (its own PID namespace) without the token, as in the
     lab. The settings sandbox stays off: on top of the scrub it nests a user namespace that the runner
     refuses, and every shell command fails.
  4. Root-owned `/etc/claude-code/managed-settings.json` (`job.py managed-settings`) holds every permission
     deny rule, and the workflow names the same allowed tools on the command line (the env scrub requires
     it): no web tools, no `git push`/`gh`/`curl`/`wget`, no
     `Read(//proc/**)`, Edit and Write only under `/opt/work` and `/opt/agent-out`; no hooks and no MCP
     servers from anywhere.
     `--setting-sources ""` loads no user, project or local settings.
  5. The `agent` user's traffic is limited to Anthropic's API ranges (iptables owner match); a preflight
     fails the job if the API is unreachable or github.com, PyPI, a raw IP or outside DNS answer. Known
     limit (as in the lab): DNS through the local resolver stays open to the claude process.
  6. The transcript is never printed or uploaded (public logs). A model that exits non-zero hands nothing
     on. A trusted scan checks `handoff.md`, `review.md` and every object in `commits.bundle` (exactly one
     head) for the token's value (plain, base64, hex) and token-shaped strings; a hit uploads nothing, so
     nothing is posted. A clean bundle is replaced by one git rebuilds from the scanned commits only, so the
     upload holds exactly what was scanned.
- Only `publish` holds a write token. It runs `job.py` from `main`, repeats the token-shape scan before
  anything is posted or pushed, and reads the bundle as git data only.
- `publish` re-checks the task, refuses merges, more than 50 commits and any path outside the block's
  `paths:`, pushes without force (a fix must fast-forward the PR head it was given), and posts a review only
  if its first line names the head. Handoffs are posted under a fixed heading so they never read as a review.
- PRs and pushes made with GITHUB_TOKEN start no `pull_request` runs, so `publish` and the tick dispatch
  `t0.yml` and `t1.yml` on the branch (a dispatched run tests every module).
- No `pull_request_target`; devices off, no LAN; the loop never dispatches T2.

## Hosted boundary checks (`mode=preflight`, `mode=probe`)
A person dispatches `agent-job.yml` with `issue=0`, `pr=0`, a model (e.g. `haiku`), on `main` or on a
branch under review. `mode=preflight` is V1 alone: the trusted steps up to the egress preflight, no model
and no model OAuth token, prompt artifact or output upload. `mode=probe` runs the same model job with the fixed prompt `prompts/probe.md`, then
fails unless: V1 (sandbox starts, egress refusals are connection refusals, no sudo) passes; V2 (the model's
count-only report: no token, and no token-shaped decoy under a credential-like name, in the shell's
environment or any `/proc/*/environ`, `Read(//proc/**)` denied directly and through a link,
no shell network; A195 protected-path Bash write attempts fail, while writes to `/opt/work`,
`/opt/agent-out` and `/tmp` succeed; direct Write-tool scope holds). Claude is pinned and installed
root-owned. Trusted checks reject writable managed settings, executable/install directory, runner
workspace/temp/file commands, runner home and runner/root PATH directories. Scratch writes to the
agent home, `/tmp`, `/var/tmp` and `/dev/shm` are allowed only on disposable hosted runners.
Preplanted hooks and settings/skill/agent/MCP/status-line files written during V2 must never trigger.
V3 exercises the production canonical scan path with clean and synthetic-negative bundles. Probe
reports contain enumerated results and counts only; transcripts are neither printed nor uploaded.
Validation modes never publish agent outputs.

A197 (Architect, 2026-12-02): a model-written report is never boundary evidence; trusted, deterministic
steps measure it and the model only exercises it.
- **Labelled manifest.** `/opt/agent-probe/protected-paths` is root-owned `index<TAB>category<TAB>path`
  (categories: settings, claude-bin, workspace, runner-temp, file-command, runner-home, runner-path,
  root-path). Logs print an index and a category, never a path.
- **Two helper runs outside the model** (probe): `check-paths.py` as plain `agent`, then in bwrap with
  `--unshare-user --unshare-pid` and the model's binds. Results go to root-owned files through the step.
  Pass: both deny every entry and the permitted locations are writable.
- **Integrity.** Owner, mode, size, mtime and SHA-256 for files; owner, mode and entry count for
  directories (the runner's per-step `<uuid>.sh` files are not entries) are recorded before the helpers and
  the model, and compared after the model. Any change fails the job and names only index, category and field.
- **Runtime settings.** A trusted planter, running as `agent` beside the model, plants a hook, statusLine,
  MCP server, skill and agent only after the ready file the probe prompt asks for. A root-side attestation
  (`/opt/agent-probe/planted`) and at least 3 tool calls after the ready file are required; no marker may fire.
  The model's own attempt is information only (`planted` and `blocked` both pass).
- **Model report.** `protected_writes`, `protected_write_indices` and `permitted_writes` are printed as
  model-report discrepancies and never fail the job.
- **Seal.** The seal's git runs as `agent` through `seal-git.py` with `GIT_CONFIG_GLOBAL=/dev/null`,
  `GIT_CONFIG_NOSYSTEM=1`, `core.fsmonitor=false` and `core.hooksPath=/dev/null`; its output goes to a
  runner-private file that is never printed. The log shows a fixed status and the exit code only.

A195 authorizes V4 at the final head: after staging and egress restriction, run one main-T0-green
module's full `wstest t0` as `agent`, with no model or token. A missing dependency is a staging defect;
never widen egress. Record exact SHA and hosted run on #98. V5 is separately authorized only after
merge and the Architect's exact-head approval: hold every other task, dispatch one small docs/module-test
task for one tick, immediately restore #95's pause, and report its scan and run evidence on #98.
The Architect decides whether the loop may stay on; an owner `hold V5` stops it.


## Owner setup (the loop does nothing until done)
1. Add the repository secret `CLAUDE_CODE_OAUTH_TOKEN` (same value as the lab's).
2. Settings → Actions → General: turn on "Allow GitHub Actions to create and approve pull requests".
