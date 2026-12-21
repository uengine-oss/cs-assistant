"""거울 동기화 — 각자 자기 장부만 쓴다.

CS 쪽(`sync_*`): 영업 시트의 「고객」 · 「이슈」 · 「계약」 과 공장 시트의 「릴리즈」 를 **읽기만** 해 CS 시트의 「고객거울」 · 「이슈거울」 ·
  「계약거울」 · 「릴리즈거울」 에 비춘다(계약거울 — board/cs-customer-wiki-model: 계약 · 무상 · 유지보수 기간 · 지원 등급 · 계약 모듈은 영업이 정한다).
  거울은 계산 결과라 통째로 바꿔 쓰되, 내용이 같으면 아무것도 쓰지 않는다(멱등).
영업 쪽(`compute_sales_updates` · `apply_sales_updates`): CS 지원이력의 상태 · 요약을 영업 시트 「이슈」 탭의 CS 거울 칸에 비춘다.
  **영업 비서가 자기 토큰으로 자기 장부에 쓴다** — CS 는 영업 시트에 쓰지 않는다. 비추는 값은 SP 번호 · 처리상태 · 건수뿐이고
  증상 · 원인 · 조치 글과 사이트 이름 · 내부 정보는 싣지 않는다.
열은 머리글 이름으로 찾는다(칸 순서가 늘어도 안 깨짐). 글의 뜻은 읽지 않는다 — 문자열 비교와 합치기만.
"""
from __future__ import annotations

from . import schema as S

SALES_MIRROR_COLS = ['CS 이력', 'CS 상태', 'CS 요약', 'CS 확인 시각']
SALES_ISSUE_TAB = '이슈'
SALES_ID_COL = '이슈 ID'


def table(api, sid, tab):
    """(머리글, [(행 번호, {칸: 값})]) — 빈 행은 뺀다."""
    v = api.values_get(sid, tab)
    if not v:
        return [], []
    head = [str(h).strip() for h in v[0]]
    out = []
    for i, r in enumerate(v[1:], start=2):
        if any(str(c).strip() for c in r):
            out.append((i, {h: (r[j] if j < len(r) else '') for j, h in enumerate(head) if h}))
    return head, out


def _same(a, b):
    return [[str(x) for x in r] for r in a] == [[str(x) for x in r] for r in b]


def replace_mirror(api, sid, tab, rows, now_iso):
    """거울 탭을 rows(동기화 시각 칸 제외)로 맞춘다. 같으면 쓰기 0. 돌려주는 값: 바뀐 행 수(같으면 0)."""
    head = S.TABS[tab]
    cur = api.values_get(sid, tab)
    cur_body = [r[:-1] + [''] * (len(head) - 1 - len(r[:-1])) if r else [] for r in cur[1:] if any(str(c).strip() for c in r)]
    new_body = [list(r) for r in rows]
    if cur and [str(h) for h in cur[0]] == head and _same(cur_body, new_body):
        return 0
    api.values_clear(sid, tab)
    api.values_append(sid, tab, [head] + [r + [now_iso] for r in new_body])
    return len(new_body)


def _pick(row, *names):
    for n in names:
        if n in row and str(row[n]).strip() != '':
            return str(row[n]).strip()
    return ''


def sync_customers(cs_api, cs_sid, sales_api, sales_sid, now_iso):
    """영업 「고객」(고객 ID 칸이 있는 행만) → CS 「고객거울」."""
    _, rs = table(sales_api, sales_sid, '고객')
    rows = [[r['고객 ID'].strip(), _pick(r, '고객명'), _pick(r, '업종'), _pick(r, '지역'), _pick(r, '담당 영업')]
            for _, r in rs if str(r.get('고객 ID', '')).strip()]
    return replace_mirror(cs_api, cs_sid, '고객거울', sorted(rows), now_iso)


def sync_issues(cs_api, cs_sid, sales_api, sales_sid, now_iso):
    """영업 「이슈」(이슈 ID 가 있는 행만) → CS 「이슈거울」. 이슈 글은 200자까지."""
    _, rs = table(sales_api, sales_sid, SALES_ISSUE_TAB)
    rows = [[r[SALES_ID_COL].strip(), _pick(r, '고객 ID'), _pick(r, '이슈')[:200], _pick(r, '상태'), _pick(r, '개발 상태'), _pick(r, 'change')]
            for _, r in rs if str(r.get(SALES_ID_COL, '')).strip()]
    return replace_mirror(cs_api, cs_sid, '이슈거울', sorted(rows), now_iso)


SALES_CONTRACT_TAB = '계약'
# 영업 「계약」 탭(영업 비서 factory-link 판)에 이미 있는 칸 + 영업 쪽에 제안한 칸(유지보수 시작일 · 유지보수 종료일 · 지원 등급 · 계약 모듈 — 없으면 빈 칸)
CONTRACT_COLS = ['계약명', '제품', '계약일', '검수일', '무상 종료일', '유지보수 시작일', '유지보수 종료일', '지원 등급', '계약 모듈']


def sync_contracts(cs_api, cs_sid, sales_api, sales_sid, now_iso):
    """영업 「계약」(고객 ID 가 있는 행만) → CS 「계약거울」. 영업 시트에 「계약」 탭이 없으면 거울을 건드리지 않고 None(건너뜀).
    금액 · 청구 · 수금 칸은 비추지 않는다(CS 일에 필요 없음)."""
    head, rs = table(sales_api, sales_sid, SALES_CONTRACT_TAB)
    if not head:
        return None
    rows = [[str(r.get('고객 ID', '')).strip()] + [_pick(r, c) for c in CONTRACT_COLS] for _, r in rs if str(r.get('고객 ID', '')).strip()]
    return replace_mirror(cs_api, cs_sid, '계약거울', sorted(rows), now_iso)


def sync_releases(cs_api, cs_sid, factory_api, factory_sid, now_iso):
    """공장 「릴리즈」(제품 · 판 · 릴리즈 날짜 · change · 요약 · 이동 주의) → CS 「릴리즈거울」(제품은 요약 앞에 붙임). 공장 시트는 읽기만."""
    head, rs = table(factory_api, factory_sid, '릴리즈')
    if not head:
        return None                  # 공장 「릴리즈」 탭이 아직 없음(수집기 배포 전) — 거울을 건드리지 않고 건너뜀
    rows = []
    for _, r in rs:
        ver = _pick(r, '판')
        if not ver:
            continue
        summ = (_pick(r, '제품') + ' — ' if _pick(r, '제품') else '') + _pick(r, '요약')
        rows.append([ver, _pick(r, '릴리즈 날짜'), _pick(r, 'change'), summ, _pick(r, '이동 주의')])
    return replace_mirror(cs_api, cs_sid, '릴리즈거울', sorted(rows, key=lambda x: (x[1], x[0]), reverse=True), now_iso)


# ---- 영업 쪽: CS 상태 · 요약 거울 ----
def cs_status_by_issue(cs_api, cs_sid):
    """CS 지원이력 → {이슈ID: {'ids': [SP-…], 'latest': SP, 'state': 처리상태, 'n': 건수}} (취소됨 · 이슈ID 없음은 뺌)."""
    _, rs = table(cs_api, cs_sid, '지원이력')
    by = {}
    for _, r in rs:
        iid = str(r.get('이슈ID', '')).strip()
        if not iid or r.get('상태') == '취소됨' or not S.is_issue_id(iid):
            continue
        by.setdefault(iid, []).append(r)
    out = {}
    for iid, lst in by.items():
        lst.sort(key=lambda r: str(r.get('지원ID', '')))
        last = lst[-1]
        out[iid] = {'ids': [str(r.get('지원ID', '')) for r in lst], 'latest': str(last.get('지원ID', '')),
                    'state': str(last.get('처리상태', '') or last.get('상태', '')), 'n': len(lst)}
    return out


def compute_sales_updates(cs_api, cs_sid, sales_api, sales_sid, now_iso):
    """영업 「이슈」 의 CS 거울 칸 갱신 계획(읽기만): {'add_columns': [없는 칸], 'updates': [(행, {칸: 값})]}.
    내용이 이미 같으면 그 행은 계획에 없다(확인 시각만 다른 것은 갱신하지 않음 — 멱등)."""
    head, rs = table(sales_api, sales_sid, SALES_ISSUE_TAB)
    if SALES_ID_COL not in head:
        raise ValueError(f'영업 「{SALES_ISSUE_TAB}」 탭에 「{SALES_ID_COL}」 칸이 없습니다(영업 연결 1단계 판이 먼저)')
    status = cs_status_by_issue(cs_api, cs_sid)
    add = [c for c in SALES_MIRROR_COLS if c not in head]
    updates = []
    for i, r in rs:
        st = status.get(str(r.get(SALES_ID_COL, '')).strip())
        if not st:
            continue
        want = {'CS 이력': ' · '.join(st['ids']), 'CS 상태': st['state'], 'CS 요약': f"{st['latest']} {st['state']}(이력 {st['n']}건)"}
        if all(str(r.get(k, '')) == v for k, v in want.items()):
            continue
        want['CS 확인 시각'] = now_iso
        updates.append((i, want))
    return {'add_columns': add, 'updates': updates}


def apply_sales_updates(sales_api, sales_sid, plan):
    """계획을 영업 시트에 쓴다(영업 비서가 자기 토큰으로). 없는 칸은 머리글 끝에 더하고, 다른 칸은 건드리지 않는다. 돌려주는 값: 쓴 행 수."""
    if not plan['add_columns'] and not plan['updates']:
        return 0
    v = sales_api.values_get(sales_sid, SALES_ISSUE_TAB)
    head = [str(h).strip() for h in v[0]] + plan['add_columns']
    if plan['add_columns']:
        sales_api.values_set(sales_sid, SALES_ISSUE_TAB, 1, head)
    n = 0
    for i, want in plan['updates']:
        row = list(v[i - 1]) if len(v) >= i else []
        row += [''] * (len(head) - len(row))
        for k, val in want.items():
            row[head.index(k)] = val
        sales_api.values_set(sales_sid, SALES_ISSUE_TAB, i, row)
        n += 1
    return n
