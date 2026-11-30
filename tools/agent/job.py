# SPDX-License-Identifier: GPL-3.0-only
"""agent-job.yml steps (lab ruling A165; docs/AGENT_LOOP.md).

  job.py prompt  --mode M --issue N [--pr P --sha S] --out FILE   # prepare job: read-only token
  job.py publish --mode M --issue N [--pr P --sha S] --dir DIR    # publish job: write token, main's code

The model job never runs this file with a token. Publish trusts nothing the model job produced: it
re-checks the task, refuses commits outside the issue's paths and checks the review's shape.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import loop  # noqa: E402

HERE = Path(__file__).resolve().parent
MAX_COMMITS = 50
LOG_TAIL = 150


# ----------------------------------------------------------------------------- pure helpers

def build_prompt(template: str, issue: dict, comments: list[dict], trusted: list[str], extra: str = "") -> str:
    parts = [template.rstrip(), "", f"# Task: issue #{issue['number']}: {issue['title']}", "", issue["body"] or ""]
    kept = [c for c in comments if c["login"] in trusted]
    if kept:
        parts += ["", "## Issue comments from trusted logins"]
        parts += [f"\n### {c['login']}\n{c['body']}" for c in kept]
    if extra:
        parts += ["", extra]
    return "\n".join(parts) + "\n"


def review_error(text: str, sha: str) -> str | None:
    lines = (text or "").splitlines()
    first = lines[0].strip() if lines else ""
    m = loop.REVIEW_OK.match(first) or loop.REVIEW_CHANGES.match(first)
    if not m:
        return "first line is neither `Reviewed <sha7>: ok` nor `Changes requested <sha7>:`"
    if m[1] != sha[:7]:
        return f"review names {m[1]}, not the head {sha[:7]}"
    if first.startswith("Changes") and not any(line.strip() for line in lines[1:]):
        return "`Changes requested` needs a numbered list"
    return None


def handoff_comment(mode: str, text: str) -> str:
    """A fixed first line, so a model's handoff can never read as a review verdict."""
    return f"**Agent handoff ({mode})**\n\n{text.strip() or '(no handoff.md)'}"


def branch_for(issue: int, title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40].strip("-")
    return f"agent/{issue}-{slug or 'task'}"


def _git(cwd, *args) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def check_commits(cwd, base: str, new: str, globs: list[str]) -> list[str]:
    """Errors for base..new: no commits, merges, too many commits, or any path outside globs."""
    count = int(_git(cwd, "rev-list", "--count", f"{base}..{new}"))
    if count == 0:
        return ["no new commits"]
    errors = []
    if count > MAX_COMMITS:
        errors.append(f"{count} commits (at most {MAX_COMMITS})")
    if _git(cwd, "rev-list", "--merges", f"{base}..{new}"):
        errors.append("merge commits are refused")
    names = set(_git(cwd, "log", "--format=", "--name-only", "--no-renames", f"{base}..{new}").split("\n"))
    errors += [f"outside the task's paths: {p}" for p in sorted(names) if p and not loop.path_allowed(p, globs)]
    return errors


# ----------------------------------------------------------------------------- GitHub steps

def _task(gh: loop.GitHub, cfg: dict, n: int) -> tuple[dict, dict]:
    raw = gh.req("GET", f"issues/{n}")
    issue = {"number": n, "title": raw["title"], "body": raw["body"] or "", "author": raw["user"]["login"]}
    block = loop.parse_block(issue["body"])
    if isinstance(block, str):
        sys.exit(f"issue #{n}: {block}")
    if raw["state"] != "open" or issue["author"] not in cfg["trusted_logins"] \
            or loop.queued_by(gh, n) not in cfg["trusted_logins"]:
        sys.exit(f"issue #{n} is not an open task queued by a trusted login")
    return issue, block


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _job_log(gh: loop.GitHub, job_id: int) -> str:
    """Tail of a job log. The token goes to the API only, never to the storage redirect."""
    req = urllib.request.Request(f"{gh.api}/repos/{gh.repo}/actions/jobs/{job_id}/logs", headers={
        "Authorization": f"Bearer {gh.token}", "User-Agent": "wirescape-agent-loop"})
    try:
        urllib.request.build_opener(_NoRedirect).open(req, timeout=60)
        return ""
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 307) or not e.headers.get("Location"):
            return ""
        with urllib.request.urlopen(e.headers["Location"], timeout=60) as resp:
            text = resp.read().decode("utf-8", "replace")
    return "\n".join(text.splitlines()[-LOG_TAIL:])


def _ci_failures(gh: loop.GitHub, sha: str) -> str:
    out = []
    for wf in ("t0", "t1"):
        runs = gh.req("GET", f"actions/workflows/{wf}.yml/runs?head_sha={sha}&per_page=5")["workflow_runs"]
        if not runs or runs[0]["conclusion"] in ("success", None):
            continue
        for j in gh.req("GET", f"actions/runs/{runs[0]['id']}/jobs?per_page=100")["jobs"]:
            if j["conclusion"] in ("failure", "timed_out", "cancelled"):
                out.append(f"### {wf}: {j['name']} ({j['conclusion']})\n```\n{_job_log(gh, j['id'])}\n```")
    return "## Failing CI at the head\n\n" + "\n\n".join(out) if out else ""


def cmd_prompt(gh: loop.GitHub, cfg: dict, a) -> int:
    issue, _ = _task(gh, cfg, a.issue)
    template = (HERE / "prompts" / f"{a.mode}.md").read_text(encoding="utf-8")
    extra = []
    if a.mode != "build":
        bots = [x for x in cfg["trusted_logins"] if x.endswith("[bot]")]
        reviews = [c["body"] for c in loop.comments(gh, a.pr)
                   if c["login"] in bots and (loop.REVIEW_CHANGES.match(c["body"].splitlines()[0] if c["body"] else ""))]
        if a.mode == "fix" and reviews:
            extra.append("## Latest review\n\n" + reviews[-1])
        if a.mode == "fix":
            extra.append(_ci_failures(gh, a.sha))
        extra.append(f"## Pull request\n\n#{a.pr} at head `{a.sha}`; the diff against main follows.")
    text = build_prompt(template, issue, loop.comments(gh, a.issue), cfg["trusted_logins"], "\n\n".join(extra))
    Path(a.out).write_text(text, encoding="utf-8")
    return 0


def _dispatch_ci(gh: loop.GitHub, branch: str) -> None:
    for wf in ("t0.yml", "t1.yml"):
        gh.req("POST", f"actions/workflows/{wf}/dispatches", {"ref": branch})


def cmd_publish(gh: loop.GitHub, cfg: dict, a) -> int:
    run_url = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{gh.repo}/actions/runs/" \
              f"{os.environ.get('GITHUB_RUN_ID', '')}"
    issue, block = _task(gh, cfg, a.issue)
    out = Path(a.dir)
    if a.mode == "review":
        text = (out / "review.md").read_text(encoding="utf-8") if (out / "review.md").is_file() else ""
        err = review_error(text, a.sha)
        if err:
            sys.exit(f"review.md refused: {err}")
        if gh.req("GET", f"pulls/{a.pr}")["head"]["sha"] != a.sha:
            print("the PR head moved; this review is stale and is not posted")
            return 0
        gh.req("POST", f"issues/{a.pr}/comments", {"body": text.strip() + loop.FOOTER})
        return 0

    bundle = out / "commits.bundle"
    where = a.pr if a.mode == "fix" else a.issue
    if not bundle.is_file():
        sys.exit("no commits.bundle: the model made no commits")
    if a.mode == "fix":
        pull = gh.req("GET", f"pulls/{a.pr}")
        branch = pull["head"]["ref"]
        if pull["head"]["sha"] != a.sha or not branch.startswith(f"agent/{a.issue}-"):
            sys.exit("the PR moved or is not this task's agent branch")
        _git(".", "fetch", "--no-tags", "origin", f"refs/heads/{branch}")
        base = a.sha
    else:
        branch = branch_for(a.issue, issue["title"])
    _git(".", "fetch", "--no-tags", str(bundle), "HEAD")
    new = _git(".", "rev-parse", "FETCH_HEAD")
    if a.mode == "build":
        base = _git(".", "merge-base", "HEAD", new)
    elif subprocess.run(["git", "merge-base", "--is-ancestor", base, new]).returncode:
        sys.exit("the fix does not build on the PR head")
    errors = check_commits(".", base, new, block["paths"])
    if errors:
        gh.req("POST", f"issues/{where}/comments", {"body": "The agent job's commits were refused:\n"
               + "\n".join(f"- {e}" for e in errors) + f"\n\nRun: {run_url}" + loop.FOOTER})
        sys.exit("\n".join(errors))
    _git(".", "push", "origin", f"{new}:refs/heads/{branch}")  # never forced: a fix must fast-forward
    handoff = (out / "handoff.md").read_text(encoding="utf-8") if (out / "handoff.md").is_file() else ""
    if a.mode == "build":
        pull = gh.req("POST", "pulls", {"title": issue["title"], "head": branch, "base": "main", "draft": False,
                                        "body": f"Closes #{a.issue}\n\nOpened by the agent loop "
                                                f"(docs/AGENT_LOOP.md) from {run_url}. The handoff is the first "
                                                "comment." + loop.FOOTER})
        where = pull["number"]
    _dispatch_ci(gh, branch)
    gh.req("POST", f"issues/{where}/comments", {"body": handoff_comment(a.mode, handoff) + loop.FOOTER})
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="job.py")
    p.add_argument("command", choices=("prompt", "publish"))
    p.add_argument("--mode", required=True, choices=("build", "fix", "review"))
    p.add_argument("--issue", required=True, type=int)
    p.add_argument("--pr", type=int, default=0)
    p.add_argument("--sha", default="")
    p.add_argument("--out")
    p.add_argument("--dir")
    a = p.parse_args(argv)
    if a.mode != "build" and (not a.pr or not re.fullmatch(r"[0-9a-f]{40}", a.sha)):
        p.error("fix and review need --pr and the full --sha")
    gh = loop.GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
    cfg = loop.load_config()
    return cmd_prompt(gh, cfg, a) if a.command == "prompt" else cmd_publish(gh, cfg, a)


if __name__ == "__main__":
    sys.exit(main())
