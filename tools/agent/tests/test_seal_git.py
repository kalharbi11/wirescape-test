# SPDX-License-Identifier: GPL-3.0-only
"""A197 item 3: the seal's git runs with the agent's config suppressed and prints nothing raw."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import seal_git  # noqa: E402

SCRIPT = HERE.parent / "seal_git.py"


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class SealGit(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.addCleanup(self._t.cleanup)
        self.repo, self.out = self.root / "work", self.root / "out"
        self.repo.mkdir()
        self.out.mkdir()
        for a in (("init", "-q", "-b", "main"), ("config", "user.email", "t@example.invalid"), ("config", "user.name", "t"),
                  ("commit", "-q", "--allow-empty", "-m", "base")):
            git(self.repo, *a)
        self.start = git(self.repo, "rev-parse", "HEAD")

    def commit(self):
        (self.repo / "x.txt").write_text("x")
        git(self.repo, "add", "x.txt")
        git(self.repo, "commit", "-q", "-m", "x")

    def run_script(self, env=None):
        e = {**os.environ, **(env or {})}
        return subprocess.run([sys.executable, str(SCRIPT), "--repo", str(self.repo), "--start=" + self.start,
                               "--out", str(self.out)], capture_output=True, text=True, env=e)

    def test_command_and_environment_suppress_agent_config(self):
        cmd = seal_git.git_command("rev-list", "--count", "x..HEAD")
        self.assertEqual(cmd[:5], ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"])
        self.assertEqual(cmd[5:], ["rev-list", "--count", "x..HEAD"])
        env = seal_git.git_env({"HOME": "/h", "GIT_DIR": "/evil", "GIT_CONFIG_COUNT": "1", "PATH": "/p"})
        self.assertEqual(env["GIT_CONFIG_GLOBAL"], "/dev/null")
        self.assertEqual(env["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertNotIn("GIT_DIR", env)
        self.assertNotIn("GIT_CONFIG_COUNT", env)
        self.assertEqual(env["PATH"], "/p")

    def test_bundle_written_when_there_are_commits_and_not_otherwise(self):
        r = self.run_script()
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, "seal git: ok", ""))
        self.assertFalse((self.out / "commits.bundle").exists())
        self.commit()
        r = self.run_script()
        self.assertEqual((r.returncode, r.stdout.strip(), r.stderr), (0, "seal git: ok", ""))
        self.assertTrue((self.out / "commits.bundle").is_file())
        self.assertIn("HEAD", git(self.repo, "bundle", "list-heads", str(self.out / "commits.bundle")))

    def test_malformed_config_fails_with_no_raw_text_and_no_bundle(self):
        self.commit()
        with open(self.repo / ".git" / "config", "a") as f:
            f.write("\n[core\n\tsecret-looking = sk-ant-oat01-" + "q" * 30 + "\n")
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.strip(), "seal git: failed (exit 128)")
        self.assertEqual(r.stderr, "")
        for raw in ("bad config", "fatal", "sk-ant", "core", str(self.repo)):
            self.assertNotIn(raw, r.stdout + r.stderr)
        self.assertFalse((self.out / "commits.bundle").exists())

    def test_hostile_global_config_is_ignored(self):
        self.commit()
        home = self.root / "home"
        home.mkdir()
        (home / ".gitconfig").write_text("[core\nbroken\n")
        r = self.run_script({"HOME": str(home), "XDG_CONFIG_HOME": str(home)})
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "seal git: ok"))

    def test_start_must_be_a_commit_id(self):
        self.start = "--output=/tmp/x"
        r = self.run_script()
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.strip(), "seal git: failed (exit 2)")


if __name__ == "__main__":
    unittest.main()
