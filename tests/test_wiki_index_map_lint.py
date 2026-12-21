from datetime import date

import pytest

from cscore import frontmatter as FM
from cscore import index as IDX
from cscore import lint as LINT
from cscore import relations as REL
from cscore import wiki as W
from cscore.store import LocalWikiStore

TODAY = date(2026, 12, 21)
# 씨앗 위키(새 꼴 — board/cs-customer-wiki-model)
ST1, ST2, ST3 = 'customers/CU-0101/sites/ST-0001.md', 'customers/CU-0101/sites/ST-0002.md', 'customers/CU-0102/sites/ST-0003.md'
CASE1, CASE3 = 'customers/CU-0101/cases/case-st0001-backup-disk.md', 'customers/CU-0102/cases/case-st0003-index-rebuild.md'
INT1 = 'customers/CU-0101/integrations/st0001-erp-sync.md'
PB, REL43 = 'general/playbooks/db-schema-upgrade.md', 'general/releases/4.3.md'


def kinds(rep, level='errors'):
    return sorted({i['kind'] for i in rep[level]})


def new_doc(store, path, **over):
    meta = {'id': path.split('/')[-1][:-3], 'type': 'playbook', 'title': '새 절차', 'summary': '요약', 'scope': 'general', 'sites': [],
            'products': ['벼리 MES'], 'versions': ['4.3'], 'related': [], 'source': 'drive', 'status': 'draft', 'updated': '2026-12-21'}
    meta.update(over)
    store.write(path, FM.dump(meta, '\n본문\n'), None, 't')


# ---------- 색인 · 지도 ----------
def test_seed_index_lists_every_doc_once_per_type_and_excludes_inbox(store):
    text, _ = store.read('index.md')                      # 루트 색인: 일반 문서 + 고객사 폴더 목록만
    for p in (PB, REL43):
        assert f'({p})' in text
    assert '(customers/CU-0101/index.md)' in text and '(customers/CU-0102/index.md)' in text
    assert '_inbox' not in text and 'draft-st0003' not in text
    assert '### 판 4.3' in text and '### 벼리 MES' in text
    cu1 = store.read('customers/CU-0101/index.md')[0]      # 고객사 색인: 그 고객 문서를 종류별 · 사이트별 · 제품 판별에 한 줄씩
    assert cu1.count('(sites/ST-0001.md)') == 3 and '(cases/case-st0001-backup-disk.md)' in cu1 and '(integrations/st0001-erp-sync.md)' in cu1
    assert 'ST-0003' not in cu1 and 'CU-0102' not in cu1


def test_root_index_and_map_never_carry_customer_doc_titles(store):
    """루트 index.md · map.md 는 영업 담당 모두가 보는 파일 — 고객사 문서의 경로 · 제목 · 요약이 없어야 한다."""
    root = store.read('index.md')[0] + store.read('map.md')[0]
    for d in W.load_docs(store):
        if d.path.startswith('customers/'):
            assert d.path not in root and d.title not in root and str(d.meta.get('summary')) not in root, d.path
    other = store.read('customers/CU-0102/index.md')[0] + store.read('customers/CU-0102/map.md')[0]
    for d in W.load_docs(store):
        if d.path.startswith('customers/CU-0101/'):
            assert d.title not in other, d.path


def test_index_and_map_are_deterministic_and_idempotent(store):
    assert IDX.rebuild(store) == []          # 이미 만들어졌으면 아무것도 쓰지 않는다
    a = store.read('index.md')[0]
    b = IDX.build_index(W.load_docs(store), a)
    assert a == b


def test_new_doc_appears_in_next_index_build(store):
    new_doc(store, 'general/playbooks/db-upgrade-two.md', title='둘째 절차')
    assert 'db-upgrade-two' not in store.read('index.md')[0]
    assert IDX.rebuild(store) == ['index.md', 'map.md']
    assert '(general/playbooks/db-upgrade-two.md)' in store.read('index.md')[0]


def test_hand_written_header_is_preserved(store):
    t, rev = store.read('index.md')
    store.write('index.md', t.replace('# CS 위키 색인', '# 우리 팀 위키 입구\n\n문의는 CS 팀.'), rev)
    new_doc(store, 'general/playbooks/x.md')
    IDX.rebuild(store)
    t2 = store.read('index.md')[0]
    assert '# 우리 팀 위키 입구' in t2 and '문의는 CS 팀.' in t2 and '(general/playbooks/x.md)' in t2
    assert t2.count(IDX.AUTO_START) == 1


def test_index_without_markers_keeps_old_body_as_header(store):
    store.write('index.md', FM.dump({'id': 'index', 'type': 'index', 'title': 't', 'summary': 's', 'sites': [], 'products': [], 'versions': [],
                                     'related': [], 'source': 'drive', 'status': 'verified', 'updated': '2026-12-21'}, '\n손으로 쓴 글\n'),
                store.read('index.md')[1])
    IDX.rebuild(store)
    t = store.read('index.md')[0]
    assert '손으로 쓴 글' in t and IDX.AUTO_START in t


def test_map_has_edges_and_relation_table(store):
    m = store.read('map.md')[0]                          # 루트 지도: 일반 문서끼리
    assert '```mermaid' in m and 'flowchart LR' in m
    assert '-->|upgrade-of|' in m and '-->|see-also|' in m and 'customers/' not in m
    c = store.read('customers/CU-0102/map.md')[0]        # 고객사 지도: 그 고객 문서 + 가리키는 일반 문서
    assert '-->|affects|' in c and '-->|site-of|' in c
    assert f'| {CASE3} | site-of | {ST3} | 확인 |' in c and f'| {CASE3} | affects | {PB} | 확인 |' in c
    assert 'draft-st0003' not in m + c and 'CU-0101' not in c                     # _inbox · 다른 고객 제외


def test_map_marks_broken_links_dotted(store):
    t, rev = store.read(CASE1)
    store.write(CASE1, t + '\n[없는 문서](../../../general/playbooks/nope.md)\n', rev)
    IDX.rebuild(store)
    m = store.read('customers/CU-0101/map.md')[0]
    assert '-.->|끊김|' in m and '(없음) ../../../general/playbooks/nope.md' in m and '끊김 |' in m


def test_map_merges_sheet_rows_with_same_id(store):
    rows = {'ST-0003': {'사이트명': '다라물산 김해 1공장(가상)', '설치 판': '4.2'}, 'SP-0001': {}}
    mine = [d for d in W.load_docs(store) if d.path.startswith('customers/CU-0102/')]
    m = IDX.build_map(store, mine, None, rows, customer='CU-0102')
    assert '시트 ST-0003: 다라물산 김해 1공장(가상) · 설치 판 4.2' in m and '시트 SP-0001' in m


def test_map_escapes_mermaid_breaking_characters(store):
    new_doc(store, 'general/playbooks/q.md', title='제목 "따옴표" <태그> | 파이프')
    m = IDX.build_map(store, W.load_docs(store))
    assert '"따옴표"' not in m.split('```mermaid')[1].split('```')[0] and '<태그>' not in m


# ---------- 점검 ----------
def test_seed_lints_clean(store):
    import json
    from conftest import SEED
    from cscore import scope as SC
    rep = LINT.lint(store, known_sites={'ST-0001', 'ST-0002', 'ST-0003'}, today=TODAY, stale_days=365,
                    sheet_index=SC.SheetIndex(json.load(open(SEED, encoding='utf-8'))))
    assert rep['ok'] and not rep['warnings'], rep
    assert rep['skipped'] == ['secret-judge']


def test_lint_missing_fields_enum_duplicate_id(store):
    store.write('general/playbooks/bad.md', '---\nid: playbook-db-schema-upgrade\ntype: wat\ntitle: x\nstatus: maybe\n---\n본문\n', None)
    rep = LINT.lint(store, today=TODAY)
    why = ' | '.join(i['why'] for i in rep['errors'] if i['path'] == 'general/playbooks/bad.md')
    assert '「summary」' in why and '「sites」' in why and 'type 「wat」' in why and 'status 「maybe」' in why
    assert any(i['kind'] == 'duplicate-id' and 'playbook-db-schema-upgrade' in i['why'] for i in rep['errors'])
    assert not rep['ok']


def test_lint_no_frontmatter_and_broken_frontmatter(store):
    store.write('customers/CU-0101/cases/plain.md', '앞머리 없음\n', None)
    store.write('customers/CU-0101/cases/broken.md', '---\nid: a\n본문만\n', None)
    rep = LINT.lint(store, today=TODAY)
    paths = {i['path'] for i in rep['errors'] if i['kind'] == 'frontmatter'}
    assert {'customers/CU-0101/cases/plain.md', 'customers/CU-0101/cases/broken.md'} <= paths


def test_lint_broken_link_in_body_and_related(store):
    t, rev = store.read(ST2)
    m, b = FM.parse(t)
    m['related'].append({'to': '../../../general/playbooks/gone.md', 'rel': 'see-also'})
    store.write(ST2, FM.dump(m, b + '\n[끊김](../cases/gone.md)\n'), rev)
    rep = LINT.lint(store, today=TODAY, stale_days=365)
    msgs = [i['why'] for i in rep['errors'] if i['kind'] == 'broken-link']
    assert any('related' in x and 'gone.md' in x for x in msgs) and any('body' in x for x in msgs)


def test_lint_orphan_and_stale_and_inbox_excluded(store):
    new_doc(store, 'general/playbooks/orphan.md', updated='2026-01-01')
    rep = LINT.lint(store, today=TODAY)                  # 색인을 다시 만들기 전
    assert ('general/playbooks/orphan.md' in [i['path'] for i in rep['warnings'] if i['kind'] == 'orphan'])
    assert 'general/playbooks/orphan.md' in [i['path'] for i in rep['warnings'] if i['kind'] == 'stale']
    assert not any(i['path'].startswith('_inbox') for i in rep['errors'] + rep['warnings'])
    IDX.rebuild(store)
    assert 'orphan' not in kinds(LINT.lint(store, today=TODAY), 'warnings')


def test_lint_stale_status(store):
    t, rev = store.read(ST2)
    m, b = FM.parse(t)
    m['status'] = 'stale'
    m['updated'] = '2026-12-20'
    store.write(ST2, FM.dump(m, b), rev)
    assert any(i['path'] == ST2 and 'stale' in i['why'] for i in LINT.lint(store, today=TODAY)['warnings'])


def test_lint_github_source_needs_url_and_site_ids(store):
    new_doc(store, 'general/playbooks/gh.md', source='github', sites=['ST-12', 'ST-0099'])
    IDX.rebuild(store)
    rep = LINT.lint(store, known_sites={'ST-0001'}, today=TODAY)
    whys = ' | '.join(i['why'] for i in rep['errors'] + rep['warnings'] if i['path'] == 'general/playbooks/gh.md')
    assert 'source_url' in whys and 'ST-12' in whys and 'ST-0099' in whys


def test_lint_unknown_sheet_ids_in_body(store):
    new_doc(store, 'general/playbooks/ids.md')
    t, rev = store.read('general/playbooks/ids.md')
    store.write('general/playbooks/ids.md', t + '\n참고 SP-0001 과 SP-0077\n', rev)
    IDX.rebuild(store)
    rep = LINT.lint(store, known_sheet_ids={'SP-0001'}, today=TODAY)
    assert any('SP-0077' in i['why'] for i in rep['warnings']) and not any('SP-0001 가' in i['why'] for i in rep['warnings'])


def test_lint_relation_kind_must_be_allowed(store):
    t, rev = store.read(ST2)
    m, b = FM.parse(t)
    m['related'] = [{'to': '../../../general/playbooks/db-schema-upgrade.md', 'rel': 'whatever'}]
    store.write(ST2, FM.dump(m, b), rev)
    assert 'relation' in kinds(LINT.lint(store, today=TODAY))


def test_lint_secret_judge_is_injected_model_not_rules(store):
    calls = []

    def judge(text):
        calls.append(text)
        return ['접속 키로 보이는 값'] if '비밀' in text else []
    new_doc(store, 'general/playbooks/sec.md')
    t, rev = store.read('general/playbooks/sec.md')
    store.write('general/playbooks/sec.md', t + '\n비밀: abc\n', rev)
    IDX.rebuild(store)
    rep = LINT.lint(store, secret_judge=judge, today=TODAY)
    assert any(i['kind'] == 'secret' and i['path'] == 'general/playbooks/sec.md' for i in rep['errors'])
    assert rep['skipped'] == [] and calls
    # 판단 함수가 없으면 이 점검은 하지 않았다고 보고한다(코드 규칙으로 대신하지 않는다)
    assert LINT.lint(store, today=TODAY)['skipped'] == ['secret-judge']


def test_lint_is_read_only(store):
    before = {p: store.read(p) for p in store.list_paths()}
    LINT.lint(store, today=TODAY)
    assert before == {p: store.read(p) for p in store.list_paths()}


# ---------- 관계 제안 · 확인 ----------
def test_relations_proposals_are_not_written_until_confirmed(store):
    docs = W.load_docs(store)
    doc = next(d for d in docs if d.path == ST2)

    def model(prompt):
        cands = [c['path'] for c in prompt['candidates']]
        assert prompt['allowed_rels'] == W.RELS and REL43 in cands
        assert not any(c.startswith('customers/CU-0102/') for c in cands)      # 다른 고객사 문서는 후보에도 없다
        return [{'to': REL43, 'rel': 'affects', 'why': '4.3 로 올릴 때 걸림'},
                {'to': 'general/releases/none.md', 'rel': 'affects'}, {'to': CASE1, 'rel': 'maybe'},
                {'to': PB, 'rel': 'affects'},                                  # 이미 있음
                {'to': ST3, 'rel': 'see-also'}]                                 # 다른 고객사 — 버림
    props, dropped = REL.propose(doc, docs, model)
    assert [(p.to, p.rel, p.confirmed) for p in props] == [(REL43, 'affects', False)]
    assert len(dropped) == 4
    before = store.read(ST2)[0]
    assert REL.apply_confirmed(store, ST2, props, 'CS 담당', '2026-12-21') == []     # 확인 전: 아무것도 안 씀
    assert store.read(ST2)[0] == before
    props[0].confirmed = True
    with pytest.raises(ValueError):
        REL.apply_confirmed(store, ST2, props, '', '2026-12-21')
    done = REL.apply_confirmed(store, ST2, props, 'CS 담당', '2026-12-21')
    assert len(done) == 1
    m, _ = FM.parse(store.read(ST2)[0])
    assert {'to': '../../../general/releases/4.3.md', 'rel': 'affects'} in m['related'] and m['updated'] == '2026-12-21'
    assert LINT.lint(store, today=TODAY, stale_days=365)['ok']


def test_general_doc_relations_only_reach_general(store):
    docs = W.load_docs(store)
    doc = next(d for d in docs if d.path == PB)
    seen = {}
    REL.propose(doc, docs, lambda prompt: seen.setdefault('c', [c['path'] for c in prompt['candidates']]) and [])
    assert seen['c'] and all(c.startswith('general/') for c in seen['c'])


def test_guard_secrets_blocks_write_with_reason():
    with pytest.raises(REL.SecretFound) as e:
        REL.guard_secrets('x', lambda t: ['비밀번호로 보임'])
    assert '비밀번호' in str(e.value)
    REL.guard_secrets('x', lambda t: [])


def test_init_folders_makes_layout(tmp_path):
    s = LocalWikiStore(tmp_path / 'new')
    W.init_folders(s)
    IDX.rebuild(s)
    assert all(s.exists(f'{f}/README.md') for f in W.FOLDERS) and s.exists('index.md') and s.exists('map.md')
    assert W.init_folders(s) == []             # 두 번째는 아무것도 만들지 않는다
    assert LINT.lint(s, today=TODAY)['ok']


def test_cli_seed_build_lint(tmp_path, capsys):
    import importlib.util
    from conftest import ROOT
    spec = importlib.util.spec_from_file_location('cs_wiki_cli', ROOT / 'tools' / 'wiki.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    root = str(tmp_path / 'w')
    assert mod.main(['seed', root, '--sheet-json', str(ROOT / 'seed' / 'sheet.json')]) == 0
    assert mod.main(['seed', root]) == 1                     # 비어 있지 않으면 거절
    assert mod.main(['lint', root, '--sheet-json', str(ROOT / 'seed' / 'sheet.json')]) == 0
    assert mod.main(['build', root]) == 0 and '없음' in capsys.readouterr().out
    assert mod.main(['links', root, CASE3]) == 0
    assert '../sites/ST-0003.md' in capsys.readouterr().out
