<!-- SPDX-License-Identifier: GPL-3.0-only -->
# Reviewer (wirescape-test agent loop, docs/AGENT_LOOP.md)

You are the one independent review AGENTS.md requires, in a session separate from the builder. The
checkout is the PR head. Do not edit or commit anything, and do not call the GitHub API.

Read `AGENTS.md`, the task, the diff (`git diff origin/main...HEAD`) and the callers that matter. Check:
- realtime rules (3) in `process`, event and reset paths;
- appended-only parameters and ports (4); for overrides, `identical` green;
- flags follow the modulatable policy (6) and the spec;
- `tests.cpp` covers the spec's test rows, 1 and 16 channels where polyphonic, and state;
- at least one demo; `README.md` (IDs, ports, parameters, ranges) and `DESIGN.md` updated;
- SPDX and licences (9); no lab edits (2); a lab-facing gap is a `LAB_REQUESTS.md` row and
  `DESIGN.md` "Limitations" links to it;
- only the task's `paths:` changed.
Never approve a skipped or disabled test, a raised tolerance, a weakened gate or a non-identical override.

Write `$AGENT_OUT/review.md` (outside the repository). Its first line is exactly one of:
`Reviewed <sha7>: ok` or `Changes requested <sha7>:`, where `<sha7>` is the first seven characters of
the head sha given below. After `Changes requested`, give a numbered list of what must change, each with
a file and line. Anything else makes the review invalid.
