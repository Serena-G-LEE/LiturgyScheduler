"""Exercise the real QML resource path without displaying a desktop window."""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('QT_QUICK_BACKEND', 'software')


@unittest.skipUnless(importlib.util.find_spec('PySide6'), 'Qt packages are required')
class ModernStartupTests(unittest.TestCase):
    def test_real_entrypoint_loads_actual_screen_and_all_pages(self):
        from modern_app import UI_FILE, build_window, dispose_window
        self.assertEqual(UI_FILE, ROOT / 'src' / 'ui' / 'Main.qml')
        with tempfile.TemporaryDirectory(dir=ROOT / 'data') as tmp:
            application, engine, bridge = build_window(Path(tmp), show=False)
            messages = []
            engine.warnings.connect(lambda errors: messages.extend(e.toString() for e in errors))
            try:
                window = engine.rootObjects()[0]
                application.processEvents()
                self.assertFalse(window.property('visible'))
                for page in range(5):
                    window.setProperty('page', page)
                    application.processEvents()
                self.assertFalse(messages, '\n'.join(messages))
                self.assertTrue(bridge.close())
            finally:
                dispose_window(engine, bridge)

    def test_missing_resource_reports_exact_file(self):
        from modern_app import build_window
        with tempfile.TemporaryDirectory(dir=ROOT / 'data') as tmp:
            missing = Path(tmp) / 'not-present.qml'
            with patch('modern_app.UI_FILE', missing):
                with self.assertRaisesRegex(RuntimeError, 'not-present.qml'):
                    build_window(Path(tmp), show=False)


if __name__ == '__main__':
    unittest.main()
