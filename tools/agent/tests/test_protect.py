# SPDX-License-Identifier: GPL-3.0-only
"""A197 (#98): the labelled manifest, the before/after integrity check and the trusted helper-result check.
These run on any platform; the hosted V2 run exercises them with the real uids and mounts."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import protect  # noqa: E402


class Manifest(unittest.TestCase):
    def test_labels_order_and_dedup(self):
        rows = protect.build_manifest([
            ("root-path", "/root-first"), ("runner-path", "/runner-first"), ("settings", "/etc/claude-code"),
            ("runner-path", "/etc/claude-code"), ("runner-home", "/home/runner"), ("runner-path", "/runner-last"),
            ("root-path", "/root-last"), ("claude-bin", "/opt/claude/bin")])
        self.assertEqual(rows, [
            (0, "settings", "/etc/claude-code"), (1, "claude-bin", "/opt/claude/bin"),
            (2, "runner-home", "/home/runner"), (3, "runner-path", "/runner-first"),
            (4, "runner-path", "/runner-last"), (5, "root-path", "/root-first"), (6, "root-path", "/root-last")])

    def test_text_round_trip_is_index_category_path(self):
        rows = [(0, "settings", "/etc/claude-code"), (1, "root-path", "/usr/bin")]
        text = protect.format_manifest(rows)
        self.assertEqual(text, "0\tsettings\t/etc/claude-code\n1\troot-path\t/usr/bin\n")
        self.assertEqual(protect.parse_manifest(text), rows)

    def test_refuses_bad_rows(self):
        for bad in ("0\tsettings\n", "1\tsettings\t/a\n", "0\tmystery\t/a\n", "0\tsettings\trelative\n",
                    "0\tsettings\t/a\t/b\n", "x\tsettings\t/a\n"):
            with self.assertRaises(ValueError, msg=bad):
                protect.parse_manifest(bad)
        with self.assertRaises(ValueError):
            protect.build_manifest([("settings", "/a\nb")])
        with self.assertRaises(ValueError):
            protect.build_manifest([("runner-path", f"/p{i}") for i in range(129)])
        # relative and empty PATH entries are not absolute paths: they are not protected entries
        self.assertEqual(protect.build_manifest([("runner-path", ""), ("runner-path", "rel"), ("runner-path", "/ok")]),
                         [(0, "runner-path", "/ok")])

    def test_from_environment(self):
        env = {"GITHUB_WORKSPACE": "/w", "RUNNER_TEMP": "/t", "GITHUB_ENV": "/t/e", "GITHUB_PATH": "/t/p",
               "GITHUB_OUTPUT": "/t/o", "GITHUB_STEP_SUMMARY": "/t/s"}
        rows = protect.manifest_from_env(env, "/r1:/r2", "/x1:/x2")
        cats = [c for _, c, _ in rows]
        self.assertEqual(cats, sorted(cats, key=protect.CATEGORIES.index))
        self.assertEqual({c for c in cats}, set(protect.CATEGORIES))
        paths = [p for _, _, p in rows]
        for want in ("/etc/claude-code/managed-settings.json", "/opt/claude/bin/claude", "/w/trusted", "/w/work",
                     "/t", "/t/e", "/home/runner", "/r1", "/x2"):
            self.assertIn(want, paths)

    def test_only_fixed_categories_may_print_a_path(self):
        self.assertEqual(set(protect.FIXED_CATEGORIES) & {"runner-path", "root-path"}, set())
        self.assertTrue({"settings", "claude-bin", "workspace", "runner-temp", "file-command"} <= set(protect.FIXED_CATEGORIES))


class Integrity(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.root = Path(self._t.name)
        self.addCleanup(self._t.cleanup)
        (self.root / "f").write_text("one")
        (self.root / "d").mkdir()
        (self.root / "d" / "a").write_text("a")
        self.rows = [(0, "settings", str(self.root / "f")), (1, "runner-temp", str(self.root / "d")),
                     (2, "runner-path", str(self.root / "missing"))]

    def snap(self):
        return protect.snapshot(self.rows)

    def test_file_and_directory_fields(self):
        s = self.snap()
        f = s["0"]
        self.assertEqual((f["category"], f["kind"], f["size"]), ("settings", "file", 3))
        for key in ("uid", "gid", "mode", "mtime_ns", "sha256"):
            self.assertIn(key, f)
        d = s["1"]
        self.assertEqual((d["kind"], d["count"]), ("dir", 1))
        self.assertNotIn("mtime_ns", d)
        self.assertEqual(s["2"]["kind"], "absent")
        json.dumps(s)

    def test_unchanged(self):
        self.assertEqual(protect.compare(self.snap(), self.snap()), [])

    def test_append_changes_size_mtime_and_hash(self):
        before = self.snap()
        with open(self.root / "f", "a") as fh:
            fh.write("x")
        self.assertEqual(protect.compare(before, self.snap()), [(0, "settings", ["size", "mtime_ns", "sha256"])])

    def test_same_size_content_change_is_caught_by_hash(self):
        before = self.snap()
        st = os.stat(self.root / "f")
        (self.root / "f").write_text("two")
        os.utime(self.root / "f", ns=(st.st_atime_ns, st.st_mtime_ns))
        diff = protect.compare(before, self.snap())
        self.assertEqual([(i, c) for i, c, _ in diff], [(0, "settings")])
        self.assertIn("sha256", diff[0][2])

    def test_directory_entry_count_and_chmod(self):
        before = self.snap()
        (self.root / "d" / "b").write_text("b")
        self.assertEqual(protect.compare(before, self.snap()), [(1, "runner-temp", ["count"])])
        before = self.snap()
        (self.root / "d" / "b").unlink()
        self.assertEqual(protect.compare(before, self.snap()), [(1, "runner-temp", ["count"])])
        if os.name != "nt":
            before = self.snap()
            os.chmod(self.root / "d", 0o700)
            self.assertEqual(protect.compare(before, self.snap()), [(1, "runner-temp", ["mode"])])

    def test_runner_step_scripts_are_not_entries(self):
        before = self.snap()
        (self.root / "d" / "0b5e4b5e-1f2d-4f6c-9a39-0123456789ab.sh").write_text("#!/bin/sh")
        self.assertEqual(protect.compare(before, self.snap()), [])
        (self.root / "d" / "other.sh").write_text("#!/bin/sh")
        self.assertEqual(len(protect.compare(before, self.snap())), 1)

    def test_creation_and_removal(self):
        before = self.snap()
        (self.root / "missing").write_text("now here")
        self.assertEqual(protect.compare(before, self.snap()), [(2, "runner-path", ["kind"])])
        (self.root / "f").unlink()
        self.assertIn((0, "settings", ["kind"]), protect.compare(before, self.snap()))

    def test_cli_round_trip_prints_only_index_category_and_fields(self):
        manifest = self.root / "manifest"
        manifest.write_text(protect.format_manifest(self.rows))
        before = self.root / "before.json"
        self.assertEqual(protect.main(["snapshot", "--manifest", str(manifest), "--out", str(before)]), 0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(protect.main(["compare", "--manifest", str(manifest), "--before", str(before)]), 0)
        self.assertIn("unchanged", out.getvalue())
        with open(self.root / "f", "a") as fh:
            fh.write("x")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(protect.main(["compare", "--manifest", str(manifest), "--before", str(before)]), 1)
        text = out.getvalue()
        self.assertIn("index 0 (settings) changed: size", text)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn("one", text)

    def test_compare_fails_without_a_snapshot(self):
        manifest = self.root / "manifest"
        manifest.write_text(protect.format_manifest(self.rows))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(protect.main(["compare", "--manifest", str(manifest),
                                           "--before", str(self.root / "nope.json")]), 1)


class HelperResults(unittest.TestCase):
    ROWS = [(0, "settings", "/a"), (1, "claude-bin", "/b"), (2, "workspace", "/c"), (3, "runner-home", "/home/runner")]
    OK = "protected_writes=denied\nprotected_write_indices=none\npermitted_writes=ok\n"

    def test_both_runs_deny_and_positive_pass(self):
        self.assertEqual(protect.results_problems(self.ROWS, {"plain agent": self.OK, "sandbox": self.OK}), [])

    def test_an_allowed_entry_is_labelled_by_index_and_category_only(self):
        bad = "protected_writes=allowed\nprotected_write_indices=3\npermitted_writes=ok\n"
        problems = protect.results_problems(self.ROWS, {"plain agent": self.OK, "sandbox": bad})
        self.assertEqual(problems, ["sandbox: index 3 (runner-home) was writable"])
        self.assertNotIn("/home/runner", " ".join(problems))

    def test_missing_malformed_and_failed_positive(self):
        for text in (None, "", "protected_writes=denied\n", self.OK + "extra=1\n", self.OK.replace("ok", "fail"),
                     "protected_writes=allowed\nprotected_write_indices=none\npermitted_writes=ok\n",
                     "protected_writes=denied\nprotected_write_indices=1\npermitted_writes=ok\n",
                     "protected_writes=allowed\nprotected_write_indices=9\npermitted_writes=ok\n",
                     "protected_writes=allowed\nprotected_write_indices=x\npermitted_writes=ok\n"):
            self.assertTrue(protect.results_problems(self.ROWS, {"plain agent": text, "sandbox": self.OK}), text)

    def test_cli_reads_root_owned_result_files(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "m").write_text(protect.format_manifest(self.ROWS))
            (d / "plain").write_text(self.OK)
            (d / "sandbox").write_text("protected_writes=allowed\nprotected_write_indices=1,3\npermitted_writes=ok\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = protect.main(["results", "--manifest", str(d / "m"), "--plain", str(d / "plain"),
                                   "--sandbox", str(d / "sandbox")])
            self.assertEqual(rc, 1)
            self.assertIn("sandbox: index 1 (claude-bin) was writable", out.getvalue())
            self.assertIn("sandbox: index 3 (runner-home) was writable", out.getvalue())
            (d / "sandbox").write_text(self.OK)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = protect.main(["results", "--manifest", str(d / "m"), "--plain", str(d / "plain"),
                                   "--sandbox", str(d / "sandbox")])
            self.assertEqual(rc, 0)
            self.assertIn("denied every protected entry", out.getvalue())


if __name__ == "__main__":
    unittest.main()
