import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(sys.platform == 'win32', 'Windows setup progress')
class SetupProgressTests(unittest.TestCase):
    def test_real_time_output_percentages_unknown_size_and_timeout(self):
        result = subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-File', str(ROOT / 'tests' / 'progress_probe.ps1'), '-Python', sys.executable],
            capture_output=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(b'PROGRESS_TESTS_OK', result.stdout)
        self.assertIn(b'100%', result.stdout)


if __name__ == '__main__':
    unittest.main()
