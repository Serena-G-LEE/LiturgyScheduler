import os
"""Member identity must follow names, and display order must follow the source sheet."""
import copy
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
from domain import ATTENDANCE, ROSTER, parse_snapshot, roster_records
from workbook import read_xlsx, file_hash
from workflow import Workflow
from test_core import fixture


class AttendanceOrderTests(unittest.TestCase):
    def test_reversed_attendance_rows_keep_each_persons_own_response(self):
        tables = fixture()
        tables[ATTENDANCE] = tables[ATTENDANCE][:2] + [tables[ATTENDANCE][4], ['', '메모'], tables[ATTENDANCE][2]]
        original = parse_snapshot(fixture(), 2026)
        reordered = parse_snapshot(tables, 2026)
        self.assertEqual(reordered.attendance, original.attendance)
        self.assertEqual(list(reordered.attendance_rows), ['라마바', '가나다'])
        with tempfile.TemporaryDirectory(dir=ROOT / 'data') as tmp:
            flow = Workflow(Path(tmp))
            flow.select_month(2026, 12)
            flow.load(tables, {'kind': 'test'}, 2026)
            matrix = flow.view()['attendance']
            self.assertEqual([row['name'] for row in matrix], ['라마바', '가나다'])
            self.assertEqual(matrix[0]['cells'][0]['original'], '')
            self.assertEqual(matrix[1]['cells'][0]['original'], '참석')
            member = next(m for m in flow.store.members() if m.name == '가나다')
            flow.save_member({'id': member.id, 'commentator': True, 'reader': True})
            flow.generate()
            self.assertEqual(flow.session.assignments['2026-12-27', '해설'], '가나다')
            self.assertNotIn('라마바', flow.session.assignments.values())

    def test_roster_only_people_are_not_fabricated_attendance_rows(self):
        tables = fixture()
        tables[ROSTER].append(['명단전용', '세례명'])
        with tempfile.TemporaryDirectory(dir=ROOT / 'data') as tmp:
            flow = Workflow(Path(tmp))
            flow.select_month(2026, 12)
            flow.load(tables, {'kind': 'test'}, 2026)
            self.assertIn('명단전용', flow.view()['attendanceMissingNames'])
            self.assertNotIn('명단전용', [r['name'] for r in flow.view()['attendance']])

    @unittest.skipUnless(os.environ.get("LITURGY_TEST_WORKBOOK"), "Optional external workbook not supplied")
    def test_updated_reference_order_and_responses_match_every_source_cell(self):
        source = Path(os.environ["LITURGY_TEST_WORKBOOK"])
        before = file_hash(source)
        tables = read_xlsx(source)
        snap = parse_snapshot(tables, 2026)
        expected_names = [row[0] for row in tables[ATTENDANCE][2:] if row and row[0]]
        self.assertNotEqual([name for name, _ in roster_records(tables) if name in expected_names], expected_names)
        with tempfile.TemporaryDirectory(dir=ROOT / 'data') as tmp:
            flow = Workflow(Path(tmp))
            flow.select_month(2026, 12)
            flow.load(tables, {'kind': 'excel', 'path': str(source), 'hash': before}, 2026)
            view = flow.view()
            self.assertEqual([row['sheetName'] for row in view['attendance']], expected_names)
            self.assertEqual(len(view['attendance']), 7)
            for row in view['attendance']:
                for response in row['cells']:
                    self.assertEqual(response['original'], snap.attendance.get((date.fromisoformat(response['day']), row['sheetName']), ''))
            self.assertEqual(view['sourceDetail'], str(source))
        self.assertEqual(before, file_hash(source))


if __name__ == '__main__':
    unittest.main()
