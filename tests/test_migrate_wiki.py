"""옛 꼴 위키 → 고객사 전용 / 일반 옮기기(board/cs-customer-wiki-model) — 가짜 시트 · 로컬 폴더 · 가짜 드라이브."""
import importlib.util
import json
import os
import shutil
from pathlib import Path

import pytest

from conftest import ROOT, SEED_WIKI
from cscore import frontmatter as FM
from cscore import lint as LINT
from cscore import migrate_wiki as MW
from cscore import scope as SC
from cscore import setup as setup_mod
from cscore.drive import DriveWikiStore, sync
from cscore.fakes import FakeDrive, FakeSheets
from cscore.sheet import SheetTool
from cscore.store import LocalWikiStore

V1_WIKI = ROOT / 'tests' / 'fixtures' / 'wiki_v1'
V1_SHEET = ROOT / 'tests' / 'fixtures' / 'sheet_v1.json'
TODAY = '2026-12-20'


def v1(tmp_path):
    api = FakeSheets()
    sid = setup_mod.init(api, 'CS 관리(시험)', None, {})
    setup_mod.seed(api, sid, V1_SHEET)
    root = tmp_path / 'wiki'
    shutil.copytree(V1_WIKI, root)
    return api, sid, SheetTool(api, sid, who='migrate'), LocalWikiStore(root), root


def docs_of(root):
    root = Path(root)
    return {str(p.relative_to(root)): p.read_text(encoding='utf-8') for p in root.rglob('*.md')
            if '.history' not in p.parts and p.name not in ('README.md', 'index.md', 'map.md')}


def test_plan_writes_nothing_and_lists_moves(tmp_path):
    api, sid, tool, store, root = v1(tmp_path)
    before = docs_of(root)
    n = len(api.writes())
    p = MW.plan(store, tool, api, sid)
    assert docs_of(root) == before and len(api.writes()) == n
    moves = {m['from']: m['to'] for m in p.moves}
    assert moves['sites/ST-0003.md'] == 'customers/CU-0102/sites/ST-0003.md'
    assert moves['cases/case-st0001-backup-disk.md'] == 'customers/CU-0101/cases/case-st0001-backup-disk.md'
    assert moves['playbooks/db-schema-upgrade.md'] == 'general/playbooks/db-schema-upgrade.md'
    assert moves['releases/4.3.md'] == 'general/releases/4.3.md'
    assert not any(k.startswith('_inbox/') for k in moves) and not p.unresolved
    assert [d['path'] for d in p.new_docs] == ['customers/CU-0101/customer.md', 'customers/CU-0102/customer.md']
    hist = [a['values'] for a in p.sheet if a['tab'] == '설치이력']
    assert {(h['사이트ID'], h['판'], h['종류'], h.get('지원ID', '')) for h in hist} == {
        ('ST-0001', '4.2', '판 올림', 'SP-0002'), ('ST-0002', '4.1', '신규 설치', ''), ('ST-0003', '4.2', '판 올림', 'SP-0001')}


def test_execute_reproduces_new_seed_and_is_idempotent(tmp_path):
    api, sid, tool, store, root = v1(tmp_path)
    p = MW.plan(store, tool, api, sid)
    done = MW.execute(p, store, tool, api, sid, who='migrate', today=TODAY)
    assert any(x.startswith('옮김: sites/ST-0003.md') for x in done)
    assert docs_of(root) == docs_of(SEED_WIKI)                       # 옮긴 결과 = 저장소의 새 씨앗(seed/wiki)
    again = MW.plan(store, tool, api, sid)
    assert again.empty(), MW.report(again)
    n = len(api.writes())
    assert MW.execute(again, store, tool, api, sid, today=TODAY) == []          # 두 번째는 쓰기 0
    assert len(api.writes()) == n
    idx = SC.SheetIndex.from_tool(tool)
    rep = LINT.lint(store, known_sites=set(idx.site_customer), sheet_index=idx, stale_days=10000)
    assert rep['ok'], rep['errors']
    site = {r['사이트ID']: r for _, r in tool.rows('사이트')[1]}
    assert site['ST-0003']['위키 문서'] == 'customers/CU-0102/sites/ST-0003.md'
    assert tool.check()['ok']                                         # 설치 판 = 설치이력 마지막 판


def test_moved_docs_keep_history_and_links_resolve(tmp_path):
    api, sid, tool, store, root = v1(tmp_path)
    MW.execute(MW.plan(store, tool, api, sid), store, tool, api, sid, today=TODAY)
    assert len(store.history('customers/CU-0102/cases/case-st0003-index-rebuild.md')) >= 2    # 옛 자리 기록이 따라옴
    meta, body = FM.parse(store.read('customers/CU-0102/cases/case-st0003-index-rebuild.md')[0])
    assert {'to': '../../../general/playbooks/db-schema-upgrade.md', 'rel': 'affects'} in meta['related']
    draft = store.read('_inbox/draft-st0003-flyway-lock.md')[0]
    assert draft == (V1_WIKI / '_inbox' / 'draft-st0003-flyway-lock.md').read_text(encoding='utf-8')   # 초안은 그대로(버전도)


def test_unresolvable_docs_are_reported_not_moved(tmp_path):
    api, sid, tool, store, root = v1(tmp_path)
    base = {'id': 'x', 'type': 'case', 'title': 't', 'summary': 's', 'products': [], 'versions': [], 'related': [], 'source': 'drive',
            'status': 'draft', 'updated': TODAY}
    store.write('cases/two.md', FM.dump(dict(base, id='two', sites=['ST-0001', 'ST-0003']), '\n둘\n'), None)
    store.write('cases/none.md', FM.dump(dict(base, id='none', sites=[]), '\n없음\n'), None)
    store.write('cases/ghost.md', FM.dump(dict(base, id='ghost', sites=['ST-0999']), '\n유령\n'), None)
    store.write('releases/site.md', FM.dump(dict(base, id='rs', type='release', sites=['ST-0001']), '\n판\n'), None)
    p = MW.plan(store, tool, api, sid)
    why = {u['path']: u['why'] for u in p.unresolved}
    assert '걸쳐' in why['cases/two.md'] and '사이트가 없는' in why['cases/none.md'] and 'ST-0999' in why['cases/ghost.md']
    assert '고객사 폴더에 둘 수 없어요' in why['releases/site.md']
    MW.execute(p, store, tool, api, sid, today=TODAY)
    for path in why:
        assert store.exists(path)                                     # 옮기지 않고 그대로
    rep = LINT.lint(store)
    assert {i['path'] for i in rep['errors'] if i['kind'] == 'scope'} >= set(why)     # 점검이 계속 알린다
    assert '범위를 정하지 못한 문서 (4)' in store.read('index.md')[0]


def test_drive_move_keeps_file_ids_and_records_folder_settings(tmp_path):
    api, sid, tool, local, root = v1(tmp_path)
    d = FakeDrive()
    top = d.mkdir('CS 위키(예제)', d.root)
    ds = DriveWikiStore(d, top)
    sync(local, ds)
    ids_before = {p: ds._ids[p] for p in ds.list_paths()}
    p = MW.plan(ds, tool, api, sid)
    MW.execute(p, ds, tool, api, sid, today=TODAY)
    ds2 = DriveWikiStore(d, top)                                         # 처음부터 다시 걸어 본다
    assert ds2._ids['customers/CU-0102/sites/ST-0003.md'] == ids_before['sites/ST-0003.md']        # 같은 파일(옮기기)
    assert not any(c for c in d.calls if c[0] in ('delete', 'trash'))
    settings = {r['항목']: r['값'] for _, r in tool.rows('설정')[1]}
    assert settings['위키 폴더 general/'] == ds2._dirs['general']
    assert settings['위키 폴더 customers/CU-0101/'] == ds2._dirs['customers/CU-0101']
    assert MW.plan(ds2, tool, api, sid).empty()


def load_cli():
    spec = importlib.util.spec_from_file_location('mig_cli', os.path.join(ROOT, 'tools', 'migrate_customer_wiki.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_cli_default_is_plan_only_and_company_needs_flag(tmp_path, capsys, monkeypatch):
    m = load_cli()
    root = tmp_path / 'w'
    shutil.copytree(V1_WIKI, root)
    before = docs_of(root)
    assert m.main(['--wiki', str(root), '--sheet-json', str(V1_SHEET)]) == 0
    out = capsys.readouterr().out
    assert '계획만' in out and '[옮김] sites/ST-0003.md → customers/CU-0102/sites/ST-0003.md' in out and docs_of(root) == before
    cfg = tmp_path / 'company.json'
    cfg.write_text(json.dumps({'workspace': 'company', 'sheet_id': 's', 'wiki_folder_id': 'w'}))
    monkeypatch.setenv('CS_AGENT_CONFIG', str(cfg))
    assert m.main(['--execute']) == 2 and '--company' in capsys.readouterr().err


def test_history_uses_only_confirmed_support_rows(tmp_path):
    api, sid, tool, store, root = v1(tmp_path)
    tool.add('지원이력', {'사이트ID': 'ST-0003', '날짜': '2026-12-20', '증상': '현장 초안', '조치': '4.3 으로 올림', '올리기 전 판': '4.2',
                       '올린 판': '4.3', '출처': '원격', '상태': '현장등록'})
    hist = [a['values'] for a in MW.plan(store, tool, api, sid).sheet if a['tab'] == '설치이력' and a['values']['사이트ID'] == 'ST-0003']
    assert [(h['판'], h['이전 판']) for h in hist] == [('4.2', '4.1.2')]          # 현장등록(확정 전)의 4.3 은 넣지 않음


def test_check_compares_installed_version_with_last_whole_product_row(tmp_path):
    api, sid, tool, store, root = v1(tmp_path)
    MW.execute(MW.plan(store, tool, api, sid), store, tool, api, sid, today=TODAY)
    assert tool.check()['ok']
    tool.add('설치이력', {'사이트ID': 'ST-0003', '제품': '벼리 MES(가상)', '모듈': '포장', '판': '1.1', '적용일': '2026-12-19', '종류': '모듈 추가'})
    assert tool.check()['ok']                                                   # 모듈 줄은 견주지 않음
    tool.add('설치이력', {'사이트ID': 'ST-0003', '제품': '벼리 MES(가상)', '판': '4.3', '이전 판': '4.2', '적용일': '2026-12-20', '종류': '판 올림'})
    errs = tool.check()['errors']
    assert any(e['tab'] == '사이트' and '4.3' in e['why'] for e in errs)        # 설치 판(4.2)이 이력과 어긋남
    tool.add('설치이력', {'사이트ID': 'ST-0003', '제품': '벼리 MES(가상)', '판': '4.2', '적용일': '2026-12-21', '종류': '정정', '메모': '4.3 줄은 잘못 씀'})
    assert tool.check()['ok']                                                   # 정정 줄이 지금 판
