"""Keep command arguments, raw streams and credentials out of the shared activity log."""
from datetime import datetime, timezone, timedelta
import json
import re
import time

KST = timezone(timedelta(hours=9))
TOOLS = {'sh','bash','python','python3','pytest','npm','node','psql','pg_isready','cat','ls','grep','find','test','uname','wc','tar'}


class StopRequested(RuntimeError):
    pass


def log_entry(stage, message):
    return dict(at=datetime.now(KST).isoformat(timespec='seconds'), stage=stage, message=message[:300])


def output_summary(output):
    # Only narrowly formatted, non-customer test metrics and OS observations.
    allowed = r'(?:\d+ (?:passed|failed|skipped)(?:, \d+ (?:passed|failed|skipped))*(?: in \d+(?:\.\d+)?s)?|(?:Ubuntu|Debian|PostgreSQL) [0-9.]+|(?:PASS|FAIL|OK|verified)|(?:ID|VERSION_ID)="?(?:ubuntu|debian|[0-9.]+)"?)'
    return ' · '.join(line for line in output.splitlines()[:40] if re.fullmatch(allowed,line))[:140]


class Progress:
    def __init__(self, tool, index, cid, fp, saved, directory):
        self.tool,self.i,self.cid,self.fp = tool,index,cid,fp
        self.logs = list(saved.get('logs', []))[-30:]
        self.seen = saved.get('feedbackSeen', [])
        self.signal = directory / 'stop.request'
        self.flushed = 0

    def check(self):
        if self.signal.exists():
            raise StopRequested('중지 요청 수신')

    def emit(self, stage, message, force=False):
        from .maintenance import digest, encode, PREFIX, ACTIVE
        self.logs.append(log_entry(stage,message))
        self.logs = self.logs[-30:]
        if not force and time.monotonic()-self.flushed < 5:
            return
        head,rows = self.tool.rows('접수함')
        row = dict(rows).get(self.i,{})
        if digest(row)!=self.fp or row.get('처리') not in ('',None,*ACTIVE):
            raise ValueError('changed during progress')
        data = dict(caseId=self.cid,digest=self.fp,status='분석중',logs=self.logs,feedbackSeen=self.seen)
        memo = PREFIX + encode(data)
        api = getattr(self.tool,'api',None)
        if (hasattr(api,'maintenance_status') and head[11:13]==['처리','처리 메모']
                and self.tool.mode=='local' and self.tool.scope is None):
            api.maintenance_status(self.tool.sid,self.i,'분석중',memo)
        else:
            self.tool.update('접수함',self.i,{'처리':'분석중','처리 메모':memo})
        self.flushed = time.monotonic()

    def run(self, ws, cmd, n, total):
        self.check()
        label = cmd[0] if cmd and isinstance(cmd[0],str) and cmd[0] in TOOLS else '명령'
        title = f'{n}/{total} · {label}'
        self.emit('시험', title+' 실행 중',force=n==1)
        started = time.monotonic()
        output = ws.run(cmd)
        self.check()
        detail = output_summary(output)
        self.emit('시험', title+f' · 종료 코드 0 · {time.monotonic()-started:.1f}초'+(' · '+detail if detail else ''),force=n==total)
        return output


def controls(rows, cid, sid, upto=None):
    from .maintenance import PREFIX
    for j, r in rows:
        if upto and j >= upto:
            break
        if r.get('사이트ID') != sid or not r.get('조치','').startswith(PREFIX):
            continue
        try:
            request = json.loads(r['조치'][len(PREFIX):])
        except ValueError:
            continue
        if isinstance(request,dict) and request.get('caseId')==cid:
            yield j,r,request.get('kind')


def feedback(rows, cid, sid):
    from .maintenance import PREFIX, digest
    result = []
    for _, row, kind in controls(rows,cid,sid):
        if kind != 'feedback' or row.get('처리')!='처리됨':
            continue
        data = json.loads(row['처리 메모'][len(PREFIX):])
        if not data.get('control') or data.get('digest')!=digest(row) or data.get('caseId')!=cid:
            raise ValueError('edited feedback')
        result.append({'event':row['지문'],'text':row.get('증상','')[:4000]})
    return result


def control(tool, rows, i, row, kind, cid, sid, signal):
    from .maintenance import ACTIVE, PREFIX, digest, encode
    before = list(controls(rows,cid,sid,i))
    if not before or before[0][2]!='open':
        raise ValueError('missing case for control')
    if kind=='feedback' and not row.get('증상','').strip():
        raise ValueError('empty feedback')
    summary = '작업 중지 확인 · 재개하려면 작업 재개를 선택하세요.' if kind=='stop' else '담당자 피드백을 기록했습니다.'
    state = '중지됨' if kind=='stop' else '분석중'
    result = dict(caseId=cid,digest=digest(row),status=state,control=kind,summary=summary,
                  logs=[log_entry('중지' if kind=='stop' else '피드백',summary)])
    if kind=='stop':
        # Called with factory.lock held only after active work has exited its container.
        for j,r,k in before:
            if k in ('stop','feedback') or r.get('처리') not in ('',None,*ACTIVE):
                continue
            current = dict(tool.rows('접수함')[1]).get(j,{})
            if digest(current)!=digest(r) or current.get('처리')!=r.get('처리'):
                raise ValueError('changed case')
            old = json.loads(r['처리 메모'][len(PREFIX):]) if r.get('처리') else {}
            if old and old.get('digest')!=digest(r):
                raise ValueError('changed original')
            stopped = dict(result,accepted=True,digest=digest(r),logs=(old.get('logs',[])+result['logs'])[-30:])
            stopped.pop('control')
            tool.update('접수함',j,{'처리':'처리됨','처리 메모':PREFIX+encode(stopped)})
        result['accepted']=True
    tool.update('접수함',i,{'처리':'처리됨','처리 메모':PREFIX+encode(result)})
    if kind=='stop':
        signal.unlink(missing_ok=True)
    return dict(result,siteId=sid,completed=True)
