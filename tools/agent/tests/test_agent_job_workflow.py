# SPDX-License-Identifier: GPL-3.0-only
"""agent-job.yml: the agent user's git commands run from a directory it can read (lab #1009)."""
import os
import re
import unittest

WORKFLOW = os.path.join(os.path.dirname(__file__), "..", "..", "..", ".github", "workflows", "agent-job.yml")


class AgentJobWorkflowTest(unittest.TestCase):
    def test_agent_git_runs_from_root(self):
        with open(WORKFLOW, encoding="utf-8") as f:
            text = f.read()
        step = text.split("- name: Unprivileged agent user", 1)[1].split("\n      - name:", 1)[0]
        self.assertRegex(step, r"\n\s*cd /\n")
        self.assertLess(step.index("cd /\n"), step.index("sudo -u agent -H git"))


if __name__ == "__main__":
    unittest.main()
