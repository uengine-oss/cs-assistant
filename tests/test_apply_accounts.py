import importlib.util
import json
import os

from cscore import layout, setup as setup_mod
from cscore.fakes import FakeDrive, FakeSheets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('toolsheet', os.path.join(ROOT, 'tools', 'sheet.py'))
sheet_tool = importlib.util.module_from_spec(spec); spec.loader.exec_module(sheet_tool)

OWNER = 'owner@x.test'
GROUPS = {'cs_agent': [OWNER], 'cs': [OWNER], 'po': [OWNER], 'aicto': ['help@x.test'], 'field': ['help@x.test'],
          'sales_assistant': ['help@x.test'], 'sales': ['help@x.test'], 'factory': ['f@x.test']}


def build(tmp_path):
    """빈 그룹으로 예제를 만든 상태(= 오늘 진짜 상태): 보호 편집자는 비고 공유는 소유자만."""
    api, drive = FakeSheets(), FakeDrive()
    p0 = layout.plan({}, '(예제)')
    top = drive.mkdir('CS 도메인 예제(예제)', None)
    ids = layout.apply(drive, p0, top)
    cs = 'CS(예제)'
    sid = setup_mod.init(api, 'CS 관리(예제)', ids[cs], {})
    drive.perms[ids[cs]] = {OWNER: '소유'}
    drive.perms[sid] = {OWNER: '소유'}
    cfg = {'sheet_id': sid, 'wiki_folder_id': ids[f'{cs}/CS 위키(예제)'], 'owner': OWNER}
    g = tmp_path / 'groups.json'
    g.write_text(json.dumps(GROUPS))
    (tmp_path / 'cs-agent.json').write_text(json.dumps(cfg))
    return api, drive, sid, ids, str(g), str(tmp_path)


def run(tmp_path, monkeypatch, api, drive, argv):
    monkeypatch.setattr(sheet_tool, 'ROOT', str(tmp_path))
    return sheet_tool.main(argv + ['--suffix', '(예제)'], api=api, drive=drive)


def test_dry_run_prints_changes_and_writes_nothing(tmp_path, monkeypatch, capsys):
    api, drive, sid, ids, g, d = build(tmp_path)
    n_calls = len(api.calls); n_drive = len(drive.calls)
    assert run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g, '--dry-run']) == 0
    out = capsys.readouterr().out
    assert '[시트 보호]' in out and '[공유]' in out and '(dry-run)' in out
    assert not any(c[0] in api.WRITE_OPS for c in api.calls[n_calls:])
    assert not any(c[0] in ('share', 'set_role') for c in drive.calls[n_drive:])


def test_apply_sets_protection_editors_and_shares_then_is_idempotent(tmp_path, monkeypatch, capsys):
    api, drive, sid, ids, g, d = build(tmp_path)
    assert run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g]) == 0
    tabs = api.books[sid]['tabs']
    intake = tabs['접수함']['protections']
    assert intake[0]['editors']['users'] == ['help@x.test']          # 요청 칸: help@ 만(소유자는 목록에서 뺌)
    assert intake[1]['editors']['users'] == []                        # 처리 칸: 소유자만
    q = tabs['질문']['protections']
    assert q[0]['editors']['users'] == ['help@x.test'] and q[1]['editors']['users'] == ['help@x.test'] and q[3]['editors']['users'] == []
    assert tabs['사이트']['protections'][0]['editors']['users'] == []
    # 공유: 시트 파일 = help@ 편집(영업 비서 · 현장 편집 > 영업 보기), CS 폴더 전체는 영업에게 주지 않고 일반 위키 폴더만 보기,
    #       소유자 본인은 공유하지 않음(board/cs-customer-wiki-model)
    assert drive.perms[sid] == {OWNER: '소유', 'help@x.test': '편집'}
    cs = ids['CS(예제)']
    assert 'help@x.test' not in drive.perms[cs] and drive.perms[cs][OWNER] == '소유'
    assert drive.perms[ids['CS(예제)/CS 위키(예제)/general']] == {'help@x.test': '보기'}
    inbox = ids['CS(예제)/CS 위키(예제)/_inbox']
    assert drive.perms[inbox] == {'help@x.test': '편집'}
    capsys.readouterr()
    n_calls, n_drive = len(api.calls), len(drive.calls)
    assert run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g]) == 0
    assert '적용 0건' in capsys.readouterr().out
    assert not any(c[0] in api.WRITE_OPS for c in api.calls[n_calls:])
    assert not any(c[0] in ('share', 'set_role') for c in drive.calls[n_drive:])


def test_role_change_and_removed_editor(tmp_path, monkeypatch, capsys):
    api, drive, sid, ids, g, d = build(tmp_path)
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g])
    gen = ids['CS(예제)/CS 위키(예제)/general']
    drive.perms[gen]['help@x.test'] = '편집'                          # 누가 일반 위키 폴더를 편집으로 올려 놓음
    tabs = api.books[sid]['tabs']
    tabs['사이트']['protections'][0]['editors']['users'] = ['help@x.test']   # 원천 탭에 help@ 가 끼어 있음
    capsys.readouterr()
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g, '--dry-run'])
    out = capsys.readouterr().out
    assert '역할 바꿈' in out and '「사이트」' in out and '뺌 1' in out
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g])
    assert drive.perms[gen]['help@x.test'] == '보기' and tabs['사이트']['protections'][0]['editors']['users'] == []


def test_old_sales_view_on_cs_folder_is_pruned_only_with_flag(tmp_path, monkeypatch, capsys):
    """옛 표대로 영업이 CS 폴더 전체를 보고 있으면 고객사 폴더까지 물려받는다 — --prune 일 때만 지운다(dry-run 에 먼저 보임)."""
    api, drive, sid, ids, g, d = build(tmp_path)
    cs = ids['CS(예제)']
    drive.perms[cs]['help@x.test'] = '보기'
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g])
    assert drive.perms[cs]['help@x.test'] == '보기' and '--prune' in capsys.readouterr().out
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g, '--prune', '--dry-run'])
    assert '지움(표에 없음)' in capsys.readouterr().out and drive.perms[cs]['help@x.test'] == '보기'
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g, '--prune'])
    assert 'help@x.test' not in drive.perms[cs]


def test_unknown_extra_share_is_reported_not_removed(tmp_path, monkeypatch, capsys):
    api, drive, sid, ids, g, d = build(tmp_path)
    drive.perms[ids['CS(예제)']]['stranger@x.test'] = '보기'
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g])
    assert 'stranger@x.test' in capsys.readouterr().out and drive.perms[ids['CS(예제)']]['stranger@x.test'] == '보기'


def test_groups_file_required(tmp_path, monkeypatch):
    api, drive, sid, ids, g, d = build(tmp_path)
    (tmp_path / 'cs-agent.json').write_text(json.dumps({'sheet_id': sid}))
    assert run(tmp_path, monkeypatch, api, drive, ['apply-accounts']) == 2


def test_stale_overlapping_protection_is_deleted_and_second_run_is_zero(tmp_path, monkeypatch, capsys):
    api, drive, sid, ids, g, d = build(tmp_path)
    # 옛 배치(M1): 질문 요청 칸이 질문ID~마감 한 범위로 있던 시트를 흉내 — 새 범위가 겹치지 않게 지워야 한다
    q = api.books[sid]['tabs']['질문']
    head = ['질문ID', '시각', '출처', '접수자', '등급', '질문', '확인', '마감']
    api._n += 1
    q['protections'].append({'range': {'sheetId': q['id'], 'startColumnIndex': 0, 'endColumnIndex': 8}, 'editors': {'users': []},
                             'description': '옛 범위', 'warningOnly': False, 'protectedRangeId': api._n})
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g, '--dry-run'])
    out = capsys.readouterr().out
    assert '옛 보호 범위 지움' in out and '보호 범위 새로 만듦' in out or '옛 보호 범위 지움' in out
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g])
    spans = sorted((p['range']['startColumnIndex'], p['range']['endColumnIndex']) for p in q['protections'])
    assert (0, 8) not in spans and spans == [(0, 6), (6, 7), (7, 8), (8, 12)]       # 겹침 없음
    capsys.readouterr()
    n = len(api.calls)
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', g])
    assert '적용 0건' in capsys.readouterr().out
    assert not any(c[0] in api.WRITE_OPS for c in api.calls[n:])


def test_inherited_share_is_not_reported_as_extra_nor_re_shared(tmp_path, monkeypatch, capsys):
    api, drive, sid, ids, g, d = build(tmp_path)
    g2 = tmp_path / 'groups2.json'
    g2.write_text(json.dumps(dict(GROUPS, po=['p@x.test'])))                 # PO 는 CS 폴더 보기 → 그 아래로 물려받음
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', str(g2)])
    capsys.readouterr()
    wiki = ids['CS(예제)/CS 위키(예제)']
    assert any(x['email'] == 'p@x.test' and x['inherited'] for x in drive.permissions(wiki))   # CS 폴더(보기)에서 물려받음
    run(tmp_path, monkeypatch, api, drive, ['apply-accounts', '--groups', str(g2), '--dry-run'])
    out = capsys.readouterr().out
    assert '표에 없는 공유' not in out and '바꿀 것 0건' in out
    assert 'p@x.test' not in drive.perms.get(wiki, {})      # 위키 폴더에 직접 공유를 새로 만들지 않음
