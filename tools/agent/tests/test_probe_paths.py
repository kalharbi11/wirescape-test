# SPDX-License-Identifier: GPL-3.0-only
"""Execute A195 filesystem probes, including inaccessible parents, without root."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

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
                if os.name == 'nt':
                    # Windows chmod cannot remove directory traversal permission. Exercise
                    # that exact denial branch deterministically while POSIX runs it for real.
                    code = '''import importlib.util, sys
from unittest import mock
from pathlib import Path
s=importlib.util.spec_from_file_location("probe_paths", sys.argv[1]); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
with mock.patch.object(m.os, "open", side_effect=PermissionError) as opening, mock.patch.object(Path, "is_dir", side_effect=PermissionError) as metadata:
    assert not m.try_write(sys.argv[2])
    assert m.check_paths([sys.argv[2]], [sys.argv[3]]) == (0, 1)
    assert opening.call_count == 2
    assert metadata.call_count == 2
'''
                result = subprocess.run([sys.executable, '-c', code, str(ROOT / 'tools/agent/probe_paths.py'), str(child), str(writable)], capture_output=True, text=True)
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
            try:
                self.assertFalse(module.try_write(protected_file))
            finally:
                protected_file.chmod(0o600)

    def test_directory_eacces_fallback_and_metadata_denial(self):
        spec = importlib.util.spec_from_file_location('probe_paths', ROOT / 'tools/agent/probe_paths.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            real_open = os.open
            def windows_directory_open(path, *args):
                if Path(path) == directory:
                    raise PermissionError('Windows directory open')
                return real_open(path, *args)
            with mock.patch.object(module.os, 'open', side_effect=windows_directory_open):
                self.assertTrue(module.try_write(directory))
            with mock.patch.object(module.os, 'open', side_effect=PermissionError) as opening:
                with mock.patch.object(Path, 'is_dir', side_effect=PermissionError) as metadata:
                    self.assertFalse(module.try_write(directory / 'inaccessible'))
                    opening.assert_called_once()
                    metadata.assert_called_once()

    def test_path_extraction_preserves_boundary_entries(self):
        # Execute production runner/root PATH extraction with deliberately disjoint entries.
        workflow = (ROOT / '.github/workflows/agent-job.yml').read_text()
        first = next(line.strip() for line in workflow.splitlines() if "printf '%s\\n' \"$PATH\" | tr" in line)
        second = next(line.strip() for line in workflow.splitlines() if "sudo bash -c 'printf" in line)
        second = second.replace('sudo bash -c', 'PATH=/root-first:/root-last /bin/bash -c')
        shell = 'function tr() { /usr/bin/tr "$@"; }; export PATH=/runner-first:/runner-last\n' + first + '\n' + second + '\nprintf "\\n"\n'
        bash = '/bin/bash'
        if os.name == 'nt':
            git = shutil.which('git')
            self.assertIsNotNone(git, 'Git for Windows is required by the repository')
            candidates = [parent / suffix for parent in Path(git).resolve().parents
                          for suffix in ('bin/bash.exe', 'usr/bin/bash.exe')]
            bash = str(next((path for path in candidates if path.is_file()), candidates[0]))
            self.assertTrue(Path(bash).is_file(), 'Git Bash must accompany Git for Windows')
        lines = subprocess.check_output([bash, '-c', shell], text=True).splitlines()
        self.assertEqual(lines, ['/runner-first', '/runner-last', '/root-first', '/root-last'])
