"""시험용 가짜 구글 — 시트 API · 드라이브 API. 진짜 구글을 부르지 않는다(영업 비서 시험과 같은 방식).

호출은 모두 `calls` 에 (이름, 인자) 로 쌓여, 「읽기만 했는가」 같은 것을 시험이 확인할 수 있다.
"""
from __future__ import annotations

import copy

from .store import RevisionConflict


class FakeSheets:
    WRITE_OPS = ('create_spreadsheet', 'values_append', 'values_set', 'batch_update', 'values_clear')

    def __init__(self):
        self.books = {}          # sheet_id → {'title', 'parent', 'tabs': {title: {...}}}
        self.permissions = {}    # file_id → [{'emailAddress', 'role', 'type', 'domain'}]
        self.restrictions = {}   # file_id → {'domainUsersOnly': bool, 'sharingFoldersRequiresOrganizerPermission': bool}
        self.calls = []
        self._n = 0

    # --- 기록 ---
    def _log(self, name, *args):
        self.calls.append((name, args))

    def writes(self):
        return [c for c in self.calls if c[0] in self.WRITE_OPS]

    # --- 시트 ---
    def create_spreadsheet(self, title, parent_id=None):
        self._log('create_spreadsheet', title, parent_id)
        self._n += 1
        sid = f'fake-sheet-{self._n}'
        self.books[sid] = {'title': title, 'parent': parent_id, 'tabs': {}}
        # 진짜 구글은 첫 탭 「Sheet1」 을 만든다. 같은 모양으로.
        self._add_tab(sid, 'Sheet1')
        return sid

    def _add_tab(self, sid, title):
        b = self.books[sid]
        if title in b['tabs']:
            raise ValueError(f'이미 있는 탭: {title}')
        self._n += 1
        b['tabs'][title] = {'id': self._n, 'rows': [], 'validations': [], 'protections': [], 'frozen': 0}

    def get_meta(self, sid):
        self._log('get_meta', sid)
        b = self.books[sid]
        return {'title': b['title'], 'sheets': [
            {'title': t, 'sheetId': v['id'], 'rowCount': len(v['rows']), 'frozen': v['frozen'],
             'protectedRanges': copy.deepcopy(v['protections']), 'validations': copy.deepcopy(v['validations'])}
            for t, v in b['tabs'].items()]}

    def values_get(self, sid, tab):
        self._log('values_get', sid, tab)
        t = self.books[sid]['tabs'].get(tab)
        return copy.deepcopy(t['rows']) if t else []

    def values_append(self, sid, tab, rows):
        self._log('values_append', sid, tab, copy.deepcopy(rows))
        t = self.books[sid]['tabs'][tab]
        first = len(t['rows']) + 1
        t['rows'].extend(copy.deepcopy(rows))
        return first          # 첫 새 행 번호(머리글이 1행)

    def values_set(self, sid, tab, row, values):
        self._log('values_set', sid, tab, row, copy.deepcopy(values))
        t = self.books[sid]['tabs'][tab]
        while len(t['rows']) < row:
            t['rows'].append([])
        t['rows'][row - 1] = copy.deepcopy(values)

    def values_clear(self, sid, tab):
        self._log('values_clear', sid, tab)
        self.books[sid]['tabs'][tab]['rows'] = []

    def batch_update(self, sid, requests):
        self._log('batch_update', sid, copy.deepcopy(requests))
        b = self.books[sid]
        by_id = lambda i: next(v for v in b['tabs'].values() if v['id'] == i)
        for r in requests:
            if 'addSheet' in r:
                self._add_tab(sid, r['addSheet']['properties']['title'])
            elif 'deleteSheet' in r:
                i = r['deleteSheet']['sheetId']
                b['tabs'] = {k: v for k, v in b['tabs'].items() if v['id'] != i}
            elif 'updateSheetProperties' in r:
                p = r['updateSheetProperties']['properties']
                t = by_id(p['sheetId'])
                t['frozen'] = p.get('gridProperties', {}).get('frozenRowCount', t['frozen'])
                if p.get('title'):                                  # 탭 이름 바꾸기(fields: title)
                    old = next(k for k, v in b['tabs'].items() if v is t)
                    b['tabs'] = {(p['title'] if k == old else k): v for k, v in b['tabs'].items()}
            elif 'setDataValidation' in r:
                d = r['setDataValidation']
                by_id(d['range']['sheetId'])['validations'].append(
                    {'startColumnIndex': d['range']['startColumnIndex'], 'values': [v['userEnteredValue'] for v in d['rule']['condition']['values']]})
            elif 'addProtectedRange' in r:
                pr = copy.deepcopy(r['addProtectedRange']['protectedRange'])
                self._n += 1
                pr['protectedRangeId'] = self._n
                by_id(pr['range']['sheetId'])['protections'].append(pr)
            elif 'deleteProtectedRange' in r:
                i = r['deleteProtectedRange']['protectedRangeId']
                for t in b['tabs'].values():
                    t['protections'] = [p for p in t['protections'] if p['protectedRangeId'] != i]
            elif 'updateProtectedRange' in r:
                u = r['updateProtectedRange']['protectedRange']
                hit = [p for t in b['tabs'].values() for p in t['protections'] if p['protectedRangeId'] == u['protectedRangeId']]
                if not hit:
                    raise ValueError('없는 보호 범위')
                hit[0]['editors'] = copy.deepcopy(u['editors'])
            else:
                raise ValueError(f'가짜가 모르는 요청: {list(r)}')

    # --- 공유 설정(점검용 읽기) ---
    def permissions_list(self, file_id):
        self._log('permissions_list', file_id)
        return copy.deepcopy(self.permissions.get(file_id, []))

    def drive_restrictions(self, file_id):
        self._log('drive_restrictions', file_id)
        return copy.deepcopy(self.restrictions.get(file_id))


class FakeDrive:
    """드라이브 `.md` 파일 가짜 — 폴더 · 파일 · 버전(revision). 진짜 API 모양은 cscore/drive.py 의 DriveAPI 참고."""

    def __init__(self):
        self.files = {}    # id → {'name', 'parent', 'mime', 'revs': [text...]}
        self.calls = []
        self._n = 0
        self.perms = {}   # 파일 ID → {메일: 권한}
        self.root = self.mkdir('root', None)

    def _log(self, name, *args):
        self.calls.append((name, args))

    def mkdir(self, name, parent):
        self._n += 1
        fid = f'd{self._n}'
        self.files[fid] = {'name': name, 'parent': parent, 'mime': 'application/vnd.google-apps.folder', 'revs': []}
        return fid

    def list_children(self, parent_id):
        self._log('list_children', parent_id)
        return [{'id': i, 'name': f['name'], 'mimeType': f['mime']} for i, f in self.files.items() if f['parent'] == parent_id]

    def create_file(self, parent_id, name, text):
        self._log('create_file', parent_id, name)
        self._n += 1
        fid = f'f{self._n}'
        self.files[fid] = {'name': name, 'parent': parent_id, 'mime': 'text/markdown', 'revs': [text]}
        return fid, self._rev(fid)

    def _rev(self, fid):
        return f'r{len(self.files[fid]["revs"])}'

    def read_file(self, file_id):
        self._log('read_file', file_id)
        f = self.files[file_id]
        return f['revs'][-1], self._rev(file_id)

    def update_file(self, file_id, text, expected_rev):
        self._log('update_file', file_id, expected_rev)
        if expected_rev != self._rev(file_id):
            raise RevisionConflict(f'버전이 바뀌었어요: 읽을 때 {expected_rev}, 지금 {self._rev(file_id)}')
        self.files[file_id]['revs'].append(text)
        return self._rev(file_id)

    def move_file(self, file_id, new_parent, new_name):
        """옮기기(진짜 드라이브: files.update addParents · removeParents · name) — 내용 · 버전 · 파일 ID 는 그대로."""
        self._log('move_file', file_id, new_parent, new_name)
        self.files[file_id]['parent'], self.files[file_id]['name'] = new_parent, new_name

    def list_revisions(self, file_id):
        self._log('list_revisions', file_id)
        return [f'r{i + 1}' for i in range(len(self.files[file_id]['revs']))]

    def read_revision(self, file_id, rev):
        self._log('read_revision', file_id, rev)
        return self.files[file_id]['revs'][int(rev[1:]) - 1]


    # --- 공유(레이아웃 시험용) ---
    def share(self, file_id, email, role):
        self._log('share', file_id, email, role)
        self.perms.setdefault(file_id, {})[email] = role

    def permissions(self, file_id):
        own = self.perms.get(file_id, {})
        out = [{'id': f'p-{file_id}-{e}', 'email': e, 'role': r, 'inherited': False} for e, r in own.items()]
        parent = self.files.get(file_id, {}).get('parent')
        seen = set(own)
        while parent:                                   # 폴더에서 물려받은 공유(진짜 구글의 permissionDetails.inherited)
            for e, r in self.perms.get(parent, {}).items():
                if e not in seen and r != '소유':
                    out.append({'id': f'p-{parent}-{e}', 'email': e, 'role': r, 'inherited': True})
                    seen.add(e)
            parent = self.files.get(parent, {}).get('parent')
        return out

    def unshare(self, file_id, perm_id):
        self._log('unshare', file_id, perm_id)
        self.perms.get(file_id, {}).pop(perm_id.split('-', 2)[2], None)

    def set_role(self, file_id, perm_id, role):
        self._log('set_role', file_id, perm_id, role)
        email = perm_id.split('-', 2)[2]
        self.perms[file_id][email] = role

    def parent_of(self, file_id):
        return self.files[file_id]['parent']
