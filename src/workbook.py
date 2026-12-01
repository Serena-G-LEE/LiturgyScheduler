"""Small OOXML adapter. Preserve all original ZIP parts except edited worksheet XML."""
from __future__ import annotations

import copy
import hashlib
import posixpath
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from domain import SHEETS, column

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
ET.register_namespace('', NS)
ET.register_namespace('r', REL)


def tag(name):
    return f'{{{NS}}}{name}'


def sheet_paths(archive):
    book = ET.fromstring(archive.read('xl/workbook.xml'))
    relations = ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
    targets = {rel.get('Id'): rel.get('Target') for rel in relations}
    return {sheet.get('name'): posixpath.normpath(
                targets[sheet.get(f'{{{REL}}}id')].lstrip('/') if
                targets[sheet.get(f'{{{REL}}}id')].startswith('/') else
                'xl/' + targets[sheet.get(f'{{{REL}}}id')])
            for sheet in book.find(tag('sheets'))}


def read_xlsx(path):
    with zipfile.ZipFile(path) as archive:
        book = ET.fromstring(archive.read('xl/workbook.xml'))
        props = book.find(tag('workbookPr'))
        if props is not None and props.get('date1904') in ('1', 'true'):
            raise ValueError('1904 날짜 체계 파일은 지원하지 않습니다. 1900 날짜 체계로 저장해 주세요.')
        shared = []
        if 'xl/sharedStrings.xml' in archive.namelist():
            shared = [''.join(node.itertext()) for node in
                      ET.fromstring(archive.read('xl/sharedStrings.xml'))]
        tables = {}
        for name, sheet_path in sheet_paths(archive).items():
            if name not in SHEETS:
                continue
            root = ET.fromstring(archive.read(sheet_path))
            grid = []
            for row in root.findall(f'{tag("sheetData")}/{tag("row")}'):
                row_index = int(row.get('r')) - 1
                while len(grid) <= row_index:
                    grid.append([])
                for node in row.findall(tag('c')):
                    index = 0
                    for letter in re.match(r'[A-Z]+', node.get('r')).group():
                        index = index * 26 + ord(letter) - 64
                    col_index = index - 1
                    while len(grid[row_index]) <= col_index:
                        grid[row_index].append('')
                    value = node.findtext(tag('v'), '')
                    kind = node.get('t')
                    if kind == 's':
                        value = shared[int(value)]
                    elif kind == 'inlineStr':
                        value = ''.join(node.find(tag('is')).itertext())
                    elif kind not in ('str', 'e', 'b') and value:
                        try:
                            value = float(value)
                            if value.is_integer():
                                value = int(value)
                        except ValueError:
                            pass
                    # Never treat formulas as blank writable cells, even without a cache.
                    if node.find(tag('f')) is not None:
                        value = '=' + node.findtext(tag('f'), '')
                    grid[row_index][col_index] = value
            tables[name] = grid
        return tables


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_copy(source, destination, updates, expected_hash=None):
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError('원본에는 저장할 수 없습니다. 다른 파일 이름을 선택하세요.')
    if destination.exists():
        raise ValueError('이미 존재하는 파일에는 저장하지 않습니다. 새 파일 이름을 선택하세요.')
    if expected_hash and file_hash(source) != expected_hash:
        raise ValueError('원본 파일이 변경되었습니다. 다시 가져온 뒤 배정하세요.')
    with zipfile.ZipFile(source) as archive:
        paths = sheet_paths(archive)
        altered = {}
        for name, row_index, col_index, value in updates:
            path = paths[name]
            if path not in altered:
                altered[path] = ET.fromstring(archive.read(path))
            root = altered[path]
            data = root.find(tag('sheetData'))
            number = row_index + 1
            row = next((r for r in data if int(r.get('r')) == number), None)
            if row is None:
                row = ET.Element(tag('row'), {'r': str(number)})
                data.append(row)
                data[:] = sorted(data, key=lambda r: int(r.get('r')))
            address = f'{column(col_index)}{number}'
            node = next((c for c in row if c.get('r') == address), None)
            if node is None:
                node = ET.SubElement(row, tag('c'), {'r': address})
            elif node.find(tag('f')) is not None:
                raise ValueError(f'수식 셀은 수정하지 않습니다: {name}!{address}')
            style = node.get('s')
            node.clear()
            node.attrib.update({'r': address, 't': 'inlineStr'})
            if style:
                node.set('s', style)
            ET.SubElement(ET.SubElement(node, tag('is')), tag('t')).text = str(value)
            def col_number(c):
                result = 0
                for char in re.match(r'[A-Z]+', c.get('r')).group():
                    result = result * 26 + ord(char) - 64
                return result
            row[:] = sorted(row, key=col_number)
            dimension = root.find(tag('dimension'))
            if dimension is not None:
                root.remove(dimension)  # Optional; avoid a stale range after appending rows.
        # Exclusive creation prevents accidentally overwriting another file.
        with destination.open('xb') as output:
            with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as target:
                for info in archive.infolist():
                    content = (ET.tostring(altered[info.filename], encoding='utf-8', xml_declaration=True)
                               if info.filename in altered else archive.read(info.filename))
                    target.writestr(copy.copy(info), content)
