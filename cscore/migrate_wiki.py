"""옛 꼴 위키(sites/ · cases/ · playbooks/ …)와 시트를 고객사 전용 / 일반 꼴로 옮기기(board/cs-customer-wiki-model).

계획(plan) → 실행(execute). 계획은 아무것도 쓰지 않는다. 실행은 멱등(두 번째 계획은 할 일 0)이고 **지우지 않는다** —
드라이브 파일은 옮기기만 한다(같은 파일 ID · 버전 기록 · 공유는 새 폴더를 따름). 시트 행도 지우지 않고 덧붙이거나 경로 칸만 고친다.

문서의 범위는 앞머리 `sites` 와 시트 「사이트」 탭의 고객ID 로 정한다(표 대조 — 글의 뜻은 읽지 않는다).
- 사이트가 없는 절차 · 판 주의 · 연동 → 일반 `general/<종류 폴더>/`
- 사이트가 한 고객의 것 → 그 고객 `customers/<CU>/<종류 폴더>/`(사이트 문서는 `sites/ST-nnnn.md`)
- 사이트가 두 고객에 걸치거나 · 시트에 없는 사이트 · 사이트 없는 사례처럼 정할 수 없는 문서는 옮기지 않고 「사람이 정할 것」으로 보고한다.
`_inbox/` 초안은 옮기지 않는다(확정 때 CS 담당이 범위를 정함) — 링크만 새 경로로 고친다.
"""
from __future__ import annotations

import posixpath
from dataclasses import asdict, dataclass, field

from . import frontmatter as FM
from . import index as IDX
from . import links as L
from . import schema as S
from . import scope as SC
from . import setup as setup_mod
from . import wiki as W
from .store import INBOX

OLD_PATH_COLS = (('사이트', '위키 문서'), ('지원이력', '관련 위키 문서'), ('커스터마이징', '위키 문서'), ('연동', '문서 링크'))
SETTING_FOLDER = '위키 폴더 '      # 설정 탭 항목: 「위키 폴더 general/」 = 드라이브 폴더 ID (대시보드가 고객사 폴더를 따로 걷는 데 씀)
HISTORY_MEMO = '옮기기 때 사이트 탭 「설치 판」 에서(그 전 이력은 모름)'


@dataclass
class Plan:
    moves: list = field(default_factory=list)        # [{'from', 'to', 'scope', 'customer'}]
    meta_only: list = field(default_factory=list)    # [{'path', 'scope', 'customer'}] — 자리는 맞고 앞머리만 없음
    link_fixes: list = field(default_factory=list)   # [{'path'(옮긴 뒤 경로), 'links'}]
    new_docs: list = field(default_factory=list)     # [{'path', 'customer'}] — 고객 개요 customer.md
    unresolved: list = field(default_factory=list)   # [{'path', 'why'}]
    sheet: list = field(default_factory=list)        # [{'op': 'add'|'update', 'tab', 'row'?, 'values', 'why'}]
    sheet_format: list = field(default_factory=list)  # setup.migrate dry-run 줄
    old_readmes: list = field(default_factory=list)

    def empty(self):
        return not (self.moves or self.meta_only or self.link_fixes or self.new_docs or self.sheet
                    or [x for x in self.sheet_format if x != '이미 형식대로입니다'])

    def to_dict(self):
        return asdict(self)


# ---------------- 문서 하나 분류 ----------------
def classify(doc, index):
    """(새 경로 | None, 범위, 고객, 까닭). 새 경로 None 이고 까닭이 있으면 사람이 정할 것, 까닭도 없으면 할 일 없음."""
    if doc.error:
        return None, '', '', f'앞머리를 읽을 수 없어요: {doc.error}'
    meta = doc.meta
    kind, cu = SC.doc_scope(doc.path, meta)
    if kind != 'unknown':
        return None, kind, cu or '', ''
    pk, pc = SC.path_scope(doc.path)
    t = meta.get('type')
    base = posixpath.basename(doc.path)
    if pk == 'general':                                  # 자리는 일반인데 앞머리가 없음
        if meta.get('scope') in (None, '') and t in W.GENERAL_TYPES:
            return doc.path, 'general', '', ''
        return None, '', '', f'general/ 에 있는데 앞머리(scope={meta.get("scope")}, type={t})가 일반 문서와 맞지 않아요'
    if pk == 'customer':
        if meta.get('scope') in (None, '') and not meta.get('customer') and t in W.CUSTOMER_TYPES:
            return doc.path, 'customer', pc, ''
        return None, '', '', f'customers/{pc}/ 에 있는데 앞머리(scope={meta.get("scope")}, customer={meta.get("customer")})가 맞지 않아요'
    if pk != 'other':
        return None, '', '', ''
    sites = [str(s) for s in (meta.get('sites') or [])]
    unknown = [s for s in sites if s not in index.site_customer]
    if unknown:
        return None, '', '', f'시트 「사이트」 탭에 없는 사이트 {unknown} — 어느 고객사 것인지 정해 주세요'
    custs = sorted({index.site_customer[s] for s in sites if index.site_customer[s]})
    if not sites:
        if t in W.GENERAL_TYPES:
            m = dict(meta, scope='general')
            m.pop('customer', None)
            return W.expected_dir(m) + base, 'general', '', ''
        return None, '', '', f'사이트가 없는 {t} 문서 — 일반으로 둘지 어느 고객사 것인지 정해 주세요'
    if len(custs) != 1:
        return None, '', '', f'사이트 {sites} 가 고객 {custs or "(없음)"} 에 걸쳐 있어요 — 고객사마다 나눠 주세요'
    cu = custs[0]
    if t not in W.CUSTOMER_TYPES:
        return None, '', '', f'{t} 문서는 고객사 폴더에 둘 수 없어요(사이트 {sites}) — 일반으로 둘지 정해 주세요'
    m = dict(meta, scope='customer', customer=cu)
    new = W.expected_dir(m) + (W.CUSTOMER_DOC if t == 'customer' else base)
    return new, 'customer', cu, ''


def _meta_update(meta, scope, cu):
    m = dict(meta)
    m['scope'] = scope
    if scope == 'customer':
        m['customer'] = cu
    else:
        m.pop('customer', None)
    return m


# ---------------- 링크 고치기(문법만) ----------------
def rewrite_links(text, old_path, new_path, mapping):
    """문서가 old_path → new_path 로 가고 다른 문서들이 mapping 대로 갈 때 상대 링크(본문 · related.to)를 새 자리에 맞춘다.
    돌려주는 값: (새 글, 고친 링크 수). 외부 · 앵커 · 코드 안은 건드리지 않는다."""
    meta, body = FM.parse(text) if text.startswith('---') else (None, text)
    lines = body.split('\n')
    n = 0

    def fix(target):
        p = L.resolve(old_path, target)
        if p is None:
            return None
        to = mapping.get(p, p)
        if to == p and new_path == old_path:
            return None
        anchor = target[len(L.split_target(target)):]
        nt = posixpath.relpath(to, posixpath.dirname(new_path) or '.') + anchor
        return nt if nt != target else None

    for lk in L.extract_links(body):
        nt = fix(lk.target)
        if nt is None:
            continue
        i = lk.line - 1
        before = lines[i]
        for pre in ('](<', '](', ']: '):
            if pre + lk.target in lines[i]:
                lines[i] = lines[i].replace(pre + lk.target, pre + nt, 1)
                break
        n += lines[i] != before
    if meta is not None:
        rel = []
        for r in meta.get('related', []) or []:
            if isinstance(r, dict) and r.get('to'):
                nt = fix(str(r['to']))
                if nt is not None:
                    r = dict(r, to=nt)
                    n += 1
            rel.append(r)
        if not n:
            return text, 0                     # 고칠 링크가 없으면 글을 다시 쓰지 않는다(앞머리 모양 · 버전 그대로)
        if 'related' in meta:
            meta['related'] = rel
        return FM.dump(meta, '\n'.join(lines)), n
    return ('\n'.join(lines), n) if n else (text, 0)


# ---------------- 고객 개요 문서 ----------------
def customer_doc(cu, sites, site_paths, products, today):
    meta = {'id': f'customer-{cu.lower()}', 'type': 'customer', 'title': f'{cu} 고객 개요',
            'summary': '이 고객사의 사이트 · 문서 입구 — 고객 속성(계약 · 유지보수 · 담당 · 환경)은 시트가 원천',
            'scope': 'customer', 'customer': cu, 'sites': list(sites), 'products': sorted(products), 'versions': [], 'related': [],
            'source': 'drive', 'status': 'draft', 'updated': today}
    body = [f'\n이 고객사(`{cu}`)만의 기록이 모이는 곳이다. 계약 · 유지보수 기간 · 담당 · 사이트 환경 같은 **속성은 여기 옮겨 적지 않고 시트가 원천**이다 — '
            '「고객거울」 · 「계약거울」(영업이 정함), 「고객상세」 · 「사이트」 · 「설치이력」(CS 가 정함).', '',
            '이 글에는 표로 담기 어려운 배경(고객사의 운영 방식 · 작업 때 주의할 사람 쪽 사정)을 글로 남긴다. 연락처 · 비밀번호 · 내부 주소는 쓰지 않는다.', '']
    for s in sites:
        p = site_paths.get(s)
        body.append(f'- 사이트 {s}: [사이트 문서]({posixpath.relpath(p, f"{SC.CUSTOMERS_DIR}/{cu}")})' if p else f'- 사이트 {s}: (사이트 문서 없음)')
    body += ['', '- 이 고객사 문서 전체: [고객사 색인](index.md)', '']
    return FM.dump(meta, '\n'.join(body))


# ---------------- 시트 쪽 ----------------
def _rows(tool, tab):
    """없는 탭은 빈 것(시트 API 가 빈 목록을 줌). 읽기 오류는 그대로 올린다 — 빈 탭으로 보고 계획을 세우면 조용히 틀린다."""
    _, rs = tool.rows(tab)
    return rs


def _split_paths(v):
    return [p.strip() for p in str(v or '').replace('\n', ',').split(',') if p.strip()]


def sheet_actions(tool, mapping, index):
    """설치이력 첫 줄 · 고객상세 줄 · 위키 경로 칸 고치기(계획). 행은 지우지 않는다."""
    acts = []
    sites = _rows(tool, '사이트')
    support = [r for _, r in _rows(tool, '지원이력') if r.get('상태') == '확인됨']     # 확정 전 현장 기록(현장등록)은 판 이력의 근거로 쓰지 않는다
    hist = [r for _, r in _rows(tool, '설치이력')]
    have_hist = {(str(r.get('사이트ID', '')).strip(), str(r.get('제품', '')).strip()) for r in hist}
    for _, s in sites:
        sid, prod, ver = str(s.get('사이트ID', '')).strip(), str(s.get('제품', '')).strip(), str(s.get('설치 판', '')).strip()
        if not sid or (sid, prod) in have_hist:
            continue
        ups = sorted((r for r in support if str(r.get('사이트ID', '')).strip() == sid and str(r.get('올린 판', '')).strip()),
                     key=lambda r: (str(r.get('날짜', '')), str(r.get('지원ID', ''))))
        last = ''
        for r in ups:
            acts.append({'op': 'add', 'tab': '설치이력', 'values': {
                '사이트ID': sid, '제품': prod, '판': str(r.get('올린 판', '')).strip(), '이전 판': str(r.get('올리기 전 판', '')).strip(),
                '적용일': str(r.get('날짜', '')).strip(), '종류': '판 올림', '지원ID': str(r.get('지원ID', '')).strip(),
                '메모': '옮기기 때 지원이력에서'}, 'why': f'{sid} 판 이력(지원이력 {r.get("지원ID")})'})
            last = str(r.get('올린 판', '')).strip()
        if ver and ver != last and ver not in {str(r.get('올린 판', '')).strip() for r in ups}:
            acts.append({'op': 'add', 'tab': '설치이력', 'values': {
                '사이트ID': sid, '제품': prod, '판': ver, '이전 판': last, '적용일': str(s.get('판 설치일', '')).strip(),
                '종류': '판 올림' if last else '신규 설치', '메모': HISTORY_MEMO}, 'why': f'{sid} 지금 판 {ver}'})
    have_cust = {str(r.get('고객ID', '')).strip() for _, r in _rows(tool, '고객상세')}
    for cu in sorted(index.customers):
        if cu not in have_cust:
            acts.append({'op': 'add', 'tab': '고객상세', 'values': {'고객ID': cu, '위키 폴더': f'{SC.CUSTOMERS_DIR}/{cu}/'},
                         'why': f'{cu} 고객상세 빈 줄(CS 담당이 채움)'})
    for tab, col in OLD_PATH_COLS:
        for i, r in _rows(tool, tab):
            cur = _split_paths(r.get(col, ''))
            new = [mapping.get(p, p) for p in cur]
            if new != cur:
                acts.append({'op': 'update', 'tab': tab, 'row': i, 'values': {col: ', '.join(new)}, 'why': f'{tab} {i}행 위키 경로'})
    return acts


# ---------------- 계획 ----------------
def plan(store, tool, api=None, sid=None, accounts=None):
    """아무것도 쓰지 않는다. tool 은 local SheetTool(범위 없음)."""
    p = Plan()
    if api is not None and sid is not None:
        p.sheet_format = setup_mod.migrate(api, sid, accounts or {}, dry_run=True) or ['이미 형식대로입니다']
    index = SC.SheetIndex.from_tool(tool)
    docs = W.load_docs(store, include_inbox=True)
    mapping, taken = {}, set(store.list_paths())
    for d in docs:
        if d.path.split('/')[0] == INBOX:
            continue
        new, scope, cu, why = classify(d, index)
        if why:
            p.unresolved.append({'path': d.path, 'why': why})
            continue
        if new is None:
            continue
        if new == d.path:
            p.meta_only.append({'path': d.path, 'scope': scope, 'customer': cu})
            continue
        if new in taken or new in mapping.values():
            p.unresolved.append({'path': d.path, 'why': f'옮길 자리 {new} 에 이미 문서가 있어요'})
            continue
        mapping[d.path] = new
        p.moves.append({'from': d.path, 'to': new, 'scope': scope, 'customer': cu})
    for d in docs:
        if d.error:
            continue
        text, _ = store.read(d.path)
        _, n = rewrite_links(text, d.path, mapping.get(d.path, d.path), mapping)
        if n:
            p.link_fixes.append({'path': mapping.get(d.path, d.path), 'links': n})
    final = {mapping.get(x, x) for x in store.list_paths()}
    for cu in sorted(index.customers):
        path = f'{SC.CUSTOMERS_DIR}/{cu}/{W.CUSTOMER_DOC}'
        if path not in final and (index.sites_of(cu) or any(m['customer'] == cu for m in p.moves)):
            p.new_docs.append({'path': path, 'customer': cu})
    p.sheet = sheet_actions(tool, mapping, index)
    p.old_readmes = [x for x in store.list_paths() if x.endswith('/README.md') and SC.path_scope(x)[0] == 'other']
    return p


# ---------------- 실행 ----------------
def execute(p, store, tool, api=None, sid=None, accounts=None, who='migrate', today='2026-12-20'):
    """계획대로 쓴다(멱등 — 이미 된 것은 건너뜀). 돌려주는 값: 한 일 줄 목록."""
    done = []
    if api is not None and sid is not None:
        done += [f'시트 형식: {x}' for x in setup_mod.migrate(api, sid, accounts or {}) or []]
    index = SC.SheetIndex.from_tool(tool)
    mapping = {m['from']: m['to'] for m in p.moves}
    scope_of = {m['from']: (m['scope'], m['customer']) for m in p.moves}
    scope_of.update({m['path']: (m['scope'], m['customer']) for m in p.meta_only})
    for path in list(store.list_paths()):
        if SC.is_generated(path) or path.endswith('README.md'):
            continue
        text, rev = store.read(path)
        new_path = mapping.get(path, path)
        new_text, n = rewrite_links(text, path, new_path, mapping)
        if path in scope_of:
            meta, body = FM.parse(new_text)
            new_text = FM.dump(_meta_update(meta, *scope_of[path]), body)
        if new_text != text:
            rev = store.write(path, new_text, rev, who, '고객사 전용 / 일반 나누기 — 앞머리 · 링크')
            done.append(f'고침: {path}' + (f' (링크 {n}곳)' if n else ''))
        if new_path != path:
            store.move(path, new_path, rev, who, '고객사 전용 / 일반 나누기')
            done.append(f'옮김: {path} → {new_path}')
    site_paths = {}
    for d in W.load_docs(store):
        if d.meta.get('type') == 'site':
            for s in d.meta.get('sites') or []:
                site_paths.setdefault(s, d.path)
    prods = {}
    for d in W.load_docs(store):                  # 고객 개요의 products 는 그 고객 문서들의 앞머리에서(색인의 제품 · 판별과 같은 이름)
        kind, cu = SC.doc_scope(d.path, d.meta)
        if kind == 'customer':
            prods.setdefault(cu, set()).update(str(x) for x in d.meta.get('products') or [])
    for nd in p.new_docs:
        if store.exists(nd['path']):
            continue
        cu = nd['customer']
        store.write(nd['path'], customer_doc(cu, index.sites_of(cu), site_paths, prods.get(cu, set()) - {''}, today), None, who,
                    '고객 개요 만들기')
        done.append(f'만듦: {nd["path"]}')
    for made in W.init_folders(store):
        done.append(f'만듦: {made}')
    for a in p.sheet:
        if a['op'] == 'add':
            if a['tab'] == '설치이력' and _has_history(tool, a['values']):
                continue
            if a['tab'] == '고객상세' and a['values']['고객ID'] in {str(r.get('고객ID', '')).strip() for _, r in _rows(tool, '고객상세')}:
                continue
            res = tool.add(a['tab'], dict(a['values']))
            done.append(f'시트 {a["tab"]} 더함: {res.get("id") or a["values"].get("고객ID")} — {a["why"]}')
        else:
            tool.update(a['tab'], a['row'], a['values'])
            done.append(f'시트 {a["tab"]} {a["row"]}행 고침 — {a["why"]}')
    done += _folder_settings(store, tool, index)
    changed = IDX.rebuild(store, who, customers=sorted(index.customers))
    done += [f'색인 · 지도: {c}' for c in changed]
    return done


def _has_history(tool, v):
    for _, r in _rows(tool, '설치이력'):
        if all(str(r.get(k, '')).strip() == str(v.get(k, '')).strip() for k in ('사이트ID', '제품', '판', '적용일')):
            return True
    return False


def _folder_settings(store, tool, index):
    """드라이브 위키면 설정 탭에 「위키 폴더 general/」 · 「위키 폴더 customers/CU-…/」 = 폴더 ID 를 적는다(대시보드가 고객사 폴더를 따로 걷는 데 씀)."""
    if not hasattr(store, 'folder_ids'):
        return []
    ids = store.folder_ids()
    want = {}
    if SC.GENERAL_DIR in ids:
        want[SETTING_FOLDER + SC.GENERAL_DIR + '/'] = ids[SC.GENERAL_DIR]
    for k, v in ids.items():
        parts = k.split('/')
        if len(parts) == 2 and parts[0] == SC.CUSTOMERS_DIR and SC.is_customer_id(parts[1]):
            want[SETTING_FOLDER + k + '/'] = v
    have = {str(r.get('항목', '')).strip(): (i, str(r.get('값', '')).strip()) for i, r in _rows(tool, '설정')}
    out = []
    for k, v in sorted(want.items()):
        if k not in have:
            tool.add('설정', {'항목': k, '값': v})
            out.append(f'설정: {k}')
        elif have[k][1] != v:
            tool.update('설정', have[k][0], {'값': v})
            out.append(f'설정 고침: {k}')
    return out


def report(p):
    """계획을 사람이 읽는 줄로."""
    out = [f'시트 형식: {x}' for x in p.sheet_format]
    out += [f'[옮김] {m["from"]} → {m["to"]}' for m in p.moves]
    out += [f'[앞머리] {m["path"]}: scope={m["scope"]}' + (f' customer={m["customer"]}' if m['customer'] else '') for m in p.meta_only]
    out += [f'[링크] {x["path"]}: {x["links"]}곳' for x in p.link_fixes]
    out += [f'[새 문서] {x["path"]}' for x in p.new_docs]
    out += [f'[시트] {a["tab"]} ' + ('더함' if a['op'] == 'add' else f'{a["row"]}행 고침') + f' — {a["why"]}' for a in p.sheet]
    out += [f'[사람이 정할 것] {x["path"]}: {x["why"]}' for x in p.unresolved]
    out += [f'[그대로 둠] 옛 폴더 안내 {x}(지우지 않음)' for x in p.old_readmes]
    out.append('할 일 없음(이미 새 꼴)' if p.empty() else
               f'합계: 옮김 {len(p.moves)} · 앞머리 {len(p.meta_only)} · 링크 고침 {len(p.link_fixes)}문서 · 새 문서 {len(p.new_docs)} · '
               f'시트 {len(p.sheet)} · 사람이 정할 것 {len(p.unresolved)}')
    return out
