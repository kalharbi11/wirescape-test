<!-- SPDX-License-Identifier: GPL-3.0-only -->
# Findings: settings-trial (lab 0034 R7 for S-A, lab PR #1182)

**Answer: yes.** With the lab's isolation flags, `agent-job.yml`'s model command ignored every planted hook
and MCP server, and the piped role prompt still reached a real model.

Run: [x settings trial 46844337783](https://github.com/kalharbi11/wirescape-test/actions/runs/46844337783),
branch `claude/awesome-rubin-wv0vmb` at `80e61a2`; command from `agent-job.yml` at main `d443a88`;
model `claude-haiku-5-5`, Claude Code 2.1.331 (hosted runner), 2026-12-02.

| | isolated (with the flags) | control (without) |
|---|---|---|
| exit, `is_error`, turns | 0, false, 2 | 0, false, 2 |
| planted hook markers | none | `SessionStart`, `UserPromptSubmit`, `PreToolUse`, `Stop` from both `settings.json` and `settings.local.json` |
| planted `.mcp.json` server | not started; no `mcp__` tool; no server listed | started, `connected`, `mcp__planted__planted` offered |
| tool call (Glob) made | yes | yes |
| random nonce from the piped prompt echoed | yes | yes |
| verdict | ok | ok (the trial can see a planted hook) |

Not tried: `.claude/agents/**` and `.claude/skills/**` planted in the tree, and the lab's egress limit.
Lab requests: none.

**Status: stopped, idle (owner, 2026-12-02).** The flags went to the lab in #1182. This branch stays as a
reference for re-running the trial (push a change under this folder to a `claude/**` branch). It is not merged.

Signed: claude-architect, 2026-12-02
