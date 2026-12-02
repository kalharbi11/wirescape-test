# SPDX-License-Identifier: GPL-3.0-only
"""Numeric diagnostics identify protected entries without emitting their paths."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('probe_paths', Path(__file__).resolve().parents[1] / 'probe_paths.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class ProbeIndices(unittest.TestCase):
    def test_indices_preserve_protected_manifest_order(self):
        with patch.object(probe, 'try_write', side_effect=[False, True, False, True]):
            self.assertEqual(probe.check_paths(['a', 'b', 'c', 'd'], [], report_indices=True), ([1, 3], 0))
        with patch.object(probe, 'try_write', return_value=False):
            self.assertEqual(probe.check_paths(['a'], [], report_indices=True), ([], 0))

    def test_overlarge_manifest_fails_before_writes(self):
        with patch.object(probe, 'try_write') as writing:
            with self.assertRaises(ValueError):
                probe.check_paths(['a'] * 129, [], report_indices=True)
            writing.assert_not_called()
