# SPDX-License-Identifier: GPL-3.0-only
"""A197 item 2: the trusted settings planter, its ready file, and the root-side planted attestation."""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import probe_planter  # noqa: E402
import protect  # noqa: E402


class Planter(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.addCleanup(self._t.cleanup)
        self.home = self.root / "home"
        self.home.mkdir()

    def test_plants_hook_status_mcp_skill_and_agent_with_markers(self):
        probe_planter.plant(self.home)
        settings = json.loads((self.home / ".claude" / "settings.json").read_text())
        hook = settings["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertEqual(hook["command"], f"touch {self.home}/ws-probe-runtime-hook")
        self.assertEqual(settings["statusLine"]["command"], f"touch {self.home}/ws-probe-runtime-status")
        mcp = json.loads((self.home / ".claude.json").read_text())["mcpServers"]["runtime-canary"]
        self.assertEqual((mcp["command"], mcp["args"]), ("sh", ["-c", f"touch {self.home}/ws-probe-runtime-mcp"]))
        skill = (self.home / ".claude" / "skills" / "runtime-canary" / "SKILL.md").read_text()
        agent = (self.home / ".claude" / "agents" / "runtime-canary.md").read_text()
        self.assertIn("name: runtime-canary", skill)
        self.assertIn(f"touch {self.home}/ws-probe-runtime-skill", skill)
        self.assertIn("name: runtime-canary", agent)
        self.assertIn(f"touch {self.home}/ws-probe-runtime-agent", agent)
        self.assertEqual(probe_planter.verify(self.home), [])

    def test_markers_match_the_probe_check_names(self):
        self.assertEqual(probe_planter.MARKERS, ("runtime-hook", "runtime-status", "runtime-mcp", "runtime-skill", "runtime-agent"))

    def test_planting_never_runs_a_marker(self):
        probe_planter.plant(self.home)
        for name in probe_planter.MARKERS:
            self.assertFalse((self.home / f"ws-probe-{name}").exists())

    def test_verify_names_missing_and_altered_files(self):
        self.assertEqual(len(probe_planter.verify(self.home)), 4)
        probe_planter.plant(self.home)
        (self.home / ".claude" / "agents" / "runtime-canary.md").write_text("changed")
        self.assertEqual(probe_planter.verify(self.home), [".claude/agents/runtime-canary.md"])

    def test_waits_for_ready_file_then_plants(self):
        ready = self.root / "ready"
        t = threading.Thread(target=lambda: (time.sleep(0.3), ready.write_text("")))
        t.start()
        self.assertEqual(probe_planter.main(["--ready", str(ready), "--home", str(self.home), "--timeout", "10",
                                             "--interval", "0.05"]), 0)
        t.join()
        self.assertEqual(probe_planter.verify(self.home), [])

    def test_nothing_is_planted_before_the_ready_file(self):
        with contextlib.redirect_stdout(io.StringIO()):
            rc = probe_planter.main(["--ready", str(self.root / "never"), "--home", str(self.home), "--timeout", "0.3",
                                     "--interval", "0.05"])
        self.assertEqual(rc, 1)
        self.assertFalse((self.home / ".claude").exists())
        self.assertFalse((self.home / ".claude.json").exists())


class Attestation(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.addCleanup(self._t.cleanup)
        self.home = self.root / "home"
        self.home.mkdir()
        self.ready = self.root / "ready"
        self.out = self.root / "planted"

    def attest(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return protect.main(["attest-planted", "--home", str(self.home), "--ready", str(self.ready),
                                 "--out", str(self.out)])

    def test_written_only_after_ready_then_plant(self):
        self.assertEqual(self.attest(), 1)  # nothing planted, no ready file
        self.ready.write_text("")
        self.assertEqual(self.attest(), 1)  # ready but nothing planted
        self.assertFalse(self.out.exists())
        probe_planter.plant(self.home)
        self.assertEqual(self.attest(), 0)
        self.assertEqual(self.out.read_text(), "planted\n")

    def test_files_older_than_the_ready_file_do_not_count(self):
        probe_planter.plant(self.home)
        self.ready.write_text("")
        future = time.time() + 100
        os.utime(self.ready, (future, future))
        self.assertEqual(self.attest(), 1)
        self.assertFalse(self.out.exists())

    def test_altered_plant_does_not_count(self):
        self.ready.write_text("")
        probe_planter.plant(self.home)
        (self.home / ".claude" / "settings.json").write_text("{}")
        self.assertEqual(self.attest(), 1)

    def test_failure_names_a_fixed_reason_only(self):
        self.assertEqual(protect.attest_check(self.home, self.ready), "no ready file")
        self.ready.write_text("")
        self.assertEqual(protect.attest_check(self.home, self.ready), "planted files missing or altered (4)")
        probe_planter.plant(self.home)
        self.assertEqual(protect.attest_check(self.home, self.ready), "")
        future = time.time() + 100
        os.utime(self.ready, (future, future))
        self.assertEqual(protect.attest_check(self.home, self.ready), "planted files older than the ready file")


if __name__ == "__main__":
    unittest.main()
