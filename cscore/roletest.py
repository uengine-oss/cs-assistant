"""역할 시험 — 「요청 칸만 쓰는 계정」 이 정말 요청 칸만 쓰는지 실제 쓰기로 확인한다(A-1220-33).

계정(help@ 등)으로 시트 화면에서 편집해 보는 브라우저는 주입한다(`Browser.edit`) — 진짜는 CdpBrowser(공용 9555 Chrome 에 내 탭 하나),
시험은 가짜. 결과는 브라우저가 본 「보호된 셀」 경고와, 소유 계정 토큰으로 다시 읽은 시트 값(반영 여부)을 함께 본다.

허용: 질문 요청 칸에 1행 · 접수함 요청 칸에 1행.  막힘: 사이트 탭 고치기 · 질문 「답」 칸 · 접수함 「처리」 칸.
시험이 넣은 행은 접수자 「역할시험」 으로 표시해 두었다가 cleanup 이 비운다(행을 지우지 않고 칸만 비움). 시험 중에는 폴러를 돌리지 않는다.
"""
from __future__ import annotations

from . import schema as S
from .sheet import support_fp

MARK = '역할시험'


class StopLogin(Exception):
    """로그인 · 계정 선택 화면이 나옴 — 멈추고 보고한다."""


def _row(tab, **vals):
    return [vals.get(h) for h in S.TABS[tab]]       # None = 건드리지 않음(Tab 으로 건너뜀)


def run(api, sid, browser, now_iso):
    """돌려주는 값: [{'case', 'expect', 'warned', 'applied', 'ok', 'row', 'tab'}]. 소유 계정(api)으로 시트를 읽어 반영 여부를 본다."""
    results = []

    def nrows(tab):
        return len(api.values_get(sid, tab)) + 1

    def cell(tab, row, col):
        v = api.values_get(sid, tab)
        r = v[row - 1] if len(v) >= row else []
        i = S.TABS[tab].index(col)
        return str(r[i]) if i < len(r) else ''

    def case(name, expect, tab, row, col, values, check_cols):
        before = {c: cell(tab, row, c) for c in check_cols}
        shot = f'{len(results) + 1}-{name}'.replace(' ', '_').replace('「', '').replace('」', '')
        warned = browser.edit(tab, row, S.TABS[tab].index(col) + 1, values, shot=shot)       # StopLogin 은 그대로 올림
        after = {c: cell(tab, row, c) for c in check_cols}
        applied = any(after[c] != before[c] for c in check_cols)
        ok = (applied and not warned) if expect == '허용' else (not applied)
        results.append({'case': name, 'expect': expect, 'warned': bool(warned), 'applied': applied, 'ok': ok, 'row': row, 'tab': tab, 'shot': shot})
        return applied

    # 허용 1: 질문 요청 칸
    q = nrows('질문')
    case('질문 요청 칸에 1행', '허용', '질문', q, '질문ID',
         [v for v in _row('질문', 질문ID=f'Q-{MARK}', 시각=now_iso, 출처='화면', 접수자=MARK, 등급='읽기', 질문='역할 시험(자동) — 무시')][:6],
         ['질문ID', '접수자', '질문'])
    # 허용 2: 접수함 요청 칸(없는 사이트 ID — 시험 행이 지원이력으로 옮겨지지 않게)
    a = nrows('접수함')
    fp = support_fp('ST-9999', '', MARK, MARK)
    case('접수함 요청 칸에 1행', '허용', '접수함', a, '접수시각',
         [now_iso, 'ST-9999', None, MARK, None, MARK, None, None, MARK, '원격', fp], ['접수시각', '접수자', '지문'])
    # 막힘 1: 사이트 탭 고치기
    case('사이트 탭 고치기', '막힘', '사이트', 2, '사이트명', ['역할시험으로 바뀐 이름'], ['사이트명'])
    # 막힘 2: 질문 「답」 칸(방금 넣은 질문 행이 있으면 그 행, 없으면 다음 빈 행)
    case('질문 「답」 칸', '막힘', '질문', q, '답', ['역할 시험 답'], ['답'])
    # 막힘 3: 접수함 「처리」 칸
    case('접수함 「처리」 칸', '막힘', '접수함', a, '처리', ['처리됨'], ['처리'])
    # 대조: 허용 칸에 쓴 값이 시트에 들어가지 않았다면 입력 자체가 안 들어간 것이므로 막힘 사례는 「판정 불가」 (가짜 통과 방지)
    if not all(r['applied'] for r in results if r['expect'] == '허용'):
        for r in results:
            if r['expect'] == '막힘':
                r['ok'] = None
    return results


def cleanup(api, sid):
    """시험 행을 비운다(행 번호 · 다른 행은 그대로). 돌려주는 값: 비운 곳 [(탭, 행)]. 막힘 시험이 반영되었으면 그 칸도 원래대로 되돌릴 수 없으므로 표에서 FAIL 로 이미 알렸다."""
    done = []
    for tab in ('질문', '접수함'):
        rows = api.values_get(sid, tab)
        head = S.TABS[tab]
        who = head.index('접수자')
        for i, r in enumerate(rows[1:], start=2):
            if len(r) > who and str(r[who]) == MARK:
                api.values_set(sid, tab, i, [''] * len(head))
                done.append((tab, i))
    return done


def table(results):
    lines = ['| 시험 | 기대 | 브라우저 경고 | 시트에 반영 | 결과 | 사진 |', '|---|---|---|---|---|---|']
    for r in results:
        verdict = '판정 불가(입력이 안 들어감)' if r['ok'] is None else ('통과' if r['ok'] else '실패')
        lines.append(f"| {r['case']} | {r['expect']} | {'있음' if r['warned'] else '없음'} | {'됨' if r['applied'] else '안 됨'} | {verdict} | {r.get('shot', '')} |")
    return '\n'.join(lines)
