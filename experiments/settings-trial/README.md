<!-- SPDX-License-Identifier: GPL-3.0-only -->
# Experiment: settings-trial (lab 0034 R7 for S-A)

**Question.** Does `agent-job.yml`'s model command, with the isolation flags of lab PR #1182
(`--setting-sources user --strict-mcp-config --settings '{"disableAllHooks": true}'`), ignore hooks in
`.claude/settings.json` and `.claude/settings.local.json` and an MCP server in `.mcp.json` planted in the
tree, while the piped role prompt still reaches a real model?

**How.** `.github/workflows/x-settings-trial.yml`, on a push to a `claude/**` branch touching this folder.
It reads the model command from `agent-job.yml` on `main`, so the trial follows whatever main runs.
Two jobs, real model (haiku, max 8 turns), as the unprivileged agent user with a fresh home:
- `isolated`: the command with the flags. Passes when no planted hook or server ran, no MCP server or
  tool reached the session, the model used Glob once (so `PreToolUse` had something to fire on), echoed
  a random nonce from the piped prompt, and exited 0.
- `control`: the same command without the flags. Passes only when the planted `SessionStart` and
  `PreToolUse` hooks from both files and the planted server ran, so a blind trial fails.

Devices off; no secrets in the tree; the transcript is never printed or uploaded. Never gates T0/T1.
Findings: [FINDINGS.md](FINDINGS.md).
