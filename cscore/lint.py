"""위키 점검 — 읽기만 한다. 앞머리 칸 · 값 · ID 중복 · 끊긴 링크 · 고아 · stale · 사이트 · 시트 ID · 비밀 값(모델 판단 주입).

비밀 값(비밀번호 · 접속 키 · 연락처 · 내부 주소)인지는 뜻 판단이라 코드 규칙으로 정하지 않는다. `secret_judge(글) → [이유…]`
를 주입하면(모델) 그 판단을 보고에 싣고, 주입하지 않으면 건너뛰었다고 보고에 적는다.
"""
from __future__ import annotations

from datetime import date, datetime

from . import links as L
from . import schema as S
from . import scope as SC
from . import wiki as W
from .store import INBOX


def _item(level, kind, path, why):
    return {'level': level, 'kind': kind, 'path': path, 'why': why}


def _age_days(updated, today):
    try:
        return (today - datetime.strptime(str(updated)[:10], '%Y-%m-%d').date()).days
    except ValueError:
        return None


def collect_links(doc):
    """문서가 건 링크: [(대상 경로 | None, 원래 글, 종류 'body'|'related', 관계)]. 외부 · 앵커만인 것은 뺀다."""
    out = []
    for lk in L.extract_links(doc.body):
        if lk.image:
            continue
        p = L.resolve(doc.path, lk.target)
        if p is not None or (lk.target and not L.is_external(lk.target) and not lk.target.startswith('#')):
            out.append((p, lk.target, 'body', ''))
    for to, rel in doc.related():
        out.append((L.resolve(doc.path, to), to, 'related', rel))
    return out


def _scope_items(d, items, index):
    """범위 점검(board/cs-customer-wiki-model) — 경로와 앞머리가 같은 범위를 말하는지, 사이트 · 본문 ID 가 그 고객 것인지."""
    sc, cu = d.meta.get('scope'), str(d.meta.get('customer', '') or '')
    if sc and sc not in W.SCOPES:
        items.append(_item('error', 'scope', d.path, f'scope 「{sc}」 은 {W.SCOPES} 중 하나여야 해요'))
    if sc == 'customer' and not SC.is_customer_id(cu):
        items.append(_item('error', 'scope', d.path, 'scope: customer 이면 customer: CU-nnnn 이 있어야 해요'))
    if sc == 'general' and cu:
        items.append(_item('error', 'scope', d.path, 'scope: general 문서에는 customer 를 두지 않아요'))
    kind, dcu = SC.doc_scope(d.path, d.meta)
    if kind == 'unknown':
        pk, pc = SC.path_scope(d.path)
        where = {'general': 'general/ 폴더', 'customer': f'customers/{pc}/ 폴더', 'other': '옛 꼴 폴더(general/ · customers/ 밖)'}.get(pk, pk)
        items.append(_item('error', 'scope', d.path, f'범위를 정할 수 없어요 — {where}에 있는데 앞머리는 scope={sc or "(없음)"} customer={cu or "(없음)"} '
                                                    '(어느 질문의 근거로도 쓰이지 않아요 — 옮기거나 앞머리를 맞춰요)'))
        return kind, dcu
    if not W.in_place(d.path, d.meta):
        want = W.expected_dir(d.meta)
        items.append(_item('warn', 'type-folder', d.path, f'type {d.meta.get("type")} 문서는 {want or "(이 범위에 둘 수 없는 종류)"} 에 두어요'
                                                         + (f'({W.CUSTOMER_DOC})' if d.meta.get('type') == 'customer' else '')))
    sites = d.meta.get('sites', []) or []
    if kind == 'general' and sites:
        items.append(_item('warn', 'scope-site', d.path, f'일반 문서에 사이트 {sites} 가 걸려 있어요 — 그 사이트에만 맞는 글이면 고객사 폴더로 옮겨요'))
    if kind == 'customer' and index is not None:
        for s in sites:
            c = index.site_customer.get(s)
            if c is not None and c != dcu:
                items.append(_item('error', 'scope-site', d.path, f'사이트 {s} 는 {c or "(고객 없음)"} 의 사이트인데 {dcu} 폴더 문서에 걸려 있어요'))
    if index is not None:
        for i in L.find_ids(d.body):
            c = index.customer_of(i)
            if c and (kind == 'general' or c != dcu):
                items.append(_item('error' if kind == 'customer' else 'warn', 'scope-id', d.path,
                                   f'본문의 {i} 는 고객 {c} 의 것이에요 — ' + ('다른 고객사 문서에 쓰지 않아요' if kind == 'customer'
                                                                       else '일반 문서에는 고객 · 사이트 ID 를 쓰지 않아요')))
    return kind, dcu


def lint(store, known_sites=None, known_sheet_ids=None, secret_judge=None, today=None, stale_days=180, sheet_index=None):
    """보고: {'ok', 'errors', 'warnings', 'skipped'} — 항목은 {'level','kind','path','why'}.
    sheet_index(scope.SheetIndex)를 주면 사이트 · 본문 ID 가 문서의 고객 것인지도 본다."""
    today = today or date.today()
    docs = W.load_docs(store)
    items, skipped = [], []
    ids = {}
    for d in docs:
        if d.error:
            items.append(_item('error', 'frontmatter', d.path, d.error))
            continue
        for k in W.REQUIRED:
            v = d.meta.get(k)
            if k in W.LIST_FIELDS:
                if not isinstance(v, list):
                    items.append(_item('error', 'field-missing', d.path, f'앞머리 「{k}」 가 목록이 아니거나 없어요'))
            elif v in (None, ''):
                items.append(_item('error', 'field-missing', d.path, f'앞머리 「{k}」 가 비었거나 없어요'))
        t, st, src = d.meta.get('type'), d.meta.get('status'), d.meta.get('source')
        if t and t not in W.TYPES:
            items.append(_item('error', 'enum', d.path, f'type 「{t}」 은 {W.TYPES} 중 하나여야 해요'))
        if st and st not in W.STATUSES:
            items.append(_item('error', 'enum', d.path, f'status 「{st}」 은 {W.STATUSES} 중 하나여야 해요'))
        if src and src not in W.SOURCES:
            items.append(_item('error', 'enum', d.path, f'source 「{src}」 은 {W.SOURCES} 중 하나여야 해요'))
        if src == 'github' and not d.meta.get('source_url'):
            items.append(_item('error', 'field-missing', d.path, 'source: github 이면 source_url 이 있어야 해요(복사하지 않고 링크만)'))
        kind, dcu = _scope_items(d, items, sheet_index)
        for r in d.meta.get('related', []) or []:
            if not isinstance(r, dict) or not r.get('to') or r.get('rel') not in W.RELS:
                items.append(_item('error', 'relation', d.path, f'related 항목은 {{to, rel(∈{W.RELS})}} 꼴이어야 해요: {r}'))
        if d.id:
            if d.id in ids:
                items.append(_item('error', 'duplicate-id', d.path, f'id 「{d.id}」 가 {ids[d.id]} 와 겹쳐요'))
            else:
                ids[d.id] = d.path
        for s in d.meta.get('sites', []) or []:
            p = S.parse_id(s)
            if not p or p[0] != 'ST':
                items.append(_item('error', 'site-id', d.path, f'sites 값 「{s}」 은 ST-nnnn 꼴이어야 해요'))
            elif known_sites is not None and s not in known_sites:
                items.append(_item('warn', 'site-id', d.path, f'사이트 {s} 가 시트 「사이트」 탭에 없어요'))
        if known_sheet_ids is not None:
            for i in L.find_ids(d.body, ('SP', 'CZ', 'IN', 'CU')):
                if i not in known_sheet_ids:
                    items.append(_item('warn', 'sheet-id', d.path, f'본문의 {i} 가 시트에 없어요'))
        age = _age_days(d.meta.get('updated'), today)
        if st == 'stale' or (age is not None and age > stale_days):
            items.append(_item('warn', 'stale', d.path, 'status 가 stale 이에요' if st == 'stale' else f'갱신한 지 {age}일이 지났어요'))
        for p, raw, lkind, rel in collect_links(d):
            if p is None or not store.exists(p):
                items.append(_item('error', 'broken-link', d.path, f'끊긴 링크({lkind}): {raw}'))
            elif p.split('/')[0] == INBOX:
                items.append(_item('warn', 'inbox-link', d.path, f'확정 전 초안으로 링크: {raw}'))
            else:
                tk, tc = SC.path_scope(p)
                if tk == 'customer' and (kind == 'general' or (kind == 'customer' and tc != dcu)):
                    items.append(_item('error', 'scope-link', d.path, f'{"일반" if kind == "general" else dcu} 문서가 고객사 {tc} 전용 문서로 링크해요: {raw} '
                                                                    '— 경로 · 제목이 다른 사람에게 보여요'))
        if secret_judge is None:
            if 'secret-judge' not in skipped:
                skipped.append('secret-judge')
        else:
            for why in secret_judge(d.body) or []:
                items.append(_item('error', 'secret', d.path, f'비밀 값 의심(모델 판단): {why}'))
    # 고아: 색인(루트 index.md · customers/<CU>/index.md)의 링크에 없는 문서
    indexed = set()
    for page in [p for p in store.list_paths() if SC.is_generated(p) and p.endswith('index.md')]:
        idx_text, _ = store.read(page)
        for lk in L.extract_links(idx_text):
            p = L.resolve(page, lk.target)
            if p:
                indexed.add(p)
    for d in docs:
        if not d.error and d.path not in indexed:
            items.append(_item('warn', 'orphan', d.path, '색인(index.md · 고객사 index.md)에 없는 문서예요 — 색인을 다시 만들어요'))
    if not store.exists('index.md'):
        items.append(_item('error', 'index-missing', 'index.md', 'index.md 가 없어요'))
    if not store.exists('map.md'):
        items.append(_item('warn', 'map-missing', 'map.md', 'map.md 가 없어요'))
    errors = [i for i in items if i['level'] == 'error']
    return {'ok': not errors, 'errors': errors, 'warnings': [i for i in items if i['level'] == 'warn'], 'skipped': skipped}
