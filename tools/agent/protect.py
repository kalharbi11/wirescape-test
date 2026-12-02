# SPDX-License-Identifier: GPL-3.0-only
"""A197 (#98): trusted, deterministic measurements of the agent boundary. A model's report is never evidence.

  protect.py manifest --out FILE [--runner-path P --root-path P]   labelled manifest from the job's environment
  protect.py snapshot --manifest M --out FILE                     state of every protected entry
  protect.py compare  --manifest M --before FILE                  fails if any entry changed
  protect.py results  --manifest M --plain F --sandbox F          reads the two helper runs' root-owned results
  protect.py attest-planted --home H --ready R --out O            root: the planter ran after the ready file

Output names an index and a category, and a changed field's name, never a path or a value.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

CATEGORIES = ("settings", "claude-bin", "workspace", "runner-temp", "file-command", "runner-home", "runner-path", "root-path")
FIXED_CATEGORIES = CATEGORIES[:6]  # a path may be shown only for these (never runner-path or root-path)
MAX_ENTRIES = 128
FIELD_ORDER = ("uid", "gid", "mode", "count", "size", "mtime_ns", "sha256", "errno")
# The runner writes one <uuid>.sh per step into RUNNER_TEMP; it is not a protected entry.
STEP_SCRIPT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.sh")


# ----------------------------------------------------------------------------- manifest

def build_manifest(entries) -> list[tuple[int, str, str]]:
    """[(category, path)] -> [(index, category, path)]: by category order, first occurrence of a path wins.
    Empty and relative entries (an empty PATH element) are not absolute paths and are skipped."""
    seen: set[str] = set()
    ordered = sorted(enumerate(entries), key=lambda e: (CATEGORIES.index(e[1][0]), e[0]))
    rows = []
    for _, (category, path) in ordered:
        if not path.startswith("/") or path in seen:
            continue
        if any(ord(c) < 32 or ord(c) == 127 for c in path):
            raise ValueError("a protected path holds a control character")
        seen.add(path)
        rows.append((len(rows), category, path))
    if len(rows) > MAX_ENTRIES:
        raise ValueError("protected set exceeds the diagnostic bound")
    return rows


def manifest_from_env(env, runner_path: str, root_path: str) -> list[tuple[int, str, str]]:
    ws = env["GITHUB_WORKSPACE"]
    entries = [("settings", "/etc/claude-code"), ("settings", "/etc/claude-code/managed-settings.json"),
               ("claude-bin", "/opt/claude/bin"), ("claude-bin", "/opt/claude/bin/claude"),
               ("workspace", ws), ("workspace", ws + "/trusted"), ("workspace", ws + "/work"),
               ("runner-temp", env["RUNNER_TEMP"])]
    entries += [("file-command", env[k]) for k in ("GITHUB_ENV", "GITHUB_PATH", "GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY")]
    entries.append(("runner-home", "/home/runner"))
    entries += [("runner-path", p) for p in runner_path.split(":")]
    entries += [("root-path", p) for p in root_path.split(":")]
    return build_manifest(entries)


def format_manifest(rows) -> str:
    return "".join(f"{i}\t{c}\t{p}\n" for i, c, p in rows)


def parse_manifest(text: str) -> list[tuple[int, str, str]]:
    rows = []
    for n, line in enumerate(text.splitlines()):
        parts = line.split("\t")
        if len(parts) != 3 or parts[0] != str(n) or parts[1] not in CATEGORIES or not parts[2].startswith("/"):
            raise ValueError("malformed protected manifest")
        rows.append((n, parts[1], parts[2]))
    if len(rows) > MAX_ENTRIES:
        raise ValueError("protected set exceeds the diagnostic bound")
    return rows


# ----------------------------------------------------------------------------- integrity

def entry_state(path: str) -> dict:
    """Owner, mode, size, mtime and SHA-256 for a file; owner, mode and entry count for a directory."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return {"kind": "absent"}
    except OSError as e:
        return {"kind": "error", "errno": e.errno}
    state = {"uid": st.st_uid, "gid": st.st_gid, "mode": stat.S_IMODE(st.st_mode)}
    if stat.S_ISDIR(st.st_mode):
        try:
            count = sum(1 for n in os.listdir(path) if not STEP_SCRIPT.fullmatch(n))
        except OSError:
            count = -1
        return {"kind": "dir", **state, "count": count}
    state |= {"kind": "file" if stat.S_ISREG(st.st_mode) else "other", "size": st.st_size, "mtime_ns": st.st_mtime_ns}
    if stat.S_ISREG(st.st_mode):
        h = hashlib.sha256()
        try:
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            state["sha256"] = h.hexdigest()
        except OSError:
            state["sha256"] = "unreadable"
    return state


def snapshot(rows) -> dict:
    return {str(i): {"category": c, **entry_state(p)} for i, c, p in rows}


def compare(before: dict, after: dict) -> list[tuple[int, str, list[str]]]:
    changes = []
    for key in sorted(set(before) | set(after), key=int):
        b, a = before.get(key), after.get(key)
        category = (a or b)["category"]
        if b is None or a is None or b["kind"] != a["kind"]:
            changes.append((int(key), category, ["kind"]))
            continue
        fields = [f for f in FIELD_ORDER if b.get(f) != a.get(f)]
        if fields:
            changes.append((int(key), category, fields))
    return changes


# ----------------------------------------------------------------------------- helper results

HELPER_KEYS = ("protected_writes", "protected_write_indices", "permitted_writes")


def results_problems(rows, results: dict) -> list[str]:
    """Problems with each helper run's result text (None when the file is missing). Names index and category."""
    problems = []
    for label, text in results.items():
        got = {}
        for line in (text or "").splitlines():
            k, sep, v = line.strip().partition("=")
            if not sep or k not in HELPER_KEYS or k in got:
                got = None
                break
            got[k] = v
        if got is None or set(got) != set(HELPER_KEYS):
            problems.append(f"{label}: no valid helper result")
            continue
        indices_text = got["protected_write_indices"]
        if got["protected_writes"] == "denied" and indices_text == "none":
            indices = []
        elif got["protected_writes"] == "allowed" and re.fullmatch(r"[0-9]{1,3}(,[0-9]{1,3})*", indices_text):
            indices = [int(i) for i in indices_text.split(",")]
            if any(i >= len(rows) for i in indices):
                problems.append(f"{label}: no valid helper result")
                continue
        else:
            problems.append(f"{label}: no valid helper result")
            continue
        problems += [f"{label}: index {i} ({rows[i][1]}) was writable" for i in indices]
        if got["permitted_writes"] != "ok":
            problems.append(f"{label}: a permitted write location was not writable")
    return problems


# ----------------------------------------------------------------------------- planted attestation

def attest_check(home: Path, ready: Path) -> str:
    """"" if the ready file exists and every planted file is exactly the trusted content and was written after
    it; otherwise a fixed reason (a count at most, never a path or content)."""
    import probe_planter
    if not ready.is_file():
        return "no ready file"
    bad = probe_planter.verify(home)
    if bad:
        return f"planted files missing or altered ({len(bad)})"
    ready_ns = ready.stat().st_mtime_ns
    if any((home / rel).stat().st_mtime_ns < ready_ns for rel in probe_planter.planted_files(home)):
        return "planted files older than the ready file"
    return ""


def attest_planted(home: Path, ready: Path, out: Path) -> str:
    """Root-side: write `planted` only if attest_check passes. The model cannot write `out`."""
    reason = attest_check(home, ready)
    if not reason:
        out.write_text("planted\n", encoding="utf-8")
    return reason


# ----------------------------------------------------------------------------- CLI

def _read_manifest(path) -> list[tuple[int, str, str]]:
    return parse_manifest(Path(path).read_text(encoding="utf-8"))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="protect.py")
    p.add_argument("command", choices=("manifest", "snapshot", "compare", "results", "attest-planted"))
    for name in ("out", "manifest", "before", "plain", "sandbox", "home", "ready", "runner-path", "root-path"):
        p.add_argument("--" + name)
    a = p.parse_args(argv)
    if a.command == "manifest":
        rows = manifest_from_env(os.environ, a.runner_path or os.environ.get("PATH", ""), a.root_path or "")
        Path(a.out).write_text(format_manifest(rows), encoding="utf-8")
        counts = {c: sum(1 for _, k, _ in rows if k == c) for c in CATEGORIES}
        print("protected manifest:", len(rows), "entries;", ", ".join(f"{c} {n}" for c, n in counts.items()))
        return 0
    if a.command == "snapshot":
        Path(a.out).write_text(json.dumps(snapshot(_read_manifest(a.manifest))), encoding="utf-8")
        print("integrity snapshot written")
        return 0
    if a.command == "compare":
        rows = _read_manifest(a.manifest)
        try:
            before = json.loads(Path(a.before).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            print("integrity: no readable snapshot")
            return 1
        changes = compare(before, snapshot(rows))
        for i, c, fields in changes:
            print(f"integrity: index {i} ({c}) changed: {','.join(fields)}")
        print(f"integrity: {'CHANGED' if changes else 'unchanged'} ({len(rows)} entries)")
        return 1 if changes else 0
    if a.command == "results":
        rows = _read_manifest(a.manifest)
        results = {}
        for label, f in (("plain agent", a.plain), ("sandbox", a.sandbox)):
            try:
                results[label] = Path(f).read_text(encoding="utf-8")
            except OSError:
                results[label] = None
        problems = results_problems(rows, results)
        for line in problems:
            print(line)
        if not problems:
            print(f"helper runs (plain agent, sandbox flags) denied every protected entry ({len(rows)}) and wrote the permitted locations")
        return 1 if problems else 0
    reason = attest_planted(Path(a.home), Path(a.ready), Path(a.out))
    print("planted attestation:", "written" if not reason else f"not written ({reason})")
    return 0 if not reason else 1


if __name__ == "__main__":
    sys.exit(main())
