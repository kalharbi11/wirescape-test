# SPDX-License-Identifier: GPL-3.0-only
"""decide() rules from docs/AGENT_LOOP.md, on fake snapshots (no network)."""
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import loop  # noqa: E402

NOW = dt.datetime(2026, 12, 1, 15, 0, tzinfo=dt.timezone.utc)
BOT = "github-actions[bot]"
H = "a" * 40
CFG = {"slots": 2, "max_jobs_per_day": 12, "max_fix_rounds": 2,
       "trusted_logins": ["kalharbi11", BOT, "wirescape-agent[bot]"],
       "serial_paths": ["tools/**", ".github/workflows/**", "LAB_PIN"],
       "models": {"light": "haiku", "standard": "sonnet", "heavy": "opus"}, "paused": False}


def block(paths="modules/delay/**, modules/README.md", tier="standard", depends=""):
    dep = f"depends: {depends}\n" if depends else ""
    return f"Do it.\n<!-- agent-task\ntier: {tier}   # light | standard | heavy\npaths: {paths}\n{dep}-->\n"


def issue(n, labels=("agent/queued",), body=None, by="kalharbi11", comments=(), created=None):
    return {"number": n, "title": f"T{n}: task", "body": block() if body is None else body,
            "labels": list(labels), "created_at": created or f"2026-11-30T10:{n % 60:02d}:00Z",
            "queued_by": by, "author": "kalharbi11", "comments": list(comments)}


def pr(n, issue_n, head=H, files=("modules/delay/dsp.h",), comments=(), labels=()):
    return {"number": n, "branch": f"agent/{issue_n}-task", "head_sha": head,
            "files": list(files), "comments": list(comments), "labels": list(labels)}


def run(wf, head=H, status="completed", conclusion="success", title="", created="2026-12-01T12:00:00Z"):
    return {"id": 1, "workflow": wf, "head_sha": head, "status": status, "conclusion": conclusion,
            "url": "https://x/run/1", "created_at": created, "title": title}


def job(mode, issue_n, pr_n=0, sha="", **kw):
    return run("agent-job", title=f"agent-job {mode} issue {issue_n} pr {pr_n} sha {sha}", **kw)


def snap(issues=(), prs=(), runs=(), board=None):
    return {"issues": list(issues), "prs": list(prs), "runs": list(runs), "board": board}


def ops(actions, op):
    return [a for a in actions if a["op"] == op]


class Block(unittest.TestCase):
    def test_parse(self):
        b = loop.parse_block(block(depends="#62, #64"))
        self.assertEqual(b, {"tier": "standard", "paths": ["modules/delay/**", "modules/README.md"],
                             "depends": [62, 64]})

    def test_invalid(self):
        for body in ("no block", block(tier="huge"), block(paths=""), block(paths="../x"),
                     "<!-- agent-task\ntier: light\npaths: a\nwho: me\n-->"):
            self.assertIsInstance(loop.parse_block(body), str, body)

    def test_globs(self):
        self.assertTrue(loop.path_allowed("modules/delay/a/b.h", ["modules/delay/**"]))
        self.assertFalse(loop.path_allowed("modules/delayx/a.h", ["modules/delay/**"]))
        self.assertFalse(loop.path_allowed("modules/x/README.md", ["modules/*.md"]))
        self.assertTrue(loop.globs_overlap(["tools/**"], ["tools/agent/loop.py"]))
        self.assertFalse(loop.globs_overlap(["modules/delay/**"], ["modules/README.md"]))


class Rules(unittest.TestCase):
    def test_paused_only_board(self):
        for cfg, board in ((dict(CFG, paused=True), None),
                           (CFG, {"number": 1, "labels": ["agent/paused"]})):
            acts = loop.decide(snap([issue(5)], board=board), cfg, NOW)
            self.assertEqual([a["op"] for a in acts], ["board"])

    def test_release_and_start(self):
        acts = loop.decide(snap([issue(5)]), CFG, NOW)
        self.assertIn({"op": "label", "issue": 5, "add": ["agent/ready"], "remove": []}, acts)
        d = ops(acts, "dispatch")
        self.assertEqual(d[0]["workflow"], "agent-job.yml")
        self.assertEqual(d[0]["inputs"], {"issue": "5", "mode": "build", "pr": "0", "sha": "",
                                           "model": "sonnet"})
        self.assertTrue(any(a["op"] == "comment" and a["body"].startswith("Claimed: agent-loop; 2026-12-01")
                            for a in acts))

    def test_depends_open_waits(self):
        acts = loop.decide(snap([issue(5, body=block(depends="#6")), issue(6, labels=())]), CFG, NOW)
        self.assertFalse(ops(acts, "dispatch"))
        acts = loop.decide(snap([issue(5, body=block(depends="#6"))]), CFG, NOW)
        self.assertTrue(ops(acts, "dispatch"))

    def test_untrusted_and_invalid_comment_once(self):
        acts = loop.decide(snap([issue(5, by="stranger"), issue(7, body="nothing")]), CFG, NOW)
        self.assertFalse(ops(acts, "dispatch"))
        self.assertEqual(sorted(a["issue"] for a in ops(acts, "comment")), [5, 7])
        said = [{"login": BOT, "body": loop.INVALID_MARK + " x"}]
        acts = loop.decide(snap([issue(7, body="nothing", comments=said)]), CFG, NOW)
        self.assertFalse(ops(acts, "comment"))

    def test_slots_budget_and_overlap(self):
        three = [issue(n, labels=("agent/queued", "agent/ready"),
                       body=block(paths=f"modules/m{n}/**")) for n in (1, 2, 3)]
        self.assertEqual(len(ops(loop.decide(snap(three), CFG, NOW), "dispatch")), 2)
        busy = [job("build", 9, status="in_progress")]
        self.assertEqual(len(ops(loop.decide(snap(three, runs=busy), CFG, NOW), "dispatch")), 1)
        spent = [job("build", 100 + i) for i in range(12)]
        self.assertFalse(ops(loop.decide(snap(three, runs=spent), CFG, NOW), "dispatch"))
        same = [issue(n, labels=("agent/queued", "agent/ready")) for n in (1, 2)]
        self.assertEqual([a["inputs"]["issue"] for a in ops(loop.decide(snap(same), CFG, NOW), "dispatch")],
                         ["1"])
        serial = [issue(1, labels=("agent/queued", "agent/ready"), body=block(paths="tools/a.py")),
                  issue(2, labels=("agent/queued", "agent/ready"), body=block(paths="LAB_PIN"))]
        self.assertEqual(len(ops(loop.decide(snap(serial), CFG, NOW), "dispatch")), 1)
        open_pr = snap(three[:1], prs=[pr(20, 9, files=["modules/m1/x.h"])])
        self.assertFalse([a for a in ops(loop.decide(open_pr, CFG, NOW), "dispatch")
                          if a["workflow"] == "agent-job.yml"])

    def test_ci_missing_dispatched(self):
        acts = loop.decide(snap([issue(5, labels=("agent/in-progress",))], [pr(20, 5)]), CFG, NOW)
        self.assertEqual(ops(acts, "ci"), [{"op": "ci", "pr": 20, "sha": H, "ref": "agent/5-task",
                                            "workflows": ["t0.yml", "t1.yml"]}])

    def test_review_then_merge(self):
        green = [run("t0"), run("t1")]
        acts = loop.decide(snap([issue(5, labels=("agent/in-progress",))], [pr(20, 5)], green), CFG, NOW)
        self.assertEqual(ops(acts, "dispatch")[0]["inputs"]["mode"], "review")
        ok = [{"login": BOT, "body": f"Reviewed {H[:7]}: ok\n\n---"}]
        acts = loop.decide(snap([issue(5, labels=("agent/in-progress",))], [pr(20, 5, comments=ok)], green),
                           CFG, NOW)
        self.assertEqual(ops(acts, "merge"), [{"op": "merge", "pr": 20, "sha": H, "issue": 5,
                                               "title": "T5: task (#20)"}])
        # a review of an older head, or by a person, does not merge
        old = [{"login": BOT, "body": "Reviewed bbbbbbb: ok"}, {"login": "kalharbi11", "body": ok[0]["body"]}]
        acts = loop.decide(snap([], [pr(20, 5, comments=old)], green), CFG, NOW)
        self.assertFalse(ops(acts, "merge"))

    def test_docs_only_needs_only_review(self):
        ok = [{"login": BOT, "body": f"Reviewed {H[:7]}: ok"}]
        acts = loop.decide(snap([], [pr(20, 5, files=["README.md"], comments=ok)]), CFG, NOW)
        self.assertTrue(ops(acts, "merge"))

    def test_fix_rounds_then_architect(self):
        red = [run("t0", conclusion="failure"), run("t1")]
        acts = loop.decide(snap([], [pr(20, 5)], red), CFG, NOW)
        self.assertEqual(ops(acts, "dispatch")[0]["inputs"]["mode"], "fix")
        self.assertIn({"op": "label", "issue": 20, "add": ["fix-round/1"], "remove": [], "after_dispatch": True},
                      acts)
        acts = loop.decide(snap([], [pr(20, 5, labels=["fix-round/2"])], red), CFG, NOW)
        self.assertFalse(ops(acts, "dispatch"))
        self.assertEqual(ops(acts, "architect")[0]["run"]["workflow"], "t0")
        changes = [{"login": BOT, "body": f"Changes requested {H[:7]}:\n1. x"}]
        acts = loop.decide(snap([], [pr(20, 5, comments=changes)], [run("t0"), run("t1")]), CFG, NOW)
        self.assertEqual(ops(acts, "dispatch")[0]["inputs"]["mode"], "fix")
        # a fix already ran on this head and changed nothing: stop
        acts = loop.decide(snap([], [pr(20, 5)], red + [job("fix", 5, 20, H[:7])]), CFG, NOW)
        self.assertTrue(ops(acts, "architect"))
        # needs/architect: never touched again
        acts = loop.decide(snap([], [pr(20, 5, labels=["needs/architect"])], red), CFG, NOW)
        self.assertEqual([a["op"] for a in acts], ["board"])

    def test_wait_while_job_runs(self):
        busy = [run("t0", conclusion="failure"), run("t1"), job("fix", 5, 20, H[:7], status="queued")]
        acts = loop.decide(snap([], [pr(20, 5)], busy), CFG, NOW)
        self.assertEqual([a["op"] for a in acts], ["board"])

    def test_job_without_pr_blocked(self):
        acts = loop.decide(snap([issue(5, labels=("agent/queued", "agent/in-progress"))],
                                runs=[job("build", 5, conclusion="failure")]), CFG, NOW)
        self.assertIn({"op": "label", "issue": 5, "add": ["agent/blocked"], "remove": ["agent/in-progress"]},
                      acts)
        acts = loop.decide(snap([issue(5, labels=("agent/queued", "agent/in-progress"))],
                                runs=[job("build", 5, status="in_progress")]), CFG, NOW)
        self.assertEqual([a["op"] for a in acts], ["board"])

    def test_retry_dispatch_not_reblocked_by_older_run(self):
        # A ready retry whose previous build failed earlier: the new dispatch must not be blocked
        # in the same pass against the old, completed run.
        old = job("build", 5, conclusion="failure", created="2026-12-01T10:00:00Z")
        acts = loop.decide(snap([issue(5, labels=("agent/queued", "agent/ready"))], runs=[old]), CFG, NOW)
        d = ops(acts, "dispatch")
        self.assertEqual([(a["workflow"], a["inputs"]["mode"], a["inputs"]["issue"]) for a in d],
                         [("agent-job.yml", "build", "5")])
        self.assertFalse([a for a in ops(acts, "label") if "agent/blocked" in a["add"]])
        self.assertFalse([a for a in ops(acts, "comment") if a["body"].startswith("agent/blocked")])

    def test_retry_replacement_run_evaluated_next_pass(self):
        # Next tick: the replacement is queued (protected), then if it ends without a PR it blocks.
        old = job("build", 5, conclusion="failure", created="2026-12-01T10:00:00Z")
        queued = job("build", 5, status="queued", created="2026-12-01T14:00:00Z")
        acts = loop.decide(snap([issue(5, labels=("agent/queued", "agent/in-progress"))],
                                runs=[old, queued]), CFG, NOW)
        self.assertEqual([a["op"] for a in acts], ["board"])
        done = job("build", 5, conclusion="failure", created="2026-12-01T14:00:00Z")
        acts = loop.decide(snap([issue(5, labels=("agent/queued", "agent/in-progress"))],
                                runs=[old, done]), CFG, NOW)
        self.assertIn({"op": "label", "issue": 5, "add": ["agent/blocked"], "remove": ["agent/in-progress"]},
                      acts)

    def test_stale_in_progress_still_blocked_when_another_build_dispatched(self):
        # Issue 5's latest attempt ended without a PR and nothing was dispatched for it this pass:
        # it stays blocked, even though issue 7 is dispatched in the same pass.
        failed = job("build", 5, conclusion="failure", created="2026-12-01T10:00:00Z")
        acts = loop.decide(snap([issue(5, labels=("agent/queued", "agent/in-progress")),
                                 issue(7, labels=("agent/queued", "agent/ready"))],
                                runs=[failed]), CFG, NOW)
        self.assertEqual([a["inputs"]["issue"] for a in ops(acts, "dispatch")], ["7"])
        self.assertIn({"op": "label", "issue": 5, "add": ["agent/blocked"], "remove": ["agent/in-progress"]},
                      acts)
        self.assertEqual([a["issue"] for a in ops(acts, "label") if "agent/blocked" in a["add"]], [5])

    def test_ci_dispatched_once_per_head(self):
        # Item 3 (#98): a trusted marker for this head means t0/t1 were already dispatched; a tick that
        # runs before those runs are listed must not dispatch them again.
        mark = [{"login": BOT, "body": loop.ci_mark(H) + "\nCI dispatched.", "created_at": "2026-12-01T14:50:00Z"}]
        acts = loop.decide(snap([issue(5, labels=("agent/in-progress",))], [pr(20, 5, comments=mark)]), CFG, NOW)
        self.assertFalse([a for a in ops(acts, "dispatch") if a["workflow"] in ("t0.yml", "t1.yml")])
        self.assertFalse(ops(acts, "ci"))
        # the marker in the PR body written by publish counts too (build mode opens the PR with it)
        p = dict(pr(20, 5), body=loop.ci_mark(H) + "\nCloses #5", author=BOT, created_at="2026-12-01T14:55:00Z")
        self.assertFalse(ops(loop.decide(snap([], [p]), CFG, NOW), "ci"))
        # a marker for an older head, by a person, or not on the first line does not count
        for c in ({"login": BOT, "body": loop.ci_mark("b" * 40)},
                  {"login": "kalharbi11", "body": loop.ci_mark(H)},
                  {"login": BOT, "body": "x\n" + loop.ci_mark(H)}):
            acts = loop.decide(snap([], [pr(20, 5, comments=[c])]), CFG, NOW)
            self.assertEqual(ops(acts, "ci"), [{"op": "ci", "pr": 20, "sha": H, "ref": "agent/5-task",
                                                "workflows": ["t0.yml", "t1.yml"]}], c)
        p = dict(pr(20, 5), body=loop.ci_mark(H), author="stranger", created_at="2026-12-01T14:55:00Z")
        self.assertTrue(ops(loop.decide(snap([], [p]), CFG, NOW), "ci"))
        p = dict(pr(20, 5), body=loop.ci_mark(H), author=BOT)  # a marker with no time counts as stale
        self.assertTrue(ops(loop.decide(snap([], [p]), CFG, NOW), "ci"))

    def test_ci_marker_expires_then_architect(self):
        # A marker whose runs never appeared (a dispatch failed) is trusted for 30 minutes only: then CI is
        # dispatched once more; a second stale marker sends the PR to the architect instead of waiting forever.
        old = {"login": BOT, "body": loop.ci_mark(H), "created_at": "2026-12-01T14:00:00Z"}
        acts = loop.decide(snap([], [pr(20, 5, comments=[old])]), CFG, NOW)
        self.assertEqual(len(ops(acts, "ci")), 1)
        acts = loop.decide(snap([], [pr(20, 5, comments=[old, dict(old, created_at="2026-12-01T14:20:00Z")])]),
                           CFG, NOW)
        self.assertFalse(ops(acts, "ci"))
        self.assertEqual([a["pr"] for a in ops(acts, "architect")], [20])


    def test_board_lists(self):
        acts = loop.decide(snap([issue(5, labels=("agent/queued", "agent/blocked"))]), CFG, NOW)
        self.assertIn("#5", ops(acts, "board")[0]["body"])


class FakeGitHub:
    """Records requests; raises HTTPError for the (method, path-prefix) pairs in fail."""

    def __init__(self, fail=()):
        self.calls, self.fail, self.repo = [], dict(fail), "o/r"

    def req(self, method, path, body=None):
        import io
        import urllib.error
        self.calls.append((method, path, body))
        for (m, prefix), code in self.fail.items():
            if m == method and path.startswith(prefix):
                raise urllib.error.HTTPError(path, code, "nope", {}, io.BytesIO(b""))
        if method == "PUT":
            return {"sha": "c" * 40}
        return {"workflow_runs": [], "jobs": []}


class Execute(unittest.TestCase):
    def test_merge_error_does_not_stop_the_tick(self):
        # Item 1 (#98): a failed merge is caught for that action, the PR goes to needs/architect and the
        # later actions (another merge, the board) still run.
        acts = [{"op": "merge", "pr": 20, "sha": H, "issue": 5, "title": "T5 (#20)"},
                {"op": "merge", "pr": 21, "sha": H, "issue": 6, "title": "T6 (#21)"},
                {"op": "board", "number": 1, "body": "b"}]
        gh = FakeGitHub(fail={("PUT", "pulls/20/merge"): 405})
        errors = loop.execute(gh, acts)
        self.assertEqual(len(errors), 1)
        self.assertIn(("POST", "issues/20/labels", {"labels": ["needs/architect"]}), gh.calls)
        self.assertTrue(any(m == "POST" and p == "issues/20/comments" and "405" in b["body"]
                            for m, p, b in gh.calls))
        self.assertIn(("PUT", "pulls/21/merge"), [(m, p) for m, p, _ in gh.calls])
        self.assertIn(("PATCH", "issues/1"), [(m, p) for m, p, _ in gh.calls])
        self.assertFalse(any(p == "issues/5" for _, p, _ in gh.calls))  # the issue is not closed

    def test_any_action_error_is_isolated(self):
        acts = [{"op": "label", "issue": 5, "add": ["agent/ready"], "remove": []},
                {"op": "board", "number": 1, "body": "b"}]
        gh = FakeGitHub(fail={("POST", "issues/5/labels"): 500})
        self.assertEqual(len(loop.execute(gh, acts)), 1)
        self.assertIn(("PATCH", "issues/1"), [(m, p) for m, p, _ in gh.calls])

    def test_failed_dispatch_skips_its_labels_and_claim(self):
        # Review of #98: a build or fix dispatch that fails must not leave in-progress labels, a claim or a
        # spent fix round behind; the next tick retries from the same state.
        acts = loop.decide(snap([issue(5, labels=("agent/queued", "agent/ready"))]), CFG, NOW)
        gh = FakeGitHub(fail={("POST", "actions/workflows/agent-job.yml/dispatches"): 500})
        errors = loop.execute(gh, acts)
        self.assertEqual(len(errors), 1)
        self.assertIn("5", errors[0])
        self.assertFalse(any(p.startswith("issues/5") for _, p, _ in gh.calls))
        red = [run("t0", conclusion="failure"), run("t1")]
        acts = loop.decide(snap([], [pr(20, 5)], red), CFG, NOW)
        gh = FakeGitHub(fail={("POST", "actions/workflows/agent-job.yml/dispatches"): 500})
        loop.execute(gh, acts)
        self.assertFalse(any(p.startswith("issues/20/labels") for _, p, _ in gh.calls))

    def test_transient_merge_error_is_left_for_the_next_tick(self):
        gh = FakeGitHub(fail={("PUT", "pulls/20/merge"): 502})
        loop.execute(gh, [{"op": "merge", "pr": 20, "sha": H, "issue": 5, "title": "T5 (#20)"}])
        self.assertFalse(any(p == "issues/20/labels" for _, p, _ in gh.calls))

    def test_ci_refused_workflow_retried_alone(self):
        # gpt-reviewer on #103: the marker is an intent; a refused dispatch is recorded per workflow and only
        # that workflow is dispatched again, with no wait for the 30-minute window.
        intent = {"login": BOT, "body": loop.ci_mark(H, ["t0.yml", "t1.yml"]), "created_at": "2026-12-01T14:50:00Z"}
        refused = {"login": BOT, "body": loop.ci_refused_mark(H, ["t1.yml"]), "created_at": "2026-12-01T14:51:00Z"}
        acts = loop.decide(snap([], [pr(20, 5, comments=[intent, refused])], [run("t0", status="in_progress")]),
                           CFG, NOW)
        self.assertEqual([a["workflows"] for a in ops(acts, "ci")], [["t1.yml"]])
        # both refused, reverse order: both again
        refused2 = dict(refused, body=loop.ci_refused_mark(H, ["t1.yml", "t0.yml"]))
        acts = loop.decide(snap([], [pr(20, 5, comments=[intent, refused2])]), CFG, NOW)
        self.assertEqual([sorted(a["workflows"]) for a in ops(acts, "ci")], [["t0.yml", "t1.yml"]])
        # a refusal older than a newer intent does not cancel it
        newer = dict(intent, created_at="2026-12-01T14:55:00Z")
        acts = loop.decide(snap([], [pr(20, 5, comments=[intent, refused2, newer])]), CFG, NOW)
        self.assertFalse(ops(acts, "ci"))
        # a refusal for another head is ignored
        other = dict(refused, body=loop.ci_refused_mark("b" * 40, ["t1.yml"]))
        acts = loop.decide(snap([], [pr(20, 5, comments=[intent, other])]), CFG, NOW)
        self.assertFalse(ops(acts, "ci"))

    def test_ci_partial_refusal_recorded(self):
        gh = FakeGitHub(fail={("POST", "actions/workflows/t1.yml/dispatches"): 422})
        errors = loop.execute(gh, [{"op": "ci", "pr": 20, "sha": H, "ref": "agent/5-task",
                                    "workflows": ["t0.yml", "t1.yml"]}, {"op": "board", "number": 1, "body": "b"}])
        self.assertEqual(len(errors), 1)
        notes = [b["body"] for m, p, b in gh.calls if p == "issues/20/comments"]
        self.assertEqual(notes[0].splitlines()[0], loop.ci_mark(H, ["t0.yml", "t1.yml"]))
        self.assertEqual(notes[1].splitlines()[0], loop.ci_refused_mark(H, ["t1.yml"]))
        self.assertIn(("PATCH", "issues/1"), [(m, p) for m, p, _ in gh.calls])

    def test_dispatch_refusal_both_orders_and_both_refused(self):
        for refused in (["t0.yml"], ["t1.yml"], ["t0.yml", "t1.yml"]):
            gh = FakeGitHub(fail={("POST", f"actions/workflows/{wf}/dispatches"): 422 for wf in refused})
            with self.assertRaises(__import__("urllib.error", fromlist=["HTTPError"]).HTTPError):
                loop.dispatch_ci(gh, 20, H, "agent/5-task", ["t0.yml", "t1.yml"])
            calls = [p for m, p, b in gh.calls if p.endswith("/dispatches")]
            self.assertEqual(len(calls), 2)
            notes = [b["body"] for m, p, b in gh.calls if p == "issues/20/comments"]
            self.assertEqual(notes[0].splitlines()[0], loop.ci_refused_mark(H, refused))

    def test_ci_timeout_is_not_a_refusal(self):
        # an ambiguous timeout may have been accepted: no refusal note, the TTL decides
        class Slow(FakeGitHub):
            def req(self, method, path, body=None):
                if path.endswith("t1.yml/dispatches"):
                    self.calls.append((method, path, body))
                    raise TimeoutError("slow")
                return super().req(method, path, body)
        gh = Slow()
        loop.execute(gh, [{"op": "ci", "pr": 20, "sha": H, "ref": "agent/5-task", "workflows": ["t0.yml", "t1.yml"]}])
        self.assertEqual(len([1 for m, p, b in gh.calls if p == "issues/20/comments"]), 1)

    def test_server_error_is_ambiguous(self):
        for code in (500, 502, 503, 504):
            gh = FakeGitHub(fail={("POST", "actions/workflows/t1.yml/dispatches"): code})
            loop.execute(gh, [{"op": "ci", "pr": 20, "sha": H, "ref": "agent/5-task", "workflows": ["t0.yml", "t1.yml"]}])
            self.assertEqual(len([1 for m, p, b in gh.calls if p == "issues/20/comments"]), 1)

    def test_marker_failure_prevents_dispatch(self):
        gh = FakeGitHub(fail={("POST", "issues/20/comments"): 500})
        self.assertTrue(loop.execute(gh, [{"op": "ci", "pr": 20, "sha": H, "ref": "agent/5-task", "workflows": ["t0.yml", "t1.yml"]}]))
        self.assertFalse(any(p.endswith("/dispatches") for _, p, _ in gh.calls))

    def test_ci_marker_posted_before_dispatch(self):
        gh = FakeGitHub()
        loop.execute(gh, [{"op": "ci", "pr": 20, "sha": H, "ref": "agent/5-task",
                           "workflows": ["t0.yml", "t1.yml"]}])
        kinds = [(m, p) for m, p, _ in gh.calls]
        self.assertEqual(kinds, [("POST", "issues/20/comments"),
                                 ("POST", "actions/workflows/t0.yml/dispatches"),
                                 ("POST", "actions/workflows/t1.yml/dispatches")])
        self.assertTrue(gh.calls[0][2]["body"].startswith(loop.ci_mark(H)))

if __name__ == "__main__":
    unittest.main()
