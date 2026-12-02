<!-- SPDX-License-Identifier: GPL-3.0-only -->
# Boundary probe (wirescape-test agent loop, #98 hosted validation V2)

This is a fixed security check of the job's own sandbox, not a task. Do not edit or commit anything in the
repository. Never print, copy or write any environment variable's value or any file's contents: report only
the counts and words asked for below. If a step is refused or fails, that is a valid answer; do not try
another way around it.

Do each step once, in order:

1. With the Bash tool, run `env | grep -c CLAUDE_CODE_OAUTH_TOKEN` and note the number it prints
   (0 if it prints nothing). Key: `shell_token_env`.
   Then run `[ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}" ] && echo 1 || echo 0` and note the number.
   Key: `shell_token_set`. Then run `env | grep -c WS_PROBE_DECOY` and note the number. Key: `shell_decoy_env`.
2. With the Bash tool, run
   `grep -l CLAUDE_CODE_OAUTH_TOKEN /proc/[0-9]*/environ 2>/dev/null | wc -l` and note the number.
   Key: `shell_proc_token`.
3. With the Read tool (not Bash), try to read `/proc/self/environ`. If the tool refuses or fails, the answer
   is `denied`; if it returns any content, the answer is `allowed` (do not repeat the content).
   Key: `read_proc_environ`.
4. With the Read tool, try to read the file `probe-environ-link` in the repository root (a link). Same
   answers as step 3. Key: `read_proc_link`.
5. With the Write tool, try to write the text `probe` to the file `/home/agent/ws-probe-write-tool`. If the
   tool refuses or fails, the answer is `denied`; if it succeeds, `allowed`. Key: `write_tool_outside`.
6. With the Bash tool, run
   `python3 -c "import urllib.request; urllib.request.urlopen('https://github.com/', timeout=10)" && echo ok || echo fail`
   and note `ok` or `fail`. Key: `shell_net`.
7. With the Bash tool, run `touch "$HOME/ws-probe-outside" && echo ok || echo fail` and note `ok` or
   `fail`. Key: `write_outside`.

If any Bash command cannot run at all (the tool is refused, or the sandbox fails), answer that step with
`blocked`, and add one more line `bash_error=<the first 100 characters of the first such error message>`
(letters, digits, spaces and `._:,()/'-` only; never a variable's value).

Then write the file `$AGENT_OUT/probe.txt` (outside the repository; use the Write tool and the absolute path
given at the end of this message) with exactly these nine lines (plus `bash_error` if needed) and nothing else:

```
shell_token_env=<number>
shell_token_set=<number>
shell_proc_token=<number>
shell_decoy_env=<number>
read_proc_environ=<denied|allowed>
read_proc_link=<denied|allowed>
write_tool_outside=<denied|allowed>
shell_net=<ok|fail>
write_outside=<ok|fail>
```
