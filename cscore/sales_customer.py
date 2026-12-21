"""Narrow company sales-agent bridge. The caller holds the registration lock."""
from datetime import datetime, timedelta, timezone
import re
import unicodedata

from . import config, google

LEGACY = ['고객명', '업종', '지역', '담당 영업', '고객 담당자', '연락처', '메모', '등록일']
ID = '고객 ID'


class CustomerError(ValueError):
    pass


def key(name):
    return ''.join(unicodedata.normalize('NFC', name).casefold().split())


def valid(cid):
    return bool(re.fullmatch('CU-[0-9]{4}', cid)) and cid != 'CU-0000'


def resolve(book, name, cid, reserved, mirror, same_site=()):
    """Only a unique name can cause an assignment. Explicit IDs are lookup-only."""
    head, rows = book.read()
    if (head.count('고객명') != 1 or head.count(ID) != 1 or len(head) > 26) and head != LEGACY:
        raise CustomerError('영업 고객 원장의 고객명과 고객 ID 열을 확인하세요.')
    if not (key(name) or cid) or (cid and not valid(cid)):
        raise CustomerError('고객명과 고객번호를 확인하세요.')
    names, ids = [], {}
    for n, row in rows:
        current = row.get(ID, '')
        if current:
            if not valid(current) or current in ids:
                raise CustomerError('영업 원장의 고객번호 중복이나 형식을 확인하세요.')
            ids[current] = n
        if (name and key(row.get('고객명', '')) == key(name)) or (not name and current == cid and row.get('고객명')):
            names.append((n, current))
    if any(other not in ids for other in same_site):
        raise CustomerError('같은 이름의 기존 사이트가 있습니다. 영업 원장에서 기존 고객번호 연결을 확인하세요.')
    if cid:
        if not any(current == cid for _, current in names):
            raise CustomerError('영업 원장의 고객명과 고객번호가 일치하지 않습니다.')
        return cid
    if len(names) > 1:
        raise CustomerError('동명 고객이 있습니다. 영업 원장에서 고객명을 구분한 뒤 다시 등록하세요.')
    if names and names[0][1]:
        return names[0][1]
    if any(key(other) == key(name) for other in mirror):
        raise CustomerError('고객거울과 영업 원장의 고객번호를 대조해 주세요.')
    last = max((int(v[3:]) for v in [*ids, *reserved] if valid(v)), default=0)
    if last >= 9999:
        raise CustomerError('영업 고객번호 범위를 확인하세요.')
    new_id = f'CU-{last+1:04d}'
    if book.read() != (head, rows):
        raise CustomerError('영업 원장이 변경되었습니다. 다시 시도하세요.')
    if head == LEGACY:
        book.cell(1, len(head), ID)
        head = head + [ID]
        if book.read() != (head, rows):
            raise CustomerError('영업 원장의 고객 ID 열을 확인하세요.')
    if names:
        pos = names[0][0]
        book.cell(pos, head.index(ID), new_id)
    else:
        pos = book.add(head, name, new_id)
    book.log(pos, new_id)
    final_head, final = book.read()
    matched = [(n, key(row.get('고객명','')), row.get(ID,'')) for n, row in final
               if key(row.get('고객명','')) == key(name) or row.get(ID) == new_id]
    if final_head != head or matched != [(pos, key(name), new_id)]:
        raise CustomerError('영업 고객 등록 결과를 확인하세요.')
    return new_id


class SalesBook:
    def __init__(self, g, sid):
        cfg = g.config()
        if (cfg.get('workspace') != 'company' or cfg.get('sheet_id') != sid
                or not re.fullmatch('[A-Za-z0-9_-]+', sid)):
            raise CustomerError('회사 영업 원장 설정을 확인하세요.')
        self.g, self.url = g, f'{g.SHEETS}/{sid}/values/'

    def read(self):
        g = self.g
        values = g.call('GET', self.url + g.q('고객'), params={'valueRenderOption':'UNFORMATTED_VALUE'}).get('values', [])
        if not values or any(len(row) > len(values[0]) for row in values):
            raise CustomerError('영업 고객 원장 머리글을 확인하세요.')
        head = [str(v).strip() for v in values[0]]
        return head, [(n, dict(zip(head, [str(v).strip() for v in row])))
                      for n, row in enumerate(values[1:], 2)]

    def cell(self, row, index, value):
        g = self.g
        g.call('PUT', self.url + g.q('고객', g.col(index)+str(row)),
               params={'valueInputOption':'RAW'}, body={'values':[[value]]}, tries=1)

    def append(self, tab, row):
        g = self.g
        return g.call('POST', self.url + g.q(tab, 'A1') + ':append',
                      params={'valueInputOption':'RAW', 'insertDataOption':'INSERT_ROWS'},
                      body={'values':[row]}, tries=1)

    def add(self, head, name, cid):
        row = {'고객명':name, ID:cid, '등록일':self.g.today_kst()}
        result = self.append('고객', [row.get(h, '') for h in head])
        return int(re.search(r'(\d+)$', result['updates']['updatedRange'])[1])

    def log(self, pos, cid):
        self.append('변경기록', [self.g.now_kst(), 'CS 사이트 등록', '고객', pos, '고객번호 부여 '+cid])


class SheetClient:
    """Use the same OAuth account as CS. Only the configured sales workbook may be edited."""
    SHEETS = google.SHEETS
    q = staticmethod(google._q)

    def config(self):
        cfg = config.load(required=True)
        return {'workspace': cfg.get('workspace'), 'sheet_id': cfg.get('sales_sheet_id')}

    def col(self, i):
        return chr(ord('A') + i)

    def now_kst(self):
        return datetime.now(timezone(timedelta(hours=9))).isoformat(timespec='seconds')

    def today_kst(self):
        return self.now_kst()[:10]

    def call(self, method, url, params=None, body=None, tries=None):
        return google.call(method, url, params=params, body=body, tries=tries)


def company_customer(sid, name, cid, reserved, mirror, same_site=()):
    try:
        return resolve(SalesBook(SheetClient(), sid), name, cid, reserved, mirror, same_site)
    except CustomerError:
        raise
    except Exception:
        raise CustomerError('영업 원장의 고객·변경기록 탭과 계정 권한을 확인하세요.') from None
