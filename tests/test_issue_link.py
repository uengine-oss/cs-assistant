import importlib.util
import json
import os

import pytest

from cscore import devsend, mirror, schema as S
from cscore.fakes import FakeSheets
from cscore.poller import Poller
from cscore.sheet import SheetTool

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'tools', name + '.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


SALES_ISSUE_HEAD = ['등록일', '고객명', '이슈', '구분', '담당', '상태', '출처', '이슈 ID', '고객 ID', '영업기회 ID', 'change', '개발 상태']


def sales_book(api):
    sid = api.create_spreadsheet('영업(시험)')
    api.values_set(sid, 'Sheet1', 1, ['x'])
    for tab, head, rows in [
        ('고객', ['고객명', '업종', '지역', '담당 영업', '고객 ID'], [['가나정밀(가상)', '제조', '경기', '영업B', 'CU-0101'], ['이름만있음', '제조', '', '', '']]),
        ('이슈', SALES_ISSUE_HEAD, [['2026-12-01', '가나정밀(가상)', '모바일에서 문서가 안 열려요', '기술', '영업B', '열림', '전화', 'IS-0123', 'CU-0101', '', '', ''],
                                  ['2026-12-02', '가나정밀(가상)', '견적 문의', '영업', '영업B', '열림', '전화', 'IS-0124', 'CU-0101', '', '', '']]),
    ]:
        api._add_tab(sid, tab)
        api.values_append(sid, tab, [head] + rows)
    return sid


# ---- 이슈ID: 접수함 → 지원이력 ----
def add_inbox(remote, **kw):
    row = dict(접수자='영업비서', 사이트ID='ST-0001', 날짜='2026-12-21', 증상='문서 열림 오류', 원인='', 조치='캐시 삭제', 판='4.2')
    row.update(kw)
    return remote.add('접수함', row)


def test_issue_id_travels_from_intake_to_support_history(tool, remote):
    add_inbox(remote, 이슈ID='IS-0123')
    Poller(tool).poll_inbox()
    sp = [r for _, r in tool.rows('지원이력')[1] if r['증상'] == '문서 열림 오류'][0]
    assert sp['이슈ID'] == 'IS-0123' and sp['지원ID'].startswith('SP-')


def test_bad_issue_id_is_blanked_with_warning(tool, remote):
    add_inbox(remote, 이슈ID='IS-12')                       # 원격 덧붙이기에서 이미 비움
    assert tool.rows('접수함')[1][0][1]['이슈ID'] == ''
    res = tool.add('지원이력', dict(사이트ID='ST-0001', 날짜='2026-12-21', 증상='a', 조치='b', 출처='전화', 이슈ID='이슈 123'))
    assert any('꼴 아님' in w for w in res['warnings'])
    assert [r for _, r in tool.rows('지원이력')[1] if r['증상'] == 'a'][0]['이슈ID'] == ''


def test_issue_not_in_mirror_warns_but_registers(tool):
    res = tool.add('지원이력', dict(사이트ID='ST-0001', 날짜='2026-12-21', 증상='c', 조치='d', 출처='전화', 이슈ID='IS-0999'))
    assert any('이슈거울' in w for w in res['warnings'])
    assert [r for _, r in tool.rows('지원이력')[1] if r['증상'] == 'c'][0]['이슈ID'] == 'IS-0999'


def test_one_issue_many_histories(tool):
    for k in range(2):
        tool.add('지원이력', dict(사이트ID='ST-0001', 날짜='2026-12-2%d' % k, 증상=f'증상{k}', 조치=f'조치{k}', 출처='전화', 이슈ID='IS-0123'))
    st = mirror.cs_status_by_issue(tool.api, tool.sid)['IS-0123']
    assert st['n'] == 2 and len(st['ids']) == 2 and st['latest'] == st['ids'][-1]


# ---- CS 쪽 거울 ----
def test_cs_in_mirrors_are_idempotent_and_read_only_on_sales(api, tool):
    sales = FakeSheets()
    ssid = sales_book(sales)
    n_before = len(sales.calls)
    assert mirror.sync_issues(api, tool.sid, sales, ssid, 't1') == 2
    assert mirror.sync_customers(api, tool.sid, sales, ssid, 't1') == 1          # 고객 ID 없는 행은 안 비춤
    rows = tool.rows('이슈거울')[1]
    assert rows[0][1]['이슈ID'] == 'IS-0123' and rows[0][1]['고객ID'] == 'CU-0101'
    n = len(api.calls)
    assert mirror.sync_issues(api, tool.sid, sales, ssid, 't2') == 0              # 같으면 쓰기 0
    assert not any(c[0] in api.WRITE_OPS for c in api.calls[n:])
    assert not any(c[0] in sales.WRITE_OPS for c in sales.calls[n_before:])       # 영업 시트에는 아무것도 쓰지 않음


def test_contract_mirror_reads_sales_contract_tab_and_skips_when_absent(api, tool):
    sales = FakeSheets()
    ssid = sales.create_spreadsheet('영업')
    assert mirror.sync_contracts(api, tool.sid, sales, ssid, 't') is None             # 「계약」 탭 없음 — 건너뜀
    before = tool.rows('계약거울')[1]
    sales._add_tab(ssid, '계약')
    sales.values_append(ssid, '계약', [['고객명', '계약명', '제품', '계약금액(원)', '계약일', '검수일', '무상 종료일', '유지보수 금액(원/년)', '고객 ID', '유지보수 종료일'],
                                      ['가나(가상)', '구축', 'MES', '100', '2025-01-01', '2025-03-01', '2026-02-28', '10', 'CU-0101', '2027-02-28'],
                                      ['이름만(가상)', '구축', 'MES', '1', '', '', '', '', '', '']])
    assert before and mirror.sync_contracts(api, tool.sid, sales, ssid, 't') == 1
    r = tool.rows('계약거울')[1][0][1]
    assert r['고객ID'] == 'CU-0101' and r['유지보수 종료일'] == '2027-02-28' and r['지원 등급'] == '' and '계약금액(원)' not in r
    assert mirror.sync_contracts(api, tool.sid, sales, ssid, 't2') == 0                  # 같으면 쓰기 0


# ---- 영업 쪽 거울 ----
def test_sales_out_plan_then_apply_then_idempotent(api, tool):
    for k in range(2):
        tool.add('지원이력', dict(사이트ID='ST-0001', 날짜='2026-12-2%d' % k, 증상=f'비밀증상{k}', 조치=f'비밀조치{k}', 출처='전화', 이슈ID='IS-0123'))
    sales = FakeSheets()
    ssid = sales_book(sales)
    plan = mirror.compute_sales_updates(api, tool.sid, sales, ssid, 'T')
    assert plan['add_columns'] == mirror.SALES_MIRROR_COLS and [u[0] for u in plan['updates']] == [2]      # IS-0124 는 CS 이력 없음
    w = sales.writes()
    assert mirror.apply_sales_updates(sales, ssid, plan) == 1
    t = {r['이슈 ID']: r for _, r in mirror.table(sales, ssid, '이슈')[1]}
    assert t['IS-0123']['CS 이력'].count('SP-') == 2 and '이력 2건' in t['IS-0123']['CS 요약'] and t['IS-0123']['CS 상태'] == '접수'
    assert t['IS-0124']['CS 요약'] == ''
    # 증상 · 조치 글은 영업 장부에 가지 않는다
    assert '비밀증상' not in json.dumps(sales.books[ssid]['tabs']['이슈']['rows'], ensure_ascii=False)
    again = mirror.compute_sales_updates(api, tool.sid, sales, ssid, 'T2')
    assert again == {'add_columns': [], 'updates': []}
    # 상태가 바뀌면 그 행만 갱신
    tool.update('지원이력', tool.rows('지원이력')[1][-1][0], {'처리상태': '해결'})
    up = mirror.compute_sales_updates(api, tool.sid, sales, ssid, 'T3')
    assert [u[0] for u in up['updates']] == [2] and up['updates'][0][1]['CS 상태'] == '해결'


def test_sales_out_without_issue_id_column_fails_clearly(api, tool):
    sales = FakeSheets()
    ssid = sales.create_spreadsheet('옛 영업')
    sales._add_tab(ssid, '이슈')
    sales.values_append(ssid, '이슈', [['등록일', '고객명', '이슈']])
    with pytest.raises(ValueError, match='이슈 ID'):
        mirror.compute_sales_updates(api, tool.sid, sales, ssid, 'T')


def test_mirror_cli_dry_run_and_execute(api, tool, capsys, monkeypatch, tmp_path):
    m = load('mirror')
    monkeypatch.setattr(m, 'ROOT', str(tmp_path))
    sales = FakeSheets()
    ssid = sales_book(sales)
    tool.add('지원이력', dict(사이트ID='ST-0001', 날짜='2026-12-21', 증상='x', 조치='y', 출처='전화', 이슈ID='IS-0123'))
    assert m.main(['sales-out', '--sheet', tool.sid, '--sales-sheet', ssid], cs_api=api, sales_api=sales, factory_api=sales) == 0
    assert '(계획만)' in capsys.readouterr().out and sales.writes() == [c for c in sales.writes()] and not [c for c in sales.calls if c[0] == 'values_set' and c[1][0] == ssid and c[1][1] == '이슈']
    assert m.main(['sales-out', '--sheet', tool.sid, '--sales-sheet', ssid, '--execute'], cs_api=api, sales_api=sales, factory_api=sales) == 0
    assert '쓴 행: 1' in capsys.readouterr().out


def test_release_mirror_from_factory_tab(api, tool):
    fact = FakeSheets()
    fsid = fact.create_spreadsheet('공장(시험)')
    fact._add_tab(fsid, '릴리즈')
    fact.values_append(fsid, '릴리즈', [['제품', '판', '릴리즈 날짜', 'change', '요약', '이동 주의', '바뀐 때'],
                                      ['제품A', '4.3', '2026-12-20', 'a/x', '4.3 올리기', 'DB 잠금', 'u']])
    assert mirror.sync_releases(api, tool.sid, fact, fsid, 't') == 1
    r = [x for _, x in tool.rows('릴리즈거울')[1] if x['판'] == '4.3'][0]
    assert r['요약'] == '제품A — 4.3 올리기' and r['이동 주의'] == 'DB 잠금' and r['연결 change'] == 'a/x'
    assert not any(c[0] in fact.WRITE_OPS for c in fact.calls[3:])


# ---- 개발로 보내기 ----
def test_devsend_plan_builds_propose_with_site_and_blocks_names(api, tool):
    sales = FakeSheets()
    ssid = sales_book(sales)
    mirror.sync_customers(api, tool.sid, sales, ssid, 't')
    p = devsend.plan(tool, 'ST-0001', '야간 배치가 잠금을 잡아 4.3 올리기가 멈춘다. 잠금을 피하게 고쳐 달라.', issue='IS-0123', agent_email='agent@x.test', now_iso='2026-12-21T10:00:00+09:00')
    assert p['row'][1:4] == ['agent@x.test', 'auto', 'propose']
    assert p['body'].startswith('review=none\n\n') and p['body'].endswith('연결:\n- 고객=CU-0101 사이트=ST-0001 이슈=IS-0123 유형=개발')
    with pytest.raises(devsend.DevSendError, match='이름'):
        devsend.plan(tool, 'ST-0001', '가나정밀(가상) 공장의 배치 문제', agent_email='a@x.test')       # 고객 이름 글자 그대로
    with pytest.raises(devsend.DevSendError, match='사이트가 없'):
        devsend.plan(tool, 'ST-9999', '글', agent_email='a@x.test')
    with pytest.raises(devsend.DevSendError, match='꼴'):
        devsend.plan(tool, 'XX-1', '글', agent_email='a@x.test')
    with pytest.raises(devsend.DevSendError, match='메일'):
        devsend.plan(tool, 'ST-0001', '글')


def test_devsend_appends_only_to_sales_events_tab_and_logs(api, tool):
    fact = FakeSheets()
    fsid = fact.create_spreadsheet('공장')
    fact._add_tab(fsid, '영업 받은 사건')
    fact.values_append(fsid, '영업 받은 사건', [['시각', '누가', 'key', '종류', '글', '처리 시각', '처리 결과']])
    p = devsend.plan(tool, 'ST-0001', '잠금 문제를 고쳐 달라', agent_email='a@x.test', now_iso='T')
    n = devsend.send(fact, fsid, tool, p)
    assert n == 2 and fact.values_get(fsid, '영업 받은 사건')[1][3] == 'propose'
    assert {c[1][1] for c in fact.calls if c[0] in fact.WRITE_OPS and c[0] != 'create_spreadsheet'} <= {'영업 받은 사건', 'Sheet1'}
    last = tool.rows('변경기록')[1][-1][1]
    assert last['탭'] == '개발로 보내기' and last['행'] == 'ST-0001'


def test_send_dev_cli_default_is_plan_only(api, tool, capsys, monkeypatch, tmp_path):
    m = load('send_dev')
    (tmp_path / 'cs-agent.json').write_text(json.dumps({'sheet_id': tool.sid, 'agent_email': 'a@x.test', 'factory_sheet_id': 'F'}))
    monkeypatch.setattr(m, 'ROOT', str(tmp_path))
    fact = FakeSheets()
    assert m.main(['ST-0001', '--text', '잠금 문제를 고쳐 달라'], cs_api=api, factory_api=fact) == 0
    assert '(계획만' in capsys.readouterr().out and fact.writes() == []


def test_devsend_sender_cell_is_plain_mail_string(api, tool):
    """보낸 사람 칸은 메일 꼴의 문자열이어야 한다 — dict 의 repr 이 들어가 공장이 「역할 없음」으로 거절한 결함(2026-12-20)."""
    from cscore import google as G
    assert G.account_email({'email': 'Agent@X.test', 'name': '가상'}) == 'agent@x.test'
    assert G.account_email('A@x.test') == 'a@x.test' and G.account_email(None) == '' and G.account_email({'name': 'x'}) == ''
    for bad in ("{'email': 'a@x.test'}", {'email': 'a@x.test'}, 'no-at-sign'):
        with pytest.raises(devsend.DevSendError, match='메일'):
            devsend.plan(tool, 'ST-0001', '글', agent_email=bad)
    p = devsend.plan(tool, 'ST-0001', '잠금을 피하게 고쳐 달라.', agent_email='agent@x.test', now_iso='2026-12-21T10:00:00+09:00')
    assert isinstance(p['row'][1], str) and '@' in p['row'][1] and not p['row'][1].startswith('{')
