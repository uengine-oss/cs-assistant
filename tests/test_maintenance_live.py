"""Full dispatcher handshake with a synthetic factory inbox. No network."""
import sys
import json
from types import SimpleNamespace
from tools import maintenance
from test_maintenance import add,CID


def test_command(tool, tmp_path, monkeypatch, capsys):
    directory=tmp_path/'.claude/change-board'
    directory.mkdir(parents=True)
    fp='a'*40
    item=dict(kind='propose',status='received',fp=fp,maintenance=dict(caseId=CID,eventId='0'*15+'1'))
    (directory/'inbox.jsonl').write_text(json.dumps(item)+'\n')
    monkeypatch.setenv('HOME',str(tmp_path))
    monkeypatch.setattr(maintenance.config,'load',lambda **kw:{'maintenance_work_dir':str(tmp_path/'case')})
    monkeypatch.setattr(maintenance,'build',lambda cfg: SimpleNamespace(tool=tool,store=None))
    add(tool,'open',1)
    monkeypatch.setattr(sys,'argv',['maintenance','context',fp])
    maintenance.main()
    ctx=json.loads(capsys.readouterr().out)
    assert ctx['siteId']=='ST-0001' and ctx['kind']=='open'
    plan=tmp_path/'plan.json'
    plan.write_text(json.dumps(dict(digest=ctx['digest'],summary='환경 확인',reviewed=True,question='설치판 확인')))
    monkeypatch.setattr(sys,'argv',['maintenance','reply',fp,'--plan',str(plan)])
    maintenance.main()
    assert json.loads(capsys.readouterr().out)['status']=='확인필요'
