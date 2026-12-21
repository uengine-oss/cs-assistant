import pytest

from cscore.drive import DriveWikiStore, sync
from cscore.fakes import FakeDrive
from cscore.store import LocalWikiStore, RevisionConflict, WikiPathError


@pytest.fixture(params=['local', 'drive'])
def st(request, tmp_path):
    log = []
    if request.param == 'local':
        s = LocalWikiStore(tmp_path / 'w', on_change=log.append)
    else:
        d = FakeDrive()
        s = DriveWikiStore(d, d.root, on_change=log.append)
    s.log = log
    return s


def test_create_read_update(st):
    r1 = st.write('cases/a.md', '하나', None, '담당', '처음')
    text, rev = st.read('cases/a.md')
    assert text == '하나' and rev == r1 and st.exists('cases/a.md') and st.list_paths() == ['cases/a.md']
    r2 = st.write('cases/a.md', '둘', rev, '담당', '고침')
    assert r2 != r1 and st.read('cases/a.md')[0] == '둘'
    assert [e['what'] for e in st.log] == ['만듦', '고침']
    assert st.log[1]['prev_rev'] == r1 and st.log[1]['who'] == '담당' and st.log[1]['why'] == '고침'


def test_conflict_when_changed_since_read(st):
    st.write('a.md', '원본', None)
    _, rev = st.read('a.md')
    st.write('a.md', '먼저 쓴 쪽', rev)
    with pytest.raises(RevisionConflict):
        st.write('a.md', '나중 쪽', rev)               # 그사이 바뀌었어요 — 덮어쓰지 않음
    assert st.read('a.md')[0] == '먼저 쓴 쪽'
    with pytest.raises(RevisionConflict):
        st.write('a.md', '새 파일처럼', None)           # 있는 문서를 버전 없이 쓰기도 거절


def test_history_and_restore(st):
    st.write('a.md', 'v1', None)
    _, r1 = st.read('a.md')
    st.write('a.md', 'v2', r1)
    _, r2 = st.read('a.md')
    assert len(st.history('a.md')) >= 2
    st.restore('a.md', r1, r2, '담당', '잘못 고침')
    assert st.read('a.md')[0] == 'v1'
    assert st.log[-1]['what'] == '되돌림'
    with pytest.raises(Exception):
        st.restore('a.md', r1, r2)                     # 오래된 버전 기준 되돌리기는 거절


def test_inbox_append_only_new_files(st):
    p1, _ = st.append_inbox('draft-a', '초안 1', '현장 김')
    p2, _ = st.append_inbox('draft-a', '초안 2', '현장 박')
    assert p1 == '_inbox/draft-a.md' and p2 == '_inbox/draft-a-2.md'
    assert st.read(p1)[0] == '초안 1'                 # 기존 초안은 그대로
    with pytest.raises(WikiPathError):
        st.append_inbox('../sites/ST-0001', 'x')
    with pytest.raises(WikiPathError):
        st.append_inbox('a/b', 'x')


def test_path_safety(st):
    for bad in ('../x.md', '/etc/x.md', 'a.txt', '.history/x.md'):
        with pytest.raises(WikiPathError):
            st.write(bad, 'x', None)
    assert not st.exists('../x.md')


def test_sync_local_to_drive_is_idempotent_and_respects_conflicts(tmp_path, wiki_root):
    local = LocalWikiStore(wiki_root)
    d = FakeDrive()
    ds = DriveWikiStore(d, d.root)
    out = sync(local, ds)
    assert len(out['created']) == len(local.list_paths()) and not out['updated']
    assert sorted(ds.list_paths()) == sorted(local.list_paths())
    assert ds.read('customers/CU-0101/sites/ST-0001.md')[0] == local.read('customers/CU-0101/sites/ST-0001.md')[0]
    again = sync(local, ds)
    assert not again['created'] and not again['updated']
    t, rev = local.read('customers/CU-0101/sites/ST-0001.md')
    local.write('customers/CU-0101/sites/ST-0001.md', t + '\n추가\n', rev)
    assert sync(local, ds)['updated'] == ['customers/CU-0101/sites/ST-0001.md']
    # 드라이브 쪽에서 새로 refresh 한 저장소가 같은 내용을 본다
    assert DriveWikiStore(d, d.root).read('customers/CU-0101/sites/ST-0001.md')[0].endswith('추가\n')
