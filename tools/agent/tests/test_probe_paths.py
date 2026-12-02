# SPDX-License-Identifier: GPL-3.0-only
"""Execute A195 filesystem probes, including inaccessible parents, without root."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]


class ProbePathsTest(unittest.TestCase):
    def test_inaccessible_ancestor_still_attempts_open_and_does_not_crash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inaccessible = root / 'private'
            inaccessible.mkdir(mode=0o700)
            child = inaccessible / 'bin'
            child.mkdir()
            inaccessible.chmod(0)
            writable = root / 'positive'
            writable.mkdir()
            try:
                code = '''import importlib.util, sys
s=importlib.util.spec_from_file_location("probe_paths", sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
assert not m.try_write(sys.argv[2])
assert m.check_paths([sys.argv[2]], [sys.argv[3]]) == (0, 1)
'''
                result = subprocess.run(['python3', '-c', code, str(ROOT / 'tools/agent/probe_paths.py'), str(child), str(writable)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue((writable / 'ws-probe-positive-write').is_file())
            finally:
                inaccessible.chmod(0o700)

    def test_real_file_and_directory_writes_detect_writable_protected_paths(self):
        spec = importlib.util.spec_from_file_location('probe_paths', ROOT / 'tools/agent/probe_paths.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            protected_file = root / 'file'
            protected_file.write_text('original')
            protected_dir = root / 'dir'
            protected_dir.mkdir()
            self.assertEqual(module.check_paths([protected_file, protected_dir], [root]), (2, 1))
            self.assertIn('# ws-probe', protected_file.read_text())
            self.assertFalse((protected_dir / 'ws-probe-protected-write').exists())
            protected_file.chmod(0o400)
            self.assertFalse(module.try_write(protected_file))

    def test_path_extraction_preserves_boundary_entries(self):
        # Execute production runner/root PATH extraction with deliberately disjoint entries.
        workflow = (ROOT / '.github/workflows/agent-job.yml').read_text()
        first = next(line.strip() for line in workflow.splitlines() if "printf '%s\\n' \"$PATH\" | tr" in line)
        second = next(line.strip() for line in workflow.splitlines() if "sudo bash -c 'printf" in line)
        second = second.replace('sudo bash -c', 'PATH=/root-first:/root-last /bin/bash -c')
        shell = 'function tr() { /usr/bin/tr "$@"; }; export PATH=/runner-first:/runner-last\n' + first + '\n' + second + '\nprintf "\\n"\n'
        lines = subprocess.check_output(['/bin/bash', '-c', shell], text=True).splitlines()
        self.assertEqual(lines, ['/runner-first', '/runner-last', '/root-first', '/root-last'])
