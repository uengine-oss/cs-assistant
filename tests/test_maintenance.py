import json
from types import SimpleNamespace

import pytest

from cscore.maintenance import Maintenance, PREFIX, encode, profile_for
from cscore.poller import Poller
from cscore.store import LocalWikiStore


def add(tool, kind, event, site='ST-0001', files=None):
    request = dict(caseId='MC-0123456789abcdef', kind=kind, files=files or [])
    tool.add('접수함', {'접수시각':'2026-12-21T10:00:00','사이트ID':site, '날짜':'2026-12-21',
                      '증상':'현장 추가' if not files else '', '조치':PREFIX + encode(request),
                      '접수자':'현장담당','출처':'원격', '지문':f'{event:016x}'})


def last(tool):
    return json.loads(tool.rows('접수함')[1][-1][1]['처리 메모'][len(PREFIX):])


CID='MC-0123456789abcdef'


@pytest.fixture
def worker(tool,tmp_path):
    store = LocalWikiStore(tmp_path / 'wiki')
    io = SimpleNamespace(work=tmp_path,documents=lambda site:{},media=lambda case,files:'현장 보고',
                         deliver=lambda *args:dict(scriptUrl='https://example.test',manualUrl='https://example.test/manual',draft='임시저장'))
    class Workspace:
        def __init__(self,cfg,sid,case_id,profile):
            assert sid=='ST-0001' and case_id==CID
            self.head='0'*40
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def regression(self,added=False): return None
        def run(self,cmd):
            assert cmd==['python3','apply.py']
            return 'verified'
        guide='# ST-0001\n## 사전 점검\n판 확인\n## 백업\n폴더 복사\n## 수동 적용\n파일 교체\n## 검증\n화면 조회\n## 원복\n폴더 복구'
        def read(self,path):
            if path.endswith('.md'): return self.guide
            return 'print("verified")'
        def publish(self): return dict(commit='1'*40,branch='maintenance/ST-0001/'+CID,fork='https://github.com/test/site.git')
    return Maintenance(tool,store,{},io=io,workspace=Workspace)


def run(worker,n,action='context',**kw):
    return worker.event(CID,f'{n:016x}',action,**kw)


def reply(worker,n,**kw):
    ctx=run(worker,n)
    return run(worker,n,'reply',plan=dict(digest=ctx['digest'],reviewed=True,summary='현장 점검 완료',**kw))


def test_roundtrip(tool,worker):
    before=len(tool.read('지원이력'))
    add(tool,'open',1)
    idle=Poller(tool,worker.store)
    idle.poll_inbox()
    assert not tool.rows('접수함')[1][-1][1].get('처리')
    ctx=run(worker,1)
    assert 'ST-0002' not in str(ctx['records'])
    plan=dict(tests=[['python3','apply.py']],digest=ctx['digest'],summary='열 추가',reviewed=True,simulation='재실행 0건',script='apply.py',manual='manual.md')
    preview=run(worker,1,'work',plan=plan)
    assert preview['logs']==['verified']
    with pytest.raises(ValueError):
        run(worker,1,'work',plan=plan,publish=True)
    plan['head']=preview['head']
    incomplete = dict(plan)
    incomplete.pop('manual')
    with pytest.raises(ValueError,match='manual required'):
        run(worker,1,'work',plan=incomplete,publish=True)
    with pytest.raises(ValueError,match='repeat rehearsal'):
        run(worker,1,'work',plan=dict(plan,manualOnly=True),publish=True)
    original=worker.workspace.guide
    worker.workspace.guide+='변경'
    with pytest.raises(ValueError,match='repeat rehearsal'):
        run(worker,1,'work',plan=plan,publish=True)
    worker.workspace.guide=original
    out=run(worker,1,'work',plan=plan,publish=True)
    assert out['manualUrl']=='https://example.test/manual'
    assert out['status']=='현장대기' and out['forkUrl'].endswith(CID)
    assert run(worker,1)['completed']
    add(tool,'question',2)
    assert reply(worker,2,answer='두 번 검증')['answer']=='두 번 검증'
    add(tool,'field',3,files=[{'id':'media'}])
    result=reply(worker,3,resolved=True,reusable=True,wikiPreview='일반 절차',gap='재시작 추가',defect=True,defectTitle='누락',defectBody='재현됨')
    assert result['status']=='해결' and result['reusable'] and result['defect']
    assert run(worker,3)['completed']
    assert len(tool.read('지원이력'))==before+1
    assert tool.read('지원이력')[-1][1]['결과']==result['gap']
    add(tool,'promote',4)
    assert worker.store.exists(reply(worker,4)['wiki'])
    assert idle.poll_wiki_inbox()==1 and idle.poll_wiki_inbox()==0


def test_tamper(tool,worker):
    add(tool,'open',1)
    reply(worker,1,question='사이트 확인')
    add(tool,'question',2,site='ST-0002')
    add(tool,'open',3)
    for n in [2,3]:
        with pytest.raises(ValueError): run(worker,n)
    tool.update('접수함',tool.rows('접수함')[1][-3][0],{'증상':'변경'})
    Poller(tool).poll_inbox()
    assert tool.rows('접수함')[1][-3][1]['처리']=='변경경고'


def test_block(tool,worker):
    add(tool,'open',1)
    ctx=run(worker,1)
    for plan in [dict(digest=ctx['digest'],summary='고객 정보'),dict(digest='changed',reviewed=True)]:
        with pytest.raises(ValueError): run(worker,1,'reply',plan=plan)


def test_profile():
    docs = {'site.md':'```json\n{"os":"debian:13","db":"sqlite:3.46.1","schema":{"orders":{"id":"INTEGER"}}}\n```'}
    assert profile_for({'OS':'Debian 13'},docs,[])['schema']['orders']['id']=='INTEGER'
    with pytest.raises(ValueError):
        profile_for({'OS':'Debian 12'},docs,[])


def test_feedback_during_work_and_stop(tool,worker):
    add(tool,'open',1)
    ctx=run(worker,1)
    assert tool.rows('접수함')[1][-1][1]['처리']=='분석중'
    assert last(tool)['logs'][0]['stage']=='분석'
    add(tool,'feedback',2)
    assert run(worker,2)['control']=='feedback'
    with pytest.raises(ValueError,match='feedback'):
        run(worker,1,'reply',plan=dict(digest=ctx['digest'],reviewed=True,summary='점검',question='판 확인'))
    assert run(worker,1)['feedback'][0]['text']=='현장 추가'
    add(tool,'stop',3)
    assert run(worker,3)['status']=='중지됨'
    assert run(worker,1)['completed']
    assert run(worker,1)['result']['status']=='중지됨'
    add(tool,'retry',4)
    assert run(worker,4)['kind']=='retry'


def test_stop_before_context(tool,worker):
    add(tool,'open',1)
    add(tool,'stop',2)
    assert run(worker,2)['status']=='중지됨'
    assert run(worker,1)['result']['status']=='중지됨'


def test_stop_during_command(tool,worker):
    from cscore.maintenance_progress import StopRequested
    add(tool,'open',1)
    ctx=run(worker,1)
    signal=worker.io.work/CID/'stop.request'
    class Slow(worker.workspace):
        def run(self,cmd):
            signal.parent.mkdir(exist_ok=True)
            signal.write_text('0000000000000002')
            self.check_stop()
        def __exit__(self,*args):
            signal.with_suffix('.closed').touch()
    worker.workspace=Slow
    with pytest.raises(StopRequested):
        run(worker,1,'work',plan=dict(digest=ctx['digest'],tests=[['sh','private@example.com']]))
    assert signal.with_suffix('.closed').exists()
    assert 'private@example' not in str(last(tool))
    add(tool,'stop',2)
    assert run(worker,2)['status']=='중지됨'
    assert not signal.exists()


def test_auto_start_only_once(tool,worker,monkeypatch):
    monkeypatch.setenv('CS_AUTO_CONTEXT','1')
    add(tool,'open',1)
    assert run(worker,1)['configured'] is False
    assert run(worker,1)=={'alreadyStarted':True}


def test_progress_failure_and_redaction(tool,worker):
    from cscore.maintenance_progress import output_summary
    assert output_summary("1 passed in 1.5s\nprivate@example.com\ntoken=123\nOK")=="1 passed in 1.5s · OK"
    add(tool,'open',1)
    def broken(site):
        assert tool.rows('접수함')[1][-1][1]['처리']=='분석중'
        raise RuntimeError('private@example.com')
    worker.io.documents=broken
    with pytest.raises(RuntimeError):run(worker,1)
    assert last(tool)['logs'][-1]['stage']=='확인필요'
    assert 'private@example' not in str(last(tool))


def test_manual_only_plan(tool,worker):
    add(tool,'open',1)
    ctx=run(worker,1)
    plan=dict(tests=[['python3','apply.py']],digest=ctx['digest'],summary='열 추가',reviewed=True,
              simulation='재실행 0건',script='apply.py',manual='manual.md',manualOnly=True)
    def deliver(site,cid,path,summary,guide,manual_only):
        assert manual_only is True and guide.read_text()==worker.workspace.guide
        return dict(manualUrl='https://example.test/manual')
    worker.io.deliver=deliver
    plan['head']=run(worker,1,'work',plan=plan)['head']
    out=run(worker,1,'work',plan=plan,publish=True)
    assert out['manualOnly'] is True and out['manualUrl']=='https://example.test/manual'


def test_regression_failure_blocks_publish_and_delivery(worker,tool):
    from unittest.mock import Mock
    add(tool,'open',1)
    ctx=run(worker,1)
    plan=dict(tests=[['python3','apply.py']],digest=ctx['digest'],summary='시험',reviewed=True,
              simulation='정상',script='apply.py',manual='manual.md')
    worker.workspace.regression=Mock(return_value='a'*64)
    plan['head']=run(worker,1,'work',plan=plan)['head']
    worker.workspace.regression.side_effect=RuntimeError('private details')
    worker.workspace.publish=Mock()
    worker.io.deliver=Mock()
    with pytest.raises(RuntimeError):
        run(worker,1,'work',plan=plan,publish=True)
    assert not worker.workspace.publish.called and not worker.io.deliver.called
    logs=last(tool)['logs']
    assert any(r['stage']=='회귀시험' and '실패' in r['message'] for r in logs)
    assert 'private details' not in str(logs)


def test_document_only_context(worker,tool):
    add(tool,'open',1,files=[dict(id='test')])
    worker.io.media=lambda *args:''
    worker.io.untrusted_documents=[{'name':'sample.txt','text':'data'}]
    assert run(worker,1)['untrustedDocuments']==worker.io.untrusted_documents
