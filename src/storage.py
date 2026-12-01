"""Single-device SQLite persistence and auditable updates."""
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from domain import Member, now


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS members (
                    id INTEGER PRIMARY KEY, name TEXT NOT NULL, baptism TEXT NOT NULL DEFAULT '',
                    attendance_name TEXT NOT NULL UNIQUE, schedule_name TEXT NOT NULL UNIQUE,
                    commentator INTEGER NOT NULL DEFAULT 0, reader INTEGER NOT NULL DEFAULT 0,
                    active INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY, time TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS drafts (
                    month TEXT PRIMARY KEY, value TEXT NOT NULL, time TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS overrides (
                    day TEXT NOT NULL, member_id INTEGER NOT NULL, value TEXT NOT NULL,
                    PRIMARY KEY(day, member_id));
                CREATE TABLE IF NOT EXISTS recent_snapshot (
                    id INTEGER PRIMARY KEY CHECK(id=1), value TEXT NOT NULL);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def log_in(db, action, detail):
        db.execute('INSERT INTO audit(time,action,detail) VALUES (?,?,?)',
                   (now(), action, json.dumps(detail, ensure_ascii=False)))

    def log(self, action, detail):
        with self.connect() as db:
            self.log_in(db, action, detail)

    def members(self):
        with self.connect() as db:
            return [Member(**dict(row)) for row in db.execute('SELECT * FROM members ORDER BY id')]

    def save_member(self, member):
        member.name = member.name.strip()
        member.attendance_name = member.attendance_name.strip()
        member.schedule_name = member.schedule_name.strip()
        if not all((member.name, member.attendance_name, member.schedule_name)):
            raise ValueError('이름, 참석표 이름, 편성표 이름은 비워둘 수 없습니다.')
        with self.connect() as db:
            old = db.execute('SELECT * FROM members WHERE id=?', (member.id,)).fetchone()
            values = asdict(member)
            if member.id:
                db.execute('''UPDATE members SET name=:name,baptism=:baptism,
                    attendance_name=:attendance_name,schedule_name=:schedule_name,
                    commentator=:commentator,reader=:reader,active=:active WHERE id=:id''', values)
            else:
                db.execute('''INSERT INTO members(name,baptism,attendance_name,schedule_name,
                    commentator,reader,active) VALUES (:name,:baptism,:attendance_name,
                    :schedule_name,:commentator,:reader,:active)''', values)
            self.log_in(db, '구성원 변경', {'before': dict(old) if old else None, 'after': values})

    def import_members(self, records):
        existing = {m.attendance_name for m in self.members()}
        counts = {}
        for name, baptism in records:
            counts[name] = counts.get(name, 0) + 1
        for name, baptism in records:
            if counts[name] != 1:
                continue  # Never silently map two people with the same name.
            if name not in existing:
                self.save_member(Member(0, name, baptism, name, name))
                existing.add(name)

    def setting(self, key, default=None):
        with self.connect() as db:
            row = db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def set_setting(self, key, value):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',
                       (key, json.dumps(value, ensure_ascii=False)))

    def save_draft(self, month, value):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO drafts VALUES (?,?,?)',
                       (month, json.dumps(value, ensure_ascii=False), now()))

    def draft(self, month):
        with self.connect() as db:
            row = db.execute('SELECT value FROM drafts WHERE month=?', (month,)).fetchone()
            return json.loads(row[0]) if row else None

    def overrides(self):
        with self.connect() as db:
            return {(row['day'], row['member_id']): row['value'] for row in db.execute('SELECT * FROM overrides')}

    def set_override(self, day, member_id, value):
        if value not in ('참석', '불참', ''):
            raise ValueError('응답 값이 올바르지 않습니다.')
        with self.connect() as db:
            if value:
                db.execute('INSERT OR REPLACE INTO overrides VALUES (?,?,?)', (day, member_id, value))
            else:
                db.execute('DELETE FROM overrides WHERE day=? AND member_id=?', (day, member_id))
            self.log_in(db, '참석 대리 입력', {'day': day, 'member': member_id, 'value': value})

    def history(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 300')]

    def backup(self, destination):
        with self.connect() as source:
            target = sqlite3.connect(destination)
            try:
                source.backup(target)
            finally:
                target.close()

    def save_snapshot(self, value):
        with self.connect() as db:
            db.execute('INSERT OR REPLACE INTO recent_snapshot VALUES (1,?)',
                       (json.dumps(value, ensure_ascii=False),))

    def recent_snapshot(self):
        with self.connect() as db:
            row = db.execute('SELECT value FROM recent_snapshot WHERE id=1').fetchone()
            return json.loads(row[0]) if row else None

    def archive_draft(self, month):
        value = self.draft(month)
        if value:
            self.log('이전 초안 보관', {'month': month, 'draft': value})
