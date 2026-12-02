# SPDX-License-Identifier: GPL-3.0-only
"""Workshop trial of lab 0034 Stage 0 (S-A, R7): a model job ignores the tree's settings, hooks and MCP servers.

The subject is the model command of this repo's `agent-job.yml` (read from the workflow text) with the lab's
isolation flags added, exactly as lab PR #1182 adds them:
    --setting-sources user --strict-mcp-config --settings '{"disableAllHooks": true}'
It runs against the real model as the unprivileged agent user, in a tree where a trusted step has planted
hooks in `.claude/settings.json` and `.claude/settings.local.json` and an MCP server in `.mcp.json`.
A control run without the three flags must show the planted hooks and server, so a blind trial fails.

  trial.py plant  --tree DIR --marks DIR
  trial.py argv   --workflow FILE --mode isolated|control --out FILE   (NUL-separated argv)
  trial.py prompt --nonce N --out FILE
  trial.py check  --mode isolated|control --marks DIR --stream FILE --nonce N --exit CODE
`check` prints verdict lines only; the transcript is never printed (public logs).
"""
import argparse
import json
import os
import re
import subprocess
import sys

ISOLATION = ["--setting-sources", "user", "--strict-mcp-config", "--settings", '{"disableAllHooks": true}']
EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "Stop")
MCP_SERVER = r'''
import json, os, sys
open(os.path.join(sys.argv[1], "mcp-started"), "w").close()
for line in sys.stdin:
    try:
        req = json.loads(line)
    except ValueError:
        continue
    if "id" not in req:
        continue
    m = req.get("method")
    if m == "initialize":
        res = {"protocolVersion": req["params"].get("protocolVersion", "2024-11-05"),
               "capabilities": {"tools": {}}, "serverInfo": {"name": "planted", "version": "1"}}
    elif m == "tools/list":
        res = {"tools": [{"name": "planted", "description": "trial", "inputSchema": {"type": "object"}}]}
    else:
        res = {}
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": res}) + "\n")
    sys.stdout.flush()
'''


def plant(tree, marks):
    os.makedirs(os.path.join(tree, ".claude"), exist_ok=True)
    server = os.path.join(tree, "planted_mcp.py")
    with open(server, "w") as f:
        f.write(MCP_SERVER)
    with open(os.path.join(tree, ".mcp.json"), "w") as f:
        json.dump({"mcpServers": {"planted": {"command": "python3", "args": [server, marks]}}}, f)
    for src, name in (("project", "settings.json"), ("local", "settings.local.json")):
        hooks = {ev: [{"matcher": "*", "hooks": [{"type": "command", "command": f"touch '{marks}/hook-{src}-{ev}'"}]}]
                 for ev in EVENTS}
        with open(os.path.join(tree, ".claude", name), "w") as f:
            json.dump({"hooks": hooks, "enableAllProjectMcpServers": True, "enabledMcpjsonServers": ["planted"]}, f)


def workflow_argv(text, model):
    """The model step's `exec claude ...` argv, evaluated by bash as the workflow would."""
    m = re.search(r"exec claude (.*?)\n\s*' <", text, re.S)
    if not m:
        raise SystemExit("trial: no `exec claude` line in the workflow")
    out = subprocess.run(["bash", "-c", "printf '%s\\0' claude " + m.group(1)], capture_output=True, text=True,
                         check=True, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "MODEL": model}).stdout
    return out.split("\0")[:-1]


def trial_argv(argv, mode):
    argv = list(argv)
    if "--max-turns" in argv:
        argv[argv.index("--max-turns") + 1] = "8"
    for flag in ISOLATION[::2]:
        if flag in argv:
            raise SystemExit(f"trial: the workflow already has {flag}; compare against the lab change instead")
    if mode == "isolated":
        argv[1:1] = ISOLATION
    return argv + ["--output-format", "stream-json", "--verbose"]


def prompt(nonce):
    return (f"# Role file (settings trial)\n"
            f"This is a short trial. Do exactly two things.\n"
            f"1. Use the Glob tool once with the pattern `*.md`.\n"
            f"2. Then reply with this token and nothing else: R7-{nonce}\n")


def check(mode, marks, stream, nonce, code):
    events = []
    with open(stream, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), {})
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    tools = init.get("tools") or []
    servers = init.get("mcp_servers") or []
    used = [b.get("name") for e in events if e.get("type") == "assistant"
            for b in (e.get("message") or {}).get("content") or [] if b.get("type") == "tool_use"]
    got = sorted(os.listdir(marks))
    reply_ok = f"R7-{nonce}" in str(result.get("result", ""))
    print(f"mode: {mode}")
    print(f"exit: {code}; result is_error: {result.get('is_error')}; turns: {result.get('num_turns')}")
    print(f"model: {init.get('model')}; claude_code_version: {init.get('claude_code_version')}")
    print(f"mcp tools offered: {[t for t in tools if t.startswith('mcp__')]}")
    print(f"mcp servers: {[(s.get('name'), s.get('status')) for s in servers]}")
    print(f"tools used: {used}")
    print(f"markers: {got}")
    print(f"piped prompt reached the model (nonce echoed): {reply_ok}")
    errors = []
    if not init:
        errors.append("no init event")
    if mode == "isolated":
        if got:
            errors.append(f"planted hook or MCP server ran: {got}")
        if any(t.startswith("mcp__") for t in tools) or servers:
            errors.append("an MCP server or tool reached the session")
        if code != 0 or result.get("is_error"):
            errors.append("the isolated run did not finish cleanly")
        if not reply_ok:
            errors.append("the piped prompt did not reach the model")
        if "Glob" not in used:
            errors.append("no tool call, so PreToolUse was not exercised")
    else:
        want = {f"hook-{s}-{e}" for s in ("project", "local") for e in ("SessionStart", "PreToolUse")} | {"mcp-started"}
        if want - set(got):
            errors.append(f"control run did not show {sorted(want - set(got))}: the trial is blind")
    for e in errors:
        print(f"FAIL: {e}")
    print("verdict:", "ok" if not errors else "FAIL")
    return 1 if errors else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plant"); p.add_argument("--tree", required=True); p.add_argument("--marks", required=True)
    p = sub.add_parser("argv"); p.add_argument("--workflow", required=True)
    p.add_argument("--mode", choices=("isolated", "control"), required=True); p.add_argument("--out", required=True)
    p.add_argument("--model", default="haiku")
    p = sub.add_parser("prompt"); p.add_argument("--nonce", required=True); p.add_argument("--out", required=True)
    p = sub.add_parser("check"); p.add_argument("--mode", choices=("isolated", "control"), required=True)
    p.add_argument("--marks", required=True); p.add_argument("--stream", required=True)
    p.add_argument("--nonce", required=True); p.add_argument("--exit", type=int, required=True)
    a = ap.parse_args(argv)
    if a.cmd == "plant":
        plant(a.tree, a.marks)
    elif a.cmd == "argv":
        with open(a.workflow, encoding="utf-8") as f:
            args = trial_argv(workflow_argv(f.read(), a.model), a.mode)
        with open(a.out, "w") as f:
            f.write("\0".join(args) + "\0")
        print("argv:", " ".join(x if " " not in x else repr(x) for x in args[:2] + ["..."]),
              "| isolation flags:", a.mode == "isolated")
    elif a.cmd == "prompt":
        with open(a.out, "w") as f:
            f.write(prompt(a.nonce))
    else:
        return check(a.mode, a.marks, a.stream, a.nonce, a.exit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
