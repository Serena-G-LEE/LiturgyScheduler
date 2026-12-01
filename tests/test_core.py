import os
import copy
import itertools
import json
import random
import sys
import tempfile
import unittest
import zipfile
from collections import Counter
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
from allocator import allocate, validate
from domain import ATTENDANCE, ROSTER, SCHEDULE, Event, Member, fingerprint, parse_snapshot, response_window
from google_sync import GoogleClient, protect
from service import Session
from storage import Store
from workbook import file_hash, read_xlsx, write_copy


def fixture():
    return {ROSTER: [['이름', '세례명'], ['가나다 email@example.com', '요한'], ['라마바', '마리아']],
            ATTENDANCE: [['', '대축일'], ['이름', '12/27', '1/3'],
                         ['가나다', '참석', '불참'], ['', '개인일정', '메모'], ['라마바', '', '참석']],
            SCHEDULE: [['날짜', '전례력', '해설', '1독서 / 보편 1,2', '2독서 / 보편 3,4', '성가'],
                       ['2026-12-27', '주일', '', '', '', '가 100'], ['2027-01-03', '주일']]}


def person(index, commentator=True, reader=True):
    return Member(index, f'인원{index}', '', f'인원{index}', f'인원{index}', commentator, reader)


class ParserTests(unittest.TestCase):
    def test_year_rollover_and_note_rows(self):
        tables = fixture()
        before = copy.deepcopy(tables)
        snap = parse_snapshot(tables, 2026)
        self.assertEqual(snap.attendance[date(2027, 1, 3), '라마바'], '참석')
        self.assertEqual(snap.attendance[date(2026, 12, 27), '라마바'], '')
        self.assertFalse(any(name == '' for day, name in snap.attendance))
        self.assertEqual(tables, before)

    def test_duplicate_names_and_dates_fail(self):
        tables = fixture()
        tables[ATTENDANCE].append(['가나다', '참석'])
        with self.assertRaisesRegex(ValueError, '중복'):
            parse_snapshot(tables, 2026)
        tables = fixture()
        tables[SCHEDULE].append(['2026-12-27'])
        with self.assertRaisesRegex(ValueError, '중복'):
            parse_snapshot(tables, 2026)

    def test_unknown_response_does_not_become_attendance(self):
        tables = fixture()
        tables[ATTENDANCE][2][1] = '미정'
        snap = parse_snapshot(tables, 2026)
        result, warnings = allocate(snap.events[:1], [Member(1, '가나다', '', '가나다', '가나다', True, True)], snap.attendance)
        self.assertFalse(any(result.values()))
        self.assertTrue(snap.warnings)

    def test_window_contains_fourth_sunday(self):
        start, end = response_window(2026, 11)
        self.assertEqual(start.isoformat(), '2026-11-15T00:00:00+09:00')
        self.assertEqual(end.isoformat(), '2026-11-23T00:00:00+09:00')

    def test_fingerprint_ignores_trailing_empty_cells(self):
        tables = fixture()
        other = copy.deepcopy(tables)
        other[SCHEDULE][0].extend(['', ''])
        other[SCHEDULE].append([])
        self.assertEqual(fingerprint(tables), fingerprint(other))


class AllocatorTests(unittest.TestCase):
    def events(self, count=2):
        return [Event(date(2026, 11, 1 + 7 * i), i + 1, roles={'해설': 2, '제1독서': 3, '제2독서': 4}) for i in range(count)]

    def test_qualifications_unique_and_fair(self):
        events = self.events()
        members = [person(1, True, True), person(2, False, True), person(3, False, True)]
        attendance = {(e.day, m.name): '참석' for e in events for m in members}
        result, warnings = allocate(events, members, attendance)
        self.assertFalse(warnings)
        self.assertEqual(result[events[0].day.isoformat(), '해설'], '인원1')
        self.assertFalse(validate(events, members, attendance, result))
        self.assertEqual(set(Counter(result.values()).values()), {2})

    def test_scarce_commentator_does_not_take_reader_from_only_reader(self):
        events = self.events(1)
        members = [person(1), person(2, True, False), person(3, False, True)]
        attendance = {(events[0].day, m.name): '참석' for m in members}
        result, warnings = allocate(events, members, attendance)
        self.assertEqual(result[events[0].day.isoformat(), '해설'], '인원2')
        self.assertFalse(warnings)

    def test_shortage_never_uses_ineligible_or_duplicate(self):
        events = self.events(1)
        members = [person(1), person(2, False, False)]
        attendance = {(events[0].day, m.name): '참석' for m in members}
        result, warnings = allocate(events, members, attendance)
        self.assertEqual(sum(bool(v) for v in result.values()), 1)
        self.assertEqual(result[events[0].day.isoformat(), '해설'], '인원1')
        self.assertEqual(len(warnings), 2)

    def test_fixed_assignments_count_toward_month_and_never_move(self):
        events = self.events()
        events[0].fixed = {'해설': '인원1'}
        members = [person(i) for i in range(1, 5)]
        attendance = {(e.day, m.name): '참석' for e in events for m in members}
        result, _ = allocate(events, members, attendance)
        self.assertEqual(result[events[0].day.isoformat(), '해설'], '인원1')
        self.assertEqual(sum(v == '인원1' for (d, _), v in result.items() if d == events[0].day.isoformat()), 1)
        self.assertLessEqual(max(Counter(result.values()).values()) - min(Counter(result.values()).values()), 1)

    def test_override_and_explicit_duplicate_exception(self):
        events = self.events(1)
        member = person(1)
        day = events[0].day.isoformat()
        result, _ = allocate(events, [member], {}, {(day, 1): '참석'})
        result[day, '제1독서'] = member.name
        self.assertTrue(validate(events, [member], {}, result, {(day, 1): '참석'}))
        self.assertFalse(validate(events, [member], {}, result, {(day, 1): '참석'}, {day}))

    def test_flow_matches_exhaustive_monthly_optimum(self):
        rng = random.Random(19)
        for trial in range(20):
            events = self.events(2)
            for event in events:
                event.roles = {'해설': 2, '제1독서': 3}
            members = [person(i, rng.choice([True, False]), rng.choice([True, False])) for i in range(1, 4)]
            attendance = {(e.day, m.name): rng.choice(['참석', '참석', '불참', '']) for e in events for m in members}
            slots = [(e, r) for e in events for r in e.roles]
            choices = [[None] + [m for m in members if m.qualified(role) and attendance[event.day, m.name] == '참석']
                       for event, role in slots]
            def score(values):
                used = [(event.day, member.id) for (event, role), member in zip(slots, values) if member]
                if len(set(used)) != len(used):
                    return None
                counts = Counter(member.id for member in values if member)
                return (sum(member is not None and role == '해설' for (event, role), member in zip(slots, values)),
                        sum(member is not None for member in values), -sum(v * v for v in counts.values()))
            optimum = max(s for values in itertools.product(*choices) if (s := score(values)) is not None)
            result, _ = allocate(events, members, attendance)
            by_name = {m.name: m for m in members}
            actual = score([by_name.get(result[event.day.isoformat(), role]) for event, role in slots])
            self.assertEqual(actual, optimum, f'trial {trial}')


class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=ROOT / 'data')
        self.addCleanup(self.directory.cleanup)
        self.store = Store(Path(self.directory.name) / 'test.sqlite3')

    def test_import_does_not_infer_qualifications_and_draft_resumes(self):
        session = Session(self.store)
        session.load(fixture(), 2026, {'kind': 'test'})
        self.assertFalse(any(m.commentator or m.reader for m in self.store.members()))
        member = self.store.members()[0]
        member.commentator = True
        self.store.save_member(member)
        self.store.set_override('2026-12-27', member.id, '참석')
        session.generate(2026, 12)
        restored = Session(self.store)
        restored.load(fixture(), 2026, {'kind': 'test'})
        restored.select_month(2026, 12)
        self.assertEqual(restored.assignments, session.assignments)
        self.assertTrue(self.store.history())

    def test_duplicate_identity_never_silently_merges(self):
        self.store.import_members([('동명', '요한'), ('동명', '바오로')])
        self.assertEqual(self.store.members(), [])

    def test_backup_and_sqlite_integrity(self):
        self.store.import_members([('이름', '')])
        path = Path(self.directory.name) / 'backup.sqlite3'
        self.store.backup(path)
        self.assertEqual(Store(path).members(), self.store.members())

    def test_fixed_cells_and_other_columns_preserved(self):
        tables = fixture()
        tables[SCHEDULE][1][2] = '가나다'
        session = Session(self.store)
        session.load(tables, 2026, {'kind': 'test'})
        member = self.store.members()[0]
        member.commentator = True
        self.store.save_member(member)
        session.select_month(2026, 12)
        session.ensure_draft(session.events(2026, 12))
        self.assertEqual(session.updates(2026, 12), [])
        session.assignments['2026-12-27', '해설'] = ''
        with self.assertRaisesRegex(ValueError, '덮어쓰지'):
            session.updates(2026, 12)

    def test_special_mass_variable_readers(self):
        session = Session(self.store)
        session.load(fixture(), 2026, {'kind': 'test'})
        self.store.set_setting('event_settings', {'2026-12-25': {'readers': 7, 'title': '성탄 미사'}})
        events = session.events(2026, 12)
        special = next(e for e in events if e.day.day == 25)
        self.assertEqual(len(special.roles), 8)
        self.assertEqual(len(set(special.roles.values())), 8)


class WorkbookTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("LITURGY_TEST_WORKBOOK"), "Optional external workbook not supplied")
    def test_real_reference_read_and_copy_preserve_other_parts(self):
        source = Path(os.environ["LITURGY_TEST_WORKBOOK"])
        before_hash = file_hash(source)
        tables = read_xlsx(source)
        snap = parse_snapshot(tables, 2026)
        self.assertGreater(len(snap.events), 40)
        self.assertEqual(len(snap.attendance), 231)
        with tempfile.TemporaryDirectory(dir=ROOT / 'backups') as tmp:
            target = Path(tmp) / 'copy.xlsx'
            row = len(tables[SCHEDULE]) + 2
            write_copy(source, target, [(SCHEDULE, row, 0, '2027-01-03'), (SCHEDULE, row, 2, '테스트')], before_hash)
            result = read_xlsx(target)
            self.assertEqual(result[SCHEDULE][row][2], '테스트')
            self.assertEqual(result[ATTENDANCE], tables[ATTENDANCE])
            with zipfile.ZipFile(source) as a, zipfile.ZipFile(target) as b:
                self.assertEqual(a.namelist(), b.namelist())
                modified = [n for n in a.namelist() if a.read(n) != b.read(n)]
                self.assertEqual(modified, ['xl/worksheets/sheet3.xml'])
            with self.assertRaises(ValueError):
                write_copy(source, source, [])
        self.assertEqual(file_hash(source), before_hash)


class GoogleTests(unittest.TestCase):
    def test_read_does_not_write_and_publish_targets_cells_only(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'data') as tmp:
            client = GoogleClient(tmp)
            client.access_token = lambda: 'test-only-token'
            client.read = lambda _: fixture()
            updates = [(SCHEDULE, 1, 2, '가나다')]
            with patch('google_sync.request_json', return_value={'totalUpdatedCells': 1}) as send:
                client.publish('test-sheet', fixture(), updates)
                payload = send.call_args.args[1]
                self.assertEqual(payload['valueInputOption'], 'RAW')
                self.assertEqual(payload['data'][0]['range'], "'전례편성표'!C2")
                self.assertEqual(len(payload['data']), 1)

    def test_changed_snapshot_aborts_without_writing(self):
        client = GoogleClient(ROOT / 'credentials')
        changed = fixture()
        changed[ATTENDANCE][2][1] = '불참'
        client.read = lambda _: changed
        with patch('google_sync.request_json') as send:
            with self.assertRaisesRegex(ValueError, '변경'):
                client.publish('test', fixture(), [(SCHEDULE, 1, 2, '가나다')])
            send.assert_not_called()

    @unittest.skipUnless(sys.platform == 'win32', 'Windows DPAPI')
    def test_token_is_protected_and_roundtrips(self):
        value = b'test-refresh-token'
        try:
            encrypted = protect(value)
        except OSError as exc:
            if getattr(exc, 'winerror', None) in (2, 5):
                self.skipTest('Restricted runner cannot access the Windows user DPAPI profile')
            raise
        self.assertNotIn(value, encrypted)
        self.assertEqual(protect(encrypted, decrypt=True), value)


if __name__ == '__main__':
    unittest.main()
