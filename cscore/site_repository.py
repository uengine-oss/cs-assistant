"""Create a private, parentless frontend snapshot for a single site registration event."""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile


ORG = os.environ.get('CS_GITHUB_ORG', '').strip()
if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?', ORG) or '--' in ORG:
    ORG = ''
UPSTREAM = 'https://github.com/uengine-oss/process-gpt-lite.git'
SOURCE = Path(__file__).resolve().parents[2] / 'process-gpt-lite'
STATE = Path(__file__).resolve().parents[1] / 'out' / 'site-repository'
FRONTEND = ('src', 'public', 'i18n', 'index.html', 'package.json', 'package-lock.json', 'vite.config.js', 'LICENSE')
MODE = 'frontend-snapshot'


class ProvisionError(ValueError):
    pass


def _check(condition, reason):
    if not condition:
        raise ProvisionError(reason)


def _run(cmd, cwd, data=None, **extra):
    env = {'PATH': os.environ.get('PATH', os.defpath), 'HOME': str(Path.home()),
           'GIT_TERMINAL_PROMPT': '0', 'GIT_NO_REPLACE_OBJECTS': '1',
           'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull,
           'GH_PROMPT_DISABLED': '1', 'GH_NO_UPDATE_NOTIFIER': '1', **extra}
    try:
        return subprocess.run(cmd, cwd=cwd, env=env, input=data, capture_output=True,
                              check=True, timeout=120).stdout
    except (OSError, subprocess.SubprocessError):
        raise ProvisionError(f'{cmd[0]} 저장소 처리 실패. 설정과 권한 확인 후 같은 접수로 재시도하세요.') from None


def _git(path, *args, data=None, **env):
    return _run(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'http.followRedirects=false',
                 '-c', 'credential.helper=!gh auth git-credential', *args], path, data, **env)


def _api(route, payload=None):
    cmd = ['gh', 'api', '--hostname', 'github.com', route]
    if payload is not None:
        cmd += ['--method', 'POST', '--input', '-']
    response = _run(cmd, STATE, json.dumps(payload).encode() if payload is not None else None)
    return json.loads(response)


def _source():
    _check(_git(SOURCE, 'remote', 'get-url', 'origin').decode().strip() == UPSTREAM, 'Lite 원본 URL 불일치')
    main = 'refs/heads/main'
    remote = _git(SOURCE, 'ls-remote', '--refs', UPSTREAM, main).decode().strip()
    sha = remote.partition('\t')[0]
    _check(re.fullmatch('[a-f0-9]{40}', sha) and remote == sha + '\t' + main,
           '공개 원본 main 조회 실패')
    tracking = _git(SOURCE, 'for-each-ref', '--format=%(objectname)', 'refs/remotes/origin/main').decode().strip()
    if tracking != sha:
        # Never move a user's branch, origin/main, index, worktree or FETCH_HEAD.
        ref = 'refs/cs-frontend/' + sha
        _git(SOURCE, 'fetch', '--no-tags', '--no-write-fetch-head', '--no-recurse-submodules',
             '--no-auto-maintenance', UPSTREAM, main + ':' + ref)
        fetched = _git(SOURCE, 'rev-parse', '--verify', ref + '^{commit}').decode().strip()
        _check(fetched == sha and _git(SOURCE, 'ls-remote', '--refs', UPSTREAM, main).decode().strip() == remote,
               '가져오는 동안 원본 main이 변경되었습니다. 같은 접수로 재시도하세요.')
    return sha


def _root(directory, sha, repo_id):
    """Use only repository blobs at the pinned commit. No working tree, hooks, links or parent commits."""
    objects = _git(SOURCE, 'rev-parse', '--path-format=absolute', '--git-path', 'objects').decode().strip()
    _git(directory, 'init', '--quiet', '--bare', '--initial-branch=main')
    env = {'GIT_ALTERNATE_OBJECT_DIRECTORIES': objects}
    listing = _git(SOURCE, 'ls-tree', '-rz', sha, '--', *FRONTEND)
    roots = set()
    for record in listing.rstrip(b'\0').split(b'\0'):
        header, _, path = record.partition(b'\t')
        parts = path.decode().split('/')
        _check(re.fullmatch(rb'100(?:644|755) blob [0-9a-f]{40}', header)
               and not any(p.lower().startswith(('.env', '.git', '.ssh', '.npmrc')) or
                           p.lower().endswith(('.pem', '.key', '.p12')) for p in parts),
               '프런트엔드 원본에 링크 또는 보호 파일이 있습니다.')
        roots.add(parts[0])
    _check(roots == set(FRONTEND), '프런트엔드 필수 원본 누락')
    _git(directory, 'update-index', '-z', '--index-info', data=listing, **env)
    anchor = {'mode': MODE, 'repoId': repo_id, 'upstream': UPSTREAM, 'originSha': sha}
    blob = _git(directory, 'hash-object', '-w', '--stdin', data=(json.dumps(anchor, sort_keys=True) + '\n').encode())
    _git(directory, 'update-index', '--add', '--cacheinfo', '100644', blob.decode().strip(), '.lite-site.json', **env)
    tree = _git(directory, 'write-tree', **env).decode().strip()
    # Deterministic identity and time make interrupted enrolment resumable without a second history.
    date = _git(SOURCE, 'show', '-s', '--format=%ct', sha).decode().strip() + ' +0000'
    for role in ('AUTHOR', 'COMMITTER'):
        env.update({f'GIT_{role}_NAME': 'Lite Frontend', f'GIT_{role}_EMAIL': 'frontend@example.invalid',
                    f'GIT_{role}_DATE': date})
    commit = _git(directory, 'commit-tree', tree, '-m', 'Lite frontend snapshot [skip ci]', **env).decode().strip()
    return commit, env


def _save(file, state):
    with tempfile.NamedTemporaryFile(mode='w', dir=file.parent, delete=False) as f:
        json.dump(state, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, file)


def _private(repo, slug, state):
    _check(isinstance(repo, dict) and repo.get('full_name') == slug and repo.get('private') is True
           and repo.get('visibility') == 'private' and repo.get('fork') is False
           and repo.get('archived') is False and type(repo.get('id')) is int and repo['id'] > 0
           and repo.get('permissions', {}).get('push') is True
           and (state['repoId'] == repo['id'] if 'repoId' in state else repo.get('description') == state['marker']),
           '기존 저장소의 소유, 비공개 설정 또는 등록 증거를 확인할 수 없습니다.')


def _register(file, event, slug):
    url = 'https://github.com/' + slug + '.git'
    if file.exists():
        state = json.loads(file.read_text())
        _check(state['event'] == event and state['fork'] == url, '등록된 사이트의 사건 키가 다릅니다.')
    else:
        state = {'event': event, 'fork': url, 'originSha': _source(),
                 'marker': 'Private frontend snapshot ' + secrets.token_hex(16)}
        _save(file, state)
    if 'repoId' not in state:
        # On a duplicate name or lost response, only a repository carrying our pre-recorded
        # unpredictable creation marker can be recovered. Never attach by name alone.
        try:
            _api('orgs/' + ORG + '/repos', {'name': slug.split('/')[1], 'private': True,
                                            'description': state['marker'], 'auto_init': False})
        except ProvisionError:
            pass
    repo = _api('repos/' + slug)
    _private(repo, slug, state)
    if 'repoId' not in state:
        state['repoId'] = repo['id']
        _save(file, state)
    with tempfile.TemporaryDirectory(prefix='lite-frontend-') as scratch:
        root, env = _root(scratch, state['originSha'], state['repoId'])
        _check(root == state.get('rootCommit', root), '초기 커밋 불일치')
        if 'rootCommit' not in state:
            state['rootCommit'] = root
            _save(file, state)
        main = 'refs/heads/main'
        expected = root + '\t' + main
        heads = _git(scratch, 'ls-remote', '--refs', url).decode().splitlines()
        if not heads:
            _check(not state.get('complete'), '이미 등록한 저장소의 main이 없어졌습니다.')
            _private(_api('repos/' + slug), slug, state)
            _git(scratch, 'push', '--porcelain', url, root + ':' + main, **env)
            heads = _git(scratch, 'ls-remote', '--refs', url, main).decode().splitlines()
        _check(expected in heads, '기존 main의 초기 커밋이 다릅니다. 자동으로 덮어쓰지 않습니다.')
    state['complete'] = True
    _save(file, state)
    return {'fork': url, 'upstream': UPSTREAM, 'base': 'main', 'mode': MODE, 'event': event,
            'originSha': state['originSha'], 'rootCommit': root, 'repoId': state['repoId']}


def provision(sid: str, event: str) -> dict:
    _check(ORG, "사이트 전용 GitHub 조직 CS_GITHUB_ORG를 설정하세요.")
    _check(isinstance(sid, str) and re.fullmatch('ST-[0-9]{4,12}', sid), '사이트 ID 오류')
    _check(isinstance(event, str) and re.fullmatch('[a-fA-F0-9]{16}', event), '등록 사건 키 오류')
    try:
        STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (STATE / (sid + '.lock')).open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            return _register(STATE / (sid + '.json'), event.lower(), ORG + '/lite-site-' + sid.lower())
    except ProvisionError:
        raise
    except (OSError, KeyError, ValueError, AttributeError, TypeError):
        raise ProvisionError('사이트 등록 기록 또는 GitHub 응답 확인 실패') from None
