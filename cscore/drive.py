"""드라이브 「CS 위키」 어댑터(스텁) — 같은 약속(store.py)을 드라이브 파일 · revision 으로 지킨다. 시험은 FakeDrive 로 돈다.

DriveAPI(주입하는 객체)가 해 줘야 하는 것:
    list_children(folder_id) → [{id, name, mimeType}]        create_file(parent_id, name, text) → (file_id, rev)
    read_file(file_id) → (글, rev)                            update_file(file_id, text, expected_rev) → rev  (다르면 예외)
    list_revisions(file_id) → [rev…]                          read_revision(file_id, rev) → 글
진짜 드라이브 v3 에 대해 알려진 것(M2.1 조사 — 진짜 호출로는 확인하지 못함, 문서 읽기 기준):
- 파일 내용 바꾸기: `PATCH upload/drive/v3/files/{id}?uploadType=media`. 조건부 쓰기(If-Match)는 공식 지원이 불확실해 「읽을 때 headRevisionId 와
  쓰기 직전에 다시 읽은 값을 비교 → 같으면 쓰기」 로 막는다(읽기와 쓰기 사이 아주 짧은 틈은 남는다. 단일 쓰기 주체(CS 오케스트레이터) · 원격은 새 파일만이라 틈이 거의 없다).
- 버전 목록: `files.revisions.list`(바이너리 파일은 headRevisionId · 마크다운 text/markdown 도 revisions 를 남기지만 보관 기간 · 「영구 보관」 설정에 영향을 받는다) →
  `keepForever` 를 켜거나, 더 안전하게 이 쪽 변경기록에 이전 내용을 `_history` 로 같이 남기는 방안을 M3 에서 정한다.
- 공유 드라이브 파일은 `supportsAllDrives=true` 가 필요하다.
진짜 클라이언트는 아직 없다(`GoogleDrive` 는 자리만). 첫 승인 실행 때 위 가정을 확인하고 이 문서를 고친다.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from .store import INBOX, RevisionConflict, WikiPathError, safe_path

FOLDER = 'application/vnd.google-apps.folder'
KST = timezone(timedelta(hours=9))


class GoogleDrive:
    """진짜 드라이브 v3 클라이언트(DriveAPI 약속 + mkdir · share · permissions). **진짜 구글에 아직 한 번도 돌려 보지 않았다** — 첫 승인 실행에서 확인한다.
    수집기 토큰 범위(drive.file)는 이 앱이 만든 폴더 · 파일만 다루므로, 부모는 비우거나(내 드라이브 최상위에 앱이 직접 만듦) 이 앱이 만든 폴더여야 한다."""

    def __init__(self, call=None, upload=None):
        from . import google
        self._call = call or google.call
        self._upload = upload or google.upload_media
        self.base = google.DRIVE

    def mkdir(self, name, parent):
        body = {'name': name, 'mimeType': FOLDER}
        if parent:
            body['parents'] = [parent]
        return self._call('POST', f'{self.base}/files', params={'supportsAllDrives': 'true', 'fields': 'id'}, body=body)['id']

    def list_children(self, parent_id):
        q = f"'{parent_id}' in parents and trashed = false"
        return self._call('GET', f'{self.base}/files', params={'q': q, 'fields': 'files(id,name,mimeType)', 'supportsAllDrives': 'true',
                                                             'includeItemsFromAllDrives': 'true', 'pageSize': '1000'}).get('files', [])

    def create_file(self, parent_id, name, text):
        f = self._upload('POST', None, {'name': name, 'parents': [parent_id], 'mimeType': 'text/markdown'}, text)
        return f['id'], f.get('headRevisionId', '')

    def read_file(self, file_id):
        text = self._call('GET', f'{self.base}/files/{file_id}', params={'alt': 'media', 'supportsAllDrives': 'true'}, raw=True)
        rev = self._call('GET', f'{self.base}/files/{file_id}', params={'fields': 'headRevisionId', 'supportsAllDrives': 'true'}).get('headRevisionId', '')
        return text, rev

    def update_file(self, file_id, text, expected_rev):
        _, cur = self.read_file(file_id)           # 쓰기 직전 다시 읽어 비교(조건부 쓰기 대신)
        if cur != expected_rev:
            raise RevisionConflict(f'버전이 바뀌었어요: 읽을 때 {expected_rev}, 지금 {cur}')
        f = self._upload('PATCH', file_id, {}, text)
        return f.get('headRevisionId', '')

    def move_file(self, file_id, new_parent, new_name):
        """옮기기 — 부모를 바꾸고 이름을 바꾼다(내용 · 버전 기록 · 파일 ID · 공유는 그대로, 지우지 않음)."""
        old = self.parent_of(file_id)
        params = {'supportsAllDrives': 'true', 'fields': 'id', 'addParents': new_parent}
        if old and old != new_parent:
            params['removeParents'] = old
        self._call('PATCH', f'{self.base}/files/{file_id}', params=params, body={'name': new_name})

    def list_revisions(self, file_id):
        r = self._call('GET', f'{self.base}/files/{file_id}/revisions', params={'fields': 'revisions(id)'})
        return [x['id'] for x in r.get('revisions', [])]

    def read_revision(self, file_id, rev):
        return self._call('GET', f'{self.base}/files/{file_id}/revisions/{rev}', params={'alt': 'media'}, raw=True)

    def parent_of(self, file_id):
        r = self._call('GET', f'{self.base}/files/{file_id}', params={'fields': 'parents', 'supportsAllDrives': 'true'})
        return (r.get('parents') or [None])[0]

    def unshare(self, file_id, perm_id):
        """공유 하나 지우기(apply-accounts --prune — 표에 없는 직접 공유). 같은 공유는 share 로 다시 걸 수 있다."""
        self._call('DELETE', f'{self.base}/files/{file_id}/permissions/{perm_id}', params={'supportsAllDrives': 'true'}, raw=True)

    def set_role(self, file_id, perm_id, role):
        self._call('PATCH', f'{self.base}/files/{file_id}/permissions/{perm_id}', params={'supportsAllDrives': 'true'},
                   body={'role': 'writer' if role == '편집' else 'reader'})

    def share(self, file_id, email, role):
        self._call('POST', f'{self.base}/files/{file_id}/permissions',
                   params={'supportsAllDrives': 'true', 'sendNotificationEmail': 'false'},
                   body={'type': 'user', 'emailAddress': email, 'role': 'writer' if role == '편집' else 'reader'})

    def permissions(self, file_id):
        r = self._call('GET', f'{self.base}/files/{file_id}/permissions',
                       params={'fields': 'permissions(id,emailAddress,role,type,permissionDetails(inherited))', 'supportsAllDrives': 'true'})
        return [{'id': x.get('id', ''), 'inherited': bool(x.get('permissionDetails')) and all(d.get('inherited') for d in x['permissionDetails']), 'email': x.get('emailAddress', ''), 'role': '소유' if x['role'] == 'owner' else ('편집' if x['role'] in ('writer', 'fileOrganizer', 'organizer') else '보기')}
                for x in r.get('permissions', []) if x.get('emailAddress')]


class DriveWikiStore:
    def __init__(self, api, root_folder_id, on_change=None, clock=lambda: datetime.now(KST)):
        self.api, self.root, self.on_change, self.clock = api, root_folder_id, on_change, clock
        self._ids = {}      # 경로 → file id
        self._dirs = {'': root_folder_id}
        self.refresh()

    def refresh(self):
        self._ids.clear()
        self._dirs = {'': self.root}

        def walk(fid, prefix):
            for c in self.api.list_children(fid):
                p = prefix + c['name']
                # Case attachments (including Markdown) are not wiki articles or drafts.
                if p == '_inbox/maintenance':
                    continue
                if c['mimeType'] == FOLDER:
                    self._dirs[p] = c['id']
                    walk(c['id'], p + '/')
                elif c['name'].endswith('.md'):
                    self._ids[p] = c['id']
        walk(self.root, '')

    def _emit(self, **kw):
        if self.on_change:
            self.on_change({'at': self.clock().isoformat(timespec='seconds'), **kw})

    def list_paths(self):
        return sorted(self._ids)

    def exists(self, path):
        try:
            return safe_path(path) in self._ids
        except WikiPathError:
            return False

    def read(self, path):
        return self.api.read_file(self._ids[safe_path(path)])

    def _dir(self, dirpath):
        if dirpath in self._dirs:
            return self._dirs[dirpath]
        parent, _, name = dirpath.rpartition('/')
        pid = self._dir(parent)
        fid = self.api.mkdir(name, pid)
        self._dirs[dirpath] = fid
        return fid

    def write(self, path, text, expected_rev=None, who='', why=''):
        p = safe_path(path)
        if p in self._ids:
            if expected_rev is None:
                raise RevisionConflict(f'이미 있는 문서입니다: {p}')
            cur, cur_rev = self.api.read_file(self._ids[p])
            if cur == text:
                return cur_rev
            rev = self.api.update_file(self._ids[p], text, expected_rev)       # 버전이 다르면 API 가 RevisionConflict
            self._emit(who=who, path=p, what='고침', why=why, prev_rev=expected_rev, rev=rev)
            return rev
        if expected_rev is not None:
            raise RevisionConflict(f'문서가 없어졌어요: {p}')
        dirpath, _, name = p.rpartition('/')
        fid, rev = self.api.create_file(self._dir(dirpath), name, text)
        self._ids[p] = fid
        self._emit(who=who, path=p, what='만듦', why=why, prev_rev=None, rev=rev)
        return rev

    def append_inbox(self, name, text, who='', why=''):
        base = name if name.endswith('.md') else name + '.md'
        if '/' in base or base.startswith('.'):
            raise WikiPathError(f'초안 이름에 경로를 쓸 수 없어요: {name}')
        stem, n, path = base[:-3], 1, f'{INBOX}/{base}'
        while self.exists(path):
            n += 1
            path = f'{INBOX}/{stem}-{n}.md'
        return path, self.write(path, text, None, who, why or '원격 제안 초안')

    def move(self, path, new_path, expected_rev, who='', why=''):
        """문서 옮기기(board/cs-customer-wiki-model migrate). 옮기기 직전 버전을 다시 읽어 같을 때만 — 내용은 바꾸지 않는다.
        드라이브에서는 같은 파일이 새 폴더로 가므로 버전 기록이 그대로 남는다."""
        p, q = safe_path(path), safe_path(new_path)
        if p not in self._ids:
            raise RevisionConflict(f'문서가 없어요: {p}')
        if q in self._ids:
            raise RevisionConflict(f'옮길 자리에 이미 문서가 있어요: {q}')
        _, cur = self.api.read_file(self._ids[p])
        if cur != expected_rev:
            raise RevisionConflict(f'그사이 바뀌었어요: {p} (읽을 때 {expected_rev}, 지금 {cur})')
        dirpath, _, name = q.rpartition('/')
        fid = self._ids.pop(p)
        self.api.move_file(fid, self._dir(dirpath), name)
        self._ids[q] = fid
        self._emit(who=who, path=q, what='옮김', why=(why or '') + f' ({p} → {q})', prev_rev=expected_rev, rev=expected_rev)
        return expected_rev

    def folder_ids(self):
        """{폴더 경로(끝 / 없음): 드라이브 폴더 ID} — 설정 탭 「위키 폴더 …」 줄에 쓴다."""
        return {k: v for k, v in self._dirs.items() if k}

    def history(self, path):
        return [(r, i + 1) for i, r in enumerate(self.api.list_revisions(self._ids[safe_path(path)]))]

    def restore(self, path, rev, expected_rev, who='', why=''):
        fid = self._ids[safe_path(path)]
        old = self.api.read_revision(fid, rev)
        new = self.api.update_file(fid, old, expected_rev)
        self._emit(who=who, path=path, what='되돌림', why=why or f'버전 {rev} 으로', prev_rev=expected_rev, rev=new)
        return new


def sync(src, dst, who='sync', only=None):
    """src 저장소의 문서를 dst 로 맞춘다(없는 것 만들기 · 다른 것 고치기). 지우지 않는다. 돌려주는 값: {'created', 'updated', 'same'}.

    쓰는 쪽(dst)의 버전 확인을 그대로 거치므로 그사이 dst 가 바뀌었으면 RevisionConflict 가 난다(덮어쓰지 않음).
    """
    out = {'created': [], 'updated': [], 'same': []}
    for p in src.list_paths():
        if only and not only(p):
            continue
        text, _ = src.read(p)
        if not dst.exists(p):
            dst.write(p, text, None, who, '동기화')
            out['created'].append(p)
        else:
            cur, rev = dst.read(p)
            if cur == text:
                out['same'].append(p)
            else:
                dst.write(p, text, rev, who, '동기화')
                out['updated'].append(p)
    return out
