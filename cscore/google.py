"""진짜 구글 API 클라이언트 — 표준 라이브러리만. 시험에서는 쓰지 않는다(시험은 fakes.FakeSheets / FakeDrive).

범위 한계: 수집기 토큰 범위는 drive.file · spreadsheets · forms 라 이 앱이 만들지 않은 폴더 · 파일에는 닿지 않는다(design 8장 「드라이브 범위」).
주의(M1 시점): 이 파일은 진짜 구글에 대해 아직 한 번도 돌려 보지 않았다. 예제 폴더 첫 실행(승인 뒤)에서 확인한다.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

SHEETS = 'https://sheets.googleapis.com/v4/spreadsheets'
DRIVE = 'https://www.googleapis.com/drive/v3'
# 토큰: 공장 수집기와 같은 구글 OAuth 클라이언트 · 같은 로그인(PO 결정 A-1220-30). 별도 토큰 경로를 만들지 않는다.
# ~/.config/change-board/token.json 을 읽기만 하고(갱신한 액세스 토큰은 이 프로세스 메모리에만 둔다 — 수집기와 파일을 다투지 않음),
# 클라이언트 값이 비면 같은 폴더의 client_secret.json 을 본다. 값은 출력 · 로그 · 커밋하지 않는다.
CONFIG_DIR = os.environ.get('CS_CONFIG_DIR') or os.path.expanduser('~/.config/change-board')
TOKEN = os.environ.get('CS_TOKEN') or os.path.join(CONFIG_DIR, 'token.json')
_CACHE = {}


class GoogleError(Exception):
    def __init__(self, msg, code=0):
        super().__init__(msg)
        self.code = code


def _client(t):
    cid, secret = t.get('client_id'), t.get('client_secret')
    uri = 'https://oauth2.googleapis.com/token'
    cs = os.path.join(os.path.dirname(TOKEN), 'client_secret.json')
    if (not cid or not secret) and os.path.exists(cs):
        c = json.load(open(cs))
        c = c.get('installed') or c.get('web') or {}
        cid, secret, uri = cid or c.get('client_id'), secret or c.get('client_secret'), c.get('token_uri') or uri
    return cid, secret, uri


def _access_token(opener=urllib.request.urlopen):
    if _CACHE.get('exp', 0) > time.time() + 120:
        return _CACHE['tok']
    if not os.path.exists(TOKEN):
        raise GoogleError(f'토큰이 없습니다: {TOKEN}')
    t = json.load(open(TOKEN))
    if t.get('access_token') and float(t.get('expires_at') or 0) > time.time() + 120:
        return t['access_token']
    cid, secret, uri = _client(t)
    body = urllib.parse.urlencode({'client_id': cid, 'client_secret': secret,
                                   'refresh_token': t['refresh_token'], 'grant_type': 'refresh_token'}).encode()
    with opener(uri, body, timeout=30) as r:
        n = json.load(r)
    _CACHE['tok'], _CACHE['exp'] = n['access_token'], time.time() + int(n.get('expires_in', 3600))
    return _CACHE['tok']


RETRY_WAITS = (2, 4, 8, 16, 30, 30)        # 429(읽기 · 쓰기 한도) — 약 1분 반까지 기다렸다 다시(요청이 처리되지 않은 것이라 다시 보내도 안전)


def call(method, url, params=None, body=None, raw=False, sleep=time.sleep, tries=None):
    """429 는 기다렸다 다시 보낸다. 5xx 는 GET 만 다시(쓰기는 두 번 들어갈 수 있어 다시 보내지 않음). 그 밖의 오류는 GoogleError(code 포함)."""
    raw_mode = raw
    if params:
        url += '?' + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    waits = RETRY_WAITS if tries is None else RETRY_WAITS[:max(0, tries - 1)]
    for i in range(len(waits) + 1):
        req = urllib.request.Request(url, data=data, method=method, headers={
            'Authorization': 'Bearer ' + _access_token(), 'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                data_bytes = r.read()
            break
        except urllib.error.HTTPError as e:
            again = e.code == 429 or (e.code >= 500 and method == 'GET')
            if again and i < len(waits):
                sleep(RETRY_WAITS[i])
                continue
            raise GoogleError(f'{method} {url} → {e.code}: {e.read()[:300]!r}', e.code)
    if raw_mode:
        return data_bytes.decode('utf-8')
    return json.loads(data_bytes) if data_bytes else {}


def _q(tab, rng=''):
    return urllib.parse.quote(f"'{tab}'" + (f'!{rng}' if rng else ''), safe='')


class GoogleSheets:
    """FakeSheets 와 같은 메서드(시트 도구가 부르는 것)."""

    def create_spreadsheet(self, title, parent_id=None):
        r = call('POST', SHEETS, body={'properties': {'title': title}})
        sid = r['spreadsheetId']
        if parent_id:
            call('PATCH', f'{DRIVE}/files/{sid}', params={'addParents': parent_id, 'supportsAllDrives': 'true'}, body={})
        return sid

    def get_meta(self, sid):
        r = call('GET', f'{SHEETS}/{sid}', params={'fields': 'properties.title,sheets(properties(title,sheetId,gridProperties),'
                                                      'protectedRanges(protectedRangeId,range,description,editors,warningOnly),conditionalFormats)'})
        # 데이터 검증은 셀 단위라 시트 메타에 없다 — migrate 는 드롭다운을 항상 다시 건다(멱등: 같은 규칙을 덮어씀)
        return {'title': r['properties']['title'], 'sheets': [
            {'title': s['properties']['title'], 'sheetId': s['properties']['sheetId'],
             'rowCount': s['properties'].get('gridProperties', {}).get('rowCount', 0),
             'frozen': s['properties'].get('gridProperties', {}).get('frozenRowCount', 0),
             'protectedRanges': s.get('protectedRanges', []), 'validations': []} for s in r['sheets']]}

    def values_get(self, sid, tab):
        """없는 탭은 빈 목록(FakeSheets 와 같게) — 400 이면 시트 메타로 탭이 정말 없는지 확인한다. 한도 초과(429) 등은 오류로 올린다
        (빈 탭으로 삼키면 migrate · 범위 대조가 조용히 틀린다)."""
        try:
            r = call('GET', f'{SHEETS}/{sid}/values/{_q(tab, "A1:Z")}', params={'valueRenderOption': 'UNFORMATTED_VALUE'})
        except GoogleError as e:
            if e.code == 400 and tab not in {x['title'] for x in self.get_meta(sid)['sheets']}:
                return []
            raise
        return r.get('values', [])

    def values_append(self, sid, tab, rows):
        r = call('POST', f'{SHEETS}/{sid}/values/{_q(tab, "A1")}:append',
                 params={'valueInputOption': 'RAW', 'insertDataOption': 'INSERT_ROWS'}, body={'values': rows})
        rng = r['updates']['updatedRange']
        digits = ''.join(c for c in rng.split('!')[-1].split(':')[0] if c.isdigit())
        return int(digits)

    def values_set(self, sid, tab, row, values):
        call('PUT', f'{SHEETS}/{sid}/values/{_q(tab, f"A{row}")}', params={'valueInputOption': 'RAW'}, body={'values': [values]})

    def maintenance_status(self, sid, row, state, memo):
        # Write only the protected response columns, never the request body.
        column = _q('접수함', f'L{row}:M{row}')
        call('PUT', f'{SHEETS}/{sid}/values/{column}', params={'valueInputOption':'RAW'},
             body={'values':[[state,memo]]})

    def values_clear(self, sid, tab):
        call('POST', f'{SHEETS}/{sid}/values/{_q(tab)}:clear', body={})

    def batch_update(self, sid, requests):
        call('POST', f'{SHEETS}/{sid}:batchUpdate', body={'requests': requests})

    def permissions_list(self, file_id):
        r = call('GET', f'{DRIVE}/files/{file_id}/permissions',
                 params={'fields': 'permissions(emailAddress,role,type,domain)', 'supportsAllDrives': 'true'})
        return r.get('permissions', [])

    def drive_restrictions(self, file_id):
        r = call('GET', f'{DRIVE}/files/{file_id}', params={'fields': 'driveId', 'supportsAllDrives': 'true'})
        if not r.get('driveId'):
            return None
        d = call('GET', f'{DRIVE}/drives/{r["driveId"]}', params={'fields': 'restrictions'})
        return d.get('restrictions', {})


def upload_media(method, file_id, metadata, text):
    """멀티파트 업로드(`.md` 글). 파일 ID 가 있으면 내용만 바꾼다."""
    boundary = 'cs' + str(int(time.time() * 1000))
    body = (f'--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(metadata)}\r\n'
            f'--{boundary}\r\nContent-Type: text/markdown; charset=UTF-8\r\n\r\n{text}\r\n--{boundary}--').encode('utf-8')
    url = 'https://www.googleapis.com/upload/drive/v3/files' + (f'/{file_id}' if file_id else '')
    url += '?uploadType=multipart&supportsAllDrives=true&fields=id,headRevisionId'
    req = urllib.request.Request(url, data=body, method=method, headers={
        'Authorization': 'Bearer ' + _access_token(), 'Content-Type': f'multipart/related; boundary={boundary}'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise GoogleError(f'{method} upload → {e.code}: {e.read()[:300]!r}')


def account_email(acc):
    """토큰 파일의 account 값(메일 글이거나 {'email': …} 꼴)에서 메일 문자열만 뽑는다. 못 뽑으면 빈 글."""
    if isinstance(acc, dict):
        acc = acc.get('email') or acc.get('emailAddress') or ''
    return acc.strip().lower() if isinstance(acc, str) else ''


def token_account():
    """수집기 토큰이 어느 계정인지(메일 문자열만 — 소유자 비교 · 공장 시트 「누가」 칸용, 출력 · 로그에 쓰지 않는다). 없으면 빈 글."""
    try:
        return account_email(json.load(open(TOKEN)).get('account'))
    except Exception:
        return ''
