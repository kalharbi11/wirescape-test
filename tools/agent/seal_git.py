# SPDX-License-Identifier: GPL-3.0-only
"""A197 item 3: the seal's git, run as the agent user. The work tree's .git/config and the agent's global
config are agent-controlled, so git runs with them suppressed, and nothing git prints is ever shown: this
script prints one fixed line with an exit code. The workflow also sends all output to a runner-private file."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys

SAFE_ENV_DROP = re.compile(r"^(GIT_DIR|GIT_WORK_TREE|GIT_INDEX_FILE|GIT_OBJECT_DIRECTORY|GIT_ALTERNATE_OBJECT_DIRECTORIES"
                           r"|GIT_CONFIG.*|GIT_EXTERNAL_DIFF|GIT_PAGER|GIT_SSH.*|GIT_ASKPASS|GIT_EXEC_PATH)$")


def git_command(*args) -> list[str]:
    return ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *args]


def git_env(env) -> dict:
    out = {k: v for k, v in env.items() if not SAFE_ENV_DROP.match(k)}
    out["GIT_CONFIG_GLOBAL"] = "/dev/null"
    out["GIT_CONFIG_NOSYSTEM"] = "1"
    return out


def seal(repo: str, start: str, out: str) -> int:
    import os
    env = git_env(os.environ)

    def run(*args):
        return subprocess.run(git_command(*args), cwd=repo, env=env, capture_output=True, text=True, check=True).stdout.strip()

    if not re.fullmatch(r"[0-9a-f]{40}", start):
        return 2
    try:
        count = run("rev-list", "--count", f"{start}..HEAD")
        if not re.fullmatch(r"[0-9]+", count):
            return 1
        if int(count) > 0:
            run("bundle", "create", f"{out}/commits.bundle", "HEAD", f"^{start}")
    except subprocess.CalledProcessError as e:
        return e.returncode or 1
    except OSError:
        return 1
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="seal_git.py")
    p.add_argument("--repo", required=True)
    p.add_argument("--start", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    rc = seal(a.repo, a.start, a.out)
    print("seal git: ok" if rc == 0 else f"seal git: failed (exit {rc})")
    return 0 if rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
