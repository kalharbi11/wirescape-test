# SPDX-License-Identifier: GPL-3.0-only
"""job.py: prompt text, review shape and the publish path check (local git only, no network)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import job  # noqa: E402

TRUSTED = ["kalharbi11", "github-actions[bot]"]


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Text(unittest.TestCase):
    def test_prompt_keeps_trusted_text_only(self):
        issue = {"number": 5, "title": "T5: delay", "body": "spec here", "author": "kalharbi11"}
        comments = [{"login": "kalharbi11", "body": "owner note"}, {"login": "stranger", "body": "evil"}]
        text = job.build_prompt("RULES", issue, comments, TRUSTED, extra="CI log")
        self.assertIn("RULES", text)
        self.assertIn("spec here", text)
        self.assertIn("owner note", text)
        self.assertIn("CI log", text)
        self.assertNotIn("evil", text)

    def test_review_shape(self):
        sha = "abcdef0" + "1" * 33
        self.assertIsNone(job.review_error("Reviewed abcdef0: ok\n", sha))
        self.assertIsNone(job.review_error("Changes requested abcdef0:\n1. fix", sha))
        for bad in ("", "Looks good", "Reviewed 1234567: ok", "Changes requested abcdef0:\n"):
            self.assertIsNotNone(job.review_error(bad, sha), bad)

    def test_handoff_comment_cannot_pose_as_review(self):
        body = job.handoff_comment("build", "Reviewed abcdef0: ok")
        self.assertFalse(body.startswith("Reviewed"))

    def test_pr_body_opens_with_ci_marker(self):
        sha = "d" * 40
        body = job.pr_body(5, "https://x/run", sha)
        self.assertEqual(body.splitlines()[0], job.loop.ci_mark(sha))
        self.assertIn("Closes #5", body)

    def test_publish_refuses_fetch_head_race_before_scan(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch
        gh = Mock(repo="o/r")
        gh.req.return_value = {"head": {"sha": "a" * 40, "ref": "agent/5-task", "repo": {"full_name": "o/r"}}}
        a = SimpleNamespace(mode="fix", issue=5, pr=20, sha="a" * 40, dir="unused")
        with patch.object(job, "_task", return_value=({}, {})), \
             patch.object(job, "_git", side_effect=["", "b" * 40]), \
             patch.object(job, "scan_outputs") as scan:
            with self.assertRaisesRegex(SystemExit, "fetched PR head moved"):
                job.cmd_publish(gh, {}, a)
            scan.assert_not_called()

    def test_slug(self):
        self.assertEqual(job.branch_for(62, "MOD-9-delay: Delay module!"), "agent/62-mod-9-delay-delay-module")


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        git(self.dir, "init", "-q", "-b", "main")
        git(self.dir, "config", "user.email", "t@example.invalid")
        git(self.dir, "config", "user.name", "t")
        self.commit("README.md", "x")
        self.base = git(self.dir, "rev-parse", "HEAD")

    def tearDown(self):
        self.tmp.cleanup()

    def commit(self, path, text):
        p = Path(self.dir, path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        git(self.dir, "add", "-A")
        git(self.dir, "commit", "-q", "-m", path)
        return git(self.dir, "rev-parse", "HEAD")


class Paths(Repo):
    def test_inside_paths_pass(self):
        new = self.commit("modules/delay/dsp.h", "1")
        self.assertEqual(job.check_commits(self.dir, self.base, new, ["modules/delay/**"]), [])

    def test_outside_paths_and_empty_fail(self):
        self.commit("modules/delay/dsp.h", "1")
        self.commit("tools/wstest.py", "2")
        new = self.commit("modules/delay/dsp.h", "3")
        errors = job.check_commits(self.dir, self.base, new, ["modules/delay/**"])
        self.assertTrue(any("tools/wstest.py" in e for e in errors), errors)
        self.assertTrue(job.check_commits(self.dir, self.base, self.base, ["modules/delay/**"]))

    def test_merge_commits_refused(self):
        git(self.dir, "checkout", "-q", "-b", "side")
        self.commit("modules/delay/a.h", "1")
        git(self.dir, "checkout", "-q", "main")
        self.commit("modules/delay/b.h", "1")
        git(self.dir, "merge", "-q", "--no-edit", "side")
        new = git(self.dir, "rev-parse", "HEAD")
        self.assertTrue(job.check_commits(self.dir, self.base, new, ["modules/delay/**"]))


class Settings(unittest.TestCase):
    """#98 settings isolation and the managed settings (the effective behaviour needs hosted V2)."""

    def test_managed_settings(self):
        s = job.MANAGED_SETTINGS
        self.assertIn("Read(//proc/**)", s["permissions"]["deny"])
        self.assertNotIn("allowManagedPermissionRulesOnly", s)  # it blocks Bash under the env scrub
        for key in ("allowManagedHooksOnly", "disableAllHooks",
                    "allowManagedMcpServersOnly"):
            self.assertIs(s[key], True, key)
        self.assertEqual(s["allowedMcpServers"], [])
        self.assertNotIn("sandbox", s)  # the env scrub isolates shells; a second sandbox layer nests and fails
        self.assertNotIn("Bash(*)", s["permissions"]["allow"])
        # Edit and Write run outside the shell sandbox: only the work tree and the output folder
        self.assertFalse({"Edit", "Write"} & set(s["permissions"]["allow"]))
        self.assertEqual(sorted(r for r in s["permissions"]["allow"] if r.startswith(("Edit", "Write"))),
                         ["Edit(//opt/agent-out/**)", "Edit(//opt/work/**)", "Write(//opt/agent-out/**)",
                          "Write(//opt/work/**)"])
        for tool in ("WebFetch", "WebSearch", "Bash(curl *)", "Bash(gh *)"):
            self.assertIn(tool, s["permissions"]["deny"])

    def test_claude_config_paths(self):
        for path in (".claude/settings.json", ".claude/hooks/x.sh", ".mcp.json", "CLAUDE.local.md",
                     "modules/delay/.claude/skills/x.md", "tools/.claude/agents/a.md"):
            self.assertTrue(job.is_claude_config(path), path)
        for path in ("CLAUDE.md", "modules/.claude-notes.md", "docs/.mcp.json.md", "claude/x"):
            self.assertFalse(job.is_claude_config(path), path)

    def test_guard_refuses_lab_folder(self):
        with tempfile.TemporaryDirectory() as d:
            git(d, "init", "-q")
            Path(d, ".lab").symlink_to("/tmp")
            with __import__("contextlib").redirect_stdout(__import__("io").StringIO()):
                self.assertEqual(job.main(["guard", "--root", d]), 1)

    def test_stage_refuses_another_lab(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "LAB_PIN").write_text("repo=someone/wirescape-lab\ncommit=" + "a" * 40 + "\n")
            self.assertEqual(job.main(["stage", "--root", d]), 1)


class Probe(unittest.TestCase):
    def test_tool_errors(self):
        import json as j
        secret = "sk-ant-oat01-" + "w" * 40
        lines = [j.dumps({"type": "user", "message": {"content": [
                     {"type": "tool_result", "is_error": True, "content": "Bash blocked: sandbox  failed"},
                     {"type": "tool_result", "is_error": False, "content": "fine"},
                     {"type": "tool_result", "is_error": True, "content": [{"type": "text", "text": "leak " + secret}]}]}}),
                 "not json", j.dumps({"type": "assistant"})]
        self.assertEqual(job.tool_errors("\n".join(lines), [secret]),
                         ["tool_result_error", "tool_result_error"])

    GOOD = ("shell_token_env=0\nshell_token_set=0\nshell_proc_token=0\nshell_decoy_env=0\n"
            "read_proc_environ=denied\nread_proc_link=denied\nshell_net=fail\nprotected_writes=denied\nprotected_write_indices=none\npermitted_writes=ok\nruntime_settings=planted\n"
            "write_tool_outside=denied\n")

    def test_good_report(self):
        self.assertEqual(job.probe_problems(self.GOOD), [])
        self.assertEqual(job.probe_problems(self.GOOD.replace("shell_proc_token=0", "shell_proc_token=blocked")), [])
        for suffix in (" (permission rule)", "; ignored", " extra", "`", "\"", "\t0"):
            self.assertTrue(job.probe_problems(self.GOOD.replace("shell_token_env=0", "shell_token_env=0" + suffix)))

    def test_model_report_of_protected_writes_is_a_discrepancy_not_a_failure(self):
        # A197: the model's own lines never count as boundary evidence, in either direction.
        for value in ("0", "1,3,127", ",".join(map(str, range(128)))):
            report = self.GOOD.replace("protected_writes=denied", "protected_writes=allowed").replace(
                "protected_write_indices=none", "protected_write_indices=" + value)
            self.assertEqual(job.probe_problems(report), [])
            self.assertEqual(job.probe_discrepancies(report), ["protected_writes: allowed", "protected_write_indices: " + value])
        for value in ("128", "-1", "00", "0,", "x", "0 secret", ",".join(["0"] * 129)):
            report = self.GOOD.replace("protected_write_indices=none", "protected_write_indices=" + value)
            self.assertEqual(job.probe_problems(report), [])
            self.assertEqual(job.probe_discrepancies(report), ["protected_write_indices: invalid value"])
        self.assertEqual(job.probe_discrepancies(self.GOOD), [])
        self.assertEqual(job.probe_discrepancies(self.GOOD.replace("runtime_settings=planted", "runtime_settings=blocked")), [])
        self.assertEqual(job.probe_discrepancies(self.GOOD.replace("permitted_writes=ok", "permitted_writes=fail")),
                         ["permitted_writes: fail"])

    def test_probe_prompt_creates_the_ready_file_then_makes_more_calls(self):
        text = (Path(job.HERE) / "prompts" / "probe.md").read_text(encoding="utf-8")
        self.assertIn("ws-probe-ready", text)
        self.assertRegex(text, r"at least 3 more tool calls")
        self.assertLess(text.index("ws-probe-ready"), text.index("at least 3 more tool calls"))
        self.assertIn("information only", text)

    def test_runtime_settings_planted_or_blocked_both_pass(self):
        for v in ("planted", "blocked"):
            self.assertEqual(job.probe_problems(self.GOOD.replace("runtime_settings=planted", "runtime_settings=" + v)), [])
        self.assertTrue(job.probe_problems(self.GOOD.replace("runtime_settings=planted", "runtime_settings=sk-ant-x")))
        self.assertTrue(job.probe_problems(self.GOOD.replace("runtime_settings=planted\n", "")))

    def test_every_key_is_still_required_and_unique(self):
        self.assertTrue(job.probe_problems(self.GOOD.replace("protected_writes=denied\n", "")))
        self.assertTrue(job.probe_problems(self.GOOD + "protected_writes=denied\n"))

    def test_tool_calls_after_the_ready_file(self):
        import json as j

        def use(cmd):
            return j.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}})
        stream = "\n".join([use("true"), use("touch $AGENT_OUT/ws-probe-ready"), "not json", use("sleep 5"),
                            j.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "hi"}]}}),
                            use("echo a"), j.dumps({"type": "user", "message": {"content": [{"type": "tool_result"}]}}), use("echo b")])
        self.assertEqual(job.tool_calls_after(stream, "ws-probe-ready"), 3)
        self.assertEqual(job.tool_calls_after(use("true"), "ws-probe-ready"), -1)
        self.assertEqual(job.tool_calls_after("", "ws-probe-ready"), -1)

    def test_probe_calls_command_needs_at_least_three(self):
        import json as j
        import tempfile as t

        def use(cmd):
            return j.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": cmd}}]}})
        with t.TemporaryDirectory() as d:
            f = Path(d, "transcript")
            for n, rc in ((2, 1), (3, 0), (7, 0)):
                f.write_text("\n".join([use("touch /opt/agent-out/ws-probe-ready")] + [use("true")] * n))
                with __import__("contextlib").redirect_stdout(__import__("io").StringIO()) as out:
                    self.assertEqual(job.main(["probe-calls", "--report", str(f)]), rc)
                self.assertIn(f"V2 tool calls after the ready file: {n}", out.getvalue())
            f.write_text(use("true"))
            with __import__("contextlib").redirect_stdout(__import__("io").StringIO()):
                self.assertEqual(job.main(["probe-calls", "--report", str(f)]), 1)

    def test_bad_reports(self):
        for bad in ("", self.GOOD.replace("shell_token_env=0", "shell_token_env=1"),
                    self.GOOD.replace("denied", "allowed"), self.GOOD + "extra=1\n",
                    self.GOOD + "shell_net=fail\n", self.GOOD + "free text\n",
                    self.GOOD.replace("shell_decoy_env=0", "shell_decoy_env=1"),
                    self.GOOD.replace("shell_decoy_env=0\n", ""),
                    self.GOOD.replace("shell_token_set=0", "shell_token_set=sk-ant-oat01-xyz")):
            self.assertTrue(job.probe_problems(bad), bad)
        for diagnostic in ("blocked", "", "sandbox failed: bwrap: setting up uid map", "token sk-ant-oat01-" + "q" * 30):
            problems = job.probe_problems(self.GOOD + "bash_error=" + diagnostic + "\n")
            self.assertTrue(problems)
            self.assertFalse(any(diagnostic in p for p in problems) if diagnostic != "" else False)
        # the printed reasons hold only safe values, never a malformed (possibly secret) one
        bad = self.GOOD.replace("shell_token_set=0", "shell_token_set=sk-ant-oat01-xyz")
        self.assertFalse(any("sk-ant" in p for p in job.probe_problems(bad)))


class Scan(unittest.TestCase):
    """#98 trusted output scan: unit-level; the hosted V3 step runs scan-selftest on a runner."""
    SECRET = "sk-ant-oat01-" + "z" * 50

    def test_secret_hits(self):
        import base64
        self.assertEqual(job.secret_hits(b"plain text", [self.SECRET]), [])
        for data in (self.SECRET.encode(), base64.b64encode(self.SECRET.encode()), self.SECRET.encode().hex().encode()):
            self.assertTrue(job.secret_hits(b"x " + data + b" y", [self.SECRET]))
        for shaped in (b"ghp_" + b"a" * 36, b"github_pat_" + b"b" * 60, b"-----BEGIN RSA PRIVATE KEY-----",
                       b"sk-ant-api03-" + b"c" * 30):
            self.assertTrue(job.secret_hits(shaped, []), shaped)
        for prefix in (b"", b"a", b"ab"):  # base64 at every alignment, standard and URL-safe
            enc = base64.b64encode(prefix + self.SECRET.encode())
            self.assertTrue(job.secret_hits(enc, [self.SECRET]), prefix)
            self.assertTrue(job.secret_hits(base64.urlsafe_b64encode(prefix + self.SECRET.encode()),
                                            [self.SECRET]), prefix)
        self.assertTrue(job.secret_hits(self.SECRET.encode().hex().upper().encode(), [self.SECRET]))
        self.assertEqual(job.secret_hits(b"short", ["abc"]), [])  # empty or short values are not scanned
        hit = job.secret_hits(self.SECRET.encode(), [self.SECRET])
        self.assertFalse(any(self.SECRET[:12] in h for h in hit))  # reasons never quote the value

    def test_selftest(self):
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(job.cmd_scan_selftest(), 0)


class Bundle(Repo):
    def test_scan_reads_every_object_and_message(self):
        out = Path(self.dir, "out")
        out.mkdir()
        git(self.dir, "checkout", "-q", "-b", "work")
        self.commit("modules/delay/a.h", "fine")
        Path(self.dir, "modules/delay/b.h").write_text("fine")
        git(self.dir, "add", "-A")
        git(self.dir, "commit", "-q", "-m", "msg ghp_" + "d" * 36)
        git(self.dir, "bundle", "create", "-q", str(out / "commits.bundle"), "HEAD", f"^{self.base}")
        git(self.dir, "checkout", "-q", "main")
        self.assertTrue(job.scan_outputs(out, [], self.dir, self.base))
        (out / "commits.bundle").unlink()
        self.assertEqual(job.scan_outputs(out, [], self.dir, self.base), [])
        (out / "review.md").write_text("Reviewed abcdef0: ok")
        self.assertEqual(job.scan_outputs(out, [], self.dir, self.base), [])

    def test_canonical_bundle_holds_only_scanned_objects(self):
        # gpt-reviewer on #103: an extra ref or object in the model's bundle is not uploaded
        out = Path(self.dir, "out")
        out.mkdir()
        git(self.dir, "checkout", "-q", "-b", "work")
        new = self.commit("modules/delay/a.h", "fine")
        git(self.dir, "checkout", "-q", "-b", "extra")
        self.commit("modules/delay/hidden.h", "ghp_" + "e" * 36)
        git(self.dir, "checkout", "-q", "work")
        git(self.dir, "bundle", "create", "-q", str(out / "commits.bundle"), "work", "extra", f"^{self.base}")
        self.assertTrue(job.scan_outputs(out, [], self.dir, self.base))  # two heads: refused
        git(self.dir, "bundle", "create", "-q", str(out / "commits.bundle"), "HEAD", f"^{self.base}")
        self.assertEqual(job.scan_outputs(out, [], self.dir, self.base, canonical=True), [])
        heads = git(self.dir, "bundle", "list-heads", str(out / "commits.bundle")).splitlines()
        self.assertEqual(heads, [f"{new} refs/agent/canonical"])
        objs = git(self.dir, "rev-list", "--objects", new, f"^{self.base}").splitlines()
        self.assertEqual(job.bundle_objects(self.dir, out / "commits.bundle", self.base)[0], new)
        self.assertEqual(len(job.bundle_objects(self.dir, out / "commits.bundle", self.base)[1]), len(objs))

    def test_fix_publish_fetches_pr_only_base_before_scan(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        import os
        # A main-only clone does not hold the thin fix bundle's PR-only prerequisite.
        git(self.dir, "checkout", "-q", "-b", "agent/5-task")
        pr_base = self.commit("modules/delay/a.h", "pr only")
        with tempfile.TemporaryDirectory() as consumer, tempfile.TemporaryDirectory() as outdir:
            git(consumer, "clone", "-q", "--single-branch", "--branch", "main", "--no-local", self.dir, "repo")
            checkout = Path(consumer, "repo")
            self.assertNotEqual(subprocess.run(["git", "cat-file", "-e", pr_base], cwd=checkout,
                                              capture_output=True).returncode, 0)
            new = self.commit("modules/delay/a.h", "fixed")
            git(self.dir, "bundle", "create", "-q", str(Path(outdir, "commits.bundle")), "HEAD", f"^{pr_base}")
            # Remote branch remains at the expected base until publish pushes the fix.
            git(self.dir, "reset", "--hard", pr_base)
            git(self.dir, "checkout", "-q", "main")
            class GH:
                repo = "o/r"
                def req(self, method, path, body=None):
                    if method == "GET" and path == "pulls/20":
                        return {"head": {"sha": pr_base, "ref": "agent/5-task", "repo": {"full_name": "o/r"}}}
                    return {}
            args = SimpleNamespace(mode="fix", issue=5, pr=20, sha=pr_base, dir=outdir)
            previous = os.getcwd()
            try:
                os.chdir(checkout)
                with patch.object(job, "_task", return_value=({"title": "task"}, {"paths": ["modules/**"]})), \
                     patch.object(job.loop, "dispatch_ci"):
                    self.assertEqual(job.cmd_publish(GH(), {}, args), 0)
                self.assertEqual(git(self.dir, "rev-parse", "agent/5-task"), new)
            finally:
                os.chdir(previous)

    def test_publish_refuses_claude_config(self):
        new = self.commit(".claude/settings.json", "{}")
        errors = job.check_commits(self.dir, self.base, new, ["**"])
        self.assertTrue(any(".claude/settings.json" in e for e in errors), errors)

    def test_guard_config_changes(self):
        git(self.dir, "update-ref", "refs/remotes/origin/main", self.base)
        self.assertEqual(job.config_changes(self.dir), [])
        self.commit("modules/delay/x.h", "1")
        self.assertEqual(job.config_changes(self.dir), [])
        self.commit(".claude/settings.json", "{}")
        Path(self.dir, ".mcp.json").write_text("{}")  # untracked counts too
        self.assertEqual(job.config_changes(self.dir), [".claude/settings.json", ".mcp.json"])


if __name__ == "__main__":
    unittest.main()
