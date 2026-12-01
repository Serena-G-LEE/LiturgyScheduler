"""Sheet parsing and allocation domain. No networking or filesystem writes."""
from __future__ import annotations

import calendar
import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
ROSTER = '청년연합회 전체명단'
ATTENDANCE = '미사참석표'
SCHEDULE = '전례편성표'
SHEETS = (ROSTER, ATTENDANCE, SCHEDULE)
ROLES = ('해설', '제1독서', '제2독서')


def now():
    return datetime.now(KST).isoformat(timespec='seconds')


def text(value):
    return '' if value is None else str(value).strip()


def cell(grid, row, col):
    return grid[row][col] if row < len(grid) and col < len(grid[row]) else ''


def column(index):
    result = ''
    while index >= 0:
        index, remainder = divmod(index, 26)
        result = chr(65 + remainder) + result
        index -= 1
    return result


def fingerprint(tables):
    # Ignore trailing empty rows/cells, which Google omits but XLSX may retain.
    normalized = {}
    for name in SHEETS:
        rows = []
        for row in tables.get(name, []):
            values = [text(v) for v in row]
            while values and not values[-1]:
                values.pop()
            rows.append(values)
        while rows and not rows[-1]:
            rows.pop()
        normalized[name] = rows
    return hashlib.sha256(json.dumps(normalized, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def parse_date(value, year):
    if isinstance(value, (int, float)):
        return (date(1899, 12, 30) + timedelta(days=int(value)))
    value = text(value)
    if re.fullmatch(r'\d{5}(?:\.0+)?', value):
        return date(1899, 12, 30) + timedelta(days=int(float(value)))
    explicit = re.match(r'^(\d{4})[년./-]\s*(\d{1,2})[월./-]\s*(\d{1,2})', value)
    short = re.match(r'^(\d{1,2})[월./-]\s*(\d{1,2})(?:일|\s|$|\()', value)
    if explicit:
        return date(*map(int, explicit.groups()))
    if short:
        return date(year, *map(int, short.groups()))
    raise ValueError(f'날짜를 해석할 수 없습니다: {value!r}')


def response_window(year, month):
    sundays = [d for d in calendar.Calendar().itermonthdates(year, month)
               if d.month == month and d.weekday() == 6]
    return (datetime.combine(sundays[2], datetime.min.time(), KST),
            datetime.combine(sundays[3] + timedelta(days=1), datetime.min.time(), KST))


@dataclass
class Member:
    id: int
    name: str
    baptism: str = ''
    attendance_name: str = ''
    schedule_name: str = ''
    commentator: bool = False
    reader: bool = False
    active: bool = True

    def qualified(self, role):
        return self.active and (self.commentator if role == '해설' else self.reader)


@dataclass
class Event:
    day: date
    row: int | None
    title: str = ''
    fixed: dict[str, str] = field(default_factory=dict)
    roles: dict[str, int] = field(default_factory=dict)


@dataclass
class Snapshot:
    tables: dict
    base_year: int
    attendance: dict[tuple[date, str], str] = field(default_factory=dict)
    events: list[Event] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    attendance_rows: dict[str, int] = field(default_factory=dict)

    @property
    def digest(self):
        return fingerprint(self.tables)


def roster_records(tables):
    rows = tables.get(ROSTER, [])
    result = []
    for row in rows[1:]:
        value = text(cell([row], 0, 0))
        if value:
            result.append((value.split()[0], text(cell([row], 0, 1))))
    return result


def parse_snapshot(tables, base_year):
    for required in (ATTENDANCE, SCHEDULE):
        if required not in tables:
            raise ValueError(f'필수 시트가 없습니다: {required}')
    snap = Snapshot(tables, base_year)
    grid = tables[ATTENDANCE]
    headers = [i for i, row in enumerate(grid[:10]) if text(cell(grid, i, 0)) == '이름']
    if len(headers) != 1:
        raise ValueError('미사참석표의 A열에서 이름 머리글을 하나만 찾을 수 있어야 합니다.')
    header = headers[0]
    dates = {}
    previous = None
    current_year = base_year
    for col in range(1, len(grid[header])):
        value = cell(grid, header, col)
        if not text(value):
            continue
        day = parse_date(value, current_year)
        if previous and day.month < previous.month and not re.match(r'^\d{4}[년./-]', text(value)):
            current_year += 1
            day = parse_date(value, current_year)
        if day in dates.values():
            raise ValueError(f'참석표에 같은 날짜가 두 번 있습니다: {day}')
        if previous and day <= previous:
            raise ValueError('참석표 날짜는 왼쪽에서 오른쪽으로 시간순이어야 합니다. 기준 연도를 확인하세요.')
        dates[col] = day
        previous = day
        current_year = day.year
    names = set()
    for row in range(header + 1, len(grid)):
        name = text(cell(grid, row, 0))
        if not name:
            continue  # Notes beneath a member are never interpreted as responses.
        if name in names:
            raise ValueError(f'참석표 이름 중복: {name}. 구분 가능한 이름이 필요합니다.')
        names.add(name)
        snap.attendance_rows[name] = row + 1
        for col, day in dates.items():
            value = text(cell(grid, row, col))
            snap.attendance[day, name] = value
            if value not in ('', '참석', '불참'):
                snap.warnings.append(f'{day} {name}: 알 수 없는 응답은 미응답 처리 ({value})')
    grid = tables[SCHEDULE]
    if text(cell(grid, 0, 0)) != '날짜':
        raise ValueError('전례편성표 A1은 날짜여야 합니다.')
    role_cols = {}
    for col, value in enumerate(grid[0]):
        label = text(value)
        if label == '해설':
            role_cols['해설'] = col
        elif re.match(r'^(?:제\s*)?\d+\s*독서', label):
            number = re.search(r'\d+', label).group()
            role_cols[f'제{int(number)}독서'] = col
    if not all(role in role_cols for role in ROLES):
        raise ValueError('전례편성표에 해설, 1독서, 2독서 열이 필요합니다.')
    seen_dates = set()
    for row in range(1, len(grid)):
        value = cell(grid, row, 0)
        if not text(value):
            continue
        day = parse_date(value, base_year)
        if day in seen_dates:
            raise ValueError(f'전례편성표 날짜 중복: {day}. 같은 날 여러 미사는 현재 지원하지 않습니다.')
        seen_dates.add(day)
        snap.events.append(Event(day, row, text(cell(grid, row, 1)),
                                 {role: text(cell(grid, row, col)) for role, col in role_cols.items()},
                                 role_cols.copy()))
    return snap
