"""GitHub is never contacted. The optional integration test uses a new local bare fork."""
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import tarfile
from unittest.mock import Mock

import pytest

from cscore.site_workspace import SiteWorkspace, WorkspaceError, _files, _path

SITE = {'fork': 'https://github.com/example/site-test.git',
        'upstream': 'https://github.com/example/platform.git',
        'base': 'main', 'image': 'python:3.13-slim'}
CFG = {'maintenance_sites': {'ST-fixture': SITE}}
META = {'private': True, 'fork': True, 'full_name': 'example/site-test',
        'parent': {'full_name': 'example/platform'}, 'permissions': {'push': True}, 'archived': False}


def ws(case='MC-101'):
    return SiteWorkspace(CFG, 'ST-fixture', case)


@pytest.mark.parametrize('field,value', [
    ('fork', 'http://github.com/owner/repo.git'), ('fork', '/tmp/repo.git'),
    ('fork', 'https://user:token@github.com/org/site.git'), ('upstream', SITE['fork']),
    ('base', 'maintenance/stale'), ('base', 'foo..bar'), ('image', '--privileged'),
    ('image', 'x;run'), ('fork', 'https://github.com/org/name.git?x=1')])
def test_bad_config(field, value):
    with pytest.raises(WorkspaceError):
        SiteWorkspace({'maintenance_sites': {'s': dict(SITE, **{field: value})}}, 's', 'case')


def test_unapproved_shared_fork_or_branch_injection():
    with pytest.raises(WorkspaceError):
        SiteWorkspace(CFG, 'other', 'case')
    with pytest.raises(WorkspaceError):
        SiteWorkspace({'maintenance_sites': {'a': SITE, 'b': dict(SITE)}}, 'a', 'case')
    with pytest.raises(WorkspaceError):
        ws('main/../main')
    assert ws().branch != ws('other').branch


def test_missing_image_uses_only_known_local_os():
    cfg = {'maintenance_sites': {'s': dict(SITE, image='')}}
    assert SiteWorkspace(cfg, 's', 'case', {'os': 'Debian 13'}).image == 'python:3.13-slim'
    with pytest.raises(WorkspaceError):
        SiteWorkspace(cfg, 's', 'case', {'os': 'unknown:19'})


def test_corrupt_archive_and_secret_are_rejected():
    with pytest.raises(WorkspaceError):
        list(_files(b'invalid'))
    f = BytesIO()
    with tarfile.open(fileobj=f, mode='w') as out:
        item = tarfile.TarInfo('src/code.txt')
        payload = b'ghp_' + b'x'*40
        item.size = len(payload)
        out.addfile(item, BytesIO(payload))
    with pytest.raises(WorkspaceError):
        list(_files(f.getvalue()))


@pytest.mark.parametrize('change', [{'private':False}, {'fork':False}, {'full_name':'example/another'},
                                    {'parent':{'full_name':'example/another'}}, {'archived':True},
                                    {'permissions':{'push':False}}, {'parent':None}])
def test_private_parent_and_rights_checked_before_fetch(change):
    w = ws()
    w._host = Mock(return_value=json.dumps({**META, **change}).encode())
    with pytest.raises(WorkspaceError):
        with w:
            pytest.fail('unexpected workspace')
    w._host.assert_called_once_with(['gh', 'api', '--hostname', 'github.com', 'repos/example/site-test'])
    assert not Path(w.root).exists()


@pytest.mark.parametrize('name', ['.git/config', '.env', 'sub/.npmrc', 'a/../b', '../other', 'x\\y',
                                  'a//b', '/work/x', '.gitmodules', '.ssh/key', 'foo\nbar', 'a/.GiT/HEAD'])
def test_unsafe_paths(name):
    with pytest.raises(WorkspaceError):
        _path(name)


def test_archive_link_rejected():
    f = BytesIO()
    with tarfile.open(fileobj=f, mode='w') as out:
        item = tarfile.TarInfo('dir/file')
        item.type = tarfile.SYMTYPE
        item.linkname = '/etc/hosts'
        out.addfile(item)
    with pytest.raises(WorkspaceError):
        list(_files(f.getvalue()))


def test_successful_run_required_after_write_and_recheck_on_publish():
    w = ws()
    w.active = True
    w._docker = Mock(return_value=b'')
    w.run(['true'])
    w.write('src/a', 'text')
    with pytest.raises(WorkspaceError):
        w.publish()
    w.run(['true'])
    w._verify = Mock(side_effect=WorkspaceError('rights changed'))
    with pytest.raises(WorkspaceError, match='rights changed'):
        w.publish()
    w._docker.side_effect = WorkspaceError('failed')
    with pytest.raises(WorkspaceError):
        w.run(['false'])
    assert not w.tested


@pytest.mark.skipif(os.environ.get('CS_TEST_LOCAL_DOCKER') != '1', reason='opt-in, local Docker only')
def test_offline_workspace_real_git_and_docker(tmp_path, monkeypatch):
    # No authentication helper, network, host repository, or user Git config needed.
    repo = tmp_path / 'fixture.git'
    subprocess.run(['git', 'init', '--bare', '-q', '--initial-branch=main', str(repo)], check=True)

    def git(*args, data=None):
        return subprocess.run(['git', '--git-dir', str(repo), '-c', 'user.name=Fixture', '-c',
                               'user.email=fixture@example.invalid', '-c', 'core.hooksPath=/dev/null', *args],
                              check=True, input=data, capture_output=True).stdout.strip()

    blob = git('hash-object', '-w', '--stdin', data=b'first\n')
    tree = git('mktree', data=b'100644 blob ' + blob + b'\tapp.txt\n')
    start = git('commit-tree', tree.decode(), '-m', 'fixture')
    git('update-ref', 'refs/heads/main', start.decode())
    host = SiteWorkspace._host

    def offline(self, argv, **kw):
        if argv[0] == 'gh':
            return json.dumps(META).encode()
        if argv[0] == 'git':
            argv = [repo.as_uri() if s == SITE['fork'] else s for s in argv]
            assert all('https://' not in s for s in argv)
        return host(self, argv, **kw)

    monkeypatch.setattr(SiteWorkspace, '_host', offline)
    monkeypatch.setenv('GH_TOKEN', 'fixture-no-access')
    with ws() as w:
        assert w.read('app.txt') == 'first\n'
        assert w.run(['sh', '-ec', 'test ! -e .git && test -z "$GH_TOKEN" && pwd']) == '/work\n'
        inspect = json.loads(w._docker('inspect', w.container))[0]
        assert inspect['HostConfig']['NetworkMode'] == 'none'
        assert inspect['HostConfig']['ReadonlyRootfs']
        assert all(m['Type'] == 'tmpfs' for m in inspect['Mounts'])
        with pytest.raises(WorkspaceError):
            w.run(['sh', '-c', 'exit 1'])
        assert not w.tested
        w.write('lib/v.txt', 'second\n')
        w.run(['sh', '-ec', 'test "$(cat lib/v.txt)" = second && echo changed > app.txt'])
        result = w.publish()
    assert git('rev-parse', 'main') == start
    assert git('rev-parse', result['branch']).decode() == result['commit']
    with ws() as w:
        assert w.read('app.txt') == 'changed\n'
        w.run(['sh', '-ec', 'rm lib/v.txt && echo last > app.txt'])
        second = w.publish()
    assert git('rev-parse', second['commit'] + '^').decode() == result['commit']
    assert git('ls-tree', '--name-only', second['commit']) == b'app.txt'
    with ws('MC-102') as w:
        assert w.read('app.txt') == 'first\n'
        w.run(['ln', '-s', '/tmp', 'link'])
        with pytest.raises(WorkspaceError):
            w.publish()
    assert git('rev-parse', 'main') == start

    cfg = {'maintenance_sites': {'ST-fixture': dict(SITE,image='')}}
    for _ in range(2):
        with SiteWorkspace(cfg,'ST-fixture','MC-104',{'os':'debian:13'}) as w:
            assert w.read('app.txt')=='first\n'

    # An approved earlier case can be the base without changing main.
    cfg = {'maintenance_sites': {'ST-fixture': dict(SITE,baselineBranch=second['branch'],baselineCommit=second['commit'])}}
    with SiteWorkspace(cfg,'ST-fixture','MC-106') as w:
        assert w.head == second['commit']
        w.write('integrations/regression.py', 'assert open("app.txt").read().strip() == "last"')
        w.run(['true'])
        with pytest.raises(WorkspaceError):
            w.publish()
        assert w.regression(added=True)
        followup = w.publish()
    with SiteWorkspace(cfg,'ST-fixture','MC-106') as w:
        assert w.head == followup['commit']
        w.run(['sh','-ec','echo incorrect > app.txt'])
        with pytest.raises(WorkspaceError):
            w.regression()
        w.run(['sh','-ec','echo pass > integrations/regression.py'])
        with pytest.raises(WorkspaceError):
            w.regression()
    cfg['maintenance_sites']['ST-fixture']['baselineCommit']=result['commit']
    with pytest.raises(WorkspaceError,match='기준 브랜치'):
        with SiteWorkspace(cfg,'ST-fixture','MC-107'):
            pytest.fail('moved baseline')
    assert git('rev-parse','main') == start

    # A command without stdout must still observe the operator's stop signal.
    import time
    from cscore.maintenance_progress import StopRequested
    with pytest.raises(StopRequested):
        with ws('MC-105') as w:
            start_time = time.monotonic()
            def stop():
                if time.monotonic() - start_time >= 0.5:
                    raise StopRequested('operator')
            w.check_stop = stop
            w.run(['sleep', '30'])
    assert not w.active and time.monotonic() - start_time < 12


@pytest.mark.parametrize('branch,commit', [
    ('maintenance/ST-other/MC-1','a'*40),('maintenance/ST-fixture/../x','a'*40),
    ('main','b'*40),('maintenance/ST-fixture/MC-1','HEAD'),(None,'a'*40)])
def test_bad_baseline(branch,commit):
    cfg={'maintenance_sites':{'ST-fixture':dict(SITE,baselineBranch=branch,baselineCommit=commit)}}
    with pytest.raises(WorkspaceError):
        SiteWorkspace(cfg,'ST-fixture','MC-102')


def test_regression_guard():
    import hashlib
    from cscore.site_workspace import REGRESSION
    w=ws()
    w.tracked=set()
    w._exec=Mock(return_value=b'absent')
    assert w.regression() is None
    with pytest.raises(WorkspaceError):
        w.regression(added=True)
    w.tracked={REGRESSION}
    with pytest.raises(WorkspaceError):
        w.regression()
    data=b'print("pass")'
    w.before={REGRESSION:(hashlib.sha256(data).digest(),'100644')}
    w._exec=Mock(side_effect=[b'present',b'pass'])
    with pytest.raises(WorkspaceError):
        w.regression()
    w._exec=Mock(side_effect=[b'present',data,b'ok',data])
    assert w.regression()==hashlib.sha256(data).hexdigest()
    assert w._exec.call_args_list[2].args[0]==['python3','-B',REGRESSION]
    w._exec=Mock(return_value=b'')
    w.run(['true'])
    assert w.regression_hash is None
