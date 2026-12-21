"""회사 작업 공간 만들기(change factory-sales-cs-live) — 가짜 구글로: 계획만 · 빈 데이터 · 예제 설정 옮김 · 다시 돌려도 같음."""
import importlib.util
import json
import os

from cscore import schema as S
from cscore.fakes import FakeDrive, FakeSheets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('create_workspace', os.path.join(ROOT, 'tools', 'create_workspace.py'))
cw = importlib.util.module_from_spec(spec); spec.loader.exec_module(cw)

GROUPS = {'factory': ['f@x.test'], 'sales': ['s@x.test'], 'cs': ['c@x.test'], 'po': ['p@x.test'], 'cs_agent': ['agent@x.test'],
          'sales_assistant': ['sa@x.test'], 'aicto': ['ai@x.test'], 'field': ['fd@x.test']}


def by_name(drive, name):
    return [i for i, f in drive.files.items() if f['name'] == name]


def test_default_is_plan_only(tmp_path, capsys):
    api, drive = FakeSheets(), FakeDrive()
    assert cw.main([], api=api, drive=drive, root=str(tmp_path)) == 0
    out = capsys.readouterr().out
    assert '계획만' in out and 'general/' in out and 'customers/' in out and '소유자만' in out
    assert api.writes() == [] and len(drive.files) == 1 and not (tmp_path / 'cs-agent.json').exists()


def test_execute_builds_empty_company_workspace(tmp_path, capsys):
    api, drive = FakeSheets(), FakeDrive()
    old = {'sheet_id': 'example-sheet', 'wiki_folder_id': 'example-wiki', 'groups': GROUPS}       # 지금의 예제 설정
    (tmp_path / 'cs-agent.json').write_text(json.dumps(old))
    g = tmp_path / 'groups.json'
    g.write_text(json.dumps(GROUPS))
    assert cw.main(['--execute', '--groups', str(g)], api=api, drive=drive, root=str(tmp_path)) == 0
    # 예제 설정은 옮겨 남고, 회사 설정이 새로 생김(0600)
    assert json.loads((tmp_path / 'cs-agent.example.json').read_text()) == old
    cfg = json.loads((tmp_path / 'cs-agent.json').read_text())
    assert cfg['workspace'] == 'company' and oct(os.stat(tmp_path / 'cs-agent.json').st_mode)[-3:] == '600'
    # 폴더: 업무 공간 / 공장 · 영업 · CS, 위키 아래 general · customers · _inbox, 영업 아래 회의록 · 음성 · 문서
    top = by_name(drive, '업무 공간')[0]
    assert {drive.files[i]['name'] for i in drive.files if drive.files[i]['parent'] == top} == {'공장', '영업', 'CS'}
    wiki = cfg['wiki_folder_id']
    assert drive.files[wiki]['name'] == 'CS 위키' and drive.files[wiki]['parent'] == cfg['folder_ids']['CS']
    kids = {f['name'] for f in drive.files.values() if f['parent'] == wiki}
    assert kids == {'index.md', 'general', 'customers', '_inbox'}
    idx = next(f for f in drive.files.values() if f['name'] == 'index.md')['revs'][-1]
    assert 'general/' in idx and 'customers/<고객ID>/' in idx and '(아직 없음)' in idx and 'updated: 1970' not in idx
    assert set(cfg['sales_folder_ids']) == {'회의록 폴더', '음성 폴더', '문서 폴더'}
    assert all(drive.files[i]['parent'] == cfg['folder_ids']['영업'] for i in cfg['sales_folder_ids'].values())
    # CS 관리: 모든 탭이 머리글뿐(씨앗 없음) · 보호가 걸림
    book = api.books[cfg['sheet_id']]
    assert book['parent'] == cfg['folder_ids']['CS'] and set(book['tabs']) == set(S.TABS)
    assert all(len(t['rows']) == 1 for t in book['tabs'].values())
    assert all(t['protections'] for t in book['tabs'].values())
    # 영업 관리: 설정과 빈 고객 원장
    sb = api.books[cfg['sales_sheet_id']]
    assert sb['parent'] == cfg['folder_ids']['영업'] and list(sb['tabs']) == ['설정', '고객', '변경기록']
    assert sb['tabs']['고객']['rows'][0][-1] == '고객 ID'
    assert len(sb['tabs']['변경기록']['rows']) == 1
    assert sb['tabs']['설정']['rows'][0] == ['항목', '값']
    assert {r[0]: r[1] for r in sb['tabs']['설정']['rows'][1:]} == cfg['sales_folder_ids']
    # 공유는 그룹 표대로(영업 비서는 CS 시트 파일만 편집). 영업 담당은 CS 폴더 전체가 아니라 시트 파일 · 일반 위키만 보기
    # (board/cs-customer-wiki-model — 고객사 폴더 customers/<CU>/ 는 그 고객 담당만)
    assert drive.perms[cfg['sheet_id']] == {'sa@x.test': '편집', 'fd@x.test': '편집', 's@x.test': '보기'}
    assert 's@x.test' not in drive.perms.get(cfg['folder_ids']['CS'], {})
    assert cfg['company_domain'] == 'x.test'
    assert '폴더 점검: 이상 없음' in capsys.readouterr().out


def test_rerun_is_idempotent(tmp_path):
    api, drive = FakeSheets(), FakeDrive()
    assert cw.main(['--execute', '--domain', 'x.test'], api=api, drive=drive, root=str(tmp_path)) == 0
    files, books = len(drive.files), len(api.books)
    cfg1 = json.loads((tmp_path / 'cs-agent.json').read_text())
    assert cw.main(['--execute', '--domain', 'x.test'], api=api, drive=drive, root=str(tmp_path)) == 0
    assert len(drive.files) == files and len(api.books) == books
    cfg2 = json.loads((tmp_path / 'cs-agent.json').read_text())
    assert {k: cfg2[k] for k in ('top_folder_id', 'sheet_id', 'wiki_folder_id', 'sales_sheet_id')} == \
           {k: cfg1[k] for k in ('top_folder_id', 'sheet_id', 'wiki_folder_id', 'sales_sheet_id')}
    assert len(api.books[cfg2['sales_sheet_id']]['tabs']['설정']['rows']) == 4      # 머리글 + 폴더 셋(두 번 적지 않음)
    assert not (tmp_path / 'cs-agent.example.json').exists()                       # 회사 설정은 옮기지 않음


def test_stops_when_both_configs_exist(tmp_path, capsys):
    (tmp_path / 'cs-agent.json').write_text(json.dumps({'sheet_id': 'a'}))
    (tmp_path / 'cs-agent.example.json').write_text(json.dumps({'sheet_id': 'b'}))
    api, drive = FakeSheets(), FakeDrive()
    assert cw.main(['--execute'], api=api, drive=drive, root=str(tmp_path)) == 2
    assert api.writes() == [] and len(drive.files) == 1
    assert json.loads((tmp_path / 'cs-agent.json').read_text()) == {'sheet_id': 'a'}


def test_no_account_addresses_or_ids_in_source():
    src = open(os.path.join(ROOT, 'tools', 'create_workspace.py'), encoding='utf-8').read()
    assert 'example.invalid' not in src and 'help@' not in src and 'private-user' not in src


def test_config_path_env(tmp_path, monkeypatch):
    from cscore import config as CFG
    (tmp_path / 'cs-agent.example.json').write_text(json.dumps({'sheet_id': 'ex'}))
    (tmp_path / 'cs-agent.json').write_text(json.dumps({'sheet_id': 'co'}))
    assert CFG.load(str(tmp_path))['sheet_id'] == 'co' and CFG.lock_name(str(tmp_path)) == 'poll.lock'
    monkeypatch.setenv('CS_AGENT_CONFIG', 'cs-agent.example.json')
    assert CFG.load(str(tmp_path))['sheet_id'] == 'ex' and CFG.lock_name(str(tmp_path)) == 'poll.cs-agent.example.lock'
