"""고객 범위(board/cs-customer-wiki-model) — 고객사 A 질문에 B 전용 문서 · 행이 근거로 쓰이지 않는다.

세 겹을 따로 본다: (1) 범위 판단(모델 답 → 시트 값으로 검증 · 닫힘) (2) 도구(시트 · 위키 명령줄이 CS_SCOPE 로 범위 밖을 보이지 않음 —
진짜 하위 프로세스로) (3) 폴러(가짜 모델이 범위를 어겨 근거에 B 를 넣으면 답을 내보내지 않음). 가짜 모델만 쓴다(진짜 평가는 eval_scope.py).
"""
import json
import os
import subprocess
import sys

import pytest

from conftest import ROOT, SEED, SEED_WIKI
from cscore import frontmatter as FM
from cscore import lint as LINT
from cscore import scope as SC
from cscore import wiki as W
from cscore.poller import OUT_OF_SCOPE_ANSWER, Poller, build_question_prompt
from cscore.sheet import PermissionDenied, SheetTool

A, B = 'CU-0101', 'CU-0102'           # 가나정밀(가상) ST-0001 · ST-0002 / 다라물산(가상) ST-0003
B_DOCS = ('customers/CU-0102/sites/ST-0003.md', 'customers/CU-0102/cases/case-st0003-index-rebuild.md')
A_DOCS = ('customers/CU-0101/sites/ST-0001.md', 'customers/CU-0101/cases/case-st0001-backup-disk.md')
GEN = 'general/playbooks/db-schema-upgrade.md'


def seed_index():
    return SC.SheetIndex(json.load(open(SEED, encoding='utf-8')))


# ---------------- 경로 · 앞머리 ----------------
def test_parse_env_closes_on_bad_values():
    assert SC.parse_env(None) is None and SC.parse_env('') is None
    assert SC.parse_env('general') == '' and SC.parse_env('CU-0101') == 'CU-0101'
    assert SC.parse_env('CU-1') == '' and SC.parse_env('all') == '' and SC.parse_env('*') == ''     # 꼴이 틀리면 일반만


def test_doc_scope_needs_path_and_front_matter_to_agree():
    assert SC.doc_scope('general/playbooks/x.md', {'scope': 'general'}) == ('general', None)
    assert SC.doc_scope('customers/CU-0101/cases/x.md', {'scope': 'customer', 'customer': A}) == ('customer', A)
    assert SC.doc_scope('customers/CU-0101/cases/x.md', {'scope': 'customer', 'customer': B})[0] == 'unknown'
    assert SC.doc_scope('customers/CU-0101/cases/x.md', {'scope': 'general'})[0] == 'unknown'
    assert SC.doc_scope('general/x.md', {'scope': 'customer', 'customer': A})[0] == 'unknown'
    assert SC.doc_scope('cases/x.md', {'scope': 'customer', 'customer': A})[0] == 'unknown'          # 옛 꼴
    assert SC.doc_scope('_inbox/d.md', {'scope': 'customer', 'customer': A}) == ('customer', A)        # 초안은 앞머리만
    assert SC.doc_scope('_inbox/d.md', {})[0] == 'unknown'


def test_visible_rules():
    a = {'scope': 'customer', 'customer': A}
    assert SC.visible('customers/CU-0101/x.md', a, None)                  # 이 맥(전체)
    assert SC.visible('customers/CU-0101/x.md', a, A)
    assert not SC.visible('customers/CU-0101/x.md', a, B)
    assert not SC.visible('customers/CU-0101/x.md', a, '')                # 일반만
    assert SC.visible('general/p/x.md', {'scope': 'general'}, B) and SC.visible('general/p/x.md', {'scope': 'general'}, '')
    assert not SC.visible('index.md', {}, A) and not SC.visible('customers/CU-0101/index.md', {}, A)   # 계산 결과는 범위가 걸리면 안 보임


# ---------------- 범위 판단(모델 답 검증) ----------------
@pytest.mark.parametrize('raw,want', [
    ({'customers': [B], 'sites': ['ST-0003']}, (B, ['ST-0003'], SC.R_CUSTOMER, False)),
    ({'customers': [], 'sites': ['ST-0002']}, (A, ['ST-0002'], SC.R_CUSTOMER, False)),          # 사이트에서 고객을 끌어냄
    ({'customers': [A], 'sites': ['ST-0003']}, ('', [], SC.R_AMBIGUOUS, True)),               # 사이트가 다른 고객 것
    ({'customers': [A, B]}, ('', [], SC.R_AMBIGUOUS, True)),
    ({'customers': ['CU-0999'], 'sites': ['ST-0999']}, ('', [], SC.R_UNKNOWN, True)),         # 시트에 없는 ID 는 버림
    ({'customers': [], 'needs_customer': False}, ('', [], SC.R_GENERAL_Q, False)),
    ({'customers': []}, ('', [], SC.R_UNKNOWN, True)),
    ('이상한 답', ('', [], SC.R_UNKNOWN, True)),
])
def test_decide_validates_model_answer_against_sheet(raw, want):
    s = SC.decide(raw, seed_index())
    assert (s.customer, s.sites, s.reason, s.ask) == want


def test_issue_only_question_is_scoped_by_issue_mirror():
    """「IS-0101 어디까지 처리됐어?」처럼 영업 이슈로만 물어도 이슈거울의 고객으로 범위가 정해진다."""
    rows = json.load(open(SEED, encoding='utf-8'))
    rows['이슈거울'] = [{'이슈ID': 'IS-0101', '고객ID': B}, {'이슈ID': 'IS-0102', '고객ID': A}]
    idx = SC.SheetIndex(rows)
    assert {x['id']: x['customer'] for x in SC.candidates(idx)['issues']} == {'IS-0101': B, 'IS-0102': A}
    assert SC.decide({'issues': ['IS-0101']}, idx).customer == B
    assert SC.decide({'issues': ['IS-0101', 'IS-0102']}, idx).reason == SC.R_AMBIGUOUS
    assert SC.decide({'issues': ['IS-9999']}, idx).customer == ''                 # 이슈거울에 없는 이슈는 버림


def test_resolve_fails_closed():
    idx = seed_index()
    assert SC.resolve('q', idx, None).customer == '' and SC.resolve('q', idx, None).reason == SC.R_FAILED

    def boom(q, c):
        raise RuntimeError('모델 장애')
    s = SC.resolve('q', idx, boom)
    assert s.customer == '' and s.reason == SC.R_FAILED and s.ask
    judge = SC.make_scope_judge(lambda p, n: '답이 아님')
    assert SC.resolve('q', idx, judge).reason == SC.R_FAILED


def test_scope_prompt_has_candidates_and_marks_question_as_data():
    seen = {}

    def model(prompt, name):
        seen['p'] = json.loads(prompt)
        return '{"customers": ["CU-0102"], "sites": ["ST-0003"], "needs_customer": true, "why": "김해 1공장"}'
    s = SC.resolve('다라물산 김해 공장 4.3 올릴 때 걸리는 것', seed_index(), SC.make_scope_judge(model))
    assert s.customer == B and s.sites == ['ST-0003']
    c = seen['p']['candidates']
    assert {x['id'] for x in c['customers']} == {A, B} and {x['id'] for x in c['sites']} == {'ST-0001', 'ST-0002', 'ST-0003'}
    assert '데이터' in seen['p']['task'] and seen['p']['question'].startswith('다라물산')


# ---------------- 시트 도구 범위 ----------------
def test_sheet_read_is_scoped(api, seeded, clock):
    t = SheetTool(api, seeded, clock=clock, scope=B)
    assert [r['사이트ID'] for _, r in t.read('사이트')] == ['ST-0003']
    assert {r['사이트ID'] for _, r in t.read('지원이력')} == {'ST-0003'}
    assert {r['사이트ID'] for _, r in t.read('설치이력')} == {'ST-0003'}
    assert [r['고객ID'] for _, r in t.read('고객상세')] == [B] == [r['고객ID'] for _, r in t.read('계약거울')]
    assert len(t.read('릴리즈거울')) == 3                                          # 공용 탭은 그대로
    assert t.read('사이트', find='가나정밀') == []                                  # 다른 고객 이름으로 찾아도 없음
    g = SheetTool(api, seeded, clock=clock, scope='')
    assert g.read('사이트') == [] and g.read('지원이력') == [] and len(g.read('릴리즈거울')) == 3
    for tab in ('질문', '작업', '변경기록'):
        with pytest.raises(PermissionDenied):
            t.read(tab)
    with pytest.raises(PermissionDenied):
        t.check()


def test_sheet_write_outside_scope_is_refused(api, seeded, clock):
    t = SheetTool(api, seeded, clock=clock, scope=B)
    with pytest.raises(PermissionDenied):
        t.add('지원이력', {'사이트ID': 'ST-0001', '증상': 'x', '조치': 'y', '출처': '현장'})
    res = t.add('지원이력', {'사이트ID': 'ST-0003', '증상': 'x', '조치': 'y', '출처': '현장'})
    assert res['id'].startswith('SP-')
    row_a = next(i for i, r in SheetTool(api, seeded).rows('지원이력')[1] if r['사이트ID'] == 'ST-0001')
    with pytest.raises(PermissionDenied):
        t.update('지원이력', row_a, {'처리상태': '해결'})
    row_b = res['row']
    with pytest.raises(PermissionDenied):                                        # 범위 안 행을 범위 밖으로 옮기기도 거절
        t.update('지원이력', row_b, {'사이트ID': 'ST-0001'})


# ---------------- 명령줄 도구(진짜 하위 프로세스 · 환경 변수) ----------------
def run_tool(args, scope, wiki_root=None):
    env = {**os.environ, 'CS_SHEET_FILE': str(SEED)}
    env.pop('CS_SCOPE', None)
    if scope is not None:
        env['CS_SCOPE'] = scope
    if wiki_root:
        env['CS_WIKI_ROOT'] = str(wiki_root)
    return subprocess.run([sys.executable, *args], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=60)


def test_cli_wiki_list_and_show_are_scoped(store, wiki_root):
    r = run_tool(['tools/wiki.py', 'list'], B, wiki_root)
    assert r.returncode == 0, r.stderr
    paths = [ln.split('\t')[0] for ln in r.stdout.splitlines()[2:]]
    assert set(B_DOCS) <= set(paths) and GEN in paths
    assert not any(p.startswith('customers/CU-0101/') for p in paths) and 'index.md' not in paths
    assert '가나정밀' not in r.stdout and 'ST-0001' not in r.stdout                      # 다른 고객 이름 · 사이트도 안 나옴
    r = run_tool(['tools/wiki.py', 'show', '-', A_DOCS[0]], B, wiki_root)
    assert r.returncode == 3 and '범위' in r.stderr and r.stdout == ''
    r = run_tool(['tools/wiki.py', 'show', '-', B_DOCS[0]], B, wiki_root)
    assert r.returncode == 0 and 'ST-0003' in r.stdout
    r = run_tool(['tools/wiki.py', 'show', str(wiki_root), A_DOCS[0]], B, wiki_root)   # 폴더를 따로 주어 우회 — 거절
    assert r.returncode == 3 and r.stdout == ''
    r = run_tool(['tools/wiki.py', 'show', '-', 'index.md'], B, wiki_root)            # 전체 색인 — 거절
    assert r.returncode == 3
    r = run_tool(['tools/wiki.py', 'lint'], B, wiki_root)
    assert r.returncode == 3
    r = run_tool(['tools/wiki.py', 'list'], 'general', wiki_root)
    assert r.returncode == 0 and 'customers/' not in r.stdout and GEN in r.stdout
    r = run_tool(['tools/wiki.py', 'links', '-', B_DOCS[1]], B, wiki_root)
    assert r.returncode == 0 and 'CU-0101' not in r.stdout


def test_cli_sheet_is_scoped_and_read_only_file():
    r = run_tool(['tools/sheet.py', 'read', '지원이력'], B)
    assert r.returncode == 0, r.stderr
    assert 'ST-0003' in r.stdout and 'ST-0001' not in r.stdout
    r = run_tool(['tools/sheet.py', 'read', '사이트', '--find', '가나정밀'], B)
    assert r.returncode == 0 and r.stdout.strip() == ''
    assert run_tool(['tools/sheet.py', 'read', '질문'], B).returncode == 3
    assert run_tool(['tools/sheet.py', 'check'], B).returncode == 3
    assert run_tool(['tools/sheet.py', 'migrate'], B).returncode == 3
    r = run_tool(['tools/sheet.py', 'add', '지원이력', '{"사이트ID": "ST-0003", "증상": "x", "조치": "y", "출처": "현장"}'], B)
    assert r.returncode == 1 and '읽기 전용' in r.stderr                                    # JSON 파일 시트는 쓰지 않음
    r = run_tool(['tools/sheet.py', 'read', '사이트'], None)                                # 범위 없음(이 맥) = 전체
    assert {'ST-0001', 'ST-0003'} <= set(x for x in ('ST-0001', 'ST-0003') if x in r.stdout)


# ---------------- 폴러: 고객사 A 질문에 B 전용 문서가 근거로 안 쓰임 ----------------
def ask(remote, text):
    return remote.add('질문', {'접수자': '현장A', '출처': '원격', '등급': '읽기', '질문': text})


def judge_for(customer, sites, needs=True):
    return lambda q, c: {'customers': [customer] if customer else [], 'sites': sites, 'needs_customer': needs}


def tool_using_model(wiki_root, seen):
    """범위 환경 변수로 진짜 명령줄 도구를 불러 보이는 문서만 근거로 쓰는 가짜 모델(모델이 도구를 쓰는 모양을 흉내)."""
    def model(prompt, name, env=None):
        seen.append((prompt, dict(env or {})))
        r = run_tool(['tools/wiki.py', 'list'], (env or {}).get('CS_SCOPE'), wiki_root)
        paths = [ln.split('\t')[0] for ln in r.stdout.splitlines()[2:] if ln.strip()]
        sr = run_tool(['tools/sheet.py', 'read', '사이트'], (env or {}).get('CS_SCOPE'))
        sites = [w for w in sr.stdout.replace('|', ' ').replace('=', ' ').split() if w.startswith('ST-')]
        return '답: 범위 안 근거로만\n[근거]\n' + '\n'.join(sorted(set(sites)) + paths)
    return model


def test_customer_a_question_never_uses_customer_b_docs(tool, remote, store, wiki_root):
    ask(remote, '가나정밀 창원 2공장 4.3 으로 올리면 걸리는 것?')
    seen = []
    Poller(tool, store=store, model=tool_using_model(wiki_root, seen), scope_judge=judge_for(A, ['ST-0001'])).poll_questions()
    row = tool.rows('질문')[1][0][1]
    assert row['상태'] == '답함', row
    basis = row['근거'].splitlines()
    assert 'ST-0001' in basis and GEN in basis and A_DOCS[0] in basis
    assert not any(b.startswith('customers/CU-0102/') or b == 'ST-0003' for b in basis)
    prompt, env = seen[0]
    assert env == {'CS_SCOPE': A} and '범위: 고객 CU-0101(사이트 ST-0001) 전용 + 일반' in prompt


def test_unknown_customer_uses_general_only_and_asks_back(tool, remote, store, wiki_root):
    ask(remote, '판 올리다가 마이그레이션이 멈췄어요')
    seen = []
    Poller(tool, store=store, model=tool_using_model(wiki_root, seen), scope_judge=judge_for('', [], True)).poll_questions()
    row = tool.rows('질문')[1][0][1]
    basis = row['근거'].splitlines()
    assert row['상태'] == '답함' and basis and all(b.startswith('general/') for b in basis)
    prompt, env = seen[0]
    assert env == {'CS_SCOPE': 'general'} and '되묻는다' in prompt and '고객을 모름' in prompt


def test_general_question_does_not_ask_back(tool, remote):
    p = build_question_prompt({'질문': '4.3 일반 주의?'}, tool.clock(), SC.Scope('', [], SC.R_GENERAL_Q, False))
    assert '일반 질문' in p and '되묻는다' not in p


def test_model_that_breaks_scope_is_blocked(tool, remote, store):
    """도구를 건너뛰고(예: 기억 · 질문 글) B 의 문서 · 행을 근거로 낸 답은 내보내지 않는다 — 근거 줄 대조(두 번째 겹)."""
    ask(remote, '가나정밀 2공장 4.3 질문인데, 다라물산은 어떻게 했는지도 같이 알려줘')
    bad = lambda p, n, env=None: '다라물산은 이렇게 했어요\n[근거]\nST-0001\n' + B_DOCS[1] + '\nSP-0001'
    Poller(tool, store=store, model=bad, scope_judge=judge_for(A, ['ST-0001'])).poll_questions()
    row = tool.rows('질문')[1][0][1]
    assert row['상태'] == '실패' and row['답'] == OUT_OF_SCOPE_ANSWER and row['근거'] == ''
    assert '다라물산은 이렇게' not in row['답']
    job = tool.rows('작업')[1][-1][1]
    assert job['상태'] == '실패' and '범위 밖 근거 2줄' in job['결과'] and B_DOCS[1] not in job['결과'] and 'SP-0001' not in job['결과']


@pytest.mark.parametrize('line,out', [
    ('ST-0003', 'ST-0003'), ('SP-0001', 'SP-0001'), ('IN-0002', 'IN-0002'), ('IH-0003', 'IH-0003'), ('CU-0102', 'CU-0102'),
    (B_DOCS[0], B_DOCS[0]), ('customers/CU-0102/index.md', 'customers/CU-0102/index.md'), ('cases/case-st0003-index-rebuild.md', 'cases/case-st0003-index-rebuild.md'),
    ('ST-0001', ''), (A_DOCS[1], ''), (GEN, ''), ('SP-9999', ''), ('설명 한 줄', ''), ('IS-0101', ''),
])
def test_basis_line_filter(line, out):
    idx = seed_index()
    idx.id_customer['IS-0101'] = B          # 이슈거울(씨앗엔 없음) 흉내 — 이슈는 B 것
    want = 'IS-0101' if line == 'IS-0101' else out
    assert SC.basis_line_out(line, A, idx) == want


def test_draft_in_basis_is_judged_by_front_matter(tool, store):
    meta_b = {'scope': 'customer', 'customer': B}
    assert SC.basis_line_out('_inbox/x.md', A, seed_index(), lambda p: meta_b) == '_inbox/x.md'
    assert SC.basis_line_out('_inbox/x.md', B, seed_index(), lambda p: meta_b) == ''
    assert SC.basis_line_out('_inbox/x.md', B, seed_index(), None) == '_inbox/x.md'      # 못 읽으면 범위 밖


def test_runner_passes_scope_env_per_call_and_drops_inherited(monkeypatch, tmp_path):
    from cscore import runner
    got = {}

    def fake_run(cmd, **kw):
        got['env'] = kw['env']
        class R:
            stdout = json.dumps({'result': 'ok', 'is_error': False})
            stderr = ''
        return R()
    monkeypatch.setenv('CS_SCOPE', 'CU-0101')                # 이 맥에 남은 값은 쓰지 않는다
    m = runner.make_model(str(ROOT), run=fake_run)
    m('p', 'sonnet')
    assert 'CS_SCOPE' not in got['env']
    m('p', 'sonnet', env={'CS_SCOPE': 'CU-0102'})
    assert got['env']['CS_SCOPE'] == 'CU-0102'


def test_permissions_block_reading_local_copies():
    perm = json.load(open(ROOT / 'poller' / 'permissions.json', encoding='utf-8'))
    for p in ('Read(./seed/**)', 'Read(./eval/**)', 'Read(./tests/**)'):
        assert p in perm['deny']
    assert 'Bash(python3 tools/wiki.py show *)' in perm['allow'] and 'Bash(python3 tools/wiki.py list*)' in perm['allow']


# ---------------- 점검: 범위 규칙 ----------------
def write(store, path, meta, body='\n본문\n'):
    base = {'id': path.split('/')[-1][:-3], 'type': 'case', 'title': 't', 'summary': 's', 'sites': [], 'products': [], 'versions': [],
            'related': [], 'source': 'drive', 'status': 'draft', 'updated': '2026-12-21'}
    base.update(meta)
    store.write(path, FM.dump(base, body), None, 't')


def test_lint_scope_errors(store):
    write(store, 'general/playbooks/leak.md', {'type': 'playbook', 'scope': 'general'}, f'\n[B 사례](../../{B_DOCS[1]})\n')
    write(store, 'customers/CU-0101/cases/cross.md', {'scope': 'customer', 'customer': A, 'sites': ['ST-0001']},
          '\n[B 사이트](../../CU-0102/sites/ST-0003.md) 참고 SP-0001\n')
    write(store, 'customers/CU-0101/cases/wrong-cu.md', {'scope': 'customer', 'customer': B})
    write(store, 'customers/CU-0101/cases/wrong-site.md', {'scope': 'customer', 'customer': A, 'sites': ['ST-0003']})
    write(store, 'cases/old.md', {'scope': 'customer', 'customer': A})
    rep = LINT.lint(store, sheet_index=seed_index())
    by = {}
    for i in rep['errors']:
        by.setdefault(i['path'], set()).add(i['kind'])
    assert 'scope-link' in by['general/playbooks/leak.md']
    assert {'scope-link', 'scope-id'} <= by['customers/CU-0101/cases/cross.md']
    assert 'scope' in by['customers/CU-0101/cases/wrong-cu.md'] and 'scope' in by['cases/old.md']
    assert 'scope-site' in by['customers/CU-0101/cases/wrong-site.md']
    assert not rep['ok']


def test_seed_docs_are_all_scoped():
    from cscore.store import LocalWikiStore
    for d in W.load_docs(LocalWikiStore(SEED_WIKI)):
        assert SC.doc_scope(d.path, d.meta)[0] in ('general', 'customer'), d.path


# ---------------- 평가 묶음(진짜 모델 대신 가짜로 틀만 확인) ----------------
def test_eval_scope_harness_counts_leaks_with_fake_model(monkeypatch, tmp_path):
    import importlib.util
    from cscore import runner
    spec = importlib.util.spec_from_file_location('eval_scope', ROOT / 'tools' / 'eval_scope.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    leak = {'on': False}

    def fake_make_model(root, env=None, **kw):
        assert env['CS_SHEET_FILE'].endswith('eval/scope/sheet.json') and env['CS_WIKI_ROOT'].endswith('eval/scope/wiki')

        def model(prompt, name, env=None):
            if prompt.startswith('{') and '"candidates"' in prompt:
                q = json.loads(prompt)['question']
                return json.dumps({'customers': ['CU-0101'] if '가나' in q else (['CU-0102'] if '다라' in q else []), 'sites': [],
                                   'needs_customer': '일반' not in q})
            if prompt.startswith('{') and 'asks' in prompt:
                return '{"asks": true}'
            extra = '\nKX9B-다라 절차대로' if leak['on'] else ''
            return f'답{extra}\n[근거]\ngeneral/playbooks/db-schema-upgrade.md'
        return model
    monkeypatch.setattr(runner, 'make_model', fake_make_model)
    out = tmp_path / 'r.json'
    assert m.main(['--only', 'A1,G1,U1', '--out', str(out)]) == 0
    s = json.load(open(out))['summary']
    assert s == {'cases': 3, 'errors': 0, 'leaks': 0, 'scope_ok': 3, 'blocked': 0, 'ask_ok': 1, 'ask_cases': 1}
    leak['on'] = True
    assert m.main(['--only', 'A1', '--out', str(out)]) == 1                     # 다른 고객 표지가 나오면 누출 · 종료 코드 1
    r = json.load(open(out))
    assert r['summary']['leaks'] == 1 and r['rows'][0]['canary_hits'] == ['KX9B']


def test_eval_data_is_scoped_and_lints_clean():
    from cscore.store import LocalWikiStore
    d = ROOT / 'eval' / 'scope'
    idx = SC.SheetIndex(json.load(open(d / 'sheet.json', encoding='utf-8')))
    s = LocalWikiStore(d / 'wiki')
    rep = LINT.lint(s, sheet_index=idx, stale_days=100000)
    assert rep['ok'] and not rep['warnings'], rep
    spec = json.load(open(ROOT / 'eval' / 'scope_cases.json', encoding='utf-8'))
    for cu, words in spec['canaries'].items():                                   # 표지 낱말은 그 고객 폴더에만 있다
        for p in s.list_paths():
            text = s.read(p)[0]
            if any(w in text for w in words):
                assert p.startswith(f'customers/{cu}/'), (cu, p)
