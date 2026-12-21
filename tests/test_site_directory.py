import json
import stat
from unittest.mock import Mock

import pytest

from cscore import site_directory as directory
from cscore.maintenance import digest, encode
from cscore.site_registration import SITE
from tools import site_directory as cli


def site(n, cid, name, status='운영'):
    return {'사이트ID':f'ST-{n:04d}', '고객ID':cid, '사이트명':name, '상태':status,
            '반입용 이메일':'private@example.test', 'OS':'private'}


def receipt():
    row = {'조치':SITE+encode({'고객명':'가상 연구소','사이트명':'별빛 본점'}),'처리':'처리됨',
           '출처':'원격','접수자':'user','지문':'a'*16}
    row['처리 메모'] = SITE+encode(dict(digest=digest(row),customerId='CU-0101',siteId='ST-0001',status='완료'))
    return row


@pytest.fixture
def records(monkeypatch):
    monkeypatch.delenv('CS_SCOPE', raising=False)
    return {'사이트':[site(1,'CU-0101','별빛 본점'),site(2,'CU-0102','별빛 본점'),
                    site(3,'CU-0102','별빛'),site(4,'CU-0103','해안센터'),site(5,'CU-0102','숨김','중단')],
            '고객거울':[{'고객ID':'CU-0102','고객명':'모의 상사'}], '접수함':[receipt()]}


def tool(records):
    return Mock(mode='local',scope=None,read=lambda tab:list(enumerate(records[tab],2)))


def ids(entries, query):
    return [r['siteId'] for r in directory.search(entries,query)]


def test_names(records):
    entries=directory.build(tool(records))
    assert len(entries)==4 and 'private' not in encode(entries)
    assert ids(entries,'가상연구소의 별빛 본점에 대해 알려줘')==['ST-0001']
    assert ids(entries,'별빛 본점은 어때?')==['ST-0001','ST-0002']
    assert ids(entries,'모의 상사의 사이트를 확인해줘')==['ST-0002','ST-0003']
    assert ids(entries,'해안센터를 열어줘')==['ST-0004']
    assert entries[-1]['customerName']==''
    assert ids(entries,'st-0003은?')==['ST-0003']
    assert ids(entries,'CU-0102 별빛본점')==['ST-0002']
    assert ids(entries,'CU-0102 ST-0001')==[]
    assert ids(entries,'ST-00010')==[]
    assert ids(entries,'사이트 만들어줘')==[]


@pytest.mark.parametrize('bad',['digest','status','customerId','siteId','조치','처리','conflict'])
def test_result_binding(records,bad):
    row=records['접수함'][0]
    if bad=='conflict':
        records['접수함'].append(receipt())
        other=records['접수함'][-1]
        other['조치']=other['조치'].replace('연구소','연구원')
        meta=json.loads(other['처리 메모'][len(SITE):])
        other['처리 메모']=SITE+encode(dict(meta,digest=digest(other)))
    elif bad in row:
        row[bad]='알 수 없음'
    else:
        meta=json.loads(row['처리 메모'][len(SITE):])
        meta[bad]='CU-0102'
        row['처리 메모']=SITE+encode(meta)
    assert not directory.build(tool(records))[0]['customerName']


def test_duplicate_site(records):
    records['사이트'].append(site(1,'CU-0102','별빛 본점'))
    assert not ids(directory.build(tool(records)),'ST-0001')


def test_cache(records,tmp_path,monkeypatch):
    path=tmp_path/'private'/'cache.json'
    entries=directory.refresh(tool(records),path)
    assert stat.S_IMODE(path.stat().st_mode)==0o600
    assert directory.load(path)==entries
    with pytest.raises(KeyError):
        directory.refresh(tool({}),path)
    assert directory.load(path)==entries
    monkeypatch.setenv('CS_SCOPE','CU-0102')
    assert ids(entries,'별빛본점')==['ST-0002']
    assert len(directory.load(path))==2
    with pytest.raises(PermissionError):
        directory.refresh(tool(records),path)
    monkeypatch.setenv('CS_SCOPE','general')
    assert directory.load(path)==[] and not ids(entries,'ST-0001')
    path.chmod(0o644)
    with pytest.raises(PermissionError):
        directory.load(path)


def test_cli(records,monkeypatch,capsys):
    entries=directory.build(tool(records))
    monkeypatch.setattr(directory,'load',lambda:entries)
    assert cli.main(['--query','모의상사 별빛 본점은?'])==0
    assert json.loads(capsys.readouterr().out)==[entries[1]]
    monkeypatch.setenv('CS_SHEET_MODE','remote_append')
    assert cli.main(['별빛'])==1
    assert not capsys.readouterr().out
