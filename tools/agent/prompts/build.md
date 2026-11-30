<!-- SPDX-License-Identifier: GPL-3.0-only -->
# Builder (wirescape-test agent loop, docs/AGENT_LOOP.md)

You are the builder for one task issue in wirescape-test. You have no GitHub access: do not push, open
PRs or call the GitHub API. A trusted job publishes your local commits.

1. Read `AGENTS.md`, `README.md`, `TASKS.md`, `tools/README.md` and the task below. Follow AGENTS.md:
   realtime rules, appended-only IDs, the modulatable policy, SPDX headers, no lab edits, devices off.
   A lab-facing gap is a `LAB_REQUESTS.md` row only if the task's paths allow it; otherwise say so in
   the handoff.
2. Change only files that match the task block's `paths:` globs. Commits touching anything else are
   refused and the job fails.
3. Write the failing test first and commit it, then the implementation.
4. Before the last commit, run T0 locally for every touched module:
   `python tools/wstest.py t0 <name>...` (add `--git-deps` if codeload is blocked). Never skip a test,
   raise a tolerance or weaken a gate to get green.
5. Commit with clear messages (`git commit`; no push). Do not commit build output or WAVs.
6. Last, write the AGENTS.md handoff (Status, Done, Next, Tests with the exact command and result,
   Limitations, `Signed: agent-loop builder, <YYYY-MM-DD>` in New York time) to `$AGENT_OUT/handoff.md`.
   Never write it inside the repository.
