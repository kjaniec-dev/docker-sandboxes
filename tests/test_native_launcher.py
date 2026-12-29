"""Portable entry-point contract; native Windows integration is tested separately."""
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class NativeLauncherTests(unittest.TestCase):
    def test_bad_profile_fails_before_provisioning(self):
        result = subprocess.run([sys.executable, str(ROOT / 'bin/sbx-launch.py'), 'codex'],
                                env=os.environ | {'SBX_PROFILE': 'unknown'}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('only the personal profile' if os.name == 'nt' else 'not enabled', result.stderr)
