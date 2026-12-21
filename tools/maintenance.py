"""Explicit factory skill entry point, no polling or model calls."""
import argparse
import fcntl
import json
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cscore import config
from cscore.maintenance import Maintenance, encode
from poller.poll import build


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=('context','work','reply','progress'))
    p.add_argument('fingerprint')
    p.add_argument('--plan',type=Path)
    p.add_argument('--publish',action='store_true')
    a = p.parse_args()
    if not re.fullmatch('[a-f0-9]{40}',a.fingerprint):
        p.error('factory fingerprint required')
    source = Path.home()/'.claude/change-board/inbox.jsonl'
    with source.open() as f:
        items = [item for item in map(json.loads,f) if item.get('fp') == a.fingerprint and item.get('kind')=='propose']
    if len(items)!=1 or items[0].get('status')!='received':
        p.error('verified proposal required')
    meta = items[0]['maintenance']
    cid,event = meta['caseId'],meta['eventId']
    if not re.fullmatch('MC-[a-f0-9]{16}',cid) or not re.fullmatch('[a-f0-9]{16}',event):
        p.error('invalid event')
    cfg = config.load(required=True)
    worker = build(cfg)
    service = Maintenance(worker.tool,worker.store,cfg)
    directory = service.io.work/cid
    directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (directory/'factory.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            if a.action != 'context':
                raise
            from cscore.maintenance_progress import controls
            matching = [(j,r,k) for j,r in worker.tool.rows('접수함')[1] if r.get('지문')==event
                        for _,_,k in controls([(j,r)],cid,r.get('사이트ID'))]
            if len(matching)!=1 or matching[0][2]!='stop' or matching[0][1].get('처리'):
                raise
            _,r,_=matching[0]
            earlier = list(controls(worker.tool.rows('접수함')[1],cid,r['사이트ID'],matching[0][0]))
            if not earlier or earlier[0][2]!='open':
                raise
            (directory/'stop.request').write_text(event)
            fcntl.flock(lock,fcntl.LOCK_EX)
        plan = json.loads(a.plan.read_text()) if a.plan else None
        print(encode(service.event(cid,event,a.action,plan,a.publish)))


if __name__ == '__main__':
    main()
