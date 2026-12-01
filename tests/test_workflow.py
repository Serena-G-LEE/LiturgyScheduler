"""Regression coverage for modern UI workflow independent of Qt rendering."""
import copy
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
from domain import ATTENDANCE, SCHEDULE
from workflow import Workflow
from test_core import fixture


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / 'data')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.flow = Workflow(self.root)
        self.flow.select_month(2026, 12)

    def prepare(self, google=False):
        source = {'kind': 'google', 'id': 'test-sheet'} if google else {'kind': 'excel', 'path': 'test.xlsx', 'hash': 'test'}
        self.flow.load(fixture(), source, 2026)
        for member in self.flow.store.members():
            self.flow.save_member({'id': member.id, 'commentator': True, 'reader': True})

    def test_no_account_does_not_autoload_reference_excel(self):
        self.assertFalse(self.flow.view()['hasData'])
        self.assertFalse(self.flow.view()['hasAccount'])

    def test_cache_and_exact_draft_restore(self):
        self.prepare()
        self.flow.generate()
        expected = self.flow.session.assignments.copy()
        self.flow.close()
        restored = Workflow(self.root)
        self.assertTrue(restored.view()['restored'])
        self.assertEqual(restored.session.assignments, expected)
        self.assertFalse(restored.session.stale)
        self.assertEqual(restored.view()['source'], 'excel')

    def test_changed_qualifications_preserve_stale_draft_across_restart(self):
        self.prepare()
        self.flow.generate()
        expected = self.flow.session.assignments.copy()
        self.flow.save_member({'id': self.flow.store.members()[0].id, 'commentator': False})
        self.assertTrue(self.flow.session.stale)
        self.flow.close()
        restored = Workflow(self.root)
        self.assertTrue(restored.session.stale)
        self.assertEqual(restored.session.assignments, expected)
        with self.assertRaisesRegex(ValueError, '바뀌었'):
            restored.build_preview('excel')

    def test_changed_source_preserves_manual_draft_for_review(self):
        self.prepare(google=True)
        self.flow.generate()
        original = self.flow.session.assignments.copy()
        changed = fixture()
        changed[ATTENDANCE][2][1] = '불참'
        self.flow.load(changed, {'kind': 'google', 'id': 'test-sheet'}, 2026)
        self.assertTrue(self.flow.session.stale)
        self.assertEqual(self.flow.session.assignments, original)

    def test_invalid_import_does_not_replace_active_source(self):
        self.prepare()
        digest = self.flow.session.snapshot.digest
        with self.assertRaises(ValueError):
            self.flow.load({}, {'kind': 'google', 'id': 'bad'})
        self.assertEqual(self.flow.session.snapshot.digest, digest)

    def test_generation_needs_confirmation_and_can_undo(self):
        self.prepare()
        self.flow.generate()
        day, role = next(key for key, value in self.flow.session.assignments.items() if value)
        self.flow.set_assignment(day, role, '')
        manual = self.flow.session.assignments.copy()
        self.assertTrue(self.flow.generate()['confirm'])
        self.assertEqual(self.flow.session.assignments, manual)
        self.flow.generate(confirmed=True)
        self.assertNotEqual(self.flow.session.assignments, manual)
        self.flow.undo_generate()
        self.assertEqual(self.flow.session.assignments, manual)

    def test_preview_contains_names_dates_missing_but_no_network(self):
        self.prepare(google=True)
        self.flow.generate()
        self.flow.google = Mock()
        preview = self.flow.build_preview('google')
        self.assertEqual(len(preview['rows']), 1)
        self.assertEqual(preview['rows'][0]['role'], '해설')
        self.assertEqual(len(preview['missing']), 2)
        self.flow.google.publish.assert_not_called()

    def test_preview_invalidates_when_assignment_changes(self):
        self.prepare(google=True)
        self.flow.generate()
        self.flow.build_preview('google')
        key = next(key for key, value in self.flow.session.assignments.items() if value)
        self.flow.session.assignments[key] = ''
        with self.assertRaisesRegex(ValueError, '담당자'):
            self.flow.verified_preview()

    def test_excel_can_never_be_published_as_google_source(self):
        self.prepare()
        self.flow.generate()
        with self.assertRaisesRegex(ValueError, 'Google'):
            self.flow.build_preview('google')

    def test_publish_success_but_read_failure_does_not_retry_write(self):
        self.prepare(google=True)
        self.flow.generate()
        self.flow.build_preview('google')
        preview = self.flow.verified_preview()
        self.flow.google = Mock()
        self.flow.google.publish.return_value = {'totalUpdatedCells': 1}
        self.flow.google.read.side_effect = RuntimeError('offline after successful write')
        result = self.flow.publish_job(preview)
        self.flow.accept_publish(result)
        self.assertEqual(self.flow.google.publish.call_count, 1)
        self.assertTrue(result['written'])
        self.assertTrue(self.flow.must_refresh)
        self.assertIn('성공', self.flow.notice)
        with self.assertRaises(ValueError):
            self.flow.build_preview('google')
        self.assertTrue(Workflow(self.root).must_refresh)

    def test_publish_success_refreshes_and_locks_existing_assignments(self):
        self.prepare(google=True)
        self.flow.generate()
        self.flow.build_preview('google')
        preview = self.flow.verified_preview()
        updated = fixture()
        for _, row, col, value in preview['updates']:
            while len(updated[SCHEDULE][row]) <= col:
                updated[SCHEDULE][row].append('')
            updated[SCHEDULE][row][col] = value
        self.flow.google = Mock()
        self.flow.google.publish.return_value = {'totalUpdatedCells': 1}
        self.flow.google.read.return_value = updated
        self.flow.accept_publish(self.flow.publish_job(preview))
        self.assertFalse(self.flow.must_refresh)
        self.assertFalse(self.flow.session.stale)
        row = self.flow.view()['events'][0]
        self.assertTrue(row['slots'][0]['locked'])
        self.assertTrue(row['slots'][0]['name'])

    def test_failed_write_retains_pending_status_across_restart(self):
        self.prepare(google=True)
        self.flow.generate()
        self.flow.build_preview('google')
        self.flow.google = Mock()
        self.flow.google.publish.side_effect = RuntimeError('unknown write result')
        with self.assertRaises(RuntimeError):
            self.flow.publish_job(self.flow.verified_preview())
        self.assertTrue(Workflow(self.root).must_refresh)

    def test_one_mass_per_row_and_attendance_matrix(self):
        self.prepare()
        result = self.flow.view()
        self.assertEqual(len(result['events']), 1)
        self.assertEqual(len(result['events'][0]['slots']), 3)
        self.assertEqual(len(result['attendance']), 2)
        self.assertEqual(len(result['attendance'][0]['cells']), 1)

    def test_history_is_readable_with_raw_details_optional(self):
        self.prepare()
        self.flow.generate()
        key = next(key for key, value in self.flow.session.assignments.items() if value)
        self.flow.set_assignment(*key, '')
        history = self.flow.history()
        self.assertEqual(history[0]['action'], '배정 수정')
        self.assertIn('→', history[0]['summary'])
        self.assertIn('details', history[0])

    def test_database_upgrade_preserves_existing_members_and_creates_backup(self):
        self.prepare()
        original = self.flow.store.members()
        with self.flow.store.connect() as db:
            db.execute('DROP TABLE recent_snapshot')
        upgraded = Workflow(self.root)
        self.assertEqual(upgraded.store.members(), original)
        self.assertEqual(len(list((self.root / 'backups').glob('화면개편전_*.sqlite3'))), 1)


if __name__ == '__main__':
    unittest.main()
