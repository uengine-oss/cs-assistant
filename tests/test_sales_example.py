import importlib.util
import json
import os

from cscore import layout, mirror
from cscore.fakes import FakeDrive, FakeSheets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, 'tools', name + '.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def setup_example(tmp_path):
    drive = FakeDrive()
    p = layout.plan({}, '(예제)')
    top = drive.mkdir('top', None)
    ids = layout.apply(drive, p, top)
    cfg = {'sheet_id': 'x', 'wiki_folder_id': ids['CS(예제)/CS 위키(예제)'], 'groups': {}}
    (tmp_path / 'cs-agent.example.json').write_text(json.dumps(cfg))
    return drive, ids


def test_plan_only_by_default(tmp_path, capsys):
    m = load('create_sales_example')
    api, drive = FakeSheets(), FakeDrive()
    assert m.main([], api=api, drive=drive, out_dir=str(tmp_path)) == 0
    assert '(계획만' in capsys.readouterr().out and api.writes() == []


def test_execute_creates_virtual_sales_sheet_in_sales_folder(tmp_path):
    m = load('create_sales_example')
    drive, ids = setup_example(tmp_path)
    api = FakeSheets()
    assert m.main(['--execute'], api=api, drive=drive, out_dir=str(tmp_path)) == 0
    sid = json.loads((tmp_path / 'cs-agent.example.json').read_text())['sales_sheet_id']
    assert api.books[sid]['parent'] == ids['영업(예제)'] and list(api.books[sid]['tabs']) == ['고객', '이슈']
    head, rs = mirror.table(api, sid, '이슈')
    assert head[7:] == ['이슈 ID', '고객 ID', '영업기회 ID', 'change', '개발 상태'] and [r['이슈 ID'] for _, r in rs] == ['IS-0101', 'IS-0102', 'IS-0103']
    assert all('(가상)' in r['고객명'] for _, r in rs)


def test_seed_customers_match_cs_example_customers():
    seed = json.load(open(os.path.join(ROOT, 'seed', 'sales-sheet.json'), encoding='utf-8'))
    cs = json.load(open(os.path.join(ROOT, 'seed', 'sheet.json'), encoding='utf-8'))
    assert {(c['고객 ID'], c['고객명']) for c in seed['고객']} == {(c['고객ID'], c['고객명']) for c in cs['고객거울']}


def test_cs_in_skips_release_mirror_when_factory_tab_missing(api, tool, capsys, monkeypatch, tmp_path):
    m = load('mirror')
    monkeypatch.setattr(m, 'ROOT', str(tmp_path))
    sales = FakeSheets()
    sc = load('create_sales_example')
    (tmp_path / 'cs-agent.json').write_text(json.dumps({'wiki_folder_id': 'w', 'groups': {}}))
    ssid = sales.create_spreadsheet('영업')
    for tab, head in sc.HEADS.items():
        sales._add_tab(ssid, tab)
        sales.values_append(ssid, tab, [head] + [[it.get(h, '') for h in head] for it in json.load(open(os.path.join(ROOT, 'seed', 'sales-sheet.json'), encoding='utf-8'))[tab]])
    fact = FakeSheets()
    fsid = fact.create_spreadsheet('공장(릴리즈 탭 없음)')
    before = tool.rows('릴리즈거울')[1]
    assert m.main(['cs-in', '--sheet', tool.sid, '--sales-sheet', ssid, '--factory-sheet', fsid], cs_api=api, sales_api=sales, factory_api=fact) == 0
    out = capsys.readouterr().out
    assert '릴리즈거울: 건너뜀' in out and '이슈거울: 3행으로 맞춤' in out
    assert tool.rows('릴리즈거울')[1] == before                  # 릴리즈 거울은 그대로
