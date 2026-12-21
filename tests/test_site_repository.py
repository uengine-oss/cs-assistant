"""Only temporary Git repositories and an in-memory GitHub fixture. No API writes."""
import json

import pytest

from cscore import site_repository as repo


SID = 'ST-0001'
EVENT = 'abcde0123456789f'
SLUG = 'example-org/lite-site-st-0001'
URL = 'https://github.com/' + SLUG + '.git'


@pytest.fixture
def local(tmp_path, monkeypatch):
    source, fork, upstream = (tmp_path / p for p in ('src', 'fork.git', 'upstream.git'))
    git = repo._git
    for path in (fork, upstream):
        git(tmp_path, 'init', '-q', '--bare', '--initial-branch=main', str(path))
    git(tmp_path, 'init', '-q', '--initial-branch=main', str(source))
    git(source, 'remote', 'add', 'origin', repo.UPSTREAM)
    for filename in ('server/history', '.github/workflows/action.yml', '.env', 'desktop/main.js'):
        path = source / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('forbidden')
    def commit():
        git(source, 'add', '.')
        git(source, '-c', 'user.name=Source', '-c', 'user.email=source@example.invalid', 'commit', '-qm', 'source')
        head = git(source, 'rev-parse', 'HEAD').decode().strip()
        git(source, 'update-ref', 'refs/remotes/origin/main', head)
        git(source, 'push', upstream.as_uri(), 'main')
        return head
    commit()
    for fn in repo.FRONTEND:
        path = source / fn
        if fn in ('src', 'i18n', 'public'):
            path /= 'file'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('frontend')
    head = commit()
    (source / 'src/file').write_text('uncommitted changes must never ship')
    monkeypatch.setattr(repo, 'SOURCE', source)
    monkeypatch.setattr(repo, 'STATE', tmp_path / 'state')
    state = dict(calls=0, head=head, commit=commit, fork=fork, source=source, repo=None)

    def api(route, payload=None):
        if payload is not None:
            state['calls'] += 1
            assert route == 'orgs/example-org/repos'
            assert payload['name'] == 'lite-site-st-0001'
            assert payload['private'] and not payload['auto_init']
            assert SID not in payload['description'] and EVENT not in payload['description']
            if state['repo']:
                raise repo.ProvisionError('already exists')
            state['repo'] = {'id': 42, 'full_name': SLUG, 'private': True, 'fork': False,
                             'visibility': 'private', 'archived': False, 'permissions': {'push': True},
                             'description': payload['description']}
            if state.get('lost_response'):
                raise repo.ProvisionError('connection lost')
        else:
            assert route == 'repos/' + SLUG
        return state['repo']

    def offline(cwd, *args, **kwargs):
        remotes = {repo.UPSTREAM: upstream.as_uri(), URL: fork.as_uri()}
        argv = [remotes.get(arg, arg) for arg in args]
        assert all('https://' not in arg for arg in argv)
        if args[0] == 'push':
            assert args[2] == URL and args[3].endswith(':refs/heads/main')
            if state.pop('fail_push', False):
                raise repo.ProvisionError('interrupted')
        return git(cwd, *argv, **kwargs)
    monkeypatch.setattr(repo, '_api', api)
    monkeypatch.setattr(repo, '_git', offline)
    return state


def test_frontend_only_parentless_main_and_pinned_retry(local):
    result = repo.provision(SID, EVENT)
    fork = local['fork']
    root = result['rootCommit']
    assert result == dict(fork=URL, upstream=repo.UPSTREAM, base='main', mode='frontend-snapshot',
                          repoId=42, originSha=local['head'], rootCommit=root, event=EVENT)
    assert repo._git(fork, 'rev-list', '--all', '--parents').decode().strip() == root
    assert set(repo._git(fork, 'ls-tree', '--name-only', 'main').decode().splitlines()) == set(repo.FRONTEND) | {'.lite-site.json'}
    assert json.loads(repo._git(fork, 'show', 'main:.lite-site.json')) == {
        key: result[key] for key in ('repoId', 'mode', 'upstream', 'originSha')}
    assert repo._git(fork, 'show', 'main:src/file') == b'frontend'
    with pytest.raises(repo.ProvisionError):
        repo._git(fork, 'cat-file', '-e', local['head'])
    local['commit']()
    assert repo.provision(SID, EVENT) == result
    with pytest.raises(repo.ProvisionError):
        repo.provision(SID, '0'*16)
    assert local['calls'] == 1


def test_lost_response_and_interrupted_push(local):
    local.update(lost_response=True, fail_push=True)
    with pytest.raises(repo.ProvisionError, match='interrupted'):
        repo.provision(SID, EVENT)
    result = repo.provision(SID, EVENT)
    assert result['repoId'] == 42 and local['calls'] == 1


def test_never_adopt_existing_private_repository(local):
    local['repo'] = dict(id=42, full_name=SLUG, private=True, visibility='private', fork=False,
                         archived=False, permissions={'push':True}, description='unrelated')
    with pytest.raises(repo.ProvisionError):
        repo.provision(SID, EVENT)
    assert not repo._git(local['fork'], 'rev-list', '--all')


@pytest.mark.parametrize('delta', [dict(id=43), dict(full_name='other/repo'), dict(private=False),
                                   dict(visibility='public'), dict(archived=True), dict(fork=True),
                                   dict(permissions={'push': False})])
def test_retry_rechecks_identity_and_privacy(local, delta):
    repo.provision(SID, EVENT)
    local['repo'].update(delta)
    with pytest.raises(repo.ProvisionError):
        repo.provision(SID, EVENT)


@pytest.mark.parametrize('sid,event', [('foo', EVENT), ('ST-0001/other', EVENT), (SID, 'not-an-event')])
def test_invalid_input_never_contacts_github(local, sid, event):
    with pytest.raises(repo.ProvisionError):
        repo.provision(sid, event)
    assert local['calls'] == 0


def test_stale_tracking_ref_fetches_only_into_isolated_ref(local):
    src = local['source']
    repo._git(src, 'update-ref', 'refs/remotes/origin/main', 'HEAD^')
    before = repo._git(src, 'rev-parse', 'HEAD', 'refs/remotes/origin/main')
    current = repo.provision(SID, EVENT)
    assert current['originSha'] == local['head']
    assert before == repo._git(src, 'rev-parse', 'HEAD', 'refs/remotes/origin/main')
    assert repo._git(src, 'rev-parse', 'refs/cs-frontend/' + local['head']).decode().strip() == local['head']
    assert (src / 'src/file').read_text() == 'uncommitted changes must never ship'
    assert not (src / '.git/FETCH_HEAD').exists()


def test_wrong_origin(local):
    repo._git(local['source'], 'remote', 'set-url', 'origin', 'invalid')
    with pytest.raises(repo.ProvisionError):
        repo.provision(SID, EVENT)
    assert local['calls'] == 0


def test_moving_upstream_rejected_before_creation(local, monkeypatch):
    repo._git(local['source'], 'update-ref', 'refs/remotes/origin/main', 'HEAD^')
    previous = repo._git
    reads = []
    def changing(cwd, *args, **kw):
        if args[0] == 'ls-remote':
            if reads:
                return b'0'*40 + b'\trefs/heads/main\n'
            reads.append(True)
        return previous(cwd, *args, **kw)
    monkeypatch.setattr(repo, '_git', changing)
    with pytest.raises(repo.ProvisionError):
        repo.provision(SID, EVENT)
    assert local['calls'] == 0
