"""Bootstrap recovery paths, without downloading or installing a Python distribution."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
from environment_check import inspect_environment


class DependencyTests(unittest.TestCase):
    def test_standard_library_probe(self):
        result = inspect_environment()
        self.assertTrue(result['ok'], result['errors'])
        self.assertTrue(result['checks']['sqlite3'])
        self.assertTrue(result['checks']['ssl'])

    def test_missing_dependency_produces_actionable_failure(self):
        import importlib
        original = importlib.import_module
        def simulate_missing(name):
            if name == 'ssl':
                raise ImportError('simulated missing SSL component')
            return original(name)
        with patch('environment_check.importlib.import_module', side_effect=simulate_missing):
            result = inspect_environment()
        self.assertFalse(result['ok'])
        self.assertFalse(result['checks']['ssl'])
        self.assertTrue(any('SSL' in error for error in result['errors']))


@unittest.skipUnless(sys.platform == 'win32', 'PowerShell bootstrap on Windows')
class SetupTests(unittest.TestCase):
    def execute(self, directory, candidate, *options):
        return subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                               '-File', str(ROOT / 'Setup.ps1'), '-ProjectRoot', str(directory),
                               '-OnlyCandidates', '-PythonCandidates', str(candidate), '-NoInstall', '-RuntimeOnly', *options],
                              capture_output=True, timeout=90, creationflags=subprocess.CREATE_NO_WINDOW)

    def test_absent_python_stops_without_downloading(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'data') as tmp:
            result = self.execute(tmp, Path(tmp) / 'absent.exe')
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertFalse(list((Path(tmp) / 'downloads').iterdir()))
            self.assertFalse((Path(tmp) / 'runtime' / 'python').exists())

    def test_broken_venv_is_preserved_then_recreated(self):
        base_python = Path(sys.base_prefix) / 'python.exe'
        with tempfile.TemporaryDirectory(dir=ROOT / 'data') as tmp:
            location = Path(tmp)
            broken = location / 'runtime' / 'venv'
            broken.mkdir(parents=True)
            (broken / 'keep.txt').write_text('preserve damaged runtime', encoding='utf-8')
            (location / 'data').mkdir()
            (location / 'data' / 'user-data.txt').write_text('do not change', encoding='utf-8')
            result = self.execute(location, base_python)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            archived = list((location / 'runtime').glob('venv.old-*'))
            self.assertEqual(len(archived), 1)
            self.assertEqual((archived[0] / 'keep.txt').read_text(), 'preserve damaged runtime')
            self.assertTrue((broken / 'Scripts' / 'python.exe').exists())
            self.assertEqual((location / 'data' / 'user-data.txt').read_text(), 'do not change')
            # A second run must reuse the healthy venv instead of creating another backup.
            second = self.execute(location, base_python)
            self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
            self.assertEqual(len(list((location / 'runtime').glob('venv.old-*'))), 1)
            report = json.loads((location / 'logs' / 'environment.json').read_text(encoding='utf-8-sig'))
            self.assertTrue(report['python']['ok'])
            self.assertEqual(report['external_packages'], [])

    def test_check_only_does_not_build_venv(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'data') as tmp:
            result = self.execute(tmp, Path(sys.base_prefix) / 'python.exe', '-CheckOnly')
            self.assertEqual(result.returncode, 1)
            self.assertFalse((Path(tmp) / 'runtime' / 'venv').exists())


if __name__ == '__main__':
    unittest.main()
