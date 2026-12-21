"""Site-bound maintenance events. Only protected results are carried between events."""
import os
import hashlib
from .maintenance_progress import Progress, control, feedback, log_entry
import json
import re
from pathlib import Path
import tempfile
from .site_workspace import SiteWorkspace, REGRESSION

from . import frontmatter, shapes, maintenance_sim
from .maintenance_io import MaintenanceIO, MaintenanceIOError, validate_manual

PREFIX = 'MAINT1:'
ANALYZING = '분석중'
ACTIVE = ('처리중', ANALYZING)
SKILL = Path(__file__).resolve().parents[1] / '.claude/skills/maintenance-case/SKILL.md'
TEXT = 'summary answer gap question evidence defectTitle defectBody wikiPreview'.split()
def encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def digest(row):
    return hashlib.sha256(encode([row.get(k, '') for k in
        '접수시각 사이트ID 날짜 증상 원인 조치 판 남은 위험 접수자 출처 지문'.split()]).encode()).hexdigest()


def profile_for(site, docs, changes):
    db = str(site.get('DB 종류·확장', '')).split()
    version = str(site.get('DB 판', '')).strip()
    profile = {'os': site.get('OS'), 'version': site.get('설치 판'),
               'db': (version if re.match('[a-zA-Z]', version) else db[0] + ':' + version if db and version else None)}
    for text in docs.values():
        for block in re.findall(r'```(?:json|maintenance)\s*\n(.*?)\n```', text, re.S):
            try:
                item = json.loads(block)
            except (ValueError, maintenance_sim.Blocked):
                continue
            if not isinstance(item, dict) or not {'schema', 'os', 'db'} & item.keys():
                continue
            for key in ('os', 'version', 'db', 'schema', 'customizations'):
                if key not in item:
                    continue
                if profile.get(key) and profile[key] != item[key]:
                    if key not in ('os', 'db') or maintenance_sim.component(profile[key]) != maintenance_sim.component(item[key]):
                        raise ValueError('conflicting profile')
                profile[key] = item[key]
    profile['customizations'] = [profile.get('customizations'), changes] if changes else profile.get('customizations', [])
    return profile


def previous(rows, i, cid, sid, event):
    history = []
    for j, row in rows:
        if j >= i:
            break
        raw = str(row.get('처리 메모', ''))
        if not raw.startswith(PREFIX):
            continue
        prior = json.loads(raw[len(PREFIX):])
        if prior.get('caseId') != cid or not prior.get('accepted'):
            continue
        if row.get('사이트ID') != sid or prior.get('digest') != digest(row) or row.get('처리') != '처리됨':
            raise ValueError('invalid case chain')
        if row.get('지문') == event:
            return history, prior
        history.append((row, prior))
    return history, None


class Maintenance:
    def __init__(self, tool, store, cfg, io=None, workspace=SiteWorkspace):
        self.tool, self.store, self.cfg = tool, store, cfg
        self.io = io or MaintenanceIO(cfg, store)
        self.workspace = workspace

    def event(self, cid, event, action, plan=None, publish=False):
        # Read the original CS row independently of anything in the public proposal.
        rows = self.tool.rows('접수함')[1]
        matches = [(i,r) for i,r in rows if r.get('지문') == event]
        if not matches or len(set(digest(r) for i,r in matches)) != 1:
            raise ValueError('missing or ambiguous CS event')
        i,row = matches[0]
        if not row['조치'].startswith(PREFIX) or row.get('처리') not in ('',None,*ACTIVE,'처리됨'):
            raise ValueError('invalid CS state')
        sites = self.tool.rows('사이트')[1]
        requested = cid
        request = json.loads(row['조치'][len(PREFIX):])
        cid, kind, files = request['caseId'], request['kind'], request.get('files', [])
        sid, event = row['사이트ID'], row['지문']
        matches = [s for _, s in sites if s.get('사이트ID') == sid]
        if (cid != requested or len(matches) != 1 or not re.fullmatch(r'MC-[0-9a-f]{16}', cid)
                or not re.fullmatch('[0-9a-f]{16}', event) or kind not in ('open','question','retry','field','promote','stop','feedback')
                or not isinstance(files, list) or len(files) > 5):
            raise ValueError('invalid event')
        fp = digest(row)
        saved = {}
        if os.getenv('CS_AUTO_CONTEXT')=='1' and row.get('처리') and action=='context':
            return {'alreadyStarted':True}
        if row.get('처리'):
            saved = json.loads(row['처리 메모'][len(PREFIX):])
            if saved.get('digest') != fp or saved.get('caseId') != cid:
                raise ValueError('edited CS event')
            if row['처리'] == '처리됨':
                return {'completed':True,'result':saved}
        progress = Progress(self.tool,i,cid,fp,saved,self.io.work/cid)
        if kind in ('stop','feedback'):
            if action!='context':
                raise ValueError('control requires context')
            return control(self.tool,rows,i,row,kind,cid,sid,progress.signal)
        progress.check()
        opinions = feedback(rows,cid,sid)
        history, _ = previous(rows, i, cid, sid, event)
        if bool(history) == (kind == 'open'):
            raise ValueError('missing or duplicate open')
        for j,earlier in rows:
            if j >= i:
                break
            if earlier.get('처리') in ('',None,*ACTIVE) and cid in str(earlier.get('조치','')):
                raise ValueError('finish earlier event first')
        site = matches[0]
        out = dict(history[-1][1]) if history else {}
        out.update(caseId=cid, digest=fp, accepted=True)
        out['logs'] = progress.logs
        if action == 'context':
            progress.seen = [r['event'] for r in opinions]
            progress.emit('분석','사이트 환경과 지원 이력 조회 시작',True)
            try:
                context = self.context(site, row, history, kind, files, out)
            except Exception:
                progress.emit('확인필요','자료 조회 실패 · 문서 접근 권한과 첨부 상태를 확인하세요.',True)
                raise
            progress.check()
            progress.emit('분석',f"환경 문서 {len(context['documents'])}건 · 지원 이력 {len(context['records']['지원이력'])}건 · 첨부 {len(files)}건 확인",True)
            return dict(context, digest=fp, siteId=sid, feedback=opinions, configured=sid in self.cfg.get('maintenance_sites',{}))
        if row.get('처리') not in ACTIVE or not plan or plan.get('digest') != fp:
            raise ValueError('read the current context before working')
        def verify():
            progress.check()
            current = self.tool.rows('접수함')[1]
            if progress.seen != [x['event'] for x in feedback(current,cid,sid)]:
                raise ValueError('review new feedback with context')
            latest = dict(current).get(i,{})
            if digest(latest) != fp or latest.get('처리') not in ACTIVE:
                raise ValueError('event changed during processing')
        verify()
        if action == 'progress' and not publish:
            note = {}
            self.prepare(plan,site,note)
            progress.emit('분석',note['summary'],True)
            return {'status':ANALYZING,'logs':progress.logs}
        if action == 'work':
            if kind not in ('open','retry') or not plan.get('tests'):
                raise ValueError('implementation and test commands required')
            progress.emit('환경','사이트 프로필과 비공개 저장소 확인 시작',True)
            try:
                records = self.tool.read('커스터마이징',where={'사이트ID':sid})
                profile = profile_for(site,self.io.documents(site),[r for _,r in records])
                if plan.get('sampleUbuntu') and not publish and profile.get('os') in ('우분투','Ubuntu','ubuntu'):
                    profile['os']='ubuntu:24.04'
                    progress.emit('환경','현장 OS 세부 판 미확인 · Ubuntu 24.04 임시 비교 환경만 사용',True)
                environment = self.workspace(self.cfg,sid,cid,profile=profile)
                environment.check_stop = progress.check
                with environment as ws:
                    progress.check()
                    os_name=getattr(ws,'os_name','')
                    label = os_name if re.fullmatch(r'(ubuntu|debian):[0-9.]+',os_name or '') else '격리 환경'
                    progress.emit('컨테이너',label+' · 사이트 작업 공간 기동 및 OS 확인',True)
                    if plan.get('files'):
                        progress.emit('구현',f"컨테이너에 작업 파일 {len(plan['files'])}개 반영 시작",True)
                    for path,text in plan.get('files',{}).items():
                        ws.write(path,text)
                    logs = [progress.run(ws,cmd,n,len(plan['tests'])) for n,cmd in enumerate(plan['tests'],1)]
                    progress.check()
                    progress.emit('회귀시험','사이트 기존 기능 시험 확인',True)
                    try:
                        regression = ws.regression(added=REGRESSION in plan.get('files',{}))
                    except Exception:
                        progress.emit('회귀시험','기존 기능 시험 실패 · 게시와 반입 차단',True)
                        raise
                    progress.check()
                    progress.emit('회귀시험','기존 기능 시험 통과' if regression else '등록된 사이트 회귀시험 없음',True)
                    receipt_file = self.io.work / cid / (event + '.rehearsal')
                    script, manual = plan.get('script'), plan.get('manual')
                    manual_only = plan.get('manualOnly', False)
                    if not isinstance(manual_only, bool):
                        raise ValueError('manualOnly must be boolean')
                    if publish and (not script or not manual):
                        raise ValueError('tested Python script and manual required')
                    artifacts = {}
                    for path, suffix in ((script, '.py'), (manual, '.md')):
                        if path is None:
                            continue
                        if (not isinstance(path, str) or not path.endswith(suffix)
                                or any(p in ('', '.', '..') for p in path.split('/')) or '\\' in path):
                            raise ValueError('invalid workspace artifact path')
                        text = ws.read(path)
                        if not text.strip() or len(text.encode()) > 2_000_000:
                            raise ValueError('invalid workspace artifact')
                        if suffix == '.md':
                            validate_manual(text, sid)
                        artifacts[path] = text
                    hashes = {p:hashlib.sha256(t.encode()).hexdigest() for p,t in artifacts.items()}
                    signature = hashlib.sha256(encode([fp,ws.head,plan.get('files',{}),plan['tests'],hashes,manual_only,profile,regression]).encode()).hexdigest()
                    if not publish:
                        receipt_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                        receipt_file.write_text(signature)
                        progress.emit('시험','리허설 완료 · 운영 환경 변경 없음',True)
                        return {'logs':logs,'head':ws.head}
                    if not receipt_file.is_file() or receipt_file.read_text()!=signature:
                        raise ValueError('repeat rehearsal with the same files, script, manual and tests')
                    if plan.get('head') != ws.head:
                        raise ValueError('fork changed, rehearse again')
                    if not plan.get('simulation') or not plan.get('summary'):
                        raise ValueError('simulation and summary required')
                    self.prepare(plan,site,out)
                    verify()
                    progress.emit('게시','시험 통과 · 사이트 브랜치 저장 시작',True)
                    receipt = ws.publish()
            except Exception:
                progress.emit('확인필요','실행 중단 · 직전 단계와 환경 또는 시험 결과 확인 필요',True)
                raise
            progress.check()
            progress.emit('게시','사이트 브랜치 저장 완료 · 반입 초안 준비',True)
            out.update(forkUrl=receipt['fork'][:-4]+'/tree/'+receipt['branch'], commit=receipt['commit'],
                       simulation=plan['simulation'][:1200],manualOnly=manual_only,status='현장대기',draftUrl='',scriptUrl='',manualUrl='',draft='')
            try:
                with tempfile.TemporaryDirectory() as d:
                    path = Path(d)/'maintenance.py'
                    path.write_bytes(artifacts[script].encode())
                    guide = Path(d)/'manual.md'
                    guide.write_bytes(artifacts[manual].encode())
                    out.update(self.io.deliver(site,cid,path,out['summary']+'\n'+out['simulation'],guide,manual_only))
            except Exception:
                out.update(status='확인필요',draft='fork 저장 완료 · 반입 파일 및 초안 저장 확인 필요')
        elif action == 'reply' and not publish:
            self.reply(site,row,history,kind,out,plan)
        else:
            raise ValueError('unknown action')
        verify()
        out['logs']=(progress.logs+[log_entry(out.get('status','처리'),'검토 결과 기록 완료')])[-30:]
        self.tool.update('접수함',i,{'처리':'처리됨','처리 메모':PREFIX+encode(out)})
        return out

    def context(self,site,row,history,kind,files,out):
        sid,cid = site['사이트ID'],out['caseId']
        message = row.get('증상', '').strip()
        media = self.io.media(cid, files) if files else ''
        documents = getattr(self.io,'untrusted_documents',[]) if files else []
        if not message and not media and not documents:
            raise ValueError('empty event')
        if hasattr(self.store, 'refresh'):
            self.store.refresh()
        docs = self.io.documents(site)
        records = {tab: [r for _, r in self.tool.read(tab, where={'사이트ID':sid}, limit=12)
                         if r.get('사이트ID') == sid] for tab in ('지원이력','커스터마이징','연동','설치이력')}
        info = {k:site.get(k,'') for k in ('제품','설치 판','아키텍처 요약','DB 종류·확장','OS','DB 판','WAS','설치 모듈')}
        dialogue = [{'input':r.get('증상','')[:500], **{k:p.get(k,'')[:500] for k in
                    ('summary','question','answer','simulation','gap')}} for r,p in history[-4:]]
        if out.get('verifiedPlan'):
            info['직전 검증 계획'] = out['verifiedPlan']
        return dict(site=info,records=records,documents=docs,history=dialogue,kind=kind,
                    input=message,media=media,untrustedDocuments=documents,prior=out)

    @staticmethod
    def prepare(result,site,out):
        strings = {k:result.get(k,'').strip()[:1200] for k in TEXT}
        if not strings['summary'] or shapes.findings(encode(strings)) or result.get('reviewed') is not True:
            raise ValueError('review summary and remove sensitive information')
        out.update(strings)
        for k in ('defectTitle','defectBody','wikiPreview'):
            if any(str(site.get(f) or '').strip() in out[k] for f in ('사이트명','고객ID','사이트ID','담당자') if site.get(f)) or re.search(
                    r'@|https?://|(?:CU|ST|MC)-[a-z0-9]+|\b(?:\d+\.){3}\d+\b', out[k], re.I):
                out[k] = ''
        out['defect'] = bool(result.get('defect') is True and out['defectTitle'] and out['defectBody'])
        out['reusable'] = False
    def reply(self,site,row,history,kind,out,result):
        sid,cid = site['사이트ID'],out['caseId']
        if kind == 'promote':
            if not out.get('reusable') or not out.get('wikiPreview') or shapes.findings(out['wikiPreview']) or result.get('reviewed') is not True:
                raise ValueError('not approved for review')
            path = '_inbox/maintenance-' + cid + '.md'
            if not self.store.exists(path):
                text = frontmatter.dump({'scope':'general','status':'draft','title':'유지보수 절차 검토'},out['wikiPreview'])
                self.store.append_inbox(path.split('/')[1],text,who='CS',why='일반 위키 검토 요청')
            out.update(wiki=path,reusable=False)
            return
        if kind == 'question':
            checked = {}
            self.prepare(result,site,checked)
            out.update(answer=checked['answer'] or checked['summary'],question=checked['question'],evidence=checked['evidence'])
            return
        self.prepare(result,site,out)
        if kind == 'field':
            out['gap'] = out['gap'] or '비교 근거 부족'
            resolved = result.get('resolved') is True
            marker = cid + '/' + row['지문']
            known = [r['지원ID'] for _, r in self.tool.read('지원이력', where={'사이트ID':sid})
                     if str(r.get('조치','')).startswith(marker + ' ')]
            out['supportId'] = known[0] if known else self.tool.add('지원이력', {
                '사이트ID':sid, '날짜':row['날짜'], '증상':history[0][1].get('summary') or '유지보수 ' + cid,
                '조치':marker + ' ' + out['summary'], '결과':out['gap'] or '비교 근거 부족', '상태':'현장등록',
                '처리상태':'해결' if resolved else '처리중', '출처':'현장','접수자':row.get('접수자','')})['id']
            out.update(status='해결' if resolved else '확인필요',
                       reusable=bool(resolved and result.get('reusable') is True and out['wikiPreview'] and not out.get('wiki')))
            return
        if not out['question']:
            raise ValueError('supply a clarification or use work')
        out.update(status='확인필요', scriptUrl='',manualUrl='',manualOnly=False, draft='', draftUrl='', simulation='')
