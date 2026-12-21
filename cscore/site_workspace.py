"""Private site forks. Git credentials stay on the host, all work runs in an offline container."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
from .site_repository import ORG
import secrets
import selectors
import time
import subprocess
import tarfile
import tempfile

from .maintenance_sim import check_os, component


class WorkspaceError(ValueError):
    pass


def _require(ok, reason):
    if not ok:
        raise WorkspaceError(reason)


def _repo(url):
    match = re.fullmatch(r'https://github\.com/([A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9_.-]*)\.git', str(url))
    _require(match, '등록된 GitHub HTTPS 저장소만 허용합니다.')
    return match[1]


def _path(name):
    _require(isinstance(name, str) and 0 < len(name) < 1024 and not name.startswith('/')
             and not re.search(r'[\x00-\x1f\\:]', name), '허용되지 않는 작업 경로')
    for part in name.casefold().split('/'):
        _require(part not in ('', '.', '..', '.git', '.ssh', '.aws', '.docker', '.netrc', '.npmrc',
                              '.pypirc', '.git-credentials', '.gitmodules', 'id_rsa', 'id_ed25519', 'credentials.json')
                 and not part.startswith('.env') and not part.endswith(('.pem', '.p12', '.key')), '인증 또는 보호 경로 차단')
    return name


def _files(raw):
    try:
        yield from _archive_files(raw)
    except (tarfile.TarError, OSError, EOFError, UnicodeError) as exc:
        raise WorkspaceError('작업 파일 모음을 확인할 수 없습니다.') from exc


def _archive_files(raw):
    seen = set()
    total = 0
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as archive:
        for item in archive:
            name = item.name
            if name.startswith('./'):
                name = name[2:]
            if item.isdir() and name in ('', '.'):
                continue
            _path(name)
            if item.isdir():
                continue
            total += item.size
            _require(item.isfile() and not item.issparse() and 0 <= item.size <= 16 << 20
                     and total <= 80 << 20 and len(seen) < 20000 and name not in seen,
                     '링크, 특수 파일, 중복 또는 작업 용량 초과')
            seen.add(name)
            data = archive.extractfile(item).read()
            _require(not re.search(rb'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}', data),
                     '인증 정보가 포함된 파일 차단')
            yield name, data, '100755' if item.mode & 0o111 else '100644'


REGRESSION = 'integrations/regression.py'


class SiteWorkspace:
    def __init__(self, cfg, sid, case_id, profile=None):
        sites = cfg.get('maintenance_sites', {})
        _require(isinstance(sites, dict) and isinstance(sites.get(sid), dict), '승인되지 않은 사이트')
        site = sites[sid]
        self.fork = site.get('fork')
        self.repo = _repo(self.fork)
        self.parent = _repo(site.get('upstream'))
        _require(self.parent.lower() != self.repo.lower(), '별도 포크가 필요합니다.')
        _require(sum(str(v.get('fork', '')).lower() == self.fork.lower() for v in sites.values() if isinstance(v, dict)) == 1,
                 '같은 포크를 여러 사이트에서 사용할 수 없습니다.')
        self.snapshot = None
        if site.get('mode') == 'frontend-snapshot':
            _require(self.repo == f'{ORG}/lite-site-' + sid.lower() and
                     self.parent == 'uengine-oss/process-gpt-lite' and site.get('base') == 'main'
                     and isinstance(site.get('repoId'),int) and site['repoId']>0
                     and all(re.fullmatch('[a-f0-9]{40}',str(site.get(k,''))) for k in ('originSha','rootCommit')),
                     'Lite 프런트 저장소 등록 정보 오류')
            self.snapshot = site.copy()
        self.base = site.get('base', '')
        _require(isinstance(self.base, str) and re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9._/-]{0,100}', self.base)
                 and '..' not in self.base and not self.base.startswith('maintenance/'), '기준 브랜치 확인 필요')
        _require(all(isinstance(k, str) and re.fullmatch('[a-zA-Z0-9_-]{1,96}', k) for k in (sid, case_id)),
                 '사이트 또는 사건 ID 오류')
        self.branch = 'maintenance/' + sid + '/' + case_id
        self.baseline = site.get('baselineBranch')
        self.pin = site.get('baselineCommit')
        if 'baselineBranch' in site or 'baselineCommit' in site:
            _require(isinstance(self.baseline,str) and isinstance(self.pin,str)
                     and re.fullmatch('maintenance/' + re.escape(sid) + '/[a-zA-Z0-9_-]{1,96}', self.baseline)
                     and re.fullmatch('[a-f0-9]{40}', self.pin), '승인된 사이트 기준 브랜치와 커밋을 확인하세요.')
        self.regression_hash = None
        self.os_name = component(profile['os']) if profile and profile.get('os') else None
        self.profile, self.site = profile, sid
        self.image = site.get('image')
        self.derive = not self.image
        if not self.image and profile:
            self.os_name = component(profile.get('os'))
            self.image = {'debian:13': 'python:3.13-slim', 'ubuntu:24.04': 'ubuntu:24.04',
                          'debian:12': 'debian:bookworm'}.get(self.os_name)
        _require(isinstance(self.image, str) and re.fullmatch('[a-z0-9][A-Za-z0-9._/:@-]{0,180}', self.image),
                 '로컬 개발 이미지 확인 필요')
        self.container = 'cs-site-' + hashlib.sha256(sid.encode()).hexdigest()[:12] + '-' + secrets.token_hex(8)
        self.active = False
        self.check_stop = lambda: None
        self.tested = False
        self.temp = None

    def _host(self, args, data=None, timeout=90, docker=False):
        env = {'PATH': os.environ.get('PATH', os.defpath), 'HOME': self.root if docker else str(Path.home()),
               'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_TERMINAL_PROMPT': '0',
               'GH_PROMPT_DISABLED': '1', 'GH_NO_UPDATE_NOTIFIER': '1'}
        # Avoid unbounded capture of output from a process inside the container. Never relay raw stderr.
        limit = (96 if ('archive' in args or args[-3:] == ['-cf', '-', '.']) else 2) << 20
        try:
            with tempfile.TemporaryFile(dir=self.root) as source, selectors.DefaultSelector() as poll:
                if data:
                    source.write(data)
                    source.seek(0)
                proc = subprocess.Popen(args, cwd=self.root, env=env, stdin=source,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                try:
                    output = bytearray()
                    poll.register(proc.stdout, selectors.EVENT_READ)
                    deadline = time.monotonic() + timeout
                    while time.monotonic() < deadline:
                        if docker and 'exec' in args:
                            self.check_stop()
                        if not poll.select(min(1.0, max(0, deadline - time.monotonic()))):
                            continue
                        chunk = os.read(proc.stdout.fileno(), 65536)
                        if not chunk:
                            if proc.wait(timeout=max(0, deadline - time.monotonic())) == 0:
                                return bytes(output)
                            break
                        output.extend(chunk)
                        _require(len(output) <= limit, '명령 출력 또는 소스 크기 한도 초과')
                finally:
                    proc.stdout.close()
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
        except (OSError, subprocess.SubprocessError):
            pass
        raise WorkspaceError('사이트 격리 작업 실패 · ' + args[0])

    def _verify(self):
        raw = self._host(['gh', 'api', '--hostname', 'github.com', 'repos/' + self.repo])
        try:
            metadata = json.loads(raw)
            source_ok = ((metadata['fork'] is False and metadata['id']==self.snapshot['repoId'])
                         if self.snapshot else
                         (metadata['fork'] is True and metadata['parent']['full_name'].lower()==self.parent.lower()))
            valid = (metadata['private'] is True and source_ok
                     and metadata['full_name'].lower() == self.repo.lower()
                     and metadata['permissions']['push'] is True and not metadata['archived'])
        except (ValueError, KeyError, TypeError, AttributeError):
            valid = False
        _require(valid, '쓰기 가능한 사이트 전용 비공개 포크와 원본을 확인하세요.')

    def _git(self, *args, data=None):
        return self._host(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'http.followRedirects=false',
                           '-c', 'credential.helper=!gh auth git-credential', '-c', 'user.name=CS maintenance',
                           '-c', 'user.email=maintenance@example.invalid', *args], data=data)

    def _docker(self, *args, data=None):
        return self._host(['docker', '--config', self.root, '--host', 'unix:///var/run/docker.sock', *args],
                          data=data, docker=True)

    def __enter__(self):
        _require(self.temp is None, '작업 공간은 한 번만 열 수 있습니다.')
        self.temp = tempfile.TemporaryDirectory(prefix='cs-site-')
        self.root = self.temp.name
        try:
            self._verify()
            self._git('init', '--bare', '--quiet')
            ref = 'refs/heads/' + self.branch
            exists = bool(self._git('ls-remote', '--heads', self.fork, ref).strip())
            start = ref if exists else 'refs/heads/' + (self.baseline or self.base)
            depth = [] if self.snapshot or self.pin else ['--depth=1']
            self._git('fetch', *depth, '--no-tags', '--no-recurse-submodules', self.fork, start)
            self.head = self._git('rev-parse', 'FETCH_HEAD').decode().strip()
            if self.pin:
                if exists:
                    self._git('merge-base', '--is-ancestor', self.pin, self.head)
                else:
                    _require(self.head == self.pin, '기준 브랜치가 변경되었습니다. 승인된 커밋을 확인하세요.')
                pinned = self._git('ls-tree', self.pin, '--', REGRESSION)
                if pinned:
                    _require(pinned == self._git('ls-tree', self.head, '--', REGRESSION),
                             '승인된 회귀시험 파일이 변경되었습니다.')
            # Build a clean tar from Git objects. No checkout filters, hooks, host files or .git.
            if self.snapshot:
                root = self.snapshot['rootCommit']
                _require(self._git('rev-list','--max-parents=0',self.head).decode().strip()==root,
                         '사이트의 초기 커밋이 다릅니다.')
                expected = {k:self.snapshot[k] for k in ('mode','repoId','upstream','originSha')}
                for ref in (root,self.head):
                    _require(json.loads(self._git('show',ref+':.lite-site.json'))==expected,
                             'Lite 프런트 원본 정보 불일치')
            self.before = {}
            # git archive honors export-ignore. Never overwrite such files from a new result.
            self.tracked = set(self._git('ls-tree', '-rz', '--name-only', self.head).decode().split('\0'))
            payload = io.BytesIO()
            with tarfile.open(fileobj=payload, mode='w') as out:
                for name, content, mode in _files(self._git('archive', '--format=tar', self.head)):
                    self.before[name] = (hashlib.sha256(content).digest(), mode)
                    item = tarfile.TarInfo(name)
                    item.size, item.mode = len(content), int(mode, 8) & 0o777
                    out.addfile(item, io.BytesIO(content))
            if REGRESSION in self.tracked:
                _require(REGRESSION in self.before and
                         self.before[REGRESSION][0] == hashlib.sha256(self._git('show', self.head+':'+REGRESSION)).digest(),
                         '기존 회귀시험 파일을 확인할 수 없습니다.')
            meta = json.loads(self._docker('image', 'inspect', self.image))[0]
            _require(not meta['Config'].get('Volumes') and not any(
                re.search(r'(?i)(TOKEN|SECRET|PASSWORD|PRIVATE_KEY|API_KEY)=.', v) for v in meta['Config'].get('Env') or []),
                '인증 정보와 외부 볼륨 없는 로컬 개발 이미지가 필요합니다.')
            if self.derive:
                # Site-specific immutable tag. Never snapshot customer work, credentials or data.
                token = hashlib.sha256(json.dumps([self.site,self.profile,meta['Id']],sort_keys=True).encode()).hexdigest()
                tag = 'cs-site-local:' + token[:32]
                cached = self._docker('image','ls','--no-trunc','--format','{{.ID}}',tag).strip()
                if not cached:
                    scratch = self._docker('create','--pull=never','--network=none','--read-only',
                                           '--entrypoint','/bin/true',meta['Id']).decode().strip()
                    try:
                        self._docker('commit','--change','LABEL cs.site.profile='+token,scratch,tag)
                    finally:
                        self._docker('rm','-v',scratch)
                derived = json.loads(self._docker('image','inspect',tag))[0]
                _require(derived['Config']['Labels']['cs.site.profile']==token and
                         derived['RootFS']['Layers'][:len(meta['RootFS']['Layers'])]==meta['RootFS']['Layers'],
                         '사이트 이미지의 환경 정보 불일치')
                meta = derived
            self._docker('run', '--pull=never', '--rm', '-d', '--name', self.container, '--network=none',
                         '--read-only', '--security-opt=no-new-privileges', '--cap-drop=ALL', '--user', '65534:65534',
                         '--memory=1g', '--cpus=1', '--pids-limit=128', '--no-healthcheck', '--log-driver=none',
                         '--tmpfs', '/work:rw,nodev,nosuid,size=96m,uid=65534,gid=65534',
                         '--tmpfs', '/tmp:rw,noexec,nodev,nosuid,size=128m,mode=1777', '--workdir=/work',
                         '--env', 'HOME=/tmp', '--entrypoint', '/bin/sleep', meta['Id'], '1800')
            self.active = True
            if self.os_name:
                check_os(self.os_name, self._exec(['cat', '/etc/os-release']).decode())
            self._exec(['tar', '-xf', '-'], payload.getvalue())
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise

    def _exec(self, args, data=None):
        _require(self.active, '작업 공간이 열리지 않았습니다.')
        return self._docker('exec', '-i', '--workdir=/work', self.container, *args, data=data)

    def run(self, argv):
        _require(isinstance(argv, list) and argv and all(type(a) is str and '\0' not in a for a in argv),
                 '실행 명령 배열 필요')
        self.tested = False
        self.regression_hash = None
        out = self._exec(argv)
        self.tested = True
        return out[:65536].decode(errors='replace')

    def write(self, path, text):
        self.tested = False
        self.regression_hash = None
        _require(type(text) is str and len(text.encode()) <= 2 << 20, '텍스트 파일 용량 초과')
        self._exec(['sh', '-ec', 'mkdir -p -- "$(dirname -- "$1")"; cat > "$1"', 'write', './' + _path(path)], text.encode())

    def read(self, path):
        return self._exec(['cat', './' + _path(path)]).decode()

    def regression(self, added=False):
        """Run after all plan commands. A tracked test may not disappear or change."""
        self.regression_hash = None
        check = ('if [ -L integrations ] || [ -L "$1" ]; then exit 1; fi; '
                 'if [ -e "$1" ]; then test -f "$1"; printf present; else printf absent; fi')
        state = self._exec(['sh','-ec',check,'check',REGRESSION])
        if state == b'absent' and REGRESSION not in self.tracked and not added:
            return None
        self.tested = False
        _require(state == b'present', '회귀시험 파일이 없습니다.')
        content = self._exec(['cat', REGRESSION])
        digest = hashlib.sha256(content).digest()
        _require(content.strip() and (REGRESSION not in self.tracked or self.before[REGRESSION][0] == digest),
                 '기존 회귀시험 파일 변경 차단')
        self.run(['python3','-B',REGRESSION])
        _require(self._exec(['cat', REGRESSION]) == content, '시험 실행 중 회귀시험 파일 변경 차단')
        self.regression_hash = digest
        return digest.hex()

    def publish(self):
        _require(self.active and self.tested, '수정 후 컨테이너 안에서 시험을 실행하세요.')
        self._verify()
        # docker cp can miss tmpfs contents. Collect one tar stream inside the mount namespace.
        # Never extract it onto the host. Only validated blobs go through the bare Git index.
        result = {n: (data, mode) for n, data, mode in _files(self._exec(['tar', '-cf', '-', '.']))}
        _require(result, '전체 작업 폴더 삭제는 지원하지 않습니다.')
        if REGRESSION in result or REGRESSION in self.tracked or self.regression_hash:
            _require(REGRESSION in result and hashlib.sha256(result[REGRESSION][0]).digest() == self.regression_hash,
                     '기존 기능 회귀시험을 통과한 파일만 게시할 수 있습니다.')
        self._git('read-tree', self.head)
        changed = 0
        for name in sorted(set(result) | set(self.before)):
            if name in result:
                data, mode = result[name]
                if self.before.get(name) == (hashlib.sha256(data).digest(), mode):
                    continue
            if self.snapshot:
                _require(name.lower()!='.lite-site.json', '프런트 원본 정보 변경 차단')
            if name not in self.before:
                _require(name not in self.tracked, '작업 공간에 제공되지 않은 파일 변경 차단')
                if any(part in ('__pycache__', '.pytest_cache', 'node_modules', '.venv') for part in name.split('/')):
                    continue
            _require(not name.lower().startswith('.github/'), '자동화 설정 변경 차단')
            changed += 1
            _require(changed <= 100, '한 번에 최대 100개 파일만 변경 가능')
            if name in result:
                oid = self._git('hash-object', '-w', '--stdin', data=data).decode().strip()
                self._git('update-index', '--add', '--cacheinfo', mode, oid, name)
            else:
                self._git('update-index', '-z', '--index-info', data=('0 ' + '0'*40 + '\t' + name + '\0').encode())
        _require(changed, '변경된 파일이 없습니다.')
        tree = self._git('write-tree').decode().strip()
        commit = self._git('commit-tree', tree, '-p', self.head, '-m', self.branch + ' [skip ci]').decode().strip()
        self.check_stop()
        self._git('push', '--porcelain', self.fork, commit + ':refs/heads/' + self.branch)
        self.tested = False
        return {'fork': self.fork, 'branch': self.branch, 'commit': commit}

    def __exit__(self, *args):
        try:
            if self.active:
                self._docker('rm', '-fv', self.container)
        finally:
            self.active = False
            self.temp.cleanup()
