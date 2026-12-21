import json
from unittest.mock import Mock

import pytest

from cscore.site_registration import Registration,SITE
from cscore.maintenance import encode
from cscore.drive import DriveWikiStore
from cscore.maintenance_io import MaintenanceIO
from cscore.poller import Poller
from cscore.site_workspace import SiteWorkspace,WorkspaceError

DATA={'고객ID':'CU-0101','사이트명':'고객 전용','설치 판':'v1','OS':'Debian 13','DB 판':'16','DB 종류·확장':'PostgreSQL','반입용 이메일':'import@example.test'}


def repo(sid,event):
    return dict(fork='https://github.com/example-org/lite-site-'+sid.lower()+'.git',upstream='https://github.com/uengine-oss/process-gpt-lite.git',mode='frontend-snapshot',event=event,base='main',rootCommit='a'*40,originSha='b'*40,repoId=44)


@pytest.fixture
def reg(tool,drive,tmp_path):
    cfg=tmp_path/'cfg.json'
    cfg.write_text(encode(dict(workspace='company',sheet_id=tool.sid,wiki_folder_id=drive.root)))
    return Registration(tool,DriveWikiStore(drive,drive.root),cfg,tmp_path/'inbox',Mock(side_effect=repo))


def add(reg,n=1,verified=True,**kw):
    data=dict(DATA,**kw)
    event=f'{n:016x}'
    reg.tool.add('접수함',{'접수자':'user','출처':'원격','증상':data['사이트명'],'조치':SITE+encode(data),'지문':event})
    if verified:
        with reg.inbox.open('a') as f:
            print(encode(dict(kind='propose',key='auto',status='received',siteRegistration=dict(eventId=event),text='[site-registration] '+event,fp='1'*40)),file=f)


def result(reg):
    return json.loads(reg.tool.rows('접수함')[1][-1][1]['처리 메모'][len(SITE):])


def test_registration(reg):
    p=Poller(reg.tool,registration=reg)
    add(reg)
    p.poll_inbox()
    assert result(reg)['status']=='완료',result(reg)
    cfg=json.loads(reg.cfg_path.read_text())
    sid=result(reg)['siteId']
    site=reg.tool.read('사이트',where={'사이트ID':sid})[0][1]
    assert site['상태']=='운영' and site['반입용 이메일']==DATA['반입용 이메일']
    docs=MaintenanceIO(cfg,reg.store).documents(site)
    assert len(docs)==1 and 'Debian 13' in next(iter(docs.values()))
    assert not p.poll_inbox()
    add(reg,2)
    p.poll_inbox()
    assert result(reg)['siteId']==sid and result(reg)['status']=='완료'
    assert reg.provision.call_count==1
    w=SiteWorkspace(cfg,sid,'MC-123',{'os':'Debian 13'})
    metadata=dict(id=44,private=True,fork=False,full_name=w.repo,archived=False,permissions={'push':True})
    w._host=lambda *a:encode(metadata).encode()
    w._verify()
    for key,value in [('id',77),('private',False),('fork',True)]:
        w._host=lambda *a:encode({**metadata,key:value}).encode()
        with pytest.raises(WorkspaceError): w._verify()


def test_retry(reg):
    p=Poller(reg.tool,registration=reg)
    add(reg)
    reg.provision.side_effect=RuntimeError('private url')
    p.poll_inbox()
    one=result(reg)
    assert one['status']=='실패' and 'private url' not in one['message']
    add(reg,2)
    reg.provision.side_effect=repo
    p.poll_inbox()
    assert result(reg)['status']=='완료' and result(reg)['siteId']==one['siteId']
    assert reg.provision.call_args_list[0]==reg.provision.call_args_list[1]


@pytest.mark.parametrize('bad',[{'고객ID':'CU-9999'},{'반입용 이메일':'a@b.com\nCc: somebody'},{'사이트명':'=test'},{'fork':'other'}])
def test_reject(reg,bad):
    add(reg,**bad)
    Poller(reg.tool,registration=reg).poll_inbox()
    assert result(reg)['status']=='실패'
    assert not reg.provision.called


def test_unverified(reg):
    add(reg,verified=False)
    Poller(reg.tool,registration=reg).poll_inbox()
    assert not reg.provision.called


def test_replay_cannot_restart_stopped_site(reg):
    add(reg)
    p=Poller(reg.tool,registration=reg)
    p.poll_inbox()
    sid=result(reg)['siteId']
    pos,_=reg.tool.read('사이트',where={'사이트ID':sid})[0]
    reg.tool.update('사이트',pos,{'상태':'중단'})
    add(reg,2)
    p.poll_inbox()
    assert result(reg)['status']=='실패'
    assert reg.tool.read('사이트',where={'사이트ID':sid})[0][1]['상태']=='중단'


def test_snapshot_reopens_in_site_workspace(reg, tmp_path, monkeypatch):
    import os
    if os.getenv('CS_TEST_LOCAL_DOCKER')!='1':
        pytest.skip('requires local Docker')
    from cscore import site_repository as sr
    bare=tmp_path/'site.git'
    fixture=tmp_path/'lite'
    fixture.mkdir()
    sr._git(fixture,'init','-q','--initial-branch=main')
    for entry in sr.FRONTEND:
        path=fixture/entry
        if entry in ('public','src','i18n'):
            path=path/'test'
        path.parent.mkdir(exist_ok=True)
        path.write_text('frontend')
    (fixture/'server').mkdir()
    (fixture/'server/secret').write_text('do not copy')
    sr._git(fixture,'add','.')
    sr._git(fixture,'-c','user.name=test','-c','user.email=t@example.test','commit','-qm','source')
    sha=sr._git(fixture,'rev-parse','HEAD').decode().strip()
    monkeypatch.setattr(sr,'SOURCE',fixture)
    monkeypatch.setattr(sr,'STATE',tmp_path/'state')
    monkeypatch.setattr(sr,'_source',lambda:sha)
    sr._git(tmp_path,'init','--bare','--initial-branch=main',str(bare))
    meta=dict(id=44,private=True,fork=False,archived=False,visibility='private',permissions={'push':True})
    def api(route,payload=None):
        if payload:
            meta.update(full_name='example-org/'+payload['name'],description=payload['description'])
        return meta
    monkeypatch.setattr(sr,'_api',api)
    def redirect(argv):
        result=[bare.as_uri() if a.startswith('https://github.com/example-org/lite-site-') else a for a in argv]
        assert not any('https://' in arg for arg in result)
        return result
    git=sr._git
    monkeypatch.setattr(sr,'_git',lambda path,*a,**kw:git(path,*redirect(a),**kw))
    host=SiteWorkspace._host
    def offline(self,args,**kw):
        if args[0]=='gh':
            return encode(meta).encode()
        return host(self,redirect(args),**kw)
    monkeypatch.setattr(SiteWorkspace,'_host',offline)
    reg.provision=sr.provision
    add(reg)
    Poller(reg.tool,registration=reg).poll_inbox()
    assert result(reg)['status']=='완료', result(reg)
    sid=result(reg)['siteId']
    cfg=json.loads(reg.cfg_path.read_text())
    with SiteWorkspace(cfg,sid,'MC-123',profile={'os':'debian:13'}) as ws:
        assert ws.read('src/test')=='frontend'
        ws.write('src/test','update')
        ws.run(['sh','-ec','test ! -e server && test "$(cat src/test)" = update'])
        receipt=ws.publish()
    with SiteWorkspace(cfg,sid,'MC-123',profile={'os':'debian:13'}) as ws:
        assert ws.head==receipt['commit'] and ws.read('src/test')=='update'
        ws.run(['sh','-ec','echo changed > .lite-site.json'])
        with pytest.raises(WorkspaceError):
            ws.publish()


def test_stop_during_provision(reg):
    add(reg)
    def stop(sid,event):
        pos,_=reg.tool.read('사이트',where={'사이트ID':sid})[0]
        reg.tool.update('사이트',pos,{'상태':'중단'})
        return repo(sid,event)
    reg.provision.side_effect=stop
    Poller(reg.tool,registration=reg).poll_inbox()
    assert result(reg)['status']=='실패'
    assert not json.loads(reg.cfg_path.read_text()).get('maintenance_sites')


@pytest.fixture
def sales(reg):
    from cscore.sales_customer import LEGACY, SalesBook, resolve
    cfg=json.loads(reg.cfg_path.read_text())
    reg.cfg_path.write_text(encode(dict(cfg,sales_sheet_id='test-sales')))
    class Agent:
        SHEETS='test'
        def __init__(self):
            self.rows=[LEGACY.copy()]
            self.logs=[]
        def config(self):
            return {'workspace':'company','sheet_id':'test-sales'}
        def today_kst(self): return '2026-12-21'
        def now_kst(self): return self.today_kst()
        def q(self,tab,rng=''): return tab+'!'+rng
        def col(self,i): return chr(ord('A')+i)
        def call(self,method,url,params,body=None,tries=None):
            tab,rng=url.split('/')[-1].split('!')
            if method=='GET':
                assert tab=='고객'
                return {'values':self.rows}
            assert tries==1 and params['valueInputOption']=='RAW'
            if method=='PUT':
                assert tab=='고객' and rng.startswith('I')
                row=self.rows[int(rng[1:])-1]
                assert len(row)<=8
                row.extend(['']*(8-len(row))+body['values'][0])
                return
            assert method=='POST' and rng=='A1:append'
            if tab=='변경기록':
                self.logs.extend(body['values'])
            else:
                assert tab=='고객'
                self.rows.extend(body['values'])
                return {'updates':{'updatedRange':'고객!A2:I'+str(len(self.rows))}}
    agent=Agent()
    reg.customer=lambda sid,*args:resolve(SalesBook(agent,sid),*args)
    return agent


def named(reg,n=1,**kw):
    add(reg,n,**{'고객명':'모의 A','고객ID':'',**kw})
    Poller(reg.tool,registration=reg).poll_inbox()
    return result(reg)


def test_customer_auto(reg,sales):
    before=reg.tool.rows('고객거울')[1]
    ids=[c['고객ID'] for _,c in before]+[r['고객ID'] for _,r in reg.tool.rows('사이트')[1]]
    expected='CU-%04d'%(max(int(i[3:]) for i in ids if i)+1)
    first=named(reg)
    assert first['status']=='완료' and first['customerId']==expected,first
    assert sales.rows[0][-1]=='고객 ID' and sales.rows[1][-1]==expected
    assert reg.tool.read('사이트',where={'사이트ID':first['siteId']})[0][1]['고객ID']==expected
    again=named(reg,2,고객명='  모의a ')
    assert again['status']=='완료' and again['siteId']==first['siteId']
    assert len(sales.rows)==2 and len(sales.logs)==1 and reg.provision.call_count==1
    assert reg.tool.rows('고객거울')[1]==before


def test_customer_missing_id(reg,sales):
    sales.rows.append(['모의A','기존 업종'])
    answer=named(reg)
    assert answer['status']=='완료',answer
    assert sales.rows[1][:2]==['모의A','기존 업종'] and sales.rows[1][-1]==answer['customerId']


def test_customer_ambiguous(reg,sales):
    sales.rows[0].append('고객 ID')
    sales.rows.extend([['모의A']+['']*7+[cid] for cid in ['CU-5010','CU-5011']])
    assert named(reg)['status']=='실패'
    assert named(reg,2,고객ID='CU-5033')['status']=='실패'
    assert not reg.provision.called
    assert named(reg,3,고객ID='CU-5011')['customerId']=='CU-5011'
    assert not sales.logs


def test_customer_retry(reg,sales):
    sales.rows[0].append('고객 ID')
    sales.rows.append(['모의B']+['']*7+['CU-5011'])
    reg.provision.side_effect=RuntimeError()
    assert named(reg)['customerId']=='CU-5012'
    reg.provision.side_effect=repo
    assert named(reg,2)['status']=='완료'
    assert len(sales.logs)==1 and len(sales.rows)==3


@pytest.mark.parametrize('bad',['','   ','=A1'])
def test_customer_invalid(reg,sales,bad):
    assert named(reg,고객명=bad)['status']=='실패'
    assert not sales.logs and not reg.provision.called


def test_company_only(reg,sales):
    sales.config=lambda:dict(workspace='company',sheet_id='wrong')
    assert named(reg)['status']=='실패'
    assert not sales.logs and not reg.provision.called


def test_duplicate_id(reg,sales):
    sales.rows[0].append('고객 ID')
    sales.rows.extend([[n]+['']*7+['CU-5010'] for n in ['모의A','모의B']])
    assert named(reg)['status']=='실패'
    assert not sales.logs and not reg.provision.called


def test_legacy_id_uses_sales_before_mirror_sync(reg,sales):
    sales.rows[0].append('고객 ID')
    sales.rows.append(['모의A']+['']*7+['CU-5010'])
    add(reg,고객ID='CU-5010')
    Poller(reg.tool,registration=reg).poll_inbox()
    assert result(reg)['customerId']=='CU-5010' and result(reg)['status']=='완료'
    assert not sales.logs


def test_no_header_change_on_unknown_id(reg,sales):
    assert named(reg,고객ID='CU-8001')['status']=='실패'
    assert not sales.logs and len(sales.rows[0])==8


def test_ambiguous_after_write_stops_site(reg,sales):
    append=sales.call
    def concurrent(*args,**kw):
        response=append(*args,**kw)
        if sales.logs and len(sales.rows)==2:
            sales.rows.append(sales.rows[1][:])
        return response
    sales.call=concurrent
    assert named(reg)['status']=='실패' and not reg.provision.called


def test_unmapped_legacy_site_is_not_duplicated(reg,sales):
    reg.tool.add('사이트',dict(DATA,고객ID='CU-9444',제품='Lite',상태='운영'))
    answer=named(reg)
    assert answer['status']=='실패' and '기존 사이트' in answer['message']
    assert not reg.provision.called and not sales.logs and len(sales.rows[0])==8


@pytest.mark.parametrize('failure',[False,True])
def test_site_directory_hook(reg,sales,monkeypatch,failure):
    from cscore import config, site_directory
    monkeypatch.setattr(config,'ROOT',str(reg.cfg_path.parent))
    monkeypatch.setattr(config,'DEFAULT',reg.cfg_path.name)
    mock=Mock(side_effect=OSError if failure else site_directory.build)
    monkeypatch.setattr(site_directory,'refresh',mock)
    answer=named(reg)
    assert answer['status']=='완료',answer
    mock.assert_called_once_with(reg.tool)
    entries=site_directory.build(reg.tool)
    assert any(row['siteId']==answer['siteId'] and row['customerName']=='모의 A' for row in entries)
