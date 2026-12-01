"""Exact minimum-cost flow: commentator coverage, reader coverage, monthly fairness."""
from collections import Counter, defaultdict, deque


def allocate(events, members, attendance, overrides=None):
    overrides = overrides or {}
    members = sorted(members, key=lambda m: m.id)
    by_name = {m.schedule_name: m for m in members}
    counts = Counter()
    occupied = defaultdict(set)
    assignments = {}
    warnings = []
    slots = []
    for event in events:
        for role in event.roles:
            key = (event.day.isoformat(), role)
            name = event.fixed.get(role, '')
            if name:
                assignments[key] = name
                member = by_name.get(name)
                if member:
                    counts[member.id] += 1
                    occupied[event.day].add(member.id)
                else:
                    warnings.append(f'{event.day} {role}: 기존 담당자 {name}의 명단 연결을 확인하세요.')
            else:
                assignments[key] = ''
                slots.append((event, role))
    graph = defaultdict(list)

    def edge(start, end, capacity, cost):
        forward = [end, capacity, cost, None]
        reverse = [start, 0, -cost, forward]
        forward[3] = reverse
        graph[start].append(forward)
        graph[end].append(reverse)
        return forward

    n = len(slots)
    # Bounds exceed the total possible fairness cost, including pre-filled roles.
    total = len(assignments) + n + 1
    reward = (total + 1) ** 3
    refs = []
    for member in members:
        if not member.active:
            continue
        for index in range(n):
            edge('source', ('member', member.id), 1, 2 * (counts[member.id] + index) + 1)
        for event in events:
            status = overrides.get((event.day.isoformat(), member.id),
                                   attendance.get((event.day, member.attendance_name), ''))
            if status == '참석' and member.id not in occupied[event.day]:
                edge(('member', member.id), ('day', member.id, event.day), 1, 0)
    for index, (event, role) in enumerate(slots):
        slot = ('slot', index)
        edge(slot, 'sink', 1, -reward * (n + 1 if role == '해설' else 1))
        for member in members:
            node = ('day', member.id, event.day)
            if node in graph and member.qualified(role):
                ref = edge(node, slot, 1, 0)
                refs.append((ref, event.day.isoformat(), role, member.schedule_name))
    # Successive shortest augmenting paths with reverse edges allow reallocating
    # earlier choices; unlike greedy selection this considers the whole month.
    while True:
        distances = {'source': 0}
        parents = {}
        queue = deque(['source'])
        in_queue = {'source'}
        while queue:
            start = queue.popleft()
            in_queue.remove(start)
            for ref in graph[start]:
                end, capacity, cost, _ = ref
                if capacity and distances.get(end, float('inf')) > distances[start] + cost:
                    distances[end] = distances[start] + cost
                    parents[end] = (start, ref)
                    if end not in in_queue:
                        queue.append(end)
                        in_queue.add(end)
        if distances.get('sink', 0) >= 0:
            break
        node = 'sink'
        while node != 'source':
            start, ref = parents[node]
            ref[1] -= 1
            ref[3][1] += 1
            node = start
    for ref, day, role, name in refs:
        if ref[1] == 0:
            assignments[day, role] = name
    for event, role in slots:
        if not assignments[event.day.isoformat(), role]:
            candidates = [m for m in members if m.qualified(role) and
                          overrides.get((event.day.isoformat(), m.id),
                                        attendance.get((event.day, m.attendance_name), '')) == '참석']
            reason = '참석·자격 조건을 충족하는 인원 없음' if not candidates else '동일 미사 중복 금지로 가용 인원 부족'
            warnings.append(f'{event.day} {role}: 미배정 — {reason}')
    return assignments, warnings


def validate(events, members, attendance, assignments, overrides=None, duplicate_exceptions=None):
    overrides = overrides or {}
    duplicate_exceptions = duplicate_exceptions or set()
    by_name = {m.schedule_name: m for m in members}
    errors = []
    for event in events:
        names = Counter()
        for role in event.roles:
            name = assignments.get((event.day.isoformat(), role), '')
            if not name:
                continue
            names[name] += 1
            member = by_name.get(name)
            if not member or not member.qualified(role):
                errors.append(f'{event.day} {role}: {name}의 자격·활성 상태를 확인하세요.')
            elif overrides.get((event.day.isoformat(), member.id),
                               attendance.get((event.day, member.attendance_name), '')) != '참석':
                errors.append(f'{event.day} {role}: {name}의 참석 응답을 확인하세요.')
        if any(count > 1 for count in names.values()) and event.day.isoformat() not in duplicate_exceptions:
            errors.append(f'{event.day}: 중복 담당 예외 확인이 필요합니다.')
    return errors
