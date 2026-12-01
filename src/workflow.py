"""UI-independent desktop workflow. Test without Qt or a Google account."""
from __future__ import annotations

import copy
import json
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path

from allocator import validate
from domain import KST, Member, ROLES, SCHEDULE, cell, now, parse_snapshot, response_window, roster_records
from google_sync import GoogleClient
from service import Session
from storage import Store
from workbook import file_hash, read_xlsx, write_copy

DEFAULT_SHEET = ''


class Workflow:
    def __init__(self, root):
        self.root = Path(root)
        for folder in ('data', 'backups', 'logs', 'credentials'):
            (self.root / folder).mkdir(parents=True, exist_ok=True)
        path = self.root / 'data' / 'liturgy.sqlite3'
        if path.exists():
            with closing(sqlite3.connect(path)) as db:
                upgraded = db.execute("SELECT 1 FROM sqlite_master WHERE name='recent_snapshot'").fetchone()
                if not upgraded:
                    stamp = datetime.now(KST).strftime('%Y%m%d_%H%M%S_%f')
                    with closing(sqlite3.connect(self.root / 'backups' / f'화면개편전_{stamp}.sqlite3')) as target:
                        db.backup(target)
        self.store = Store(path)
        self.session = Session(self.store)
        self.google = GoogleClient(self.root / 'credentials')
        current = datetime.now(KST)
        self.year, self.month = self.store.setting('selected_month', [current.year, current.month])
        self.base_year = self.store.setting('base_year', current.year)
        self.imported_at = ''
        self.notice = ''
        self.preview = None
        self.undo = None
        self.google_outcome = ''
        self.must_refresh = self.store.setting('publication_pending', False)
        self.restored_cache = False
        cached = self.store.recent_snapshot()
        if cached:
            try:
                self.session.load(cached['tables'], cached['base_year'], cached['source'])
                self.imported_at = cached['imported_at']
                self.session.select_month(self.year, self.month)
                self.restored_cache = True
                self.notice = '저장한 작업을 열었습니다. 최신 참석표를 확인하고 진행하세요.'
            except (ValueError, KeyError):
                self.notice = '저장된 자료를 열지 못했습니다. Google 또는 Excel에서 다시 가져오세요.'

    def events(self):
        return self.session.events(self.year, self.month) if self.session.snapshot else []

    def load(self, tables, source, base_year=None):
        # Validate before replacing the active session or touching a saved draft.
        year = self.base_year if base_year is None else int(base_year)
        parse_snapshot(tables, year)
        self.session.save()
        self.session.load(tables, year, source)
        self.base_year = year
        self.imported_at = now()
        self.session.select_month(self.year, self.month)
        self.store.save_snapshot({'tables': tables, 'source': source, 'base_year': year,
                                  'imported_at': self.imported_at})
        self.store.set_setting('base_year', year)
        self.preview = None
        self.undo = None
        self.must_refresh = False
        self.store.set_setting('publication_pending', False)
        self.restored_cache = False
        self.notice = '참석표와 자격이 바뀌어 이전 초안을 보존했습니다. 확인 후 다시 배정하세요.' if self.session.stale else '자료를 가져왔습니다. 이번 달 응답과 자격을 확인하세요.'

    def load_excel(self, path):
        path = Path(path)
        self.load(read_xlsx(path), {'kind': 'excel', 'path': str(path), 'hash': file_hash(path)})

    def load_public(self, downloaded):
        parse_snapshot(downloaded['tables'], self.base_year)
        cache = self.root / 'data' / 'imports'
        cache.mkdir(exist_ok=True)
        path = cache / (downloaded['hash'] + '.xlsx')
        if not path.exists():
            path.write_bytes(downloaded['content'])
        self.load(downloaded['tables'], {'kind': 'public', 'id': downloaded['id'],
            'url': downloaded['url'], 'path': str(path), 'hash': downloaded['hash']})
        self.store.set_setting('public_url', downloaded['url'])
        self.store.set_setting('preferred_source', 'public')
        self.notice = '공개 링크에서 자료를 읽었습니다. 결과는 Excel 복사본으로 저장할 수 있습니다.'

    def select_month(self, year, month):
        date(int(year), int(month), 1)
        self.session.save()
        self.year, self.month = int(year), int(month)
        self.store.set_setting('selected_month', [self.year, self.month])
        if self.session.snapshot:
            self.session.select_month(self.year, self.month)
        self.preview = None
        self.undo = None

    def mark_changed(self):
        if self.session.assignments:
            self.session.stale = True
            self.notice = '변경 내용을 저장했습니다. 이전 초안은 보존되며, 다시 배정해야 올릴 수 있습니다.'
        self.preview = None

    def generate(self, confirmed=False):
        if not self.session.snapshot:
            raise ValueError('먼저 Google이나 Excel에서 참석표를 가져오세요.')
        if self.must_refresh:
            raise ValueError('올리기 결과를 먼저 확인해야 합니다. Google 참석표를 다시 가져오세요.')
        if self.session.assignments and not confirmed:
            return {'confirm': True}
        self.undo = {'assignments': self.session.assignments.copy(), 'exceptions': self.session.exceptions.copy(),
                     'stale': self.session.stale, 'signature': copy.deepcopy(self.session.draft_signature)}
        self.session.generate(self.year, self.month)
        self.preview = None
        self.notice = '자동 배정을 마쳤습니다. 담당자와 미배정 자리를 확인하세요.'
        return {'confirm': False}

    def undo_generate(self):
        if not self.undo:
            return
        for key in ('assignments', 'exceptions', 'stale'):
            setattr(self.session, key, copy.deepcopy(self.undo[key]))
        self.session.draft_signature = self.undo['signature']
        self.store.log('재배정 되돌리기', {'month': self.session.month})
        if self.session.stale:
            signature = self.session.draft_signature
            self.store.save_draft(self.session.month, {'signature': signature,
                'assignments': [[d, r, n] for (d, r), n in self.session.assignments.items()],
                'exceptions': self.session.exceptions})
        else:
            self.session.save()
        self.undo = None
        self.preview = None
        self.notice = '재배정 직전의 초안으로 돌아갔습니다.'

    def member(self, member_id):
        return next(m for m in self.store.members() if m.id == int(member_id))

    def save_member(self, payload):
        member = self.member(payload['id']) if payload.get('id') else Member(0, '')
        for field in ('name', 'baptism', 'attendance_name', 'schedule_name'):
            if field in payload:
                setattr(member, field, str(payload[field]).strip())
        for field in ('commentator', 'reader', 'active'):
            if field in payload:
                setattr(member, field, bool(payload[field]))
        member.attendance_name = member.attendance_name or member.name
        member.schedule_name = member.schedule_name or member.name
        self.store.save_member(member)
        self.mark_changed()

    def set_attendance(self, day, member_id, value):
        self.store.set_override(day, int(member_id), value)
        self.mark_changed()

    def editor(self, day, role):
        event = next(event for event in self.events() if event.day.isoformat() == day)
        counts = Counter(self.session.assignments.get((e.day.isoformat(), r), e.fixed.get(r, ''))
                         for e in self.events() for r in e.roles)
        candidates = []
        for member in self.store.members():
            response = self.store.overrides().get((day, member.id),
                       self.session.snapshot.attendance.get((event.day, member.attendance_name), ''))
            if member.qualified(role) and response == '참석':
                occupied = any(self.session.assignments.get((day, other), event.fixed.get(other, '')) == member.schedule_name
                               for other in event.roles if other != role)
                candidates.append({'name': member.schedule_name, 'label': f'{member.name} · 이번 달 {counts[member.schedule_name]}회' +
                                   (' · 같은 미사 담당 있음' if occupied else ''), 'duplicate': occupied})
        return {'day': day, 'role': role, 'locked': bool(event.fixed.get(role)), 'candidates': candidates,
                'current': self.session.assignments.get((day, role), event.fixed.get(role, '')),
                'stale': self.session.stale}

    def set_assignment(self, day, role, name, reason=''):
        if self.session.stale or self.must_refresh:
            raise ValueError('자료가 바뀌었습니다. 최신 자료로 다시 배정한 뒤 수정하세요.')
        editor = self.editor(day, role)
        if editor['locked']:
            raise ValueError('기존 담당자는 Google 시트에서 수정한 뒤 다시 가져오세요.')
        candidate = next((c for c in editor['candidates'] if c['name'] == name), None)
        if name and not candidate:
            raise ValueError('참석 가능하고 해당 역할 자격이 있는 사람을 선택하세요.')
        if candidate and candidate['duplicate']:
            if not reason.strip():
                raise ValueError('중복 담당을 허용하는 이유를 입력하세요.')
            self.session.exceptions[day] = reason.strip()
        self.session.ensure_draft(self.events())
        self.session.set_assignment(day, role, name, reason)
        self.preview = None
        self.notice = '담당자를 초안에 저장했습니다. 아직 구글 시트에는 올리지 않았습니다.'

    def approve_duplicate(self, day, reason):
        if not reason.strip():
            raise ValueError('중복 담당을 허용하는 이유를 입력하세요.')
        self.session.exceptions[day] = reason.strip()
        self.store.log('중복 담당 예외 승인', {'day': day, 'reason': reason})
        self.session.save()
        self.preview = None

    def set_event(self, day, title, readers, excluded=False):
        date.fromisoformat(day)
        readers = int(readers)
        if not 0 <= readers <= 9:
            raise ValueError('독서 담당자는 0~9명으로 설정하세요.')
        settings = self.store.setting('event_settings', {})
        before = copy.deepcopy(settings)
        settings[day] = {'title': title.strip(), 'readers': readers, 'exclude': bool(excluded)}
        self.store.set_setting('event_settings', settings)
        try:
            self.events()
        except Exception:
            self.store.set_setting('event_settings', before)
            raise
        self.store.log('미사 일정 설정', {'day': day, 'title': title, 'readers': readers, 'exclude': excluded})
        self.mark_changed()

    def build_preview(self, destination):
        if self.must_refresh:
            raise ValueError('이미 올리기를 시도한 자료입니다. Google에서 결과를 먼저 다시 확인하세요.')
        if not self.session.snapshot:
            raise ValueError('참석표를 먼저 가져오세요.')
        source = self.session.source
        if destination == 'google' and source['kind'] != 'google':
            raise ValueError('Google에서 최신 자료를 가져온 다음 올릴 수 있습니다. Excel 자료는 복사본으로 저장하세요.')
        if destination == 'excel' and source['kind'] not in ('excel', 'public'):
            raise ValueError('Excel에서 가져온 자료만 Excel 복사본으로 저장할 수 있습니다.')
        updates = self.session.updates(self.year, self.month)
        if not updates:
            raise ValueError('새로 기록할 담당자나 일정이 없습니다.')
        rows, missing = [], []
        for event in self.events():
            for role, col in event.roles.items():
                name = self.session.assignments.get((event.day.isoformat(), role), event.fixed.get(role, ''))
                if not name:
                    missing.append({'day': event.day.isoformat(), 'role': role})
                elif not event.fixed.get(role):
                    rows.append({'day': event.day.isoformat(), 'role': role, 'name': name})
        additions = [{'day': e.day.isoformat(), 'title': e.title} for e in self.events()
                     if e.row >= len(self.session.snapshot.tables[SCHEDULE])]
        self.preview = {'destination': destination, 'updates': updates, 'rows': rows, 'missing': missing,
                        'additions': additions, 'signature': self.session.signature(),
                        'source': copy.deepcopy(source),
                        'assignments': sorted([d, r, n] for (d, r), n in self.session.assignments.items()),
                        'exceptions': copy.deepcopy(self.session.exceptions)}
        return {key: value for key, value in self.preview.items() if key in ('destination', 'rows', 'missing', 'additions')}

    def verified_preview(self):
        if self.must_refresh:
            raise ValueError('올리기 결과를 먼저 확인하세요. Google 자료를 다시 가져와 주세요.')
        preview = self.preview
        if not preview or preview['signature'] != self.session.signature() or preview['source'] != self.session.source:
            raise ValueError('미리보기 이후 자료가 바뀌었습니다. 올릴 내용을 다시 확인하세요.')
        if (preview['assignments'] != sorted([d, r, n] for (d, r), n in self.session.assignments.items())
                or preview['exceptions'] != self.session.exceptions):
            raise ValueError('담당자가 바뀌었습니다. 올릴 내용을 다시 확인하세요.')
        self.session.updates(self.year, self.month)
        return copy.deepcopy(preview)

    def publish_job(self, preview):
        # Executed by a worker. The UI serializes state changes while this runs.
        backup = self.session.write_backup(self.root / 'backups', preview['updates'])
        self.store.set_setting('publication_pending', True)
        self.store.log('구글 반영 시도', {'backup': backup.name, 'updates': preview['updates']})
        result = self.google.publish(preview['source']['id'], copy.deepcopy(self.session.snapshot.tables), preview['updates'])
        self.store.log('구글 반영 완료', {'cells': result.get('totalUpdatedCells', 0), 'backup': backup.name})
        try:
            tables = self.google.read(preview['source']['id'])
            return {'written': True, 'tables': tables, 'result': result}
        except Exception as exc:
            return {'written': True, 'tables': None, 'result': result, 'read_error': str(exc)}

    def accept_publish(self, result):
        self.preview = None
        self.must_refresh = True
        self.store.set_setting('publication_pending', True)
        self.google_outcome = 'success'
        if result['tables'] is not None:
            # Published draft is no longer an editable local proposal.
            self.session.assignments = {}
            self.session.exceptions = {}
            self.session.stale = False
            self.session.save()
            self.load(result['tables'], self.session.source)
            self.session.stale = False
            self.session.assignments = {}
            self.session.draft_signature = None
            self.session.save()
            self.notice = '구글 시트에 올렸고, 최신 배정표도 다시 확인했습니다.'
        else:
            self.notice = '구글 시트에 올리기는 성공했습니다. 최신 결과를 다시 읽지 못했으므로 ‘참석표 가져오기’로 확인하세요. 다시 올리지 마세요.'

    def export(self, destination):
        preview = self.verified_preview()
        if preview['destination'] != 'excel':
            raise ValueError('Excel 저장용 미리보기를 먼저 확인하세요.')
        source = preview['source']
        write_copy(source['path'], destination, preview['updates'], source['hash'])
        self.store.log('Excel 복사본 저장', {'path': str(destination), 'updates': preview['updates']})
        self.preview = None
        self.notice = '원본을 보존하고 새 Excel 복사본을 저장했습니다.'

    def backup(self):
        self.session.save()
        target = self.root / 'backups' / f'liturgy_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        self.store.backup(target)
        self.notice = '구성원 자격, 초안, 변경 이력을 백업했습니다.'
        return target

    def restore(self, path):
        path = Path(path)
        if path.resolve() == self.store.path.resolve():
            raise ValueError('현재 사용 중인 데이터 파일은 선택할 수 없습니다.')
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as source:
            if source.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('백업 파일이 손상되어 있습니다.')
            for table in ('members', 'settings', 'audit', 'drafts', 'overrides'):
                source.execute(f'SELECT * FROM {table} LIMIT 0')
        self.backup()
        with closing(sqlite3.connect(path)) as source, self.store.connect() as destination:
            source.backup(destination)
        self.__init__(self.root)
        self.store.log('로컬 백업 복원', {'file': path.name})
        self.notice = '백업을 복원했습니다. Google에 연결되어 있다면 최신 자료를 다시 가져오세요.'

    def close(self):
        self.session.save()
        self.store.backup(self.root / 'backups' / '자동백업_최근.sqlite3')

    def history(self):
        members = {m.id: m.name for m in self.store.members()}
        result = []
        for row in self.store.history():
            detail = json.loads(row['detail'])
            action = row['action']
            if action == '배정 수정':
                summary = f"{detail['day']} {detail['role']}: {detail.get('before') or '미배정'} → {detail.get('after') or '미배정'}"
            elif action == '구성원 변경':
                after = detail.get('after', {})
                summary = f"{after.get('name', '')} · 해설 {'가능' if after.get('commentator') else '불가'} · 독서 {'가능' if after.get('reader') else '불가'}"
            elif action == '참석 대리 입력':
                summary = f"{detail['day']} {members.get(detail['member'], '구성원')}: {detail.get('value') or '시트 응답 사용'}"
            elif action == '이전 초안 보관':
                summary = f"{detail.get('month', '')} 재배정 전 초안 보관"
            else:
                summary = detail.get('day', detail.get('month', detail.get('file', detail.get('path', ''))))
                if 'cells' in detail:
                    summary = f"{detail['cells']}개 칸 기록 완료"
            result.append({'time': row['time'], 'action': action, 'summary': str(summary), 'details': row['detail']})
        return result

    def view(self):
        snapshot = self.session.snapshot
        events = self.events()
        members = self.store.members()
        overrides = self.store.overrides()
        assignments = self.session.assignments
        attendance_rows = snapshot.attendance_rows if snapshot else {}
        event_rows, responses = [], []
        counts = Counter()
        missing = 0
        for event in events:
            slots = []
            for role in event.roles:
                name = assignments.get((event.day.isoformat(), role), event.fixed.get(role, ''))
                counts[name] += bool(name)
                missing += not bool(name)
                slots.append({'day': event.day.isoformat(), 'role': role, 'name': name,
                              'locked': bool(event.fixed.get(role))})
            response_values = []
            for member in members:
                if member.attendance_name in attendance_rows:
                    original = snapshot.attendance.get((event.day, member.attendance_name), '')
                    effective = overrides.get((event.day.isoformat(), member.id), original)
                    response_values.append({'id': member.id, 'day': event.day.isoformat(), 'name': member.name,
                        'original': original, 'value': effective, 'active': bool(member.active),
                        'override': (event.day.isoformat(), member.id) in overrides})
            responses.extend(response_values)
            event_rows.append({'day': event.day.isoformat(), 'title': event.title, 'slots': slots,
                               'readers': len(slots) - 1,
                               'missing': sum(not s['name'] for s in slots),
                               'added': event.row >= len(snapshot.tables[SCHEDULE]),
                               'duplicates': any(c > 1 for n, c in Counter(s['name'] for s in slots if s['name']).items()),
                               'exception': self.session.exceptions.get(event.day.isoformat(), '')})
        matrix = []
        by_attendance_name = {member.attendance_name: member for member in members}
        for name, source_row in attendance_rows.items():
            member = by_attendance_name.get(name)
            if member:
                matrix.append({'id': member.id, 'name': member.name,
                    'sheetName': name, 'sourceRow': source_row, 'active': bool(member.active),
                    'cells': [r for r in responses if r['id'] == member.id]})
        roster_names = {name for name, _ in roster_records(snapshot.tables)} if snapshot else set()
        absent_from_attendance = [member.name for member in members
            if (member.name in roster_names or member.schedule_name in roster_names)
            and member.attendance_name not in attendance_rows]
        errors = validate(events, members, snapshot.attendance, assignments | {
            (s['day'], s['role']): s['name'] for e in event_rows for s in e['slots']}, overrides,
            set(self.session.exceptions)) if snapshot else []
        warnings = list(dict.fromkeys(self.session.warnings + errors))
        preceding = date(self.year - 1, 12, 1) if self.month == 1 else date(self.year, self.month - 1, 1)
        start, end = response_window(preceding.year, preceding.month)
        source = self.session.source or {}
        blockers = []
        if not snapshot:
            blockers.append('Google 또는 Excel에서 참석표를 가져오세요.')
        if self.session.stale:
            blockers.append('참석표·자격이 바뀌었습니다. 다시 배정하세요.')
        if self.must_refresh:
            blockers.append('올리기 결과를 Google에서 다시 확인하세요.')
        return {'year': self.year, 'month': self.month, 'baseYear': self.base_year,
                'hasData': bool(snapshot), 'source': source.get('kind', ''),
                'sourceLabel': '공개 링크에서 가져옴' if source.get('kind') == 'public' else 'Google에서 가져옴' if source.get('kind') == 'google' else ('Excel 파일' if snapshot else '자료 없음'),
                'sourceDetail': source.get('url', '') if source.get('kind') == 'public' else source.get('path', '') if source.get('kind') == 'excel' else '',
                'importedAt': self.imported_at.replace('T', ' ')[:19],
                'hasAccount': self.google.token_path.exists(), 'hasClient': self.google.client_path.exists(),
                'sheetUrl': self.store.setting('sheet_url', DEFAULT_SHEET),
                'publicUrl': self.store.setting('public_url', ''),
                'stale': self.session.stale, 'restored': self.restored_cache, 'mustRefresh': self.must_refresh,
                'notice': self.notice, 'events': event_rows, 'members': [asdict(m) for m in members],
                'attendance': matrix, 'attendanceMissingNames': absent_from_attendance,
                'eventCount': len(events), 'missingCount': missing,
                'responseCount': sum(r['active'] and r['value'] in ('참석', '불참') for r in responses),
                'responseTotal': sum(r['active'] for r in responses), 'warnings': warnings, 'blockers': blockers,
                'canPublish': bool(snapshot) and not blockers and not errors,
                'hasDraft': bool(assignments), 'canUndo': self.undo is not None,
                'theme': self.store.setting('theme', 'light'),
                'counts': [{'name': name, 'count': count} for name, count in counts.items() if name],
                'window': f'{start:%m월 %d일} ~ {end:%m월 %d일 %H:%M} 직전 (한국 시간)',
                'history': self.history()}
