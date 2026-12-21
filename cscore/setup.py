"""시트 만들기 · 올리기(init · migrate) · 씨앗 — 탭 · 머리글 · 드롭다운 · 보호 배치를 형식대로 맞춘다.

migrate 는 멱등이다: 빠진 탭 · 빠진 칸(끝에 덧붙임) · 빠진 드롭다운 · 빠진 보호만 더하고, 있는 값은 건드리지 않는다.
머리글 순서가 어긋난 탭은 고치지 않고 보고만 한다(칸을 옮기면 값이 뒤섞이므로 사람이 판단).
구글 계정에 쓰는 일이라 진짜 실행은 사용자 승인 뒤에 한다(예제 폴더 — A-1220-16).
"""
from __future__ import annotations

import json

from . import schema as S
from .sheet import support_fp


def _default_tab(api, sid, meta):
    """비어 있는 기본 탭의 이름(첫 탭 · 값 없음 · 우리 배치에 없는 이름) — 로케일마다 이름이 다르다(Sheet1 · 시트1 …). 없으면 ''."""
    sheets = meta['sheets']
    if not sheets or sheets[0]['title'] in S.TABS:
        return ''
    first = sheets[0]['title']
    return first if not any(any(str(c).strip() for c in r) for r in (api.values_get(sid, first) or [])) else ''


def plan(api, sid):
    """바꿀 것 목록(읽기만). {'add_tabs': [...], 'add_columns': {탭: [칸]}, 'mismatch': {탭: (있는 머리글, 형식)}}."""
    meta = api.get_meta(sid)
    have = {s['title']: s for s in meta['sheets']}
    out = {'add_tabs': [], 'add_columns': {}, 'mismatch': {}, 'unused_default_tab': _default_tab(api, sid, meta)}
    for tab, head in S.TABS.items():
        if tab not in have:
            out['add_tabs'].append(tab)
            continue
        cur = [str(h).strip() for h in (api.values_get(sid, tab) or [[]])[0]]
        if cur == head:
            continue
        if cur == head[:len(cur)]:
            out['add_columns'][tab] = head[len(cur):]
        else:
            out['mismatch'][tab] = (cur, head)
    return out


def _validation_request(sheet_id, col_index, values):
    return {'setDataValidation': {
        'range': {'sheetId': sheet_id, 'startRowIndex': 1, 'startColumnIndex': col_index, 'endColumnIndex': col_index + 1},
        'rule': {'condition': {'type': 'ONE_OF_LIST', 'values': [{'userEnteredValue': v} for v in values]},
                 'strict': True, 'showCustomUi': True}}}


def _protect_requests(sheet_id, tab, accounts):
    """탭의 칸 묶음마다 보호 범위 하나 — 편집자는 역할의 계정만. 읽기 전용 계정은 어디에도 넣지 않는다(보기만)."""
    reqs = []
    for start, end, roles in S.PROTECTION[tab]:
        s, e = S.column_range(tab, start, end)
        editors = [accounts[r] for r in roles if accounts.get(r)]
        reqs.append({'addProtectedRange': {'protectedRange': {
            'range': {'sheetId': sheet_id, 'startColumnIndex': s - 1, 'endColumnIndex': e},
            'description': f'{tab} {start}~{end or S.TABS[tab][-1]} — 편집: {"·".join(roles)}',
            'warningOnly': False, 'editors': {'users': editors}}}})
    return reqs


def init(api, title='CS 관리', parent_id=None, accounts=None):
    """새 시트를 만든다(처음 한 번). 돌려주는 값: sheet_id."""
    sid = api.create_spreadsheet(title, parent_id)
    migrate(api, sid, accounts=accounts)
    return sid


def migrate(api, sid, accounts=None, dry_run=False):
    """있는 시트를 지금 형식으로. 돌려주는 값: 한 일(또는 dry_run 이면 할 일)의 글 목록."""
    accounts = accounts or {}
    p = plan(api, sid)
    done = []
    meta = api.get_meta(sid)
    have = {s['title']: s for s in meta['sheets']}
    if p['mismatch']:
        for tab, (cur, head) in p['mismatch'].items():
            done.append(f'주의: 「{tab}」 머리글이 형식과 달라 건드리지 않았습니다 — 있는 것 {cur}')
    if dry_run:
        return [f'탭 추가: {t}' for t in p['add_tabs']] + [f'칸 추가 {t}: {c}' for t, c in p['add_columns'].items()] + done
    if p['add_tabs']:
        api.batch_update(sid, [{'addSheet': {'properties': {'title': t}}} for t in p['add_tabs']])
        meta = api.get_meta(sid)
        have = {s['title']: s for s in meta['sheets']}
    for tab in p['add_tabs']:
        api.values_set(sid, tab, 1, S.TABS[tab])
        done.append(f'탭 추가: {tab}')
    for tab, cols in p['add_columns'].items():
        api.values_set(sid, tab, 1, S.TABS[tab])
        done.append(f'칸 추가 {tab}: {cols}')
    dflt = p['unused_default_tab']
    if dflt and dflt in have and len(have) > 1:
        api.batch_update(sid, [{'deleteSheet': {'sheetId': have[dflt]['sheetId']}}])
        done.append(f'빈 기본 탭({dflt}) 지움')
    meta = api.get_meta(sid)
    have = {s['title']: s for s in meta['sheets']}
    reqs = []
    for tab, head in S.TABS.items():
        if tab in p['mismatch']:
            continue
        s = have[tab]
        if s.get('frozen', 0) < 1:
            reqs.append({'updateSheetProperties': {'properties': {'sheetId': s['sheetId'], 'gridProperties': {'frozenRowCount': 1}},
                                                   'fields': 'gridProperties.frozenRowCount'}})
        have_cols = {v['startColumnIndex'] for v in s.get('validations', [])}
        for col, values in S.VALIDATION.get(tab, {}).items():
            idx = head.index(col)
            if idx not in have_cols:
                reqs.append(_validation_request(s['sheetId'], idx, values))
        if not s.get('protectedRanges'):
            reqs.extend(_protect_requests(s['sheetId'], tab, accounts))
    stale = []
    if not dry_run:                                                    # 옛 배치의 겹치는 보호 범위는 지우고, 지운 자리(열이 늘어난 탭)는 새 범위로 채운다 — 보호가 빈 틈을 남기지 않게
        for x in diff_accounts(api, sid, accounts):
            if x['op'] == 'delete':
                stale.append(x)
                reqs.append({'deleteProtectedRange': {'protectedRangeId': x['id']}})
            elif x['op'] == 'add' and have.get(x['tab'], {}).get('protectedRanges'):      # (보호가 아직 없는 탭은 위에서 이미 만듦)
                reqs.append({'addProtectedRange': {'protectedRange': {
                    'range': {'sheetId': x['sheetId'], 'startColumnIndex': x['start'], 'endColumnIndex': x['end']},
                    'description': x['desc'], 'warningOnly': False, 'editors': {'users': x['editors']}}}})
    if reqs:
        api.batch_update(sid, reqs)
        done.append(f'형식 맞춤: 고정 행 · 드롭다운 · 보호 범위 요청 {len(reqs)}건' + (f'(옛 보호 범위 {len(stale)}개 지움)' if stale else ''))
    return done


def seed(api, sid, data_path):
    """가상 예제 데이터(JSON: {탭: [{칸: 값}]})를 빈 탭에만 쓴다. ID 는 데이터에 적힌 대로(예제 고정)."""
    data = json.load(open(data_path, encoding='utf-8'))
    done = []
    for tab, items in data.items():
        if tab not in S.TABS:
            raise ValueError(f'형식에 없는 탭: {tab}')
        if len(api.values_get(sid, tab)) > 1:
            done.append(f'건너뜀(이미 데이터 있음): {tab}')
            continue
        head = S.TABS[tab]
        bad = {k for it in items for k in it if k not in head}
        if bad:
            raise ValueError(f'「{tab}」 에 없는 칸: {sorted(bad)}')
        if tab == '지원이력':
            for it in items:
                it.setdefault('지문', support_fp(it['사이트ID'], it['날짜'], it['증상'], it['조치'], it.get('정정 대상', '')))
        api.values_append(sid, tab, [[it.get(h, '') for h in head] for it in items])
        done.append(f'씨앗: {tab} {len(items)}행')
    return done


def accounts_from_groups(groups):
    """그룹 파일 → 시트 보호에 쓰는 역할별 계정 하나씩(cs 는 오케스트레이터 계정)."""
    def first(g):
        v = groups.get(g, [])
        return v if isinstance(v, str) else (v[0] if v else '')
    return {'cs': first('cs_agent') or first('cs'), 'aicto': first('aicto'), 'field': first('field'),
            'sales_assistant': first('sales_assistant')}


def diff_accounts(api, sid, accounts, owner=''):
    """이미 있는 시트의 보호 범위 편집자를 형식(schema.PROTECTION)에 맞추려면 할 일(읽기만).

    범위는 열 구간으로 맞춘다. 소유자는 늘 편집할 수 있으므로 비교에서 뺀다(공유 · 보호 목록에 넣지도 않는다).
    돌려주는 값: [{'op': 'add'|'update', 'tab', 'sheetId', 'start', 'end', 'editors': [...], 'id': 보호범위ID, 'why'}]
    """
    meta = api.get_meta(sid)
    have = {s['title']: s for s in meta['sheets']}
    out = []
    for tab, ranges in S.PROTECTION.items():
        if tab not in have:
            continue
        sheet = have[tab]
        wanted = {(S.column_range(tab, st, en)[0] - 1, S.column_range(tab, st, en)[1]) for st, en, _ in ranges}
        seen = set()
        for p in sheet.get('protectedRanges', []):        # 지금 배치에 없는 옛 범위 · 같은 구간의 중복(겹치면 모든 범위가 허용해야 써지므로 지운다)
            r = p.get('range', {})
            span = (r.get('startColumnIndex', 0), r.get('endColumnIndex'))
            if span not in wanted or span in seen:
                out.append({'op': 'delete', 'tab': tab, 'id': p['protectedRangeId'],
                            'why': f'「{tab}」 {"중복" if span in wanted else "옛"} 보호 범위 지움(열 {span[0]}~{span[1]})'})
            else:
                seen.add(span)
        for start, end, roles in ranges:
            s, e = S.column_range(tab, start, end)
            want = sorted({accounts[r] for r in roles if accounts.get(r)} - {owner})
            dup_ids = {x['id'] for x in out if x['op'] == 'delete'}
            cur = next((p for p in sheet.get('protectedRanges', []) if p['protectedRangeId'] not in dup_ids
                        and p.get('range', {}).get('startColumnIndex') == s - 1 and p['range'].get('endColumnIndex') == e), None)
            if cur is None:
                out.append({'op': 'add', 'tab': tab, 'sheetId': sheet['sheetId'], 'start': s - 1, 'end': e, 'editors': want,
                            'desc': f'{tab} {start}~{end or S.TABS[tab][-1]} — 편집: {"·".join(roles)}',
                            'why': f'「{tab}」 {start}~{end or S.TABS[tab][-1]} 보호 범위 새로 만듦'})
                continue
            have_ed = sorted(set(cur.get('editors', {}).get('users', [])) - {owner})
            if have_ed != want:
                out.append({'op': 'update', 'tab': tab, 'id': cur['protectedRangeId'], 'editors': want, 'have': have_ed,
                            'why': f'「{tab}」 {start}~{end or S.TABS[tab][-1]} 편집자 {len(have_ed)}명 → {len(want)}명(더함 {len(set(want)-set(have_ed))} · 뺌 {len(set(have_ed)-set(want))})'})
    return out


def apply_accounts(api, sid, accounts, owner='', dry_run=False):
    """보호 범위 편집자를 계정에 맞춘다(멱등 — 두 번째는 할 일 0). 돌려주는 값: 한 일 (또는 dry_run 이면 할 일) 설명 글 목록."""
    acts = diff_accounts(api, sid, accounts, owner)
    if acts and not dry_run:
        reqs = []
        for a in sorted(acts, key=lambda x: x['op'] != 'delete'):          # 옛 범위부터 지운다
            if a['op'] == 'delete':
                reqs.append({'deleteProtectedRange': {'protectedRangeId': a['id']}})
            elif a['op'] == 'add':
                reqs.append({'addProtectedRange': {'protectedRange': {
                    'range': {'sheetId': a['sheetId'], 'startColumnIndex': a['start'], 'endColumnIndex': a['end']},
                    'description': a['desc'], 'warningOnly': False, 'editors': {'users': a['editors']}}}})
            else:
                reqs.append({'updateProtectedRange': {'protectedRange': {'protectedRangeId': a['id'], 'editors': {'users': a['editors']}},
                                                      'fields': 'editors'}})
        api.batch_update(sid, reqs)
    return [a['why'] for a in acts]
