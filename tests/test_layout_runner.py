import json
import os

from cscore import google, layout, runner
from cscore.fakes import FakeDrive

GROUPS = {'factory': ['f@x.test'], 'sales': ['s@x.test'], 'cs': ['c@x.test'], 'po': ['p@x.test'], 'sales_assistant': ['sa@x.test'],
          'cs_agent': ['agent@x.test'], 'field': ['fd@x.test']}


def test_plan_is_pure_and_matches_rules():
    p = layout.plan(GROUPS, '(예제)')
    assert p['folders'] == ['공장(예제)', '영업(예제)', 'CS(예제)']
    assert p['subfolders'] == {'CS(예제)': ['CS 위키(예제)'], 'CS(예제)/CS 위키(예제)': ['_inbox', 'general', 'customers']}
    by = lambda t: {(s['email'], s['role']) for s in p['shares'] if s['target'] == t}
    assert by('공장(예제)') == {('f@x.test', '편집'), ('p@x.test', '편집')}
    assert by('CS(예제)') == {('agent@x.test', '편집'), ('c@x.test', '보기'), ('p@x.test', '보기')}   # 사람은 보기만, 영업은 폴더 전체를 보지 않음
    assert by('CS(예제)/CS 관리(예제)') == {('sa@x.test', '편집'), ('fd@x.test', '편집'), ('s@x.test', '보기')}   # 시트 파일(영업 보기 — D14)
    assert by('CS(예제)/CS 위키(예제)/general') == {('s@x.test', '보기')} == by('CS(예제)/CS 위키(예제)/index.md')
    assert by('CS(예제)/CS 위키(예제)/_inbox') == {('fd@x.test', '편집')}                  # 위키는 _inbox 만 현장 편집
    assert ('s@x.test', '편집') in by('영업(예제)') and ('sa@x.test', '편집') in by('영업(예제)')


def test_customer_folders_only_for_that_customers_owner():
    """고객사 전용 폴더는 CS(폴더 물려받음)와 그 고객 담당 영업만 — 다른 영업은 일반 · 루트 색인만."""
    g = dict(GROUPS, sales=['s@x.test', 's2@x.test'], customer_owners={'CU-0101': ['s@x.test'], 'CU-0102': 's2@x.test', 'nope': ['z@x.test']})
    p = layout.plan(g, '', customers=['CU-0101', 'CU-0102', 'CU-0103'])
    by = lambda t: {(s['email'], s['role']) for s in p['shares'] if s['target'] == t}
    assert p['subfolders']['CS/CS 위키/customers'] == ['CU-0101', 'CU-0102', 'CU-0103']
    assert by('CS/CS 위키/customers/CU-0101') == {('s@x.test', '보기')}
    assert by('CS/CS 위키/customers/CU-0102') == {('s2@x.test', '보기')}
    assert by('CS/CS 위키/customers/CU-0103') == set()                     # 담당이 없으면 CS 만
    assert not any(s['email'] == 'z@x.test' for s in p['shares'])         # 꼴이 틀린 고객 ID 는 무시
    assert ('s@x.test', '보기') not in by('CS') and ('s2@x.test', '보기') not in by('CS')
    d = FakeDrive()
    ids = layout.apply(d, p, d.root)
    sees = lambda e, k: any(x['email'] == e for x in d.permissions(ids[k]))
    assert sees('s@x.test', 'CS/CS 위키/customers/CU-0101') and not sees('s@x.test', 'CS/CS 위키/customers/CU-0102')
    assert sees('c@x.test', 'CS/CS 위키/customers/CU-0102')              # CS 는 CS 폴더에서 물려받음
    assert sees('s2@x.test', 'CS/CS 위키/general') and not sees('s2@x.test', 'CS/CS 위키/customers/CU-0101')


def test_prune_lists_old_sales_view_on_cs_folder_only_when_asked():
    d = FakeDrive()
    p = layout.plan(GROUPS)
    ids = layout.apply(d, p, d.root)
    d.share(ids['CS'], 's@x.test', '보기')                                  # 옛 표(영업 → CS 폴더 보기)
    acts, notes = layout.diff_shares(d, p, ids)
    assert not [a for a in acts if a['op'] == 'remove'] and any('s@x.test' in n and '--prune' in n for n in notes)
    acts, _ = layout.diff_shares(d, p, ids, prune=True)
    rm = [a for a in acts if a['op'] == 'remove']
    assert [(a['target'], a['email']) for a in rm] == [('CS', 's@x.test')]
    layout.apply_shares(d, rm)
    assert not any(x['email'] == 's@x.test' for x in d.permissions(ids['CS/CS 위키/customers'] if 'CS/CS 위키/customers' in ids else ids['CS']))


def test_apply_idempotent_and_check_clean():
    d = FakeDrive()
    p = layout.plan(GROUPS)
    ids = layout.apply(d, p, d.root)
    assert layout.apply(d, p, d.root) == ids
    assert len([f for f in d.files.values() if f['name'] == 'CS']) == 1
    assert 'CS/CS 위키' in ids and 'CS/CS 위키/_inbox' in ids
    assert layout.check(d, ids, p, company_domain='x.test') == []


def test_check_reports_sales_edit_outside_domain_and_missing():
    d = FakeDrive()
    p = layout.plan(GROUPS)
    ids = layout.apply(d, p, d.root)
    d.share(ids['CS'], 's@x.test', '편집')                                   # 영업이 CS 폴더 편집(표에 없음 — 고객사 폴더까지 물려받음)
    d.share(ids['CS/CS 위키/general'], 's@x.test', '편집')                   # 일반 위키는 영업 보기만인데 편집
    d.share(ids['CS'], 'evil@other.test', '보기')
    d.perms[ids['공장']].pop('p@x.test')
    errs = layout.check(d, ids, p, company_domain='x.test')
    assert any('영업은 보기만' in e and 'general' in e for e in errs)
    assert any(e.startswith('CS: 표에 없는 공유 s@x.test') for e in errs)
    assert any('회사 밖' in e and 'evil@other.test' in e for e in errs)
    assert any('p@x.test' in e and '공유가 없어요' in e for e in errs)


def test_layout_command_writes_nothing(tmp_path, monkeypatch, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location('toolsheet', os.path.join(os.path.dirname(__file__), '..', 'tools', 'sheet.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    (tmp_path / 'cs-agent.json').write_text(json.dumps({'groups': GROUPS}))
    monkeypatch.setattr(m, 'ROOT', str(tmp_path))
    from cscore.fakes import FakeSheets
    api = FakeSheets()
    assert m.main(['layout', '--suffix', '(예제)'], api=api) == 0
    out = json.loads(capsys.readouterr().out)
    assert out['folders'][2] == 'CS(예제)' and api.writes() == []


# ---- 실행기 · 토큰(진짜 구글 · 진짜 claude 없이) ----
class R:
    def __init__(self, out, err=''):
        self.stdout, self.stderr = out, err


def test_runner_builds_restricted_command_and_reads_result(tmp_path):
    seen = {}

    def run(cmd, **kw):
        seen['cmd'], seen['kw'] = cmd, kw
        return R(json.dumps({'result': '답\n[근거]\nST-0001'}))
    m = runner.make_model(runner.ROOT, run=run)
    assert m('질문', 'sonnet') == '답\n[근거]\nST-0001'
    cmd = seen['cmd']
    assert cmd[1] == '-p' and '--allowedTools' in cmd and '--disallowedTools' in cmd and 'Bash(rm *)' in cmd
    assert 'Bash(python3 tools/sheet.py init*)' in cmd and 'Edit(./CLAUDE.md)' in cmd
    assert seen['kw']['cwd'] == runner.ROOT


def test_runner_errors():
    import pytest
    m = runner.make_model(runner.ROOT, run=lambda c, **k: R('not json', 'boom'))
    with pytest.raises(RuntimeError):
        m('q', 'sonnet')
    m = runner.make_model(runner.ROOT, run=lambda c, **k: R(json.dumps({'is_error': True, 'result': '한도'})))
    with pytest.raises(RuntimeError):
        m('q', 'sonnet')


def test_google_token_reads_collector_style_file_without_writing(tmp_path, monkeypatch):
    tok = tmp_path / 'token.json'
    tok.write_text(json.dumps({'client_id': 'cid', 'client_secret': 'sec', 'refresh_token': 'rt', 'expires_at': 0}))
    before = tok.read_text()
    monkeypatch.setattr(google, 'TOKEN', str(tok))
    google._CACHE.clear()
    sent = {}

    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({'access_token': 'new', 'expires_in': 3600}).encode()

    def opener(url, body, timeout):
        sent['body'] = body.decode()
        return Resp()
    assert google._access_token(opener) == 'new'
    assert 'refresh_token=rt' in sent['body']
    assert tok.read_text() == before                  # 수집기 토큰 파일을 건드리지 않는다
    assert google._access_token(opener) == 'new'      # 메모리 캐시
    assert 'cs-orchestrator' not in google.TOKEN


def test_owner_is_not_listed_or_shared_and_duplicate_groups_merge():
    g = dict(GROUPS, po=['agent@x.test'], cs_agent=['agent@x.test'])           # 같은 사람이 보기(po) + 편집(cs_agent)
    p = layout.plan(g)
    rows = [s for s in p['shares'] if s['target'] == 'CS' and s['email'] == 'agent@x.test']
    assert rows == [{'target': 'CS', 'group': 'cs_agent', 'email': 'agent@x.test', 'role': '편집'}]
    d = FakeDrive()
    ids = layout.apply(d, p, d.root)
    d2 = FakeDrive()
    d2.perms['d99'] = {}
    # 소유자가 계획 안의 사람이면 공유하지 않고, 점검은 소유자 줄을 표 밖으로 본다
    d3 = FakeDrive()
    top = d3.mkdir('CS', d3.root)
    d3.perms[top] = {'owner@x.test': '소유'}
    p3 = layout.plan({'cs_agent': ['owner@x.test'], 'cs': ['c@x.test']})
    layout.apply(d3, p3, d3.root)
    assert d3.perms[top] == {'owner@x.test': '소유', 'c@x.test': '보기'}
    assert layout.check(d3, {'CS': top}, p3) == []
    d3.share(top, 'stranger@x.test', '보기')
    assert any('표에 없는 공유 stranger@x.test' in e for e in layout.check(d3, {'CS': top}, p3))


def test_google_call_retries_429_and_get_5xx_but_not_post_5xx(monkeypatch):
    import io
    import urllib.error
    calls = []

    def opener(codes):
        def urlopen(req, timeout=60):
            calls.append(req.get_method())
            c = codes.pop(0)
            if c != 200:
                raise urllib.error.HTTPError(req.full_url, c, 'x', {}, io.BytesIO(b'{}'))
            class R:
                def __enter__(self): return self
                def __exit__(self, *a): return False
                def read(self): return b'{"ok": 1}'
            return R()
        return urlopen
    monkeypatch.setattr(google, '_access_token', lambda: 't')
    monkeypatch.setattr(google.urllib.request, 'urlopen', opener([429, 429, 200]))
    assert google.call('POST', 'https://x', sleep=lambda s: None) == {'ok': 1} and len(calls) == 3
    calls.clear()
    monkeypatch.setattr(google.urllib.request, 'urlopen', opener([503, 200]))
    assert google.call('GET', 'https://x', sleep=lambda s: None) == {'ok': 1}
    calls.clear()
    monkeypatch.setattr(google.urllib.request, 'urlopen', opener([503, 200]))
    import pytest
    with pytest.raises(google.GoogleError) as e:
        google.call('POST', 'https://x', sleep=lambda s: None)               # 쓰기는 두 번 들어갈 수 있어 다시 보내지 않음
    assert e.value.code == 503 and calls == ['POST']
