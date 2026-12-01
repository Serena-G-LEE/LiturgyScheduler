"""Korean Windows desktop application. Only the explicit publish action writes Sheets."""
from __future__ import annotations

import copy
import json
import os
import queue
import shutil
import sys
import threading
import traceback
import webbrowser
from collections import Counter
from datetime import date, datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from allocator import validate
from domain import KST, Member, ROLES, SCHEDULE, cell, now, response_window
from google_sync import GoogleClient
from service import Session
from storage import Store
from workbook import file_hash, read_xlsx, write_copy
from bootstrap import configure_tk

configure_tk()

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SHEET = ''


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('창동성당 · 청년 전례 편성')
        self.geometry('1210x820')
        self.minsize(1020, 700)
        self.configure(bg='#f4f2ed')
        for folder in ('data', 'backups', 'logs', 'credentials'):
            (ROOT / folder).mkdir(exist_ok=True)
        self.store = Store(ROOT / 'data' / 'liturgy.sqlite3')
        self.session = Session(self.store)
        self.google = GoogleClient(ROOT / 'credentials')
        self.messages = queue.Queue()
        self.busy = False
        current = datetime.now(KST)
        self.year = tk.IntVar(value=current.year)
        self.month = tk.IntVar(value=current.month)
        self.base_year = tk.IntVar(value=self.store.setting('base_year', current.year))
        self.sheet_url = tk.StringVar(value=self.store.setting('sheet_url', DEFAULT_SHEET))
        self.status = tk.StringVar(value='자료를 가져온 뒤 구성원 자격을 설정하세요.')
        self.source_label = tk.StringVar(value='불러온 자료 없음')
        self.summary = tk.StringVar(value='')
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure('.', font=('맑은 고딕', 10), background='#f4f2ed', foreground='#25382f')
        style.configure('TButton', padding=(12, 7), background='#e5e9e1')
        style.configure('Accent.TButton', foreground='white', background='#315f4e')
        style.configure('Treeview', rowheight=29, fieldbackground='white', background='white')
        style.configure('Treeview.Heading', padding=7, background='#e5e9e1')
        style.configure('TNotebook.Tab', padding=(15, 9))
        self.build()
        self.window_label = tk.StringVar(value='')
        ttk.Label(self, textvariable=self.window_label,
                  padding=(24, 0, 24, 8)).pack(before=self.tabs, anchor='w')
        self.after(100, self.poll)
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.after(250, self.initial_load)

    def build(self):
        header = ttk.Frame(self, padding=(24, 18))
        header.pack(fill='x')
        ttk.Label(header, text='함께 준비하는 주일 전례', font=('맑은 고딕', 21, 'bold')).pack(anchor='w')
        ttk.Label(header, text='참석표 가져오기  →  자격 확인  →  자동 배정·검토  →  편성표 반영').pack(anchor='w', pady=(6, 0))
        toolbar = ttk.Frame(self, padding=(24, 0, 24, 10))
        toolbar.pack(fill='x')
        ttk.Label(toolbar, text='배정 대상').pack(side='left')
        ttk.Spinbox(toolbar, from_=2020, to=2100, textvariable=self.year, width=6).pack(side='left', padx=(8, 3))
        ttk.Label(toolbar, text='년').pack(side='left')
        ttk.Spinbox(toolbar, from_=1, to=12, textvariable=self.month, width=4).pack(side='left', padx=(8, 3))
        ttk.Label(toolbar, text='월').pack(side='left')
        ttk.Button(toolbar, text='월 조회', command=self.guard(self.select_month)).pack(side='left', padx=10)
        ttk.Button(toolbar, text='Excel 가져오기', command=self.guard(self.open_excel)).pack(side='right')
        ttk.Label(self, textvariable=self.source_label, padding=(24, 0, 24, 8)).pack(anchor='w')
        self.tabs = ttk.Notebook(self)
        self.tabs.pack(fill='both', expand=True, padx=24)
        self.frames = {}
        for name in ('배정 검토', '구성원·자격', '참석 현황', '미사 일정', '구글 연결', '변경 이력'):
            frame = ttk.Frame(self.tabs, padding=14)
            self.tabs.add(frame, text=name)
            self.frames[name] = frame
        self.build_assignment()
        self.build_members()
        self.build_attendance()
        self.build_events()
        self.build_google()
        frame = self.frames['변경 이력']
        ttk.Button(frame, text='새로고침', command=self.refresh_history).pack(anchor='w', pady=(0, 8))
        self.history_tree = self.tree(frame, ('time', 'action', 'detail'), ('시각 (한국)', '작업', '내용'), (190, 140, 650))
        footer = ttk.Frame(self, padding=(24, 12))
        footer.pack(fill='x')
        ttk.Label(footer, textvariable=self.status, wraplength=960).pack(side='left')
        ttk.Button(footer, text='도움말', command=lambda: os.startfile(ROOT / 'docs' / '사용안내.md')).pack(side='right')

    def tree(self, frame, columns, headings, widths):
        area = ttk.Frame(frame)
        area.pack(fill='both', expand=True)
        tree = ttk.Treeview(area, columns=columns, show='headings', selectmode='browse')
        for col, label, width in zip(columns, headings, widths):
            tree.heading(col, text=label)
            tree.column(col, width=width, minwidth=55, stretch=col == columns[-1])
        scrollbar = ttk.Scrollbar(area, orient='vertical', command=tree.yview)
        horizontal = ttk.Scrollbar(area, orient='horizontal', command=tree.xview)
        tree.configure(yscrollcommand=scrollbar.set, xscrollcommand=horizontal.set)
        tree.grid(row=0, column=0, sticky='nsew')
        scrollbar.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        area.rowconfigure(0, weight=1)
        area.columnconfigure(0, weight=1)
        return tree

    def build_assignment(self):
        frame = self.frames['배정 검토']
        bar = ttk.Frame(frame)
        bar.pack(fill='x', pady=(0, 10))
        ttk.Button(bar, text='자동 배정', style='Accent.TButton', command=self.guard(self.generate)).pack(side='left')
        ttk.Button(bar, text='선택 역할 수정', command=self.guard(self.edit_assignment)).pack(side='left', padx=6)
        ttk.Button(bar, text='중복 예외 승인', command=self.guard(self.approve_duplicate)).pack(side='left', padx=(0, 6))
        ttk.Button(bar, text='독서 공식 출처', command=lambda: webbrowser.open('https://missa.cbck.or.kr/')).pack(side='left')
        ttk.Button(bar, text='Excel 복사본 저장', command=self.guard(self.export_excel)).pack(side='right')
        ttk.Button(bar, text='구글 편성표 반영', command=self.guard(self.publish), style='Accent.TButton').pack(side='right', padx=6)
        ttk.Label(frame, textvariable=self.summary).pack(anchor='w', pady=(0, 8))
        self.assignment_tree = self.tree(frame, ('day', 'title', 'role', 'name', 'state'),
                                         ('날짜', '전례·메모', '역할', '담당자', '상태'), (115, 230, 120, 150, 160))
        self.assignment_tree.bind('<Double-1>', self.guard(self.edit_assignment))
        self.warning_box = tk.Text(frame, height=5, font=('맑은 고딕', 9), relief='flat', bg='#fff8e8', wrap='word')
        self.warning_box.pack(fill='x', pady=(10, 0))
        self.warning_box.configure(state='disabled')

    def build_members(self):
        frame = self.frames['구성원·자격']
        bar = ttk.Frame(frame)
        bar.pack(fill='x', pady=(0, 8))
        ttk.Button(bar, text='구성원 추가', command=self.guard(lambda: self.member_dialog())).pack(side='left')
        ttk.Button(bar, text='선택 구성원 수정', command=self.guard(self.edit_member)).pack(side='left', padx=6)
        ttk.Label(frame, text='자격은 처음에 모두 꺼져 있습니다. 소속·과거 배정으로 추정하지 않습니다. 변경 시 배정 초안을 다시 검토하세요.').pack(anchor='w', pady=(0, 8))
        self.member_tree = self.tree(frame, ('name', 'baptism', 'attendance', 'schedule', 'commentator', 'reader', 'active'),
                                    ('이름', '세례명', '참석표 이름', '편성표 이름', '해설 가능', '독서 가능', '활동'),
                                    (120, 120, 145, 145, 90, 90, 70))
        self.member_tree.bind('<Double-1>', self.guard(self.edit_member))

    def build_attendance(self):
        frame = self.frames['참석 현황']
        ttk.Label(frame, text='빈칸은 미응답으로 유지합니다. 관리자 대리 입력은 로컬 배정에만 적용되며 구글 참석표는 수정하지 않습니다.').pack(anchor='w', pady=(0, 8))
        ttk.Button(frame, text='선택 응답 대리 입력', command=self.guard(self.edit_attendance)).pack(anchor='w', pady=(0, 8))
        self.attendance_tree = self.tree(frame, ('day', 'name', 'original', 'effective'),
                                        ('날짜', '이름', '시트 응답', '배정에 사용할 응답'), (140, 200, 170, 220))

    def build_events(self):
        frame = self.frames['미사 일정']
        ttk.Label(frame, text='기존 시트의 일정을 우선합니다. 추가 일정은 편성표 반영 시 새 행으로 기록합니다. 참석 입력용 날짜는 공유시트에서 미리 준비하세요.').pack(anchor='w', pady=(0, 8))
        bar = ttk.Frame(frame)
        bar.pack(fill='x', pady=(0, 8))
        ttk.Button(bar, text='미사 추가·설정', command=self.guard(self.event_dialog)).pack(side='left')
        ttk.Button(bar, text='선택 일정 배정 제외', command=self.guard(self.exclude_event)).pack(side='left', padx=6)
        ttk.Button(bar, text='월의 주일 일정 추가', command=self.guard(self.add_sundays)).pack(side='left')
        self.event_tree = self.tree(frame, ('day', 'title', 'readers', 'state'),
                                   ('날짜', '전례·메모', '독서 인원', '위치'), (150, 380, 100, 200))

    def build_google(self):
        frame = self.frames['구글 연결']
        ttk.Label(frame, text='구글 스프레드시트 주소').pack(anchor='w')
        ttk.Entry(frame, textvariable=self.sheet_url, width=100).pack(fill='x', pady=(6, 16))
        row = ttk.Frame(frame)
        row.pack(fill='x')
        ttk.Label(row, text='참석표 첫 날짜 열의 기준 연도').pack(side='left')
        ttk.Spinbox(row, from_=2020, to=2100, textvariable=self.base_year, width=7).pack(side='left', padx=8)
        ttk.Button(row, text='연도 적용', command=self.guard(self.apply_year)).pack(side='left')
        bar = ttk.Frame(frame)
        bar.pack(fill='x', pady=18)
        ttk.Button(bar, text='OAuth JSON 등록', command=self.guard(self.install_credentials)).pack(side='left')
        ttk.Button(bar, text='Google 계정 연결', command=self.guard(self.authorize)).pack(side='left', padx=8)
        ttk.Button(bar, text='시트 가져오기', command=self.guard(self.import_google), style='Accent.TButton').pack(side='left')
        ttk.Button(bar, text='연결 해제', command=self.guard(self.disconnect)).pack(side='left', padx=8)
        ttk.Label(frame, text=('시트 가져오기는 읽기만 합니다. 실제 쓰기는 배정 검토 탭의 ‘구글 편성표 반영’에서 실행합니다.\n\n'
                              '공유시트를 누구나 볼 수 있어도, 쓰기에는 편집 권한이 있는 Google 계정의 승인이 필요합니다.\n'
                              '앱은 참석표·명단·편성표가 바뀌었는지 반영 직전에 다시 확인합니다.\n'
                              '확인과 쓰기 사이의 동시 편집은 완전히 차단할 수 없으므로 반영 중에는 시트 편집을 멈춰 주세요.\n\n'
                              '서버·외부 패키지 설치 없이 실행합니다. Google 연결을 위한 초기 설정 안내는 아래에서 열 수 있습니다.'),
                  wraplength=950, justify='left').pack(anchor='w')
        ttk.Button(frame, text='Google 연결 설정 안내', command=lambda: os.startfile(ROOT / 'docs' / 'GOOGLE_SETUP.md')).pack(anchor='w', pady=18)
        ttk.Button(frame, text='로컬 데이터 백업', command=self.guard(self.backup)).pack(anchor='w')
        ttk.Button(frame, text='로컬 데이터 복원', command=self.guard(self.restore)).pack(anchor='w', pady=8)

    def guard(self, callback):
        def wrapped(*args):
            if self.busy:
                self.status.set('진행 중인 작업이 끝난 뒤 다시 시도하세요.')
                return
            try:
                return callback()
            except Exception as exc:
                self.report(exc)
        return wrapped

    def report(self, exc):
        # Error logs intentionally exclude complete sheet data and OAuth credentials.
        self.status.set(str(exc).split('\n')[0])
        messagebox.showerror('작업을 완료하지 못했습니다', str(exc), parent=self)

    def background(self, description, worker, done):
        self.busy = True
        self.status.set(description)
        def run():
            try:
                self.messages.put((True, worker(), done))
            except Exception as exc:
                self.messages.put((False, exc, None))
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        try:
            success, value, callback = self.messages.get_nowait()
            self.busy = False
            if success:
                try:
                    callback(value)
                except Exception as exc:
                    self.report(exc)
            else:
                self.report(value)
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def initial_load(self):
        self.refresh_members()
        self.refresh_history()
        self.status.set('Excel 파일을 선택하거나 Google 계정을 연결하세요.')

    def target(self):
        year, month = self.year.get(), self.month.get()
        date(year, month, 1)
        return year, month

    def current_events(self):
        return self.session.events(*self.target())

    def open_excel(self):
        path = filedialog.askopenfilename(parent=self, initialdir=ROOT / 'references', filetypes=[('Excel', '*.xlsx')])
        if path:
            self.load_excel(Path(path))

    def load_excel(self, path):
        tables = read_xlsx(path)
        self.session.load(tables, self.base_year.get(), {'kind': 'excel', 'path': str(path), 'hash': file_hash(path)})
        self.source_label.set(f'오프라인 Excel · {path.name} · 구글 업로드하려면 구글에서 다시 가져오세요.')
        self.select_month()
        self.refresh_members()
        self.status.set('Excel을 읽었습니다. 원본은 수정하지 않았습니다. 구성원 자격을 확인하세요.')

    def select_month(self):
        self.session.select_month(*self.target())
        self.refresh()

    def refresh(self):
        if not self.session.snapshot:
            return
        events = self.current_events()
        year, month = self.target()
        preceding = date(year - 1, 12, 1) if month == 1 else date(year, month - 1, 1)
        start, end = response_window(preceding.year, preceding.month)
        self.window_label.set(f'기본 응답 기간 (한국): {start:%Y-%m-%d %H:%M} ~ {end:%Y-%m-%d %H:%M} 직전 · 공유시트 마감은 관리자가 직접 처리')
        self.session.ensure_draft(events)
        self.assignment_rows = {}
        self.assignment_tree.delete(*self.assignment_tree.get_children())
        counts = Counter()
        empty = 0
        for event in events:
            for role in event.roles:
                key = event.day.isoformat(), role
                name = self.session.assignments.get(key, '')
                if name:
                    counts[name] += 1
                else:
                    empty += 1
                state = '기존 담당자 유지' if event.fixed.get(role) else ('초안' if name else '미배정')
                iid = str(len(self.assignment_rows))
                self.assignment_rows[iid] = (event, role)
                self.assignment_tree.insert('', 'end', iid=iid, values=(key[0], event.title, role, name or '미배정', state))
        self.summary.set(f'{len(events)}회 미사 · 미배정 {empty}자리  |  ' + ' / '.join(f'{name} {count}회' for name, count in counts.items()))
        warnings = self.session.warnings + validate(events, self.store.members(), self.session.snapshot.attendance,
                    self.session.assignments, self.store.overrides(), set(self.session.exceptions))
        self.warning_box.configure(state='normal')
        self.warning_box.delete('1.0', 'end')
        self.warning_box.insert('1.0', '\n'.join(dict.fromkeys(warnings)) or '참석·자격·중복 조건을 확인했습니다. 미배정은 확정 시 별도 안내합니다.')
        self.warning_box.configure(state='disabled')
        self.refresh_attendance(events)
        self.event_tree.delete(*self.event_tree.get_children())
        for event in events:
            self.event_tree.insert('', 'end', iid=event.day.isoformat(), values=(event.day, event.title,
                                   len(event.roles) - 1, '기존 시트' if event.day in {e.day for e in self.session.snapshot.events} else '추가 예정'))
        self.refresh_history()

    def refresh_members(self):
        self.member_tree.delete(*self.member_tree.get_children())
        for member in self.store.members():
            self.member_tree.insert('', 'end', iid=str(member.id), values=(member.name, member.baptism,
                member.attendance_name, member.schedule_name, '가능' if member.commentator else '—',
                '가능' if member.reader else '—', '활동' if member.active else '비활동'))

    def edit_member(self):
        selection = self.member_tree.selection()
        if selection:
            self.member_dialog(next(m for m in self.store.members() if m.id == int(selection[0])))

    def member_dialog(self, member=None):
        member = copy.deepcopy(member) if member else Member(0, '')
        dialog = tk.Toplevel(self)
        dialog.title('구성원·자격 설정')
        dialog.transient(self)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=20)
        frame.pack(fill='both', expand=True)
        variables = {}
        for index, (key, label) in enumerate((('name', '이름'), ('baptism', '세례명'), ('attendance_name', '참석표의 이름'), ('schedule_name', '편성표에 기록할 이름'))):
            ttk.Label(frame, text=label).grid(row=index, column=0, sticky='w', pady=6)
            var = tk.StringVar(value=getattr(member, key))
            ttk.Entry(frame, textvariable=var, width=30).grid(row=index, column=1, padx=10)
            variables[key] = var
        for index, (key, label) in enumerate((('commentator', '해설 가능'), ('reader', '독서 가능 (모든 독서)'), ('active', '활동 구성원')), 4):
            var = tk.BooleanVar(value=bool(getattr(member, key)))
            ttk.Checkbutton(frame, text=label, variable=var).grid(row=index, column=0, columnspan=2, sticky='w', pady=5)
            variables[key] = var
        def save():
            try:
                for key, variable in variables.items():
                    setattr(member, key, variable.get())
                if not member.attendance_name:
                    member.attendance_name = member.name
                if not member.schedule_name:
                    member.schedule_name = member.name
                self.store.save_member(member)
                self.session.assignments = {}
                self.session.exceptions = {}
                self.refresh_members()
                self.refresh()
                dialog.destroy()
            except Exception as exc:
                messagebox.showerror('저장 오류', str(exc), parent=dialog)
        ttk.Button(frame, text='저장', command=save).grid(row=8, column=1, sticky='e', pady=12)

    def generate(self):
        events = self.current_events()
        year, month = self.target()
        if self.session.month != f'{year:04}-{month:02}':
            self.session.select_month(year, month)
        if self.session.assignments and not messagebox.askyesno('초안 다시 계산', '현재 초안을 다시 계산할까요? 기존 시트의 담당자는 유지됩니다.', parent=self):
            return
        self.session.generate(year, month)
        self.refresh()
        self.status.set('자동 배정 초안을 저장했습니다. 미배정과 경고를 확인하세요.')

    def edit_assignment(self):
        selection = self.assignment_tree.selection()
        if not selection:
            return
        event, role = self.assignment_rows[selection[0]]
        if event.fixed.get(role):
            raise ValueError('기존 담당자는 덮어쓰지 않습니다. 원본 시트에서 수정 후 다시 가져오세요.')
        options = [m for m in self.store.members() if m.qualified(role) and
                   self.store.overrides().get((event.day.isoformat(), m.id),
                   self.session.snapshot.attendance.get((event.day, m.attendance_name), '')) == '참석']
        dialog = tk.Toplevel(self)
        dialog.title(f'{event.day} {role} 담당자')
        dialog.transient(self)
        dialog.grab_set()
        frame = ttk.Frame(dialog, padding=20)
        frame.pack()
        current = self.session.assignments.get((event.day.isoformat(), role), '')
        var = tk.StringVar(value=current or '미배정')
        ttk.Combobox(frame, values=['미배정'] + [m.schedule_name for m in options], textvariable=var,
                     state='readonly', width=30).pack(pady=10)
        ttk.Label(frame, text='참석 가능하고 해당 자격이 있는 사람만 선택할 수 있습니다.').pack()
        def save():
            name = '' if var.get() == '미배정' else var.get()
            if name and name not in {m.schedule_name for m in options}:
                messagebox.showerror('선택 오류', '선택한 사람의 참석·자격을 확인하세요.', parent=dialog)
                return
            others = [self.session.assignments.get((event.day.isoformat(), r), '') for r in event.roles if r != role]
            reason = ''
            if name and name in others:
                reason = simpledialog.askstring('중복 담당 예외', '동일 미사 중복 담당을 허용하는 사유를 입력하세요. 취소하면 적용하지 않습니다.', parent=dialog)
                if not reason or not reason.strip():
                    return
                self.session.exceptions[event.day.isoformat()] = reason.strip()
            self.session.set_assignment(event.day.isoformat(), role, name, reason)
            self.refresh()
            dialog.destroy()
        ttk.Button(frame, text='초안에 적용', command=save).pack(pady=12)

    def refresh_attendance(self, events):
        self.attendance_rows = {}
        self.attendance_tree.delete(*self.attendance_tree.get_children())
        overrides = self.store.overrides()
        for event in events:
            for member in self.store.members():
                if not member.active:
                    continue
                original = self.session.snapshot.attendance.get((event.day, member.attendance_name), '')
                effective = overrides.get((event.day.isoformat(), member.id), original)
                iid = str(len(self.attendance_rows))
                self.attendance_rows[iid] = event.day, member
                self.attendance_tree.insert('', 'end', iid=iid, values=(event.day, member.name,
                    original or '미응답', (effective or '미응답') + (' (관리자)' if (event.day.isoformat(), member.id) in overrides else '')))

    def approve_duplicate(self):
        selection = self.assignment_tree.selection()
        if not selection:
            return
        event, role = self.assignment_rows[selection[0]]
        names = [self.session.assignments.get((event.day.isoformat(), r), '') for r in event.roles]
        if not any(count > 1 for name, count in Counter(names).items() if name):
            raise ValueError('선택한 미사에는 중복 담당이 없습니다.')
        reason = simpledialog.askstring('관리자 중복 예외 승인', f'{event.day} 중복 담당을 허용할 사유를 입력하세요.', parent=self)
        if reason and reason.strip():
            self.session.exceptions[event.day.isoformat()] = reason.strip()
            self.store.log('중복 담당 예외 승인', {'day': event.day.isoformat(), 'reason': reason.strip()})
            self.session.save()
            self.refresh()

    def edit_attendance(self):
        selection = self.attendance_tree.selection()
        if not selection:
            return
        day, member = self.attendance_rows[selection[0]]
        value = simpledialog.askstring('참석 대리 입력', f'{day} {member.name}\n참석 / 불참 / 해제 중 하나를 입력하세요.\n해제는 시트 응답으로 돌아갑니다.', parent=self)
        if value is None:
            return
        if value.strip() not in ('참석', '불참', '해제'):
            raise ValueError('참석, 불참, 해제 중 하나를 입력하세요.')
        self.store.set_override(day.isoformat(), member.id, '' if value.strip() == '해제' else value.strip())
        self.session.assignments = {}
        self.session.exceptions = {}
        self.refresh()
        self.status.set('대리 입력을 로컬에 기록했습니다. 배정 초안을 다시 계산하세요.')

    def event_dialog(self):
        if not self.session.snapshot:
            raise ValueError('먼저 자료를 가져오세요.')
        selection = self.event_tree.selection()
        initial = selection[0] if selection else f'{self.year.get():04}-{self.month.get():02}-01'
        value = simpledialog.askstring('미사 추가·설정', '날짜를 YYYY-MM-DD 형식으로 입력하세요.', initialvalue=initial, parent=self)
        if not value:
            return
        day = date.fromisoformat(value)
        title = simpledialog.askstring('미사 이름', '전례 또는 미사 이름 (기존 시트의 이름은 덮어쓰지 않습니다)', parent=self)
        if title is None:
            return
        count = simpledialog.askinteger('독서 인원', '필요한 독서 담당자 수 (0~9)', initialvalue=2, minvalue=0, maxvalue=9, parent=self)
        if count is None:
            return
        settings = self.store.setting('event_settings', {})
        settings[day.isoformat()] = {'title': title, 'readers': count}
        self.store.set_setting('event_settings', settings)
        self.store.log('미사 일정 설정', {'day': day.isoformat(), 'title': title, 'readers': count})
        self.session.assignments = {}
        self.refresh()

    def exclude_event(self):
        selection = self.event_tree.selection()
        if not selection:
            return
        if not messagebox.askyesno('배정 제외', '이 날짜를 로컬 배정 대상에서 제외할까요? 시트 행은 삭제하지 않습니다. 추가·설정에서 다시 포함할 수 있습니다.', parent=self):
            return
        settings = self.store.setting('event_settings', {})
        settings[selection[0]] = {'exclude': True}
        self.store.set_setting('event_settings', settings)
        self.store.log('미사 배정 제외', {'day': selection[0]})
        self.session.assignments = {}
        self.refresh()

    def add_sundays(self):
        import calendar
        year, month = self.target()
        settings = self.store.setting('event_settings', {})
        existing = {event.day for event in self.current_events()}
        for day in calendar.Calendar().itermonthdates(year, month):
            if day.month == month and day.weekday() == 6 and day not in existing:
                settings[day.isoformat()] = {'title': '주일 청년미사', 'readers': 2}
        self.store.set_setting('event_settings', settings)
        self.session.assignments = {}
        self.refresh()

    def apply_year(self):
        year = self.base_year.get()
        date(year, 1, 1)
        self.store.set_setting('base_year', year)
        if self.session.snapshot:
            source = self.session.source.copy()
            self.session.load(self.session.snapshot.tables, year, source)
            self.select_month()
        self.status.set('참석표의 기준 연도를 적용했습니다. 연말 이후 1월은 다음 연도로 해석합니다.')

    def install_credentials(self):
        path = filedialog.askopenfilename(parent=self, filetypes=[('Google OAuth JSON', '*.json')])
        if not path:
            return
        info = json.loads(Path(path).read_text(encoding='utf-8'))
        if not info.get('installed', {}).get('client_id'):
            raise ValueError('Google 데스크톱 앱 OAuth JSON이 아닙니다.')
        target = self.google.client_path
        if target.exists() and not messagebox.askyesno('설정 교체', '기존 Google 연결 설정을 교체할까요? 계정 연결을 다시 해야 합니다.', parent=self):
            return
        target.write_text(json.dumps(info), encoding='utf-8')
        self.google.token_path.unlink(missing_ok=True)
        self.status.set('OAuth 설정을 등록했습니다. Google 계정을 연결하세요.')

    def authorize(self):
        self.background('브라우저에서 Google 연결을 승인하세요. 최대 3분 대기합니다.', self.google.authorize,
                        lambda result: self.status.set('Google 계정을 연결했습니다. 시트 가져오기를 누르세요.'))

    def disconnect(self):
        if messagebox.askyesno('연결 해제', '이 기기에 저장된 Google 연결 토큰을 삭제할까요? Google 계정의 앱 접근 권한 철회는 Google 계정 설정에서 별도로 할 수 있습니다.', parent=self):
            self.google.token_path.unlink(missing_ok=True)
            self.status.set('이 기기의 Google 연결 토큰을 삭제했습니다.')

    def import_google(self):
        sheet_id = self.google.spreadsheet_id(self.sheet_url.get())
        year = self.base_year.get()
        self.store.set_setting('sheet_url', self.sheet_url.get())
        def done(tables):
            self.session.load(tables, year, {'kind': 'google', 'id': sheet_id})
            self.source_label.set('Google 시트에서 가져온 자료 · 실제 반영 전 변경 여부 재확인')
            self.select_month()
            self.refresh_members()
            self.status.set('Google 자료를 읽었습니다. 시트에는 아무것도 쓰지 않았습니다.')
        self.background('Google 시트를 읽는 중…', lambda: self.google.read(sheet_id), done)

    def confirm_updates(self):
        updates = self.session.updates(*self.target())
        if not updates:
            raise ValueError('기록할 변경 사항이 없습니다. 자격 설정과 배정 결과를 확인하세요.')
        empty = sum(not name for name in self.session.assignments.values())
        if not messagebox.askyesno('반영 내용 확인', f'{len(updates)}개 셀을 기록합니다.\n미배정 {empty}자리는 빈칸으로 유지하고 화면에서 미배정으로 표시합니다.\n기존 담당자·참석 응답·성가 정보는 덮어쓰지 않습니다.\n\n계속할까요?', parent=self):
            return None
        return updates

    def publish(self):
        if not self.session.source or self.session.source['kind'] != 'google':
            raise ValueError('먼저 Google 시트에서 자료를 가져오세요. Excel 자료를 Google에 직접 덮어쓰지 않습니다.')
        updates = self.confirm_updates()
        if updates is None:
            return
        sheet_id = self.session.source['id']
        expected = copy.deepcopy(self.session.snapshot.tables)
        backup = self.session.write_backup(ROOT / 'backups', updates)
        self.store.log('구글 반영 시도', {'backup': backup.name, 'updates': updates})
        def done(result):
            self.store.log('구글 반영 완료', {'cells': result.get('totalUpdatedCells', 0), 'backup': backup.name})
            self.session.assignments = {}
            self.source_label.set('Google 반영 완료 · 다시 가져와 최신 결과를 확인하세요.')
            self.status.set('시트에 반영했습니다. 다음 작업 전에 시트를 다시 가져오세요.')
            self.session.snapshot = None
            self.assignment_tree.delete(*self.assignment_tree.get_children())
            self.refresh_history()
        self.background('시트 변경 여부 확인 후 편성표에 반영 중… 실패하면 시트를 다시 가져와 결과를 확인하세요.',
                        lambda: self.google.publish(sheet_id, expected, updates), done)

    def export_excel(self):
        if not self.session.source or self.session.source['kind'] != 'excel':
            raise ValueError('Excel에서 가져온 자료만 Excel 복사본으로 저장할 수 있습니다.')
        updates = self.confirm_updates()
        if updates is None:
            return
        path = filedialog.asksaveasfilename(parent=self, initialdir=ROOT / 'backups',
                    initialfile=f'전례편성_{self.session.month}_{datetime.now(KST):%H%M%S}.xlsx',
                    defaultextension='.xlsx', filetypes=[('Excel', '*.xlsx')])
        if path:
            write_copy(self.session.source['path'], path, updates, self.session.source['hash'])
            self.store.log('Excel 복사본 저장', {'path': path, 'updates': updates})
            self.status.set(f'원본을 보존하고 복사본에 저장했습니다: {Path(path).name}')

    def refresh_history(self):
        if not hasattr(self, 'history_tree'):
            return
        self.history_tree.delete(*self.history_tree.get_children())
        for row in self.store.history():
            self.history_tree.insert('', 'end', values=(row['time'], row['action'], row['detail']))

    def backup(self):
        target = ROOT / 'backups' / f'liturgy_{datetime.now(KST):%Y%m%d_%H%M%S_%f}.sqlite3'
        self.session.save()
        self.store.backup(target)
        self.status.set(f'로컬 자격·이력·초안을 백업했습니다: {target.name}')

    def restore(self):
        import sqlite3
        path = filedialog.askopenfilename(parent=self, initialdir=ROOT / 'backups', filetypes=[('백업 DB', '*.sqlite3')])
        if not path:
            return
        if Path(path).resolve() == self.store.path.resolve():
            raise ValueError('현재 사용 중인 DB는 복원 대상으로 선택할 수 없습니다.')
        with sqlite3.connect(f'file:{Path(path).as_posix()}?mode=ro', uri=True) as test:
            if test.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('백업 DB 검증에 실패했습니다.')
            for table in ('members', 'settings', 'audit', 'drafts', 'overrides'):
                test.execute(f'SELECT * FROM {table} LIMIT 0')
        if not messagebox.askyesno('로컬 백업 복원', '현재 데이터를 먼저 백업한 뒤 선택한 백업으로 교체할까요? Google 시트에는 영향을 주지 않습니다.', parent=self):
            return
        self.backup()
        with sqlite3.connect(path) as source, self.store.connect() as destination:
            source.backup(destination)
        self.session = Session(self.store)
        self.store.log('로컬 백업 복원', {'file': Path(path).name})
        self.base_year.set(self.store.setting('base_year', datetime.now(KST).year))
        self.sheet_url.set(self.store.setting('sheet_url', DEFAULT_SHEET))
        self.refresh_members()
        self.initial_load()
        self.status.set('로컬 백업을 복원했습니다. 연결 설정과 기준 연도를 확인하고 최신 자료를 가져오세요.')

    def close(self):
        if self.busy:
            messagebox.showinfo('작업 진행 중', '진행 중인 Google 작업이 끝난 뒤 종료해 주세요.', parent=self)
            return
        try:
            self.session.save()
            self.store.backup(ROOT / 'backups' / '자동백업_최근.sqlite3')
        finally:
            self.destroy()


if __name__ == '__main__':
    App().mainloop()
