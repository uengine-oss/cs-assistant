from cscore import schema as S
from cscore import setup as setup_mod
from cscore.fakes import FakeSheets
from conftest import ACCOUNTS


def test_init_makes_all_tabs_with_headers(api, sid):
    book = api.books[sid]
    assert list(book['tabs']) == list(S.TABS)           # 기본 탭 Sheet1 은 지워지고 형식 탭만, 순서대로
    for tab, head in S.TABS.items():
        assert book['tabs'][tab]['rows'][0] == head
        assert book['tabs'][tab]['frozen'] == 1
    assert book['parent'] == 'folder-1'


def test_headers_cover_design_columns():
    assert S.TABS['사이트'][:2] == ['사이트ID', '고객ID']
    for col in ('사이트ID', '날짜', '증상', '원인', '조치', '올리기 전 판', '올린 판', '남은 위험', '출처', '상태',
                '접수자', '정정 대상', '옛 번호', '지문', '처리상태'):
        assert col in S.TABS['지원이력']
    assert S.TABS['질문'][:8] == ['질문ID', '시각', '출처', '접수자', '등급', '질문', '확인', '마감']   # 요청 칸
    assert S.TABS['질문'][8:] == ['상태', '답', '근거', '처리 시각']                                  # 응답 칸


def test_validation_dropdowns(api, sid):
    sup = api.books[sid]['tabs']['지원이력']['validations']
    idx = {v['startColumnIndex']: v['values'] for v in sup}
    assert idx[S.TABS['지원이력'].index('상태')] == ['현장등록', '확인됨', '취소됨']
    assert idx[S.TABS['지원이력'].index('처리상태')] == ['접수', '처리중', '해결', '보류']
    assert idx[S.TABS['지원이력'].index('출처')] == S.SOURCES


def test_protection_layout_append_only_areas(api, sid):
    tabs = api.books[sid]['tabs']
    # 접수함: 요청 칸(접수시각~지문)은 cs · field 가 편집, 「처리」 이후는 cs 만
    prs = tabs['접수함']['protections']
    assert len(prs) == 3
    head = S.TABS['접수함']
    req, done, issue = prs
    assert issue['range']['startColumnIndex'] == head.index('이슈ID') and ACCOUNTS['field'] in issue['editors']['users']   # 이슈ID 는 요청 칸
    assert req['range']['startColumnIndex'] == 0 and req['range']['endColumnIndex'] == head.index('지문') + 1
    assert set(req['editors']['users']) == {ACCOUNTS['cs'], ACCOUNTS['field']}
    assert done['range']['startColumnIndex'] == head.index('처리')
    assert done['editors']['users'] == [ACCOUNTS['cs']]
    # 질문: 요청 칸 cs · aicto, 응답 칸 cs 만
    q = tabs['질문']['protections']
    qh = S.TABS['질문']
    assert set(q[0]['editors']['users']) == {ACCOUNTS['cs'], ACCOUNTS['aicto'], ACCOUNTS['field']}
    assert q[1]['range']['startColumnIndex'] == qh.index('확인') and set(q[1]['editors']['users']) == {ACCOUNTS['cs'], ACCOUNTS['aicto']}   # field 는 확인 칸을 못 쓴다
    assert q[3]['range']['startColumnIndex'] == qh.index('상태') and q[3]['editors']['users'] == [ACCOUNTS['cs']]
    # 원천 · 거울 · 변경기록은 cs 만(나머지는 보기만)
    for tab in S.ORIGIN_TABS + S.MIRROR_TABS + ['변경기록', '설정', '작업']:
        pr = tabs[tab]['protections']
        assert len(pr) == 1 and pr[0]['editors']['users'] == [ACCOUNTS['cs']], tab
        assert pr[0]['warningOnly'] is False
    # field 계정은 접수함 요청 칸 말고는 어디에도 편집자로 없다
    for tab, t in tabs.items():
        for pr in t['protections']:
            if ACCOUNTS['field'] in pr['editors']['users']:
                assert tab in ('접수함', '질문')


def test_every_column_is_covered_by_protection():
    for tab, head in S.TABS.items():
        covered = set()
        for start, end, _ in S.PROTECTION[tab]:
            s, e = S.column_range(tab, start, end)
            covered |= set(range(s, e + 1))
        assert covered == set(range(1, len(head) + 1)), tab


def test_migrate_is_idempotent(api, sid):
    n = len(api.writes())
    assert setup_mod.migrate(api, sid, ACCOUNTS) == []
    assert len(api.writes()) == n          # 두 번째 돌려도 아무것도 쓰지 않는다


def test_migrate_adds_missing_tab_and_column_without_touching_data(api, sid):
    setup_mod.seed(api, sid, __import__('conftest').SEED)
    tabs = api.books[sid]['tabs']
    del tabs['연동']
    tabs['사이트']['rows'][0] = tabs['사이트']['rows'][0][:-1]             # 마지막 칸 머리글 빠짐
    before = [list(r) for r in tabs['지원이력']['rows']]
    p = setup_mod.plan(api, sid)
    assert p['add_tabs'] == ['연동'] and p['add_columns'] == {'사이트': ['반입용 이메일']}
    done = setup_mod.migrate(api, sid, ACCOUNTS)
    assert any('연동' in d for d in done) and any('반입용 이메일' in d for d in done)
    assert tabs['사이트']['rows'][0] == S.TABS['사이트']
    assert tabs['지원이력']['rows'] == before
    assert setup_mod.plan(api, sid)['add_tabs'] == []


def test_migrate_reports_mismatch_and_leaves_it(api, sid):
    tabs = api.books[sid]['tabs']
    tabs['연동']['rows'][0] = ['방식', 'IN ID'] + tabs['연동']['rows'][0][2:]
    done = setup_mod.migrate(api, sid, ACCOUNTS)
    assert any('건드리지 않았습니다' in d for d in done)
    assert tabs['연동']['rows'][0][0] == '방식'


def test_dry_run_writes_nothing(api):
    s = api.create_spreadsheet('빈 시트')
    n = len(api.writes())
    out = setup_mod.migrate(api, s, ACCOUNTS, dry_run=True)
    assert len(out) >= len(S.TABS) and len(api.writes()) == n


def test_seed_skips_nonempty_and_fills_fingerprint(api, sid):
    out = setup_mod.seed(api, sid, __import__('conftest').SEED)
    assert any('지원이력 2행' in o for o in out)
    head = S.TABS['지원이력']
    for r in api.books[sid]['tabs']['지원이력']['rows'][1:]:
        assert r[head.index('지문')]
    again = setup_mod.seed(api, sid, __import__('conftest').SEED)
    assert all(a.startswith('건너뜀') for a in again)


def test_ids_next_and_parse():
    assert S.next_id('사이트', ['ST-0001', 'ST-0003']) == 'ST-0004'
    assert S.next_id('지원이력', []) == 'SP-0001'
    assert S.next_id('연동', ['IN-0009']) == 'IN-0010'
    assert S.parse_id('CU-0101') == ('CU', 101)
    assert S.parse_id('ST-12') is None and S.parse_id('XX-0001') is None and S.parse_id('ST-00a1') is None


def test_seed_data_valid_against_check(api, seeded, clock):
    from cscore.sheet import SheetTool
    r = SheetTool(api, seeded, clock=clock).check()
    assert r['ok'], r['errors']


def test_default_tab_in_any_locale_is_removed_by_position_not_name(api):
    from cscore import setup as setup_mod
    sid = api.create_spreadsheet('시험')
    first = api.books[sid]['tabs'].pop('Sheet1')               # 한국어 로케일: 「시트1」 이 첫 탭
    api.books[sid]['tabs'] = {'시트1': first, **api.books[sid]['tabs']}
    setup_mod.migrate(api, sid)
    assert '시트1' not in api.books[sid]['tabs'] and list(api.books[sid]['tabs']) == list(S.TABS)


def test_default_tab_with_values_is_kept(api):
    from cscore import setup as setup_mod
    sid = api.create_spreadsheet('시험')
    api.values_set(sid, 'Sheet1', 1, ['누가 쓴 글'])
    setup_mod.migrate(api, sid)
    assert 'Sheet1' in api.books[sid]['tabs']


def test_migrate_refills_protection_after_column_growth(api, sid):
    """열이 늘어난 탭: 옛 범위(끝 열이 다름)는 지우고 새 범위를 채워 보호가 빈 틈을 남기지 않는다."""
    t = api.books[sid]['tabs']['지원이력']
    t['protections'][0]['range']['endColumnIndex'] -= 1            # 옛 배치(한 칸 짧음)
    from cscore import setup as setup_mod
    setup_mod.migrate(api, sid, ACCOUNTS)
    spans = [(p['range']['startColumnIndex'], p['range']['endColumnIndex']) for p in t['protections']]
    assert spans == [(0, len(S.TABS['지원이력']))]


def test_duplicate_protection_ranges_are_removed(api, sid):
    from cscore import setup as setup_mod
    t = api.books[sid]['tabs']['지원이력']
    import copy
    dup = copy.deepcopy(t['protections'][0]); api._n += 1; dup['protectedRangeId'] = api._n
    t['protections'].append(dup)
    assert any('중복' in w for w in setup_mod.apply_accounts(api, sid, ACCOUNTS, '', dry_run=True))
    setup_mod.apply_accounts(api, sid, ACCOUNTS, '')
    assert len(t['protections']) == 1
    assert setup_mod.apply_accounts(api, sid, ACCOUNTS, '') == []
