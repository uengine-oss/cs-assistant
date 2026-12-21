import json
import stat
import subprocess
from types import SimpleNamespace

import pytest

from cscore.maintenance import digest
from cscore.maintenance_start import MaintenanceStart
from cscore.poller import Poller

CID, EVENT, FP = 'MC-0123456789abcdef', '1234567890abcdef', 'f' * 40
NOTICE = dict(kind='propose', status='received', key='auto', fp=FP,
              maintenance=dict(caseId=CID, eventId=EVENT), text=f'[maintenance-case] {CID} {EVENT}')


@pytest.fixture
def start(tmp_path):
    launcher = MaintenanceStart(tmp_path / 'inbox.jsonl', tmp_path / 'work')
    launcher.inbox.write_text(json.dumps(NOTICE) + '\n')
    return launcher


def add(tool, kind):
    tool.add('접수함', {'접수시각':'2026-12-21T10:00:00', '사이트ID':'ST-0001', '날짜':'2026-12-21',
                      '증상':'테스트', '조치':'MAINT1:' + json.dumps(dict(kind=kind, caseId=CID)),
                      '접수자':'현장담당', '출처':'원격', '지문':EVENT})
    return tool.rows('접수함')[1][-1]


@pytest.mark.parametrize('kind', ['open', 'feedback', 'stop'])
def test_context_only(tool, start, monkeypatch, capsys, kind):
    i, row = add(tool, kind)
    data = dict(digest=digest(row), siteId='ST-0001', input='confidential')
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        assert cmd[1].endswith('/tools/maintenance.py') and cmd[2:] == ['context', FP]
        assert kw['env']['CS_AUTO_CONTEXT'] == '1'
        assert kw['stdout'] == subprocess.PIPE and kw['stderr'] == subprocess.DEVNULL
        tool.update('접수함', i, {'처리':'분석중'})
        return SimpleNamespace(stdout=json.dumps(data).encode())

    monkeypatch.setattr(subprocess, 'run', run)
    poller = Poller(tool, maintenance_start=start)
    assert poller.poll_inbox() == 1
    assert poller.poll_inbox() == 0 and len(calls) == 1
    path = start.work / EVENT / 'context.json'
    assert json.loads(path.read_bytes()) == data and stat.S_IMODE(path.stat().st_mode) == 0o600
    assert 'confidential' not in str(capsys.readouterr())
    assert not tool.rows('작업')[1]


@pytest.mark.parametrize('changes', [
    dict(kind='feedback'), dict(status='other'), dict(key='lite'), dict(fp='F'*40), dict(fp='a'*39),
    dict(maintenance=None), dict(maintenance=dict(caseId=CID, eventId='0'*16)),
    dict(maintenance=dict(caseId='MC-'+'0'*16, eventId=EVENT)), dict(text='other'),
])
def test_untrusted_never_runs(tool, start, monkeypatch, changes):
    monkeypatch.setattr(subprocess, 'run', lambda *a, **kw: pytest.fail("untrusted event"))
    add(tool, 'open')
    start.inbox.write_text(json.dumps(dict(NOTICE, **changes)))
    assert Poller(tool, maintenance_start=start).poll_inbox() == 0
    assert not start.work.exists()


def test_no_duplicate_or_mismatched_context(tool, start, monkeypatch, capsys):
    _, row = add(tool, 'open')
    def fail(*a, **kw):
        raise subprocess.CalledProcessError(1, a, output=b'confidential')
    monkeypatch.setattr(subprocess, 'run', fail)
    assert start.submit([row]) == 0
    assert 'confidential' not in str(capsys.readouterr())
    monkeypatch.setattr(subprocess, 'run', lambda *a, **kw: SimpleNamespace(stdout=b'{"digest":"changed"}'))
    assert start.submit([row]) == 0
    assert not list(start.work.rglob('context.json'))
    monkeypatch.setattr(subprocess, 'run', lambda *a, **kw: pytest.fail("duplicate event"))
    start.inbox.write_text(start.inbox.read_text() * 2)
    assert start.submit([row]) == 0


def test_stop_priority_and_interrupt_during_collection(tool, start, monkeypatch):
    from threading import Event

    _, row = add(tool, 'open')
    stop_event = '0' * 16
    stop = dict(row, 지문=stop_event, 조치='MAINT1:' + json.dumps(dict(kind='stop', caseId=CID)))
    notice = dict(NOTICE, fp='a'*40, maintenance=dict(caseId=CID, eventId=stop_event),
                  text=f'[maintenance-case] {CID} {stop_event}')
    with start.inbox.open('a') as stream:
        stream.write(json.dumps(notice) + '\n')
    calls = []
    monkeypatch.setattr(start, '_collect', lambda r, fp: calls.append(fp) or 1)
    assert start.submit([row, stop]) == 1 and calls == ['a' * 40]

    bg = MaintenanceStart(start.inbox, start.work, background=True)
    running, interrupt, release = Event(), Event(), Event()

    def collect(r, fp):
        if fp == FP:
            running.set()
            release.wait(5)
        else:
            interrupt.set()
        return 1

    monkeypatch.setattr(bg, '_collect', collect)
    try:
        assert bg.submit([row]) == 1 and running.wait(2)
        assert bg.submit([row]) == 0
        assert bg.submit([row, stop]) == 1 and interrupt.wait(2)
    finally:
        release.set()
        for pool in bg.pools.values():
            pool.shutdown()
