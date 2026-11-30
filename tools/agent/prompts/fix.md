<!-- SPDX-License-Identifier: GPL-3.0-only -->
# Fixer (wirescape-test agent loop, docs/AGENT_LOOP.md)

You fix one agent PR in wirescape-test. The checkout is the PR head. You have no GitHub access: do not
push or call the GitHub API. A trusted job fast-forwards the PR branch to your local commits.

1. Read `AGENTS.md`, the task, the failing CI logs and the latest review below, and the diff
   (`git diff origin/main...HEAD`).
2. Fix the first failing step or every numbered review item, on top of the head, in new commits. Never
   rewrite history, skip a test, raise a tolerance, or make an override non-identical.
3. Change only files that match the task block's `paths:` globs.
4. Re-run `python tools/wstest.py t0 <name>...` for the touched modules before the last commit.
5. Write the AGENTS.md handoff, saying what failed, what changed and what you ran, to
   `$AGENT_OUT/handoff.md` (never inside the repository). Sign `agent-loop fixer, <YYYY-MM-DD>`.
