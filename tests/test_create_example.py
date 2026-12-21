import importlib.util
import json
import os

from cscore.fakes import FakeDrive, FakeSheets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('create_example', os.path.join(ROOT, 'tools', 'create_example.py'))
ce = importlib.util.module_from_spec(spec); spec.loader.exec_module(ce)

GROUPS = {'factory': ['f@x.test'], 'sales': ['s@x.test'], 'cs': ['c@x.test'], 'po': ['p@x.test'], 'cs_agent': ['agent@x.test'],
          'sales_assistant': ['sa@x.test'], 'aicto': ['ai@x.test'], 'field': ['fd@x.test']}


def groups_file(tmp_path):
    p = tmp_path / 'groups.json'
    p.write_text(json.dumps(GROUPS))
    return str(p)


def test_default_is_plan_only(tmp_path, capsys):
    api, drive = FakeSheets(), FakeDrive()
    assert ce.main(['--groups', groups_file(tmp_path)], api=api, drive=drive) == 0
    assert '계획만' in capsys.readouterr().out
    assert api.writes() == [] and [c for c in drive.calls if c[0] in ('share', 'create_file')] == []
    assert len(drive.files) == 1                          # root 하나뿐(폴더를 만들지 않음)


def test_execute_builds_folders_sheet_wiki_and_shares(tmp_path, capsys):
    api, drive = FakeSheets(), FakeDrive()
    assert ce.main(['--groups', groups_file(tmp_path), '--execute'], api=api, drive=drive, out_dir=str(tmp_path)) == 0
    names = {f['name'] for f in drive.files.values()}
    assert {'공장(예제)', '영업(예제)', 'CS(예제)', 'CS 위키(예제)'} <= names
    cfg = json.loads((tmp_path / 'cs-agent.example.json').read_text())
    assert cfg['sheet_id'] and cfg['wiki_folder_id']
    assert oct(os.stat(tmp_path / 'cs-agent.example.json').st_mode)[-3:] == '600'
    # 영업 비서는 시트 파일에만 편집, 영업 담당 개인은 시트 파일 · 일반 위키 보기만(CS 폴더 전체는 보지 않음 — 고객사 폴더가 물려받지 않게)
    assert drive.perms[cfg['sheet_id']] == {'sa@x.test': '편집', 'fd@x.test': '편집', 's@x.test': '보기'}
    cs_folder = next(i for i, f in drive.files.items() if f['name'] == 'CS(예제)')
    assert 's@x.test' not in drive.perms[cs_folder] and 'sa@x.test' not in drive.perms[cs_folder]
    general = next(i for i, f in drive.files.items() if f['name'] == 'general' and f['mime'].endswith('folder'))
    assert drive.perms[general] == {'s@x.test': '보기'}
    assert drive.perms[cs_folder]['c@x.test'] == '보기' and drive.perms[cs_folder]['agent@x.test'] == '편집'
    # 위키 문서가 폴더 안에 올라감
    assert any(f['mime'] == 'text/markdown' for f in drive.files.values())
    assert '폴더 점검: 이상 없음' in capsys.readouterr().out


def test_no_account_addresses_in_source():
    src = open(os.path.join(ROOT, 'tools', 'create_example.py'), encoding='utf-8').read()
    assert 'example.invalid' not in src and 'help@' not in src and 'private-user' not in src


def test_intake_range_editors_include_sales_assistant():
    from cscore import schema as S
    assert 'sales_assistant' in S.PROTECTION['접수함'][0][2] and 'sales_assistant' not in S.PROTECTION['접수함'][1][2]
    assert all('sales_assistant' not in r[2] for t, rs in S.PROTECTION.items() if t != '접수함' for r in rs)
