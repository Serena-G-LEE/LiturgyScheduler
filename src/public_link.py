"""Anonymous, read-only import of a user-supplied Google Sheets link."""
import hashlib
import io
import re
import zipfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from domain import SHEETS
from workbook import read_xlsx

MAX_BYTES = 16 * 1024 * 1024
MAX_EXPANDED_BYTES = 64 * 1024 * 1024


def normalize_public_url(value):
    parsed = urlparse(str(value).strip())
    if parsed.scheme != 'https' or parsed.hostname != 'docs.google.com' or parsed.username or parsed.password or parsed.port:
        raise ValueError('https://docs.google.com/spreadsheets/d/... 형식의 공유 링크를 붙여 넣어 주세요.')
    match = re.fullmatch(r'/spreadsheets/d/([A-Za-z0-9_-]{20,})(?:/[^?#]*)?', parsed.path)
    if not match:
        raise ValueError('Google 스프레드시트 공유 링크를 확인하세요.')
    identifier = match.group(1)
    # gid selects a browser tab; importing needs all three named sheets.
    return identifier, 'https://docs.google.com/spreadsheets/d/' + identifier + '/edit'


def fetch_public_sheet(value):
    identifier, url = normalize_public_url(value)
    endpoint = 'https://docs.google.com/spreadsheets/d/' + identifier + '/export?format=xlsx'
    try:
        request = Request(endpoint, headers={'User-Agent': 'LiturgyScheduler/1.0', 'Accept': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'})
        # No OAuth header, stored token, browser cookies, or API key is used.
        with urlopen(request, timeout=30) as response:
            if urlparse(response.geturl()).hostname == 'accounts.google.com':
                raise ValueError('로그인이 필요한 문서입니다. 공개 열람 권한을 확인하거나 Google 계정을 연결하세요.')
            content = response.read(MAX_BYTES + 1)
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise ValueError('공개 열람 또는 다운로드가 허용되지 않았습니다. 공유 권한을 확인하거나 Excel·Google 계정 연결을 이용하세요.') from None
        raise ValueError(f'시트를 읽지 못했습니다 (HTTP {exc.code}). 링크와 공유 설정을 확인하세요.') from None
    except (URLError, TimeoutError):
        raise ValueError('공개 시트에 연결하지 못했습니다. 인터넷 연결을 확인한 뒤 다시 시도하세요.') from None
    if len(content) > MAX_BYTES:
        raise ValueError('문서 크기가 너무 큽니다. 필요한 자료만 담은 문서를 사용하세요.')
    if not zipfile.is_zipfile(io.BytesIO(content)):
        raise ValueError('Excel 자료를 받지 못했습니다. 로그인 없는 열람과 다운로드가 허용되는지 확인하세요.')
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_EXPANDED_BYTES:
            raise ValueError('문서 내용이 너무 큽니다.')
    tables = read_xlsx(io.BytesIO(content))
    missing = [name for name in SHEETS if name not in tables]
    if missing:
        raise ValueError('필수 시트가 없습니다: ' + ', '.join(missing))
    return {'id': identifier, 'url': url, 'content': content, 'tables': tables,
            'hash': hashlib.sha256(content).hexdigest()}
