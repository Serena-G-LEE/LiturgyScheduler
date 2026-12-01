"""Application workflow, preflight checks, and persisted offline drafts."""
import calendar
import copy
import json
from collections import Counter
from dataclasses import asdict
from datetime import date

from allocator import allocate, validate
from domain import Event, SCHEDULE, cell, now, parse_snapshot, roster_records


class Session:
    def __init__(self, store):
        self.store = store
        self.snapshot = None
        self.source = None
        self.assignments = {}
        self.exceptions = {}
        self.warnings = []
        self.month = ''
        self.stale = False
        self.draft_signature = None

    def load(self, tables, base_year, source):
        snap = parse_snapshot(tables, base_year)
        records = roster_records(tables)
        duplicates = [name for name, count in Counter(name for name, _ in records).items() if count > 1]
        if duplicates:
            raise ValueError('전체명단의 동명이인을 구분한 뒤 가져오세요: ' + ', '.join(duplicates))
        self.store.import_members(records)
        attendance_names = {name for day, name in snap.attendance}
        self.store.import_members([(name, '') for name in sorted(attendance_names)])
        self.snapshot, self.source = snap, source
        self.assignments = {}
        self.exceptions = {}
        self.warnings = snap.warnings.copy()
        self.stale = False
        self.draft_signature = None
        self.store.log('자료 가져오기', {'kind': source['kind'], 'digest': snap.digest})

    def signature(self):
        return {'snapshot': self.snapshot.digest, 'base_year': self.snapshot.base_year,
                'members': [asdict(member) for member in self.store.members()],
                'overrides': sorted([d, m, v] for (d, m), v in self.store.overrides().items()),
                'events': self.store.setting('event_settings', {})}

    def events(self, year, month):
        if not self.snapshot:
            raise ValueError('먼저 참석표를 가져오세요.')
        events = [copy.deepcopy(event) for event in self.snapshot.events
                  if (event.day.year, event.day.month) == (year, month)]
        by_day = {event.day.isoformat(): event for event in events}
        settings = self.store.setting('event_settings', {})
        next_row = max(len(self.snapshot.tables[SCHEDULE]), 1)
        for day_string, item in sorted(settings.items()):
            day = date.fromisoformat(day_string)
            if (day.year, day.month) != (year, month):
                continue
            if item.get('exclude'):
                by_day.pop(day_string, None)
                continue
            if day_string not in by_day:
                roles = next(iter(self.snapshot.events)).roles.copy() if self.snapshot.events else {'해설': 2, '제1독서': 3, '제2독서': 4}
                by_day[day_string] = Event(day, next_row, item.get('title', ''), {}, roles)
                next_row += 1
            event = by_day[day_string]
            if 'title' in item:
                event.title = item['title']
            reader_count = item.get('readers', 2)
            if reader_count < 0 or reader_count > 9:
                raise ValueError('독서 담당자 수는 0~9명입니다.')
            if any(name and role != '해설' and int(role[1:-2]) > reader_count
                   for role, name in event.fixed.items()):
                raise ValueError(f'{day}: 기존 독서 담당자를 숨기도록 역할 수를 줄일 수 없습니다.')
            event.roles = {role: col for role, col in event.roles.items()
                           if role == '해설' or int(role[1:-2]) <= reader_count}
            width = max(len(self.snapshot.tables[SCHEDULE][0]), 11)
            for number in range(1, reader_count + 1):
                role = f'제{number}독서'
                if role not in event.roles:
                    event.roles[role] = width + number - 3 if number >= 3 else number + 2
        return sorted(by_day.values(), key=lambda event: event.day)

    def select_month(self, year, month):
        self.month = f'{year:04}-{month:02}'
        self.assignments = {}
        self.exceptions = {}
        self.stale = False
        self.draft_signature = None
        saved = self.store.draft(self.month)
        if saved:
            self.assignments = {(day, role): name for day, role, name in saved['assignments']}
            self.exceptions = saved.get('exceptions', {})
            self.draft_signature = saved.get('signature')
            self.stale = self.draft_signature != self.signature()

    def generate(self, year, month):
        events = self.events(year, month)
        if not events:
            raise ValueError('선택한 월의 미사 일정이 없습니다. 일정 탭에서 추가하세요.')
        self.month = f'{year:04}-{month:02}'
        self.store.archive_draft(self.month)
        self.assignments, self.warnings = allocate(events, self.store.members(),
                                                 self.snapshot.attendance, self.store.overrides())
        self.exceptions = {}
        self.stale = False
        self.draft_signature = self.signature()
        self.store.log('자동 배정', {'month': self.month, 'warnings': self.warnings})
        self.save()

    def save(self):
        if not self.snapshot or not self.month:
            return
        if self.stale:
            return  # Preserve the previous input signature until explicit regeneration.
        self.draft_signature = self.signature()
        self.store.save_draft(self.month, {'signature': self.signature(),
                              'assignments': [[day, role, name] for (day, role), name in self.assignments.items()],
                              'exceptions': self.exceptions})

    def ensure_draft(self, events):
        for event in events:
            for role in event.roles:
                self.assignments.setdefault((event.day.isoformat(), role), event.fixed.get(role, ''))

    def updates(self, year, month):
        if self.stale or (self.draft_signature and self.draft_signature != self.signature()):
            raise ValueError('참석표 또는 자격이 바뀌었습니다. 기존 초안을 확인한 뒤 다시 배정하세요.')
        if self.month != f'{year:04}-{month:02}':
            raise ValueError('배정 대상 월을 다시 선택하세요.')
        events = self.events(year, month)
        self.ensure_draft(events)
        errors = validate(events, self.store.members(), self.snapshot.attendance,
                          self.assignments, self.store.overrides(), set(self.exceptions))
        if errors:
            raise ValueError('\n'.join(errors[:15]))
        updates = []
        grid = self.snapshot.tables[SCHEDULE]
        added_headers = {}
        for event in events:
            row = event.row
            if row >= len(grid):
                updates.extend([(SCHEDULE, row, 0, event.day.isoformat()), (SCHEDULE, row, 1, event.title)])
            for role, col in event.roles.items():
                original = str(cell(grid, row, col)).strip()
                name = self.assignments.get((event.day.isoformat(), role), '')
                if original:
                    if name != original:
                        raise ValueError('기존 담당자는 덮어쓰지 않습니다. 구글 시트에서 수정 후 다시 가져오세요.')
                elif name:
                    updates.append((SCHEDULE, row, col, name))
                if not cell(grid, 0, col):
                    added_headers[col] = role
        updates.extend((SCHEDULE, 0, col, role) for col, role in added_headers.items())
        return updates

    def set_assignment(self, day, role, name, reason=''):
        old = self.assignments.get((day, role), '')
        self.assignments[day, role] = name
        self.store.log('배정 수정', {'day': day, 'role': role, 'before': old, 'after': name, 'reason': reason})
        self.save()

    def write_backup(self, directory, updates):
        import uuid
        stamp = now().replace(':', '').replace('+', '_') + '_' + uuid.uuid4().hex[:8]
        path = directory / f'시트반영전_{stamp}.json'
        path.write_text(json.dumps({'source': self.source, 'snapshot': self.snapshot.tables,
                        'updates': updates, 'time': now()}, ensure_ascii=False, indent=2), encoding='utf-8')
        return path
