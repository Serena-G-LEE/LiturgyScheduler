"""Google desktop OAuth with PKCE, DPAPI token storage, and Sheets REST adapter."""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import secrets
import time
import webbrowser
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import Request, urlopen

from domain import SHEETS, column, fingerprint

SCOPE = 'https://www.googleapis.com/auth/spreadsheets'
API = 'https://sheets.googleapis.com/v4/spreadsheets/'


def request_json(url, data=None, token=None, form=False):
    headers = {}
    payload = None
    if data is not None:
        payload = (urlencode(data).encode() if form else json.dumps(data).encode())
        headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = Request(url, payload, headers)
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        # Never propagate token-bearing bodies or request headers to UI/logs.
        try:
            error = json.loads(exc.read().decode()).get('error', {})
            detail = error.get('message', '') if isinstance(error, dict) else error
        except Exception:
            detail = ''
        raise RuntimeError(f'Google 요청 실패 (HTTP {exc.code}): {detail}') from None
    except URLError:
        raise RuntimeError('Google에 연결하지 못했습니다. 인터넷 연결을 확인하세요.') from None


class Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_byte))]


def protect(data, decrypt=False):
    buffer = ctypes.create_string_buffer(data)
    incoming = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    outgoing = Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    if not function(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(outgoing.data, outgoing.size)
    finally:
        ctypes.windll.kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        ctypes.windll.kernel32.LocalFree(outgoing.data)


class GoogleClient:
    def __init__(self, credential_dir):
        self.directory = Path(credential_dir)
        self.client_path = self.directory / 'client_secret.json'
        self.token_path = self.directory / 'token.dpapi'

    def client(self):
        if not self.client_path.exists():
            raise ValueError('Google 데스크톱 OAuth JSON을 먼저 등록하세요. docs/GOOGLE_SETUP.md를 확인하세요.')
        info = json.loads(self.client_path.read_text(encoding='utf-8'))
        if 'installed' not in info:
            raise ValueError('OAuth 클라이언트 유형은 데스크톱 앱이어야 합니다.')
        return info['installed']

    def save_token(self, value):
        try:
            encrypted = protect(json.dumps(value).encode())
        except OSError:
            raise ValueError('Windows 사용자 암호화 저장소에 접근하지 못했습니다. 일반 Windows 사용자 세션에서 프로그램을 실행하고 다시 연결하세요. 토큰을 평문으로 저장하지 않았습니다.') from None
        temporary = self.token_path.with_suffix('.tmp')
        temporary.write_bytes(encrypted)
        temporary.replace(self.token_path)

    def authorize(self):
        client = self.client()
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        result = {}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                if parsed.path != '/' or query.get('state', [''])[0] != state:
                    self.send_error(400)
                    return
                result.update({key: values[0] for key, values in query.items()})
                body = '인증 응답을 받았습니다. 프로그램 창으로 돌아가세요.'.encode()
                self.send_response(200)
                self.send_header('Content-Type', 'text/plain; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with HTTPServer(('127.0.0.1', 0), Handler) as server:
            server.timeout = 1
            redirect = f'http://127.0.0.1:{server.server_port}/'
            query = urlencode({'client_id': client['client_id'], 'redirect_uri': redirect,
                               'response_type': 'code', 'scope': SCOPE, 'state': state,
                               'code_challenge': challenge, 'code_challenge_method': 'S256',
                               'access_type': 'offline', 'prompt': 'consent'})
            webbrowser.open('https://accounts.google.com/o/oauth2/v2/auth?' + query)
            deadline = time.monotonic() + 180
            while not result and time.monotonic() < deadline:
                server.handle_request()
        if 'code' not in result:
            raise ValueError('Google 연결이 취소되었거나 3분이 지났습니다.')
        token = request_json('https://oauth2.googleapis.com/token', {
            'client_id': client['client_id'], 'client_secret': client.get('client_secret', ''),
            'code': result['code'], 'code_verifier': verifier, 'redirect_uri': redirect,
            'grant_type': 'authorization_code'}, form=True)
        token['expires_at'] = time.time() + token.get('expires_in', 3600) - 60
        self.save_token(token)
        return True

    def access_token(self):
        if not self.token_path.exists():
            raise ValueError('먼저 Google 계정을 연결하세요.')
        token = json.loads(protect(self.token_path.read_bytes(), decrypt=True))
        if time.time() >= token.get('expires_at', 0):
            client = self.client()
            if not token.get('refresh_token'):
                raise ValueError('Google 계정 연결을 다시 진행하세요.')
            updated = request_json('https://oauth2.googleapis.com/token', {
                'client_id': client['client_id'], 'client_secret': client.get('client_secret', ''),
                'refresh_token': token['refresh_token'], 'grant_type': 'refresh_token'}, form=True)
            token.update(updated)
            token['expires_at'] = time.time() + updated.get('expires_in', 3600) - 60
            self.save_token(token)
        return token['access_token']

    @staticmethod
    def spreadsheet_id(value):
        match = __import__('re').search(r'/spreadsheets/d/([A-Za-z0-9_-]+)', value)
        result = match.group(1) if match else value.strip()
        if not __import__('re').fullmatch(r'[A-Za-z0-9_-]{20,}', result):
            raise ValueError('구글 시트 주소 또는 ID를 확인하세요.')
        return result

    def read(self, spreadsheet_id):
        # FORMULA keeps formula cells distinguishable from writable blanks.
        query = urlencode([('ranges', "'" + name.replace("'", "''") + "'") for name in SHEETS] +
                          [('valueRenderOption', 'FORMULA'), ('dateTimeRenderOption', 'SERIAL_NUMBER')])
        result = request_json(API + spreadsheet_id + '/values:batchGet?' + query, token=self.access_token())
        return {name: item.get('values', []) for name, item in zip(SHEETS, result['valueRanges'])}

    def publish(self, spreadsheet_id, expected_tables, updates):
        current = self.read(spreadsheet_id)
        if fingerprint(current) != fingerprint(expected_tables):
            raise ValueError('참석표·명단·편성표가 변경되었습니다. 다시 가져와 배정하세요.')
        if not updates:
            return {'totalUpdatedCells': 0}
        payload = {'valueInputOption': 'RAW', 'data': [
            {'range': "'" + name.replace("'", "''") + f"'!{column(col)}{row + 1}",
             'values': [[value]]} for name, row, col, value in updates]}
        # Do not retry writes automatically: a lost response can hide a successful write.
        return request_json(API + spreadsheet_id + '/values:batchUpdate', payload, self.access_token())
