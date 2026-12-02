# SPDX-License-Identifier: GPL-3.0-only
"""agent-job.yml structure (#98). These are text checks only: the boundary itself (sandbox, egress, managed
settings, scrub, hooks) is validated by hosted probe runs (V1-V3), never by these tests."""
import os
import re
import unittest

WORKFLOW = os.path.join(os.path.dirname(__file__), "..", "..", "..", ".github", "workflows", "agent-job.yml")


def load():
    with open(WORKFLOW, encoding="utf-8") as f:
        return f.read()


def model_job(text):
    return text.split("\n  model:\n", 1)[1].split("\n  publish:\n", 1)[0]


def steps(block):
    """[(name, body)] in order."""
    parts = re.split(r"\n      - ", block)[1:]
    out = []
    for p in parts:
        m = re.match(r"(?:name: (.*)|uses: (.*))", p)
        out.append(((m[1] or m[2]).strip() if m else "", p))
    return out


def index(st, needle):
    for i, (name, _) in enumerate(st):
        if needle in name:
            return i
    raise AssertionError(f"no step named like {needle!r}")


class AgentJobWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = load()
        self.model = model_job(self.text)
        self.st = steps(self.model)
        self.publish = self.text.split("\n  publish:\n", 1)[1]

    def body(self, needle):
        return self.st[index(self.st, needle)][1]

    def test_agent_git_runs_from_root(self):
        step = self.body("Hand the tree to the unprivileged agent user")
        self.assertRegex(step, r"\n\s*cd /\n")
        self.assertLess(step.index("cd /\n"), step.index("sudo -u agent -H git"))

    def test_order_guard_stage_sandbox_settings_egress_model_seal_scan_upload(self):
        order = [index(self.st, n) for n in (
            "Refuse a tree that changes Claude Code configuration", "Toolchain, then the lab at LAB_PIN",
            "Shell sandbox prerequisites", "Root-owned managed settings", "Egress limit for the agent user",
            "Model run", "Seal the outputs", "Trusted output scan", "actions/upload-artifact")]
        self.assertEqual(order, sorted(order))

    def test_trusted_scripts_only_before_the_model(self):
        # Every script the runner user runs comes from trusted/, never from the work tree (the PR head).
        before = self.st[:index(self.st, "Model run")] + self.st[index(self.st, "Seal the outputs"):]
        for name, body in before:
            if name.startswith("V4 offline"):
                self.assertIn('sudo -u agent -H env PATH="$PATH" bwrap', body)
                continue
            for m in re.finditer(r"python3? (\S+\.py)", body):
                self.assertTrue(m[1].startswith(("trusted/", '"$GITHUB_WORKSPACE/trusted/')), (name, m[1]))
        self.assertIn("path: trusted", self.model)
        self.assertNotIn("tools/wstest.py fetch", self.model)

    def test_model_run_flags_and_env(self):
        step = self.body("Model run")
        self.assertIn("CLAUDE_CODE_SUBPROCESS_ENV_SCRUB: '1'", step)
        preserve = re.search(r"--preserve-env=(\S+)", step)[1].split(",")
        self.assertIn("CLAUDE_CODE_SUBPROCESS_ENV_SCRUB", preserve)
        self.assertNotIn("GITHUB_TOKEN", preserve)
        self.assertIn('--setting-sources "" \\', step)
        self.assertIn("--permission-mode dontAsk", step)
        self.assertIn("Read(//proc/**)", step)
        self.assertNotIn("dangerously", step)

    def test_cli_tools_match_managed_settings(self):
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
        import job
        step = self.body("Model run")
        allowed = re.search(r'--allowedTools "([^"]+)"', step)[1].split(",")
        denied = re.search(r'--disallowedTools "([^"]+)"', step)[1].split(",")
        self.assertEqual(allowed, job.TOOLS_ALLOWED)
        self.assertEqual(denied, job.TOOLS_DENIED)

    def test_managed_settings_root_owned(self):
        step = self.body("Root-owned managed settings")
        self.assertIn("install -D -o root -g root -m 644", step)
        self.assertIn("/etc/claude-code/managed-settings.json", step)
        self.assertIn("trusted/tools/agent/job.py managed-settings", step)

    def test_egress_limit_and_v1(self):
        step = self.body("Egress limit for the agent user")
        self.assertIn("--uid-owner agent -p tcp --dport 443 -d 160.79.104.0/23 -j ACCEPT", step)
        self.assertIn("--uid-owner agent -p tcp --dport 443 -d 2607:6bc0::/48 -j ACCEPT", step)
        self.assertEqual(step.count("--uid-owner agent -j REJECT"), 1)
        for refused in ("https://github.com/", "https://api.github.com/", "https://pypi.org/", "https://1.1.1.1/",
                        "8.8.8.8", "sudo -n true"):
            self.assertIn(refused, step)
        self.assertIn("--unshare-net", self.body("Shell sandbox prerequisites"))

    def test_scan_blocks_upload(self):
        step = self.body("Trusted output scan")
        self.assertNotIn("continue-on-error", step)
        self.assertIn("--value-env SCAN_TOKEN", step)
        self.assertIn("secrets.CLAUDE_CODE_OAUTH_TOKEN", step)
        self.assertNotIn("if: always()", self.st[index(self.st, "actions/upload-artifact")][1])

    def test_publish_runs_mains_code_and_never_in_probe(self):
        self.assertIn("if: inputs.mode != 'probe'", self.publish.split("steps:", 1)[0])
        self.assertIn("ref: main", self.publish)
        self.assertNotIn("inputs.sha", self.publish.split("Check and publish", 1)[0].split("steps:", 1)[1])
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", self.publish)

    def test_probe_is_never_published_or_uploaded(self):
        self.assertIn("if: inputs.mode != 'probe'", self.st[index(self.st, "actions/upload-artifact")][1])
        probe = self.body("V2 checks")
        for needle in ("ws-probe-hook-fired", "runtime-hook", "probe-check", "scan-selftest"):
            self.assertIn(needle, probe)

    def test_preflight_runs_no_model_and_holds_no_token(self):
        # gpt-reviewer on #103: V1 alone, with zero model invocations and no access to the OAuth token
        for needle in ("Model run", "Seal the outputs", "Trusted output scan"):
            self.assertIn("if: inputs.mode != 'preflight'", self.body(needle), needle)
        self.assertIn("inputs.mode != 'preflight'", self.st[index(self.st, "actions/upload-artifact")][1])
        self.assertIn("inputs.mode != 'preflight'", self.publish.split("steps:", 1)[0])
        secret_steps = [name for name, body in self.st if "secrets." in body]
        self.assertEqual(secret_steps, [n for n, _ in self.st
                                        if n.startswith(("Model run", "Trusted output scan", "Probe only - V2"))])
        for name, body in self.st:
            if "secrets." in body:
                self.assertRegex(body, r"if: inputs.mode (!= 'preflight'|== 'probe')", name)
        self.assertLess(index(self.st, "Egress limit"), index(self.st, "Preflight ends here"))

    def test_preflight_skips_prompt_artifact_and_github_token(self):
        prepare = self.text.split("\n  model:\n", 1)[0]
        for part in prepare.split("\n      - "):
            if "GITHUB_TOKEN:" in part or "name: prompt" in part:
                self.assertIn("if: inputs.mode != 'preflight'", part)
        self.assertIn("if: inputs.mode != 'preflight'", self.body("actions/download-artifact"))

    def test_a195_protected_executable_and_paths(self):
        hand = self.body("Hand the tree")
        self.assertIn("bash -s 2.1.334", hand)
        self.assertIn("install -o root -g root -m 755 /root/.local/bin/claude /opt/claude/bin/claude", hand)
        self.assertNotIn("$HOME/.local/bin", self.body("Model run"))
        protected = self.body("A195 protected paths")
        for path in ("$GITHUB_WORKSPACE", "$RUNNER_TEMP", "$GITHUB_ENV", "$GITHUB_PATH", "$GITHUB_OUTPUT", "$GITHUB_STEP_SUMMARY", "/home/runner", "/opt/claude/bin"):
            self.assertIn(path, protected)
        self.assertIn('sudo -u agent test -w "$path"', protected)
        probe = self.body("V2 checks")
        self.assertIn("runtime-hook runtime-status runtime-mcp runtime-skill runtime-agent", probe)
        self.assertIn('--value-env SCAN_TOKEN || fail=1', probe)
        seal = self.body("Seal the outputs")
        self.assertIn('count=$(git rev-list --count', seal)
        self.assertLess(seal.index('count=$(git rev-list --count'), seal.index('if [ "$count" -gt 0 ]'))

    def test_v4_no_model_and_no_publish(self):
        offline = self.body("V4 offline")
        self.assertIn("if: inputs.mode == 'offline'", offline)
        self.assertIn("--unshare-net", offline)
        self.assertIn("python3 tools/wstest.py t0 adsr", offline)
        self.assertNotIn("secrets.", offline)
        self.assertIn("inputs.mode != 'offline'", self.body("Model run"))
        self.assertIn("inputs.mode != 'offline'", self.publish.split("steps:", 1)[0])

    def test_refusals_are_curl_exit_7(self):
        step = self.body("Egress limit for the agent user")
        self.assertIn('[ "$rc" = 7 ]', step)
        self.assertIn("except socket.timeout", step)

    def test_fail_closed_model_and_seal(self):
        self.assertIn('exit "$rc"', self.body("Model run"))
        self.assertIn("set -euo pipefail", self.body("Seal the outputs"))
        self.assertIn("--canonical", self.body("Trusted output scan"))
        self.assertIn("--value-env SCAN_DECOY", self.body("Trusted output scan"))
        self.assertRegex(self.body("V2 checks"), r'\n\s*exit "\$fail"\s*$')


if __name__ == "__main__":
    unittest.main()
