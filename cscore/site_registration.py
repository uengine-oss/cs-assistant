"""Provision one Lite web repository for a verified factory site event."""
from pathlib import Path
import fcntl
import json
import logging
import re
from .site_repository import ORG
import unicodedata

from . import config, frontmatter, schema
from .sales_customer import company_customer, CustomerError, key, valid
from .maintenance import digest, encode
from .maintenance_io import MaintenanceIO

SITE = 'SITE1:'
FIELDS = ('고객명','고객ID','사이트명','설치 판','OS','DB 종류·확장','DB 판','반입용 이메일')
INBOX = Path.home()/'.claude/change-board/inbox.jsonl'


class InvalidRequest(ValueError):
    pass


def verified(event, inbox):
    if not re.fullmatch('[0-9a-f]{16}', event) or not inbox.is_file():
        return False
    with inbox.open(encoding='utf-8') as lines:
        for line in lines:
            if event not in line:
                continue
            try:
                notice = json.loads(line)
            except ValueError:
                continue
            if (notice.get('kind')=='propose' and notice.get('status')=='received'
                    and notice.get('key')=='auto' and notice.get('siteRegistration')=={'eventId':event}
                    and notice.get('text')=='[site-registration] '+event
                    and re.fullmatch('[0-9a-f]{40}', str(notice.get('fp','')))):
                return True
    return False


def fields(row):
    try:
        data = json.loads(row['조치'][len(SITE):])
    except ValueError:
        raise InvalidRequest('등록 요청 형식을 확인하세요.') from None
    if (not isinstance(data,dict) or set(data)-set(FIELDS) or
            any(not isinstance(v,str) or len(v)>160 or re.search(r'[\x00-\x1f\x7f]',v) for v in data.values())):
        raise InvalidRequest('등록 항목과 길이를 확인하세요.')
    data = {k:unicodedata.normalize('NFC',data.get(k,'').strip()) for k in FIELDS}
    if (not (data['고객명'] or data['고객ID']) or (data['고객ID'] and not valid(data['고객ID']))
            or not data['사이트명'] or len(data['사이트명'])>80 or row.get('사이트ID')
            or row.get('출처')!='원격' or not row.get('접수자')
            or any(v.startswith(('=','+','@','-')) for v in data.values())):
        raise InvalidRequest('고객명과 사이트명을 확인하세요.')
    if data['반입용 이메일'] and not re.fullmatch(r'[a-zA-Z0-9_+%-]+(?:\.[a-zA-Z0-9_+%-]+)*@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+',data['반입용 이메일']):
        raise InvalidRequest('반입 주소는 이메일 한 개만 입력하세요.')
    return data


def identity(data):
    return data['고객ID'], ' '.join(unicodedata.normalize('NFC',data['사이트명']).casefold().split())


class Registration:
    def __init__(self, tool, store, cfg_path=None, inbox=INBOX, provision=None, customer=company_customer):
        self.customer = customer
        self.tool, self.store = tool,store
        self.cfg_path = Path(cfg_path or config.path())
        self.inbox = inbox
        if provision is None:
            from .site_repository import provision
        self.provision = provision

    def handle(self,i,row):
        event = row.get('지문','')
        if not verified(event,self.inbox):
            return 0
        with self.cfg_path.with_suffix('.registration.lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            rows = self.tool.rows('접수함')[1]
            current = dict(rows).get(i)
            if not current or digest(row)!=digest(current) or current.get('처리') not in ('','처리중',None):
                return 0
            state = {'digest':digest(row),'siteId':'','repoUrl':'','customerId':''}
            def mark(status,message,code):
                state.update(status=status,message=message)
                self.tool.update('접수함',i,{'처리':code,'처리 메모':SITE+encode(state)})
            saved = {}
            try:
                if current.get('처리')=='처리중':
                    saved=json.loads(current['처리 메모'][len(SITE):])
                    if saved.get('digest')!=state['digest']:
                        raise InvalidRequest('처리 중 원문 변경을 확인하세요.')
                if any(digest(r)!=state['digest'] for _,r in rows if r.get('지문')==event):
                    raise InvalidRequest('등록 지문이 다른 요청에서 사용되었습니다.')
                data = fields(row)
                cfg=json.loads(self.cfg_path.read_text())
                initial=json.loads(encode(cfg))
                if cfg.get('workspace')!='company' or cfg.get('sheet_id')!=self.tool.sid:
                    raise InvalidRequest('회사 CS 설정을 확인하세요.')
                all_sites = self.tool.rows('사이트')[1]
                customers = [c for _,c in self.tool.rows('고객거울')[1]]
                name = data.pop('고객명')
                sales = cfg.get('sales_sheet_id')
                if name or sales:
                    if not sales or sales == self.tool.sid:
                        raise InvalidRequest('회사 영업 원장 설정을 확인하세요.')
                    reserved = [c.get('고객ID','') for c in customers + [r for _,r in all_sites]]
                    known_ids = {c.get('고객ID') for c in customers}
                    same_site = [r.get('고객ID','') for _,r in all_sites if name
                                 and key(r.get('사이트명','')) == key(data['사이트명'])
                                 and r.get('고객ID') not in known_ids]
                    data['고객ID'] = self.customer(sales, name, saved.get('customerId') or data['고객ID'],
                        reserved, [c.get('고객명','') for c in customers], same_site)
                elif sum(c.get('고객ID') == data['고객ID'] for c in customers) != 1:
                    raise InvalidRequest('영업 고객 목록에서 고객번호를 확인하세요.')
                if name and any(c.get('고객ID') == data['고객ID'] and key(c.get('고객명','')) != key(name)
                                for c in customers):
                    raise InvalidRequest('고객거울과 영업 원장의 고객명이 일치하지 않습니다.')
                state['customerId'] = data['고객ID']
                sites = [(n,r) for n,r in all_sites if identity(r)==identity(data)]
                if len(sites)>1:
                    raise InvalidRequest('같은 고객에 동일한 사이트가 여러 건 있습니다.')
                if sites:
                    position,site=sites[0]
                    sid=site['사이트ID']
                    if site.get('상태') not in ('구축중','운영'):
                        raise InvalidRequest('기존 사이트 상태를 확인하세요.')
                    if any(site.get(k,'')!=v for k,v in data.items()) or site.get('제품')!='Lite':
                        raise InvalidRequest('같은 고객의 사이트가 이미 있습니다. 등록 정보를 확인하세요.')
                    original=next((r['지문'] for n,r in rows if n<=i and
                        str(r.get('처리 메모','')).startswith(SITE) and
                        json.loads(r['처리 메모'][len(SITE):]).get('siteId')==sid and
                        json.loads(r['처리 메모'][len(SITE):]).get('digest')==digest(r)),None)
                    if not original:
                        raise InvalidRequest('기존 사이트의 저장소 설정을 확인하세요.')
                else:
                    original=event
                    expected=schema.next_id('사이트',[s['사이트ID'] for _,s in all_sites])
                    if not re.fullmatch('ST-[0-9]{4}',expected) or expected in cfg.get('maintenance_sites',{}):
                        raise InvalidRequest('사이트 ID와 저장소 매핑을 확인하세요.')
                    state['siteId']=expected
                    mark('생성중','사이트 번호를 예약합니다.','처리중')
                    created=self.tool.add('사이트',dict(data,제품='Lite',상태='구축중'))
                    position,sid=created['row'],created['id']
                    if sid!=expected:
                        raise RuntimeError('concurrent site assignment')
                state['siteId']=sid
                mark('생성중','프런트 저장소와 문서 폴더를 준비합니다.','처리중')
                mapping=cfg.setdefault('maintenance_sites',{})
                if sid in mapping and mapping[sid].get('event')!=original:
                    raise InvalidRequest('이미 다른 저장소가 지정되어 있습니다.')
                repo=mapping.get(sid) or self.provision(sid,original)
                if (repo.get('event')!=original or repo.get('mode')!='frontend-snapshot'
                        or repo.get('fork')!=f'https://github.com/{ORG}/lite-site-'+sid.lower()+'.git'
                        or repo.get('upstream')!='https://github.com/uengine-oss/process-gpt-lite.git'
                        or not isinstance(repo.get('repoId'),int)):
                    raise RuntimeError('unverified repository')
                if sid in mapping and any(mapping[sid].get(k)!=v for k,v in repo.items()):
                    raise RuntimeError('repository mapping changed')
                latest = dict(self.tool.rows('접수함')[1]).get(i,{})
                if digest(latest)!=state['digest']:
                    raise InvalidRequest('등록 요청이 바뀌었습니다. CS 담당자가 확인하세요.')
                current_site = dict(self.tool.rows('사이트')[1]).get(position,{})
                if (current_site.get('사이트ID')!=sid or current_site.get('제품')!='Lite'
                        or current_site.get('상태') not in ('구축중','운영')
                        or any(current_site.get(k,'')!=v for k,v in data.items())):
                    raise InvalidRequest('등록 중 사이트가 변경되었습니다.')
                folder = self.document(cfg,sid,data)
                if sid not in mapping:
                    latest_cfg = json.loads(self.cfg_path.read_text())
                    if latest_cfg!=initial:
                        raise RuntimeError('configuration changed')
                    mapping[sid]=repo
                    config.save(cfg,str(self.cfg_path))
                self.tool.update('사이트',position,{'상태':'운영','문서 폴더':folder})
                state['repoUrl']=repo['fork'][:-4]
                mark('완료','사이트와 비공개 Lite 프런트 저장소가 연결되었습니다.','처리됨')
                if self.cfg_path.resolve() == (Path(config.ROOT)/config.DEFAULT).resolve():
                    try:
                        from .site_directory import refresh
                        refresh(self.tool)
                    except Exception:
                        logging.getLogger(__name__).warning('사이트 목록 갱신 실패. tools/site_directory.py --refresh 필요')
            except (InvalidRequest, CustomerError) as exc:
                mark('실패',str(exc),'거절')
            except Exception as exc:
                mark('실패','사이트 준비를 마치지 못했습니다. 같은 정보로 재시도하세요. '+type(exc).__name__,'검토필요')
            return 1

    def document(self,cfg,sid,data):
        io=MaintenanceIO(cfg,self.store)
        folder=io._folder((sid,),create=True)
        self.store.refresh()
        path=sid+'/environment.md'
        if not self.store.exists(path):
            meta={'id':sid,'scope':'customer','customer':data['고객ID'],'sites':[sid],
                  'title':sid+' Lite 환경','type':'site'}
            body='# '+sid+' Lite\n\n'+'\n'.join('- '+k+' '+(data[k] or '미확인') for k in ('설치 판','OS','DB 종류·확장','DB 판'))
            self.store.write(path,frontmatter.dump(meta,body),who='CS',why='사이트 등록')
        saved,_=frontmatter.parse(self.store.read(path)[0])
        if not saved or saved.get('customer')!=data['고객ID'] or saved.get('sites')!=[sid]:
            raise RuntimeError('site scope mismatch')
        return 'https://drive.google.com/drive/folders/'+folder
