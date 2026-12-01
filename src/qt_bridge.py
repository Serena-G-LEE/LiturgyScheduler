"""Qt UI adapter. All Google requests run outside the GUI thread."""
import json
import os
import queue
import threading
import webbrowser
from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog

from workflow import Workflow, DEFAULT_SHEET
from public_link import fetch_public_sheet


class Bridge(QObject):
    changed = Signal()
    dialogRequested = Signal(str, 'QVariantMap')
    errorRaised = Signal(str, str)
    pageRequested = Signal(int)

    def __init__(self, root, parent=None):
        super().__init__(parent)
        self.workflow = Workflow(root)
        self._state = {}
        self._busy = False
        self._status = ''
        self.messages = queue.Queue()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(80)
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda _: self.changed.emit())
        self.refresh()

    @Property('QVariantMap', notify=changed)
    def state(self):
        return self._state

    @Property(bool, notify=changed)
    def busy(self):
        return self._busy

    @Property(str, notify=changed)
    def status(self):
        return self._status

    @Property(bool, notify=changed)
    def systemDark(self):
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark

    def refresh(self):
        self._state = self.workflow.view()
        self.changed.emit()

    def error(self, exc, action=''):
        detail = str(exc)
        if action == 'publish':
            self.workflow.must_refresh = True
            self.workflow.preview = None
            title = '올리기를 완료했는지 확인이 필요합니다'
            self.workflow.notice = '자동으로 다시 올리지 않습니다. 최신 참석표를 가져와 구글 시트의 결과를 확인하세요.'
        elif action == 'import_public':
            title = '공개 링크를 읽지 못했습니다'
            self.workflow.notice = '로그인 없는 열람과 다운로드가 가능한지 확인하거나 Excel 파일을 선택하세요.'
        elif action in ('import_google', 'startup'):
            title = 'Google 자료를 가져오지 못했습니다'
            self.workflow.notice = '인터넷과 계정 연결을 확인하거나 Excel 파일을 열어 작업하세요. 기존 초안은 보존했습니다.'
        else:
            title = '작업을 마치지 못했습니다'
        self.refresh()
        self.errorRaised.emit(title, detail)

    def background(self, label, worker, callback, action=''):
        self._busy = True
        self._status = label
        self.changed.emit()
        def run():
            try:
                self.messages.put((True, worker(), callback, action))
            except Exception as exc:
                self.messages.put((False, exc, None, action))
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        try:
            ok, result, callback, action = self.messages.get_nowait()
        except queue.Empty:
            return
        self._busy = False
        self._status = ''
        if ok:
            try:
                callback(result)
                self.refresh()
            except Exception as exc:
                self.error(exc, action)
        else:
            self.error(result, action)

    @Slot()
    def startup(self):
        if self.workflow.store.setting('preferred_source') == 'public' and self.workflow.store.setting('public_url'):
            self.perform('import_public', {})
        elif self.workflow.google.token_path.exists():
            self.perform('import_google', {})
        else:
            self.workflow.notice = 'Excel 참석표를 열거나 Google 계정을 연결해 시작하세요.' if not self.workflow.session.snapshot else '저장한 작업입니다. Excel 참석표를 다시 열거나 Google 계정을 연결해 최신 자료를 확인하세요.'
            self.refresh()

    @Slot(str, 'QVariantMap')
    def perform(self, action, payload):
        if self._busy:
            return
        flow = self.workflow
        try:
            if action == 'month':
                flow.select_month(payload['year'], payload['month'])
            elif action == 'open_excel':
                path, _ = QFileDialog.getOpenFileName(None, '참석표 Excel 파일 선택', str(flow.root / 'references'), 'Excel 파일 (*.xlsx)')
                if path:
                    flow.load_excel(path)
                    self.pageRequested.emit(0)
            elif action == 'public_dialog':
                self.dialogRequested.emit('public_link', {'url': flow.store.setting('public_url', '')})
            elif action == 'import_public':
                value = str(payload.get('url') or flow.store.setting('public_url', '')).strip()
                self.background('공개 링크에서 최신 참석표를 읽고 있어요…',
                    lambda: fetch_public_sheet(value), flow.load_public, action)
            elif action == 'import_google':
                sheet_id = flow.google.spreadsheet_id(flow.store.setting('sheet_url', DEFAULT_SHEET))
                self.background('최신 참석표를 가져오고 있어요…', lambda: flow.google.read(sheet_id),
                                lambda tables: flow.load(tables, {'kind': 'google', 'id': sheet_id}), action)
            elif action == 'generate':
                result = flow.generate(payload.get('confirmed', False))
                if result['confirm']:
                    self.dialogRequested.emit('regenerate', {})
            elif action == 'undo':
                flow.undo_generate()
            elif action == 'edit_assignment':
                self.dialogRequested.emit('assignment', flow.editor(payload['day'], payload['role']))
            elif action == 'save_assignment':
                flow.set_assignment(payload['day'], payload['role'], payload.get('name', ''), payload.get('reason', ''))
            elif action == 'approve_duplicate':
                flow.approve_duplicate(payload['day'], payload.get('reason', ''))
            elif action == 'save_member':
                flow.save_member(payload)
            elif action == 'attendance':
                flow.set_attendance(payload['day'], payload['id'], payload['value'])
            elif action == 'save_event':
                flow.set_event(payload['day'], payload.get('title', ''), payload['readers'], payload.get('exclude', False))
            elif action == 'add_sundays':
                import calendar
                for day in calendar.Calendar().itermonthdates(flow.year, flow.month):
                    if day.month == flow.month and day.weekday() == 6 and day not in {e.day for e in flow.events()}:
                        flow.set_event(day.isoformat(), '주일 청년미사', 2)
            elif action == 'preview':
                self.dialogRequested.emit('preview', flow.build_preview(payload['destination']))
            elif action == 'publish':
                preview = flow.verified_preview()
                if preview['destination'] != 'google':
                    raise ValueError('구글에 올릴 내용을 다시 확인하세요.')
                self.background('변경 여부를 확인하고 구글 시트에 올리고 있어요…',
                                lambda: flow.publish_job(preview), flow.accept_publish, action)
            elif action == 'export':
                path, _ = QFileDialog.getSaveFileName(None, '새 Excel 복사본 저장',
                    str(flow.root / 'backups' / f'전례편성_{flow.year:04}-{flow.month:02}.xlsx'), 'Excel 파일 (*.xlsx)')
                if path:
                    flow.export(Path(path))
            elif action == 'settings':
                self.save_settings(payload)
            elif action == 'credentials':
                path, _ = QFileDialog.getOpenFileName(None, 'Google 연결 설정 파일 선택', str(flow.root), 'Google 설정 (*.json)')
                if path:
                    info = json.loads(Path(path).read_text(encoding='utf-8-sig'))
                    if not info.get('installed', {}).get('client_id'):
                        raise ValueError('Google 데스크톱 앱용 설정 파일을 선택하세요. 연결 안내에서 준비 방법을 확인할 수 있습니다.')
                    self.dialogRequested.emit('credentials', {'path': path})
            elif action == 'install_credentials':
                path = Path(payload['path'])
                info = json.loads(path.read_text(encoding='utf-8-sig'))
                if not info.get('installed', {}).get('client_id'):
                    raise ValueError('Google 설정 파일을 확인하세요.')
                flow.google.client_path.write_text(json.dumps(info), encoding='utf-8')
                flow.google.token_path.unlink(missing_ok=True)
                flow.notice = '설정 파일을 등록했습니다. Google 계정을 연결하세요.'
            elif action == 'authorize':
                def connected(_):
                    flow.notice = 'Google 계정을 연결했습니다. 최신 자료를 가져오세요.'
                self.background('브라우저에서 Google 계정을 연결해 주세요. 최대 3분 기다립니다.', flow.google.authorize, connected, action)
            elif action == 'disconnect':
                flow.google.token_path.unlink(missing_ok=True)
                flow.notice = '이 기기의 Google 연결을 해제했습니다. Google 계정의 접근 권한 철회는 계정 설정에서 할 수 있습니다.'
            elif action == 'backup':
                flow.backup()
            elif action == 'restore':
                path, _ = QFileDialog.getOpenFileName(None, '복원할 백업 선택', str(flow.root / 'backups'), '전례 백업 (*.sqlite3)')
                if path:
                    self.dialogRequested.emit('restore', {'path': path})
            elif action == 'restore_confirmed':
                flow.restore(payload['path'])
            elif action == 'source':
                value = (flow.session.source or {}).get('url') or flow.store.setting('sheet_url', DEFAULT_SHEET)
                if not value:
                    raise ValueError('먼저 공유 링크 또는 Google 시트 주소를 등록하세요.')
                webbrowser.open(value)
            elif action == 'readings':
                webbrowser.open('https://missa.cbck.or.kr/')
            elif action == 'help':
                os.startfile(flow.root / 'docs' / ('GOOGLE_SETUP.md' if payload.get('google') else '사용안내.md'))
            elif action == 'folder':
                os.startfile(flow.root / 'backups')
            self.refresh()
        except Exception as exc:
            self.error(exc, action)

    def save_settings(self, payload):
        flow = self.workflow
        if 'sheetUrl' in payload:
            flow.google.spreadsheet_id(payload['sheetUrl'])
            flow.store.set_setting('sheet_url', payload['sheetUrl'])
        if 'theme' in payload:
            if payload['theme'] not in ('light', 'dark', 'system'):
                raise ValueError('화면 모드를 확인하세요.')
            flow.store.set_setting('theme', payload['theme'])
        if 'baseYear' in payload:
            year = int(payload['baseYear'])
            date(year, 1, 1)
            if flow.session.snapshot:
                flow.load(flow.session.snapshot.tables, flow.session.source, year)
            else:
                flow.base_year = year
                flow.store.set_setting('base_year', year)
        flow.notice = '설정을 저장했습니다.'

    @Slot(result=bool)
    def close(self):
        if self._busy:
            self.errorRaised.emit('작업이 진행 중입니다', 'Google 작업이 끝난 뒤 종료해 주세요.')
            return False
        self.workflow.close()
        return True
