import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))
from domain import ATTENDANCE, ROSTER, SCHEDULE
from public_link import fetch_public_sheet, normalize_public_url
from workflow import Workflow
from workbook import read_xlsx
from test_core import fixture

FAKE_ID = 'a' * 32
FAKE_URL = 'https://docs.google.com/spreadsheets/d/' + FAKE_ID + '/edit?gid=0#gid=0'


def fake_workbook():
    tables = fixture()
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    book = ET.Element('{' + ns + '}workbook')
    sheets = ET.SubElement(book, '{' + ns + '}sheets')
    relationships = ET.Element('Relationships', xmlns='http://schemas.openxmlformats.org/package/2006/relationships')
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as archive:
        for index, (name, rows) in enumerate(tables.items(), 1):
            ET.SubElement(sheets, '{' + ns + '}sheet', name=name, sheetId=str(index), attrib={'{' + rel + '}id': 'rId' + str(index)})
            ET.SubElement(relationships, 'Relationship', Id='rId' + str(index), Target='worksheets/sheet' + str(index) + '.xml', Type=rel + '/worksheet')
            worksheet = ET.Element('{' + ns + '}worksheet')
            data = ET.SubElement(worksheet, '{' + ns + '}sheetData')
            for row_index, values in enumerate(rows, 1):
                row = ET.SubElement(data, '{' + ns + '}row', r=str(row_index))
                for col, value in enumerate(values):
                    if value == '':
                        continue
                    node = ET.SubElement(row, '{' + ns + '}c', r=chr(65 + col) + str(row_index), t='inlineStr')
                    ET.SubElement(ET.SubElement(node, '{' + ns + '}is'), '{' + ns + '}t').text = str(value)
            archive.writestr('xl/worksheets/sheet' + str(index) + '.xml', ET.tostring(worksheet))
        archive.writestr('xl/workbook.xml', ET.tostring(book))
        archive.writestr('xl/_rels/workbook.xml.rels', ET.tostring(relationships))
    return output.getvalue()


class PublicLinkTests(unittest.TestCase):
    def test_normalizes_browser_tab_parameters(self):
        identifier, normalized = normalize_public_url(FAKE_URL)
        self.assertEqual(identifier, FAKE_ID)
        self.assertTrue(normalized.endswith('/edit'))
        self.assertNotIn('gid', normalized)

    def test_rejects_untrusted_hosts_and_non_https(self):
        for url in ('http://docs.google.com/spreadsheets/d/' + FAKE_ID,
                    'https://docs.google.com.evil.invalid/spreadsheets/d/' + FAKE_ID,
                    'https://user:pass@docs.google.com/spreadsheets/d/' + FAKE_ID):
            with self.assertRaises(ValueError):
                normalize_public_url(url)

    def test_anonymous_read_and_excel_result_export(self):
        content = fake_workbook()
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.geturl.return_value = FAKE_URL
        response.read.return_value = content
        with patch('public_link.urlopen', return_value=response) as request:
            downloaded = fetch_public_sheet(FAKE_URL)
            headers = dict(request.call_args.args[0].header_items())
            self.assertNotIn('Authorization', headers)
            self.assertNotIn('Cookie', headers)
        with tempfile.TemporaryDirectory(dir=ROOT / 'data') as tmp:
            flow = Workflow(Path(tmp))
            flow.select_month(2026, 12)
            flow.load_public(downloaded)
            self.assertEqual(flow.view()['source'], 'public')
            for member in flow.store.members():
                flow.save_member({'id': member.id, 'commentator': True, 'reader': True})
            flow.generate()
            with self.assertRaises(ValueError):
                flow.build_preview('google')
            flow.build_preview('excel')
            destination = Path(tmp) / 'result.xlsx'
            flow.export(destination)
            result = read_xlsx(destination)
            self.assertTrue(result[SCHEDULE][1][2])
            self.assertEqual(result[ATTENDANCE], fixture()[ATTENDANCE])
            self.assertEqual(flow.store.setting('public_url'), downloaded['url'])

    def test_html_login_page_is_not_imported_as_data(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.geturl.return_value = FAKE_URL
        response.read.return_value = b'<html>Sign in</html>'
        with patch('public_link.urlopen', return_value=response):
            with self.assertRaises(ValueError):
                fetch_public_sheet(FAKE_URL)


if __name__ == '__main__':
    unittest.main()
