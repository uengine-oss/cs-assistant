"""CS 시트 도구 — read · add · update · cancel · check. 구글 호출은 주입한 API 객체로(시험은 FakeSheets).

모드
- local         이 맥의 CS 오케스트레이터(서비스 계정). 전체 읽기 · 쓰기.
- remote_append 원격(현장 · AI CTO). 접수함 · 질문 요청 칸에 새 행 덧붙이기만. 고치기 · 지우기 · 다른 탭은 거절(MUST).
쓰기마다 행을 다시 읽어 들어갔는지 확인하고, 그 뒤에야 「등록했다」고 돌려준다. 행은 지우지 않는다(취소됨 상태).

고객 범위(board/cs-customer-wiki-model): scope='CU-…' 이면 그 고객의 행(고객ID · 사이트ID 로 가림)과 공용 탭(릴리즈거울 · 설정)만 읽고 쓰며,
scope='' 이면 공용 탭만. 질문 · 작업 · 변경기록 탭은 범위가 걸리면 읽지 않는다(여러 고객의 글이 섞임). scope=None 은 이 맥의 CS 담당(전체).
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from . import schema as S
from . import scope as SC

KST = timezone(timedelta(hours=9))


class SheetError(Exception):
    pass


class PermissionDenied(SheetError):
    pass


class WriteVerifyError(SheetError):
    pass


def now_kst() -> datetime:
    return datetime.now(KST)


def norm(s) -> str:
    return ''.join(str(s).split()).lower()


def fingerprint(*parts) -> str:
    """같은 일이면 같은 지문 — 공백을 접어 해시한다(뜻 판단 아님)."""
    text = '|'.join(' '.join(str(p).split()) for p in parts)
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]


def support_fp(site_id, date, symptom, action, correction_target='') -> str:
    return fingerprint(site_id, date, symptom, action, correction_target)


class SheetTool:
    def __init__(self, api, sheet_id, mode='local', who='', clock=now_kst, daily_limit=S.DEFAULT_DAILY_APPEND_LIMIT, scope=None):
        if mode not in ('local', 'remote_append'):
            raise ValueError(mode)
        if scope is not None and scope != '' and not SC.is_customer_id(scope):
            scope = ''                       # 꼴이 틀린 범위는 일반만(닫힘)
        self.api, self.sid, self.mode, self.who = api, sheet_id, mode, who
        self.clock, self.daily_limit, self.scope = clock, daily_limit, scope

    # ---------- 고객 범위 ----------
    def _index(self):
        return SC.SheetIndex.from_tool(self)

    def _scope_tab(self, tab):
        if self.scope is None:
            return
        if tab in S.SCOPE_HIDDEN_TABS:
            raise PermissionDenied(f'범위({self.scope or "일반"})가 걸린 질문에서는 「{tab}」 탭을 읽거나 쓰지 않아요(여러 고객의 글이 섞여 있음)')
        if tab not in S.SHARED_TABS and tab not in S.CUSTOMER_KEYED and tab not in S.SITE_KEYED:
            raise PermissionDenied(f'범위가 걸린 질문에서 「{tab}」 탭은 쓸 수 없어요')

    def _scope_row(self, tab, row, index=None):
        """범위 밖 행에 쓰려 하면 거절(읽기는 read 가 거른다)."""
        if self.scope is None or tab in S.SHARED_TABS:
            return
        index = index or self._index()
        if not SC.row_visible(tab, row, index, self.scope):
            raise PermissionDenied(f'범위({self.scope or "일반"}) 밖 행이에요 — 다른 고객사 행은 이 질문에서 쓰지 않아요')

    # ---------- 읽기 ----------
    def rows(self, tab):
        """(머리글, [(행 번호, {칸: 값})]) — 빈 행은 뺀다. 행 번호는 시트에 보이는 번호(머리글이 1행)."""
        v = self.api.values_get(self.sid, tab)
        if not v:
            return [], []
        head = [str(h).strip() for h in v[0]]
        out = []
        for i, r in enumerate(v[1:], start=2):
            if not any(str(c).strip() for c in r):
                continue
            out.append((i, {h: (r[j] if j < len(r) else '') for j, h in enumerate(head) if h}))
        return head, out

    def read(self, tab, where=None, find=None, include_cancelled=False, limit=0):
        self._scope_tab(tab)
        head, rs = self.rows(tab)
        if not head:
            raise SheetError(f'탭 「{tab}」 이 없거나 비었습니다')
        if self.scope is not None and tab not in S.SHARED_TABS:
            index = self._index()
            rs = [(i, r) for i, r in rs if SC.row_visible(tab, r, index, self.scope)]
        for k, val in (where or {}).items():
            if k not in head:
                raise SheetError(f'「{tab}」 에 「{k}」 칸이 없습니다. 칸: ' + ' · '.join(head))
            rs = [(i, r) for i, r in rs if norm(r.get(k, '')) == norm(val)]
        if find:
            f = norm(find)
            rs = [(i, r) for i, r in rs if any(f in norm(v) for v in r.values())]
        if tab == '지원이력' and not include_cancelled:
            rs = [(i, r) for i, r in rs if r.get('상태') != '취소됨']
        return rs[-limit:] if limit else rs

    # ---------- 쓰기 공통 ----------
    def _need_local(self, what):
        if self.mode != 'local':
            raise PermissionDenied(f'원격은 새 행 덧붙이기만 할 수 있어요 — {what} 는 이 맥(CS 담당)에서만')

    def _head(self, tab):
        head, _ = self.rows(tab)
        if not head:
            raise SheetError(f'탭 「{tab}」 이 없습니다 — init · migrate 를 먼저 하세요')
        return head

    def _check_values(self, tab, obj):
        for col, allowed in S.VALIDATION.get(tab, {}).items():
            v = obj.get(col)
            if v not in (None, '') and v not in allowed:
                raise SheetError(f'「{tab}」 「{col}」 은 {allowed} 중 하나여야 합니다: {v!r}')

    def _log(self, tab, row, text, prev=''):
        if self.mode != 'local':      # 원천 · 변경기록 쓰기는 CS 하나(원격은 변경기록을 쓰지 못한다 — 처리할 때 CS 가 남김)
            return
        self.api.values_append(self.sid, '변경기록',
                               [[self.clock().isoformat(timespec='seconds'), self.who, tab, row, text[:1000], prev[:1000]]])

    def _verify(self, tab, row, expected):
        got = self.api.values_get(self.sid, tab)
        cells = got[row - 1] if len(got) >= row else []
        for j, e in enumerate(expected):
            g = cells[j] if j < len(cells) else ''
            if str(g) != str(e):
                raise WriteVerifyError(f'「{tab}」 {row}행을 다시 읽으니 칸이 다릅니다(칸 {j + 1}: 쓴 값 {e!r}, 읽은 값 {g!r}) — 등록했다고 말하지 않습니다')

    def _id_set(self, tab, col):
        _, rs = self.rows(tab)
        return {str(r.get(col, '')).strip() for _, r in rs if str(r.get(col, '')).strip()}

    # ---------- add ----------
    def add(self, tab, obj):
        """새 행. 돌려주는 값: {'id', 'row', 'warnings', 'duplicate'}. 같은 지문은 한 번만 쓴다."""
        obj = dict(obj)
        if self.mode == 'remote_append' and tab not in S.REMOTE_APPEND:
            raise PermissionDenied(f'원격은 「{tab}」 에 쓸 수 없어요(접수함 · 질문 요청 칸만 새 행 덧붙이기)')
        self._scope_tab(tab)
        self._scope_row(tab, obj)
        head = self._head(tab)
        bad = [k for k in obj if k not in head]
        if bad:
            raise SheetError(f'없는 칸: {bad} — 「{tab}」 칸: ' + ' · '.join(head))
        if self.mode == 'remote_append':
            self._remote_prepare(tab, obj)
        else:
            warnings = self._local_prepare(tab, obj)
            dup = self._duplicate(tab, obj)
            if dup:
                return {'id': dup[0], 'row': dup[1], 'warnings': ['같은 지문의 행이 이미 있어 다시 쓰지 않았습니다'], 'duplicate': True}
        self._check_values(tab, obj)
        row_cells = [obj.get(h, '') for h in head]
        first = self.api.values_append(self.sid, tab, [row_cells])
        self._verify(tab, first, row_cells)
        id_col = S.ID_COLUMN.get(tab)
        rid = obj.get(id_col, '') if id_col else obj.get('질문ID', '')
        self._log(tab, first, '추가: ' + ', '.join(f'{k}={v}' for k, v in obj.items() if str(v) != ''))
        return {'id': rid, 'row': first, 'warnings': [] if self.mode == 'remote_append' else warnings, 'duplicate': False}

    def _duplicate(self, tab, obj):
        if tab != '지원이력':
            return None
        _, rs = self.rows(tab)
        for i, r in rs:
            if r.get('지문') == obj['지문']:
                return r.get('지원ID', ''), i
        return None

    def _local_prepare(self, tab, obj):
        self._need_local('쓰기')
        if tab in S.MIRROR_TABS:
            raise PermissionDenied('거울 탭은 동기화만 쓴다(사람 · 오케스트레이터가 직접 쓰지 않음)')
        warnings = []
        today = self.clock().date().isoformat()
        id_col = S.ID_COLUMN.get(tab)
        if id_col:
            if obj.get(id_col):
                raise SheetError(f'「{id_col}」 는 번호를 매겨 주는 칸입니다 — 직접 쓰지 마세요')
            obj[id_col] = S.next_id(tab, self._id_set(tab, id_col))
        for col in ('등록일', '수정일'):
            if col in S.TABS.get(tab, []) and not obj.get(col):
                obj[col] = today
        if tab in ('지원이력', '커스터마이징', '연동') and not obj.get('사이트ID'):
            raise SheetError('사이트ID 가 필요합니다')
        if tab == '지원이력':
            if not obj.get('출처'):
                raise SheetError('지원이력에는 출처(원격 · 현장 · 전화 · 메일 · 공장 change)가 필요합니다')
            obj.setdefault('날짜', today)
            obj.setdefault('상태', '확인됨')
            obj.setdefault('처리상태', '접수')
            obj['지문'] = support_fp(obj['사이트ID'], obj['날짜'], obj.get('증상', ''), obj.get('조치', ''), obj.get('정정 대상', ''))
            warnings.extend(self._issue_id(obj))
        if tab == '사이트':
            if obj.get('고객ID') and obj['고객ID'] not in self._id_set('고객거울', '고객ID'):
                warnings.append('연결 끊김: 고객ID 가 「고객거울」 에 없습니다')
            if obj.get('설치 판') and obj['설치 판'] not in self._id_set('릴리즈거울', '판'):
                warnings.append('릴리즈 연결 없음: 설치 판이 「릴리즈거울」 에 없습니다')
        elif tab in ('지원이력', '커스터마이징', '연동') and obj.get('사이트ID') not in self._id_set('사이트', '사이트ID'):
            warnings.append('연결 끊김: 사이트ID 가 「사이트」 에 없습니다')
        return warnings

    def _issue_id(self, obj):
        """이슈ID(영업의 IS-)는 만들거나 바꾸지 않는다 — 꼴이 틀리면 비우고 경고, 이슈거울에 없으면 경고만."""
        v = str(obj.get('이슈ID', '')).strip()
        if not v:
            return []
        if not S.is_issue_id(v):
            obj['이슈ID'] = ''
            return ['이슈ID 꼴 아님 — 칸을 비웠습니다']
        obj['이슈ID'] = v
        _, rs = self.rows('이슈거울')
        if v not in {str(r.get('이슈ID', '')).strip() for _, r in rs}:
            return [f'이슈거울에 {v} 가 아직 없습니다(영업 시트 동기화 전일 수 있음)']
        return []

    def _remote_prepare(self, tab, obj):
        allowed = S.REMOTE_APPEND.get(tab)
        if allowed is None:
            raise PermissionDenied(f'원격은 「{tab}」 에 쓸 수 없어요(접수함 · 질문 요청 칸만 새 행 덧붙이기)')
        extra = [k for k in obj if k not in allowed]
        if extra:
            raise PermissionDenied(f'원격이 쓸 수 없는 칸: {extra}')
        if not obj.get('접수자'):
            raise SheetError('접수자가 필요합니다')
        now = self.clock()
        if tab == '접수함':
            if not obj.get('사이트ID'):
                raise SheetError('사이트ID 가 필요합니다')
            obj['출처'] = '원격'
            obj['접수시각'] = now.isoformat(timespec='seconds')
            obj['지문'] = support_fp(obj['사이트ID'], obj.get('날짜', ''), obj.get('증상', ''), obj.get('조치', ''))
            if str(obj.get('이슈ID', '')).strip() and not S.is_issue_id(obj['이슈ID']):
                obj['이슈ID'] = ''                        # 원격은 경고를 낼 곳이 없어 비운다(처리할 때 CS 가 다시 본다)
            self._daily_limit(tab, obj['접수자'], now)
        else:
            obj['시각'] = now.isoformat(timespec='seconds')
            n = len(self._id_set('질문', '질문ID')) + 1
            obj.setdefault('질문ID', f'Q-{n:04d}')

    def _daily_limit(self, tab, who, now):
        day = now.date().isoformat()
        _, rs = self.rows(tab)
        n = sum(1 for _, r in rs if r.get('접수자') == who and str(r.get('접수시각', '')).startswith(day))
        if n >= self.daily_limit:
            raise PermissionDenied(f'하루 덧붙이기 상한({self.daily_limit})을 넘었어요: {who}')

    # ---------- update · cancel · delete ----------
    def update(self, tab, row, changes):
        """고치기 — 이 맥(local)만. 옛 값은 변경기록의 「이전 값」 에 남긴다. ID 칸은 바꾸지 않는다."""
        self._need_local('고치기')
        if tab in S.MIRROR_TABS:
            raise PermissionDenied('거울 탭은 사람이 고치지 않는다')
        head = self._head(tab)
        bad = [k for k in changes if k not in head]
        if bad:
            raise SheetError(f'없는 칸: {bad}')
        id_col = S.ID_COLUMN.get(tab)
        if id_col and id_col in changes:
            raise SheetError(f'「{id_col}」 는 한 번 매기면 바꾸지 않습니다')
        self._check_values(tab, changes)
        all_rows = self.api.values_get(self.sid, tab)
        if row < 2 or row > len(all_rows):
            raise SheetError(f'「{tab}」 에 {row}행이 없습니다')
        cur = list(all_rows[row - 1]) + [''] * (len(head) - len(all_rows[row - 1]))
        old = {h: cur[j] for j, h in enumerate(head)}
        self._scope_tab(tab)
        if self.scope is not None:
            index = self._index()
            self._scope_row(tab, old, index)
            self._scope_row(tab, {**old, **changes}, index)
        changes = dict(changes)
        if '수정일' in head and '수정일' not in changes:
            changes['수정일'] = self.clock().date().isoformat()
        for k, v in changes.items():
            cur[head.index(k)] = v
        if tab == '지원이력' and ({'증상', '조치', '날짜', '정정 대상'} & set(changes)):
            new = dict(zip(head, cur))
            cur[head.index('지문')] = support_fp(new['사이트ID'], new['날짜'], new['증상'], new['조치'], new['정정 대상'])
        self.api.values_set(self.sid, tab, row, cur)
        self._verify(tab, row, cur)
        self._log(tab, row, '수정: ' + ', '.join(f'{k}={v}' for k, v in changes.items()),
                  '; '.join(f'{k}={old[k]}' for k in changes if k in old))
        return {'row': row}

    def cancel(self, tab, row):
        """지우기 요청 — 행은 남기고 상태만 「취소됨」(사이트는 「중단」)."""
        if tab == '지원이력':
            return self.update(tab, row, {'상태': '취소됨'})
        if tab == '사이트':
            return self.update(tab, row, {'상태': '중단'})
        raise SheetError(f'「{tab}」 는 취소 상태가 없습니다 — 행을 지우지 않으며 정정은 새 행으로')

    def delete(self, *a, **k):
        raise PermissionDenied('행은 지우지 않습니다 — 지원이력은 「취소됨」 상태로')

    # ---------- 점검(읽기만) ----------
    def check(self, wiki_exists=None, company_domain='', allowed_external=(), wiki_folder_id=None):
        """연결 끊김 · 중복 ID · 머리글 어긋남 · 공유 설정을 보고한다. 시트는 고치지 않는다(MUST)."""
        if self.scope is not None:
            raise PermissionDenied('범위가 걸린 질문에서는 시트 전체 점검을 하지 않아요(CS 담당이 이 맥에서)')
        errors, warnings = [], []

        def err(tab, row, why):
            errors.append({'tab': tab, 'row': row, 'why': why})

        tabs = {}
        for tab in S.TABS:
            head, rs = self.rows(tab)
            if not head:
                err(tab, 1, '탭이 없습니다')
                continue
            if head != S.TABS[tab]:
                err(tab, 1, '머리글이 형식과 다릅니다(migrate 로 맞추세요)')
            tabs[tab] = rs
        for tab, id_col in S.ID_COLUMN.items():
            seen = {}
            for i, r in tabs.get(tab, []):
                v = str(r.get(id_col, '')).strip()
                p = S.parse_id(v)
                if not p or p[0] != S.PREFIX[tab]:
                    err(tab, i, f'{id_col} 꼴이 맞지 않습니다: {v!r}')
                elif v in seen:
                    err(tab, i, f'중복 ID {v} (먼저 나온 행 {seen[v]})')
                else:
                    seen[v] = i
        for tab, col, ttab, tcol, _ in S.LINKS:
            targets = {str(r.get(tcol, '')).strip() for _, r in tabs.get(ttab, [])}
            for i, r in tabs.get(tab, []):
                if tab == '지원이력' and r.get('상태') == '취소됨':
                    continue
                v = str(r.get(col, '')).strip()
                if v and v not in targets:
                    err(tab, i, f'연결 끊김: {col}={v} 가 「{ttab}」 에 없습니다')
                elif not v and col in ('사이트ID', '고객ID'):
                    err(tab, i, f'연결 끊김: {col} 가 비었습니다')
        # 사이트 「설치 판」 은 설치이력에서 그 사이트 · 제품의 가장 늦은 줄의 판과 같아야 한다(board/cs-customer-wiki-model)
        hist = {}
        for i, r in tabs.get('설치이력', []):
            if str(r.get('모듈', '')).strip():
                continue                      # 모듈 줄(모듈 추가 · 뺌 · 모듈 판)은 제품 전체의 지금 판과 견주지 않는다
            key = (str(r.get('사이트ID', '')).strip(), str(r.get('제품', '')).strip())
            if (str(r.get('적용일', '')), i) >= hist.get(key, ('', 0)):
                hist[key] = (str(r.get('적용일', '')), i, str(r.get('판', '')).strip())
        for i, r in tabs.get('사이트', []):
            key = (str(r.get('사이트ID', '')).strip(), str(r.get('제품', '')).strip())
            ver = str(r.get('설치 판', '')).strip()
            if '설치이력' in tabs and ver:
                if key not in hist:
                    warnings.append(f'사이트 {key[0]}: 설치이력에 {key[1]} 줄이 없어요(설치 판 {ver}) — migrate 로 첫 줄을 만들어요')
                elif hist[key][2] != ver:
                    err('사이트', i, f'설치 판 {ver} 이 설치이력의 마지막 판 {hist[key][2]} 과 달라요')
        fps = {}
        sp_ids = {str(r.get('지원ID')) for _, r in tabs.get('지원이력', [])}
        for i, r in tabs.get('지원이력', []):
            f = r.get('지문')
            if f:
                if f in fps:
                    err('지원이력', i, f'같은 지문의 행이 또 있습니다(행 {fps[f]})')
                fps[f] = i
            t = str(r.get('정정 대상', '')).strip()
            if t and t not in sp_ids:
                err('지원이력', i, f'연결 끊김: 정정 대상 {t} 가 없습니다')
        if wiki_exists is None:
            warnings.append('위키 문서 링크는 점검하지 않았습니다(위키 확인 함수 없음)')
        else:
            for tab, col in (('사이트', '위키 문서'), ('지원이력', '관련 위키 문서'), ('커스터마이징', '위키 문서')):
                for i, r in tabs.get(tab, []):
                    for path in [p.strip() for p in str(r.get(col, '')).replace('\n', ',').split(',') if p.strip()]:
                        if not wiki_exists(path):
                            err(tab, i, f'연결 끊김: {col} 「{path}」 가 위키에 없습니다')
        self._check_sharing(errors, warnings, company_domain, set(allowed_external), wiki_folder_id)
        return {'ok': not errors, 'errors': errors, 'warnings': warnings}

    def _check_sharing(self, errors, warnings, domain, allowed, wiki_folder_id):
        if not domain:
            warnings.append('공유 설정은 점검하지 않았습니다(회사 도메인 설정 없음)')
            return
        for label, fid in (('시트', self.sid), ('위키 폴더', wiki_folder_id)):
            if not fid:
                continue
            for p in self.api.permissions_list(fid):
                mail = p.get('emailAddress', '')
                if p.get('type') == 'anyone':
                    errors.append({'tab': label, 'row': 0, 'why': '링크를 가진 누구나 열 수 있게 공유되어 있습니다'})
                elif p.get('type') == 'domain' and p.get('domain') != domain:
                    errors.append({'tab': label, 'row': 0, 'why': f'회사 밖 도메인 공유: {p.get("domain")}'})
                elif p.get('type') in ('user', 'group') and not mail.endswith('@' + domain) and mail not in allowed:
                    errors.append({'tab': label, 'row': 0, 'why': f'회사 밖 공유 항목: {mail}'})
            r = self.api.drive_restrictions(fid)
            if r is None:
                warnings.append(f'{label}: 공유 드라이브 제한 설정을 읽지 못했습니다(공유 드라이브가 아닐 수 있음)')
            else:
                if not r.get('domainUsersOnly'):
                    errors.append({'tab': label, 'row': 0, 'why': '「회사 밖 공유 금지」 가 꺼져 있습니다'})
                if not r.get('sharingFoldersRequiresOrganizerPermission'):
                    errors.append({'tab': label, 'row': 0, 'why': '「편집자의 공유 변경 금지」 가 꺼져 있습니다'})
