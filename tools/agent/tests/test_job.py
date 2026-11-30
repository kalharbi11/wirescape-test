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

    def test_slug(self):
        self.assertEqual(job.branch_for(62, "MOD-9-delay: Delay module!"), "agent/62-mod-9-delay-delay-module")


class Paths(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
