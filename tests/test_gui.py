"""Real Tk lifecycle and offline workflow; no Google requests or production DB changes."""
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
import legacy_app as app
from test_core import fixture


class GuiTests(unittest.TestCase):
    def test_preserved_legacy_offline_workflow_and_shutdown_backup(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'data') as tmp:
            location = Path(tmp)
            def exercise(window):
                try:
                    window.update_idletasks()
                    self.assertEqual(len(window.tabs.tabs()), 6)
                    window.session.load(fixture(), 2026, {'kind': 'test'})
                    window.year.set(2026)
                    window.month.set(12)
                    for member in window.store.members():
                        member.commentator = True
                        member.reader = True
                        window.store.save_member(member)
                    window.select_month()
                    window.session.generate(2026, 12)
                    window.refresh()
                    window.refresh_members()
                    window.update_idletasks()
                    self.assertEqual(len(window.assignment_tree.get_children()), 3)
                    self.assertEqual(len(window.member_tree.get_children()), 2)
                    self.assertEqual(len(window.attendance_tree.get_children()), 2)
                    self.assertEqual(len(window.event_tree.get_children()), 1)
                    self.assertTrue(window.session.assignments)
                    # Prevent the launcher's top-level error dialog hiding assertions.
                except BaseException as exc:
                    self.failure = exc
                finally:
                    window.close()
            self.failure = None
            with patch.object(app, 'ROOT', location), patch.object(app.App, 'mainloop', exercise):
                app.App().mainloop()
            if self.failure:
                raise self.failure
            self.assertTrue((location / 'backups' / '자동백업_최근.sqlite3').exists())


if __name__ == '__main__':
    unittest.main()
