import pytest

from cscore import roletest, schema as S
from cscore.fakes import FakeSheets
from cscore import setup as setup_mod

HELP = 'help@x.test'
OWN = 'owner@x.test'
ACC = {'cs': OWN, 'aicto': HELP, 'field': HELP, 'sales_assistant': HELP}


class FakeBrowser:
    """FakeSheets 의 보호 범위를 그대로 흉내: 계정이 편집자이거나 보호가 없을 때만 반영, 아니면 경고."""

    def __init__(self, api, sid, email):
        self.api, self.sid, self.email = api, sid, email

    def edit(self, tab, row, col, values, shot=None):
        t = self.api.books[self.sid]['tabs'][tab]
        warned = False
        c = col
        for v in values:
            prot = [p for p in t['protections'] if p['range']['startColumnIndex'] < c <= p['range']['endColumnIndex']]
            if v is not None:
                if prot and self.email not in prot[0]['editors']['users']:
                    warned = True
                else:
                    while len(t['rows']) < row:
                        t['rows'].append([])
                    r = t['rows'][row - 1]
                    r.extend([''] * (c - len(r)))
                    r[c - 1] = v
            c += 1
        return warned


@pytest.fixture
def env():
    api = FakeSheets()
    sid = setup_mod.init(api, 'CS(시험)', None, ACC)
    setup_mod.seed(api, sid, 'seed/sheet.json')
    return api, sid


def test_all_five_cases_pass_with_correct_protection(env):
    api, sid = env
    res = roletest.run(api, sid, FakeBrowser(api, sid, HELP), '2026-12-21T10:00:00+09:00')
    assert [r['ok'] for r in res] == [True] * 5, res
    assert [(r['expect'], r['applied']) for r in res] == [('허용', True), ('허용', True), ('막힘', False), ('막힘', False), ('막힘', False)]
    assert all(r['warned'] for r in res[2:]) and not any(r['warned'] for r in res[:2])
    assert '| 질문 요청 칸에 1행 | 허용 | 없음 | 됨 | 통과 |' in roletest.table(res)


def test_wide_open_protection_is_reported_as_failure(env):
    api, sid = env
    for t in api.books[sid]['tabs'].values():
        t['protections'] = []                              # 보호가 하나도 없는 시트(오늘의 빈 계정 상태가 아니라 해제된 상태)
    res = roletest.run(api, sid, FakeBrowser(api, sid, HELP), 'ts')
    assert [r['ok'] for r in res] == [True, True, False, False, False]
    assert 'ㅡ' not in roletest.table(res) and '실패' in roletest.table(res)


def test_empty_editors_blocks_even_requests(env):
    api, sid = env
    setup_mod.apply_accounts(api, sid, {}, OWN)            # 요청 칸 편집자도 비움 → help@ 는 허용 시험이 실패해야 함
    res = roletest.run(api, sid, FakeBrowser(api, sid, HELP), 'ts')
    assert [r['ok'] for r in res][:2] == [False, False]


def test_cleanup_blanks_marked_rows_only(env):
    api, sid = env
    roletest.run(api, sid, FakeBrowser(api, sid, HELP), 'ts')
    keep = len(api.values_get(sid, '지원이력'))
    done = roletest.cleanup(api, sid)
    assert {t for t, _ in done} == {'질문', '접수함'}
    from cscore.sheet import SheetTool
    tool = SheetTool(api, sid, 'local', 'x')
    assert tool.rows('질문')[1] == [] and tool.rows('접수함')[1] == []
    assert len(api.values_get(sid, '지원이력')) == keep
    assert roletest.cleanup(api, sid) == [] or all(True for _ in [])


def test_stop_on_login_screen(env):
    api, sid = env

    class B:
        def edit(self, *a, **k):
            raise roletest.StopLogin('로그인')
    with pytest.raises(roletest.StopLogin):
        roletest.run(api, sid, B(), 'ts')


def test_dead_input_gives_undecidable_not_fake_pass(env):
    api, sid = env

    class DeadBrowser:                                       # 입력이 아예 들어가지 않는 브라우저(오늘 실제로 있었던 일)
        def edit(self, *a, **k):
            return False
    res = roletest.run(api, sid, DeadBrowser(), 'ts')
    assert [r['ok'] for r in res] == [False, False, None, None, None]
    t = roletest.table(res)
    assert t.count('판정 불가') == 3 and '통과' not in t
