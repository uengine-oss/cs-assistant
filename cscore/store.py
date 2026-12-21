"""위키 저장소 — 로컬 폴더(LocalWikiStore). 드라이브판은 cscore/drive.py(같은 메서드).

모든 저장소가 같은 약속을 지킨다.
- read(path) → (글, 버전)            버전은 내용이 바뀌면 바뀌는 글(로컬: 내용 해시, 드라이브: revision id)
- write(path, text, expected_rev)    쓰기 직전 버전이 expected_rev 와 다르면 RevisionConflict(덮어쓰지 않음). 새 파일은 expected_rev=None.
- append_inbox(name, text)           `_inbox/` 에 새 파일만(원격이 쓰는 유일한 길). 같은 이름이 있으면 번호를 붙인다.
- history(path) / restore(path, rev) 이전 버전 보기 · 되돌리기(이전 내용이 새 버전으로 쓰인다)
바꿀 때마다 on_change(entry) 로 {who, path, what, why, prev_rev, rev, at} 를 알린다(M3 가 변경기록 탭에 남김).
"""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HISTORY = '.history'
INBOX = '_inbox'


class RevisionConflict(Exception):
    """그사이 바뀌었어요 — 다시 읽고 합친 뒤 시도하세요."""


class WikiPathError(ValueError):
    pass


def rev_of(text: str) -> str:
    return hashlib.sha1(text.encode('utf-8')).hexdigest()[:12]


def safe_path(path: str) -> str:
    p = os.path.normpath(path.replace('\\', '/')).replace(os.sep, '/')
    if p.startswith('..') or p.startswith('/') or p == '.' or p.split('/')[0] == HISTORY:
        raise WikiPathError(f'위키 밖 경로입니다: {path}')
    if not p.endswith('.md'):
        raise WikiPathError(f'위키 문서는 .md 파일입니다: {path}')
    return p


class LocalWikiStore:
    def __init__(self, root, on_change=None, clock=lambda: datetime.now(KST)):
        self.root = str(root)
        self.on_change, self.clock = on_change, clock
        os.makedirs(self.root, exist_ok=True)

    def _abs(self, path):
        return os.path.join(self.root, *safe_path(path).split('/'))

    def _emit(self, **kw):
        if self.on_change:
            self.on_change({'at': self.clock().isoformat(timespec='seconds'), **kw})

    def list_paths(self):
        out = []
        for d, dirs, files in os.walk(self.root):
            dirs[:] = sorted(x for x in dirs if x != HISTORY and not x.startswith('.'))
            for f in files:
                if f.endswith('.md'):
                    out.append(os.path.relpath(os.path.join(d, f), self.root).replace(os.sep, '/'))
        return sorted(out)

    def exists(self, path):
        try:
            return os.path.isfile(self._abs(path))
        except WikiPathError:
            return False

    def read(self, path):
        with open(self._abs(path), encoding='utf-8') as f:
            t = f.read()
        return t, rev_of(t)

    def _save_history(self, path, text):
        d = os.path.join(self.root, HISTORY, *safe_path(path).split('/'))
        os.makedirs(d, exist_ok=True)
        n = len(os.listdir(d)) + 1
        with open(os.path.join(d, f'{n:05d}-{rev_of(text)}.md'), 'w', encoding='utf-8') as f:
            f.write(text)

    def write(self, path, text, expected_rev=None, who='', why=''):
        a = self._abs(path)
        prev = None
        if os.path.exists(a):
            cur, cur_rev = self.read(path)
            if expected_rev is None:
                raise RevisionConflict(f'이미 있는 문서입니다: {path} — 읽은 뒤 버전을 알려 주세요')
            if cur_rev != expected_rev:
                raise RevisionConflict(f'그사이 바뀌었어요: {path} (읽을 때 {expected_rev}, 지금 {cur_rev}) — 다시 읽고 합쳐 주세요')
            if cur == text:
                return cur_rev
            if not self._has_history(path):
                self._save_history(path, cur)
            prev = cur_rev
        elif expected_rev is not None:
            raise RevisionConflict(f'문서가 없어졌어요: {path}')
        os.makedirs(os.path.dirname(a), exist_ok=True)
        tmp = a + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write(text)
        os.replace(tmp, a)
        self._save_history(path, text)
        rev = rev_of(text)
        self._emit(who=who, path=path, what='만듦' if prev is None else '고침', why=why, prev_rev=prev, rev=rev)
        return rev

    def _has_history(self, path):
        d = os.path.join(self.root, HISTORY, *safe_path(path).split('/'))
        return os.path.isdir(d) and bool(os.listdir(d))

    def append_inbox(self, name, text, who='', why=''):
        """`_inbox/` 에 새 파일 하나. 이름이 겹치면 -2, -3 …  돌려주는 값: (경로, 버전)."""
        base = name if name.endswith('.md') else name + '.md'
        if '/' in base or base.startswith('.'):
            raise WikiPathError(f'초안 이름에 경로를 쓸 수 없어요: {name}')
        stem, n, path = base[:-3], 1, f'{INBOX}/{base}'
        while self.exists(path):
            n += 1
            path = f'{INBOX}/{stem}-{n}.md'
        return path, self.write(path, text, None, who, why or '원격 제안 초안')

    def move(self, path, new_path, expected_rev, who='', why=''):
        """문서 옮기기(내용은 그대로). 옮기기 직전 버전이 같을 때만, 옮길 자리에 문서가 없을 때만. 이전 버전 기록도 같이 옮긴다(지우지 않음)."""
        a, b = self._abs(path), self._abs(new_path)
        if not os.path.exists(a):
            raise RevisionConflict(f'문서가 없어요: {path}')
        if os.path.exists(b):
            raise RevisionConflict(f'옮길 자리에 이미 문서가 있어요: {new_path}')
        _, cur = self.read(path)
        if cur != expected_rev:
            raise RevisionConflict(f'그사이 바뀌었어요: {path} (읽을 때 {expected_rev}, 지금 {cur})')
        os.makedirs(os.path.dirname(b), exist_ok=True)
        os.replace(a, b)
        ha = os.path.join(self.root, HISTORY, *safe_path(path).split('/'))
        hb = os.path.join(self.root, HISTORY, *safe_path(new_path).split('/'))
        if os.path.isdir(ha) and not os.path.exists(hb):
            os.makedirs(os.path.dirname(hb), exist_ok=True)
            os.replace(ha, hb)
        self._emit(who=who, path=safe_path(new_path), what='옮김', why=(why or '') + f' ({safe_path(path)} → {safe_path(new_path)})',
                   prev_rev=cur, rev=cur)
        return cur

    def history(self, path):
        """[(버전, 번호)] 오래된 것부터."""
        d = os.path.join(self.root, HISTORY, *safe_path(path).split('/'))
        if not os.path.isdir(d):
            return []
        return [(f.split('-', 1)[1][:-3], int(f.split('-', 1)[0])) for f in sorted(os.listdir(d))]

    def read_revision(self, path, rev):
        d = os.path.join(self.root, HISTORY, *safe_path(path).split('/'))
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if f.split('-', 1)[1][:-3] == rev:
                with open(os.path.join(d, f), encoding='utf-8') as fh:
                    return fh.read()
        raise KeyError(f'{path} 에 버전 {rev} 이 없습니다')

    def restore(self, path, rev, expected_rev, who='', why=''):
        old = self.read_revision(path, rev)
        cur, cur_rev = self.read(path)
        if cur_rev != expected_rev:
            raise RevisionConflict(f'그사이 바뀌었어요: {path}')
        new = self.write(path, old, expected_rev, who, why or f'되돌림: {rev}')
        self._emit(who=who, path=path, what='되돌림', why=why or f'버전 {rev} 으로', prev_rev=cur_rev, rev=new)
        return new
