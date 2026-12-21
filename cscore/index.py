"""index.md · map.md 만들기 — 문서의 앞머리와 링크에서 계산한다(결정적: 같은 문서면 같은 글).

머리말(사람이 쓴 구간)은 다시 만들 때 보존한다. 자동 구간은 표지 줄 사이에만 쓴다.
범위(board/cs-customer-wiki-model): 루트 `index.md` · `map.md` 는 **일반 문서와 고객사 폴더 목록(ID 와 문서 수)만** 싣는다 — 영업 담당 모두가
보는 파일이라 다른 고객사 문서의 제목 · 요약이 새면 안 된다. 고객사 문서는 `customers/<CU>/index.md` · `map.md`(그 폴더 권한을 따름)에 싣는다.
"""
from __future__ import annotations

import posixpath

from . import frontmatter as FM
from . import links as L
from . import scope as SC
from . import wiki as W
from .lint import collect_links

AUTO_START = '<!-- cs-wiki:auto-start (아래는 자동으로 다시 만들어져요 — 손으로 고치지 마세요) -->'
AUTO_END = '<!-- cs-wiki:auto-end -->'
INDEX_HEADER = ('# CS 위키 색인\n\n모든 문서의 입구예요. 누구에게나 맞는 문서는 `general/`, 한 고객사에만 맞는 문서는 `customers/<고객ID>/` 에 둬요.\n'
                '이 머리말은 사람이 고쳐도 되고, 아래 자동 구간만 다시 만들어져요.\n')
MAP_HEADER = '# CS 위키 지도\n\n문서 사이의 링크와 앞머리 관계로 계산한 지도예요. 실선은 확인된 관계, 점선은 끊긴 링크예요.\n'
CUSTOMER_INDEX_HEADER = '# {cu} 고객사 위키\n\n이 고객사에만 맞는 문서의 입구예요. 일반 문서는 [CS 위키 색인](../../index.md) 에 있어요.\n'
CUSTOMER_MAP_HEADER = '# {cu} 고객사 위키 지도\n\n이 고객사 문서와 그 문서가 가리키는 일반 문서의 지도예요. 실선은 확인된 관계, 점선은 끊긴 링크예요.\n'


def _rel(from_path, to_path):
    return posixpath.relpath(to_path, posixpath.dirname(from_path) or '.')


def _line(d, from_path):
    status = d.meta.get('status', '')
    return f'- [{d.title}]({_rel(from_path, d.path)}) — {d.meta.get("summary", "")} · {status} · {d.meta.get("updated", "")}'


def _sorted(docs):
    return sorted(docs, key=lambda d: (str(d.meta.get('id', '')), d.path))


def _split_page(old_text):
    """(머리말, 꼬리말) — 기존 파일의 사람 구간. 표지가 없으면 본문 전체가 머리말."""
    if not old_text:
        return None, ''
    _, body = FM.split(old_text) if old_text.startswith('---') else (None, old_text)
    if AUTO_START in body and AUTO_END in body:
        head, rest = body.split(AUTO_START, 1)
        _, tail = rest.split(AUTO_END, 1)
        return head.lstrip('\n'), tail.lstrip('\n') if tail.strip() else ''
    return (body.strip('\n') + '\n') if body.strip() else None, ''


def _page(meta_id, title, summary, updated, header, auto, tail, customer=''):
    meta = {'id': meta_id, 'type': 'index', 'title': title, 'summary': summary}
    meta.update({'scope': 'customer', 'customer': customer} if customer else {'scope': 'general'})
    meta.update({'sites': [], 'products': [], 'versions': [], 'related': [], 'source': 'drive', 'status': 'verified', 'updated': updated})
    body = '\n' + header.rstrip('\n') + '\n\n' + AUTO_START + '\n' + auto.rstrip('\n') + '\n' + AUTO_END + '\n'
    if tail:
        body += '\n' + tail.rstrip('\n') + '\n'
    return FM.dump(meta, body)


def _latest(docs):
    return max([str(d.meta.get('updated', '')) for d in docs] or ['']) or '1970-01-01'


def _sections(docs, page, types):
    out = ['## 종류별']
    for t in types:
        mine = _sorted(d for d in docs if d.meta.get('type') == t)
        out += ['', f'### {W.TYPE_LABEL[t]} ({len(mine)})']
        out += [_line(d, page) for d in mine] or ['- (아직 없음)']
    sites = sorted({s for d in docs for s in d.meta.get('sites', []) or []})
    if sites:
        out += ['', '## 사이트별']
        for s in sites:
            out += ['', f'### {s}'] + [_line(d, page) for d in _sorted(d for d in docs if s in (d.meta.get('sites') or []))]
    prods = sorted({p for d in docs for p in d.meta.get('products', []) or []})
    out += ['', '## 제품 · 판별']
    for p in prods:
        out += ['', f'### {p}']
        vers = sorted({v for d in docs if p in (d.meta.get('products') or []) for v in d.meta.get('versions', []) or []}, key=_vkey)
        for v in vers:
            out += ['', f'#### 판 {v}']
            out += [_line(d, page) for d in _sorted(
                d for d in docs if p in (d.meta.get('products') or []) and v in (d.meta.get('versions') or []))]
        nov = _sorted(d for d in docs if p in (d.meta.get('products') or []) and not d.meta.get('versions'))
        if nov:
            out += ['', '#### 판 무관'] + [_line(d, page) for d in nov]
    return out


def split_by_scope(docs):
    """(일반 문서, {고객ID: [문서]}, 범위를 정하지 못한 문서) — 경로와 앞머리가 같은 말을 할 때만 범위가 정해진다."""
    general, by_cu, unknown = [], {}, []
    for d in docs:
        if d.error:
            unknown.append(d)
            continue
        kind, cu = SC.doc_scope(d.path, d.meta)
        if kind == 'general':
            general.append(d)
        elif kind == 'customer':
            by_cu.setdefault(cu, []).append(d)
        else:
            unknown.append(d)
    return general, by_cu, unknown


def build_index(docs, old_text=None, customers=None):
    """루트 색인: 일반 문서 + 고객사 폴더 목록(ID · 문서 수만 — 제목 · 요약은 싣지 않음) + 범위를 정하지 못한 문서 수."""
    general, by_cu, unknown = split_by_scope(docs)
    out = _sections(general, 'index.md', W.GENERAL_TYPES)
    cus = sorted(set(by_cu) | set(customers or []))
    out += ['', '## 고객사 위키', '', '고객사 전용 문서는 그 고객사 폴더에 있어요(그 폴더를 공유받은 사람만 열 수 있어요).']
    out += [f'- [{cu}]({SC.CUSTOMERS_DIR}/{cu}/index.md) — 문서 {len(by_cu.get(cu, []))}개' for cu in cus] or ['- (아직 없음)']
    if unknown:
        out += ['', f'## 범위를 정하지 못한 문서 ({len(unknown)})', '',
                '- 앞머리 `scope` · `customer` 와 폴더가 어긋나거나 옛 꼴이에요. `python3 tools/wiki.py lint` 로 경로를 보고 옮겨요(migrate).']
    header, tail = _split_page(old_text)
    return _page('index', 'CS 위키 색인', '모든 문서의 입구(일반 문서 · 고객사 폴더)', _latest(general),
                 header or INDEX_HEADER, '\n'.join(out), tail)


def build_customer_index(cu, docs, old_text=None):
    """고객사 색인 `customers/<CU>/index.md`: 그 고객 문서만."""
    page = f'{SC.CUSTOMERS_DIR}/{cu}/index.md'
    out = _sections(docs, page, W.CUSTOMER_TYPES)
    header, tail = _split_page(old_text)
    return _page(f'index-{cu.lower()}', f'{cu} 고객사 위키 색인', '이 고객사 전용 문서의 입구', _latest(docs),
                 header or CUSTOMER_INDEX_HEADER.format(cu=cu), '\n'.join(out), tail, customer=cu)


def _vkey(v):
    parts = []
    for x in str(v).split('.'):
        parts.append((0, int(x), '') if x.isdigit() else (1, 0, x))
    return parts


def _esc(s):
    return str(s).replace('"', "'").replace('<', '‹').replace('>', '›').replace('|', '¦')


def build_map(store, docs, old_text=None, sheet_rows=None, customer='', extra=None):
    """링크 지도. sheet_rows: {ID → 시트 행 dict} 를 주면 같은 ID 를 가진 사이트 · 사례를 시트 행과 한 점으로 보인다.
    customer 를 주면 고객사 지도(`customers/<CU>/map.md`) — docs 는 그 고객 문서, extra 는 그 문서들이 가리키는 일반 문서(점으로만)."""
    sheet_rows = sheet_rows or {}
    docs = [d for d in docs if not d.error] + [d for d in (extra or []) if not d.error]
    by_path = {d.path: d for d in docs}
    node = {d.path: f'n{i}' for i, d in enumerate(sorted(docs, key=lambda x: x.path))}
    edges, missing = {}, {}    # (a, b) → (관계, 확인 여부)
    for d in docs:
        for p, raw, kind, rel in collect_links(d):
            if p is None or not store.exists(p):
                key = raw
                missing.setdefault(key, f'm{len(missing)}')
                edges[(d.path, 'missing:' + key)] = ('끊김', False)
                continue
            if p not in by_path:        # index · map · _inbox 같은 비문서 대상은 지도에 그리지 않는다
                continue
            cur = edges.get((d.path, p))
            if kind == 'related' and rel:
                edges[(d.path, p)] = (rel, True)
            elif cur is None:
                edges[(d.path, p)] = ('링크', True)
    lines = ['```mermaid', 'flowchart LR']
    for d in sorted(docs, key=lambda x: x.path):
        label = [_esc(d.meta.get('id', d.path)), _esc(d.title)]
        site_ids = [s for s in d.meta.get('sites', []) or [] if d.meta.get('type') == 'site' and s in sheet_rows]
        for s in site_ids:                      # 같은 ID → 시트 행과 한 점
            r = sheet_rows[s]
            label.append(_esc(f'시트 {s}: {r.get("사이트명", "")} · 설치 판 {r.get("설치 판", "")}'))
        for i in L.find_ids(d.body, ('SP',)):
            if i in sheet_rows:
                label.append(_esc(f'시트 {i}'))
        lines.append(f'  {node[d.path]}["' + '<br/>'.join(label) + '"]')
    for key, nid in missing.items():
        lines.append(f'  {nid}["(없음) {_esc(key)}"]:::missing')
    for (a, b), (rel, ok) in sorted(edges.items()):
        if b.startswith('missing:'):
            lines.append(f'  {node[a]} -.->|끊김| {missing[b[8:]]}')
        else:
            lines.append(f'  {node[a]} -->|{_esc(rel)}| {node[b]}')
    lines += ['  classDef missing stroke-dasharray: 4 3,color:#b42318', '```', '']
    table = ['| 문서 | 관계 | 대상 | 상태 |', '|---|---|---|---|']
    for (a, b), (rel, ok) in sorted(edges.items()):
        tgt = b[8:] if b.startswith('missing:') else b
        table.append(f'| {_esc(a)} | {_esc(rel)} | {_esc(tgt)} | {"확인" if ok and rel != "링크" else ("링크" if ok else "끊김")} |')
    header, tail = _split_page(old_text)
    if customer:
        return _page(f'map-{customer.lower()}', f'{customer} 고객사 위키 지도', '이 고객사 문서의 링크 지도(계산 결과)', _latest(docs),
                     header or CUSTOMER_MAP_HEADER.format(cu=customer), '\n'.join(lines + table), tail, customer=customer)
    return _page('map', 'CS 위키 지도', '일반 문서의 링크 지도(계산 결과)', _latest(docs),
                 header or MAP_HEADER, '\n'.join(lines + table), tail)


def _linked_general(store, docs, general):
    """고객 문서들이 가리키는 일반 문서(고객사 지도에 점으로만)."""
    by_path = {d.path: d for d in general}
    out = {}
    for d in docs:
        for p, raw, kind, rel in collect_links(d):
            if p in by_path:
                out[p] = by_path[p]
    return list(out.values())


def _sheet_rows_for(sheet_rows, cu, index):
    """지도에 시트 행을 붙일 때도 범위를 지킨다 — 그 고객의 행만(일반 지도에는 없음)."""
    if not sheet_rows or index is None:
        return {}
    return {k: v for k, v in sheet_rows.items() if index.customer_of(k) == cu}


def rebuild(store, who='orchestrator', sheet_rows=None, customers=None, sheet_index=None):
    """index.md · map.md(루트)와 customers/<CU>/index.md · map.md 를 다시 만든다(바뀐 것만 쓴다). 돌려주는 값: 바뀐 경로 목록.
    sheet_rows 는 고객사 지도에만 그 고객 행으로 붙인다(sheet_index 가 있을 때 — 없으면 시트 행을 붙이지 않는다)."""
    docs = W.load_docs(store)
    general, by_cu, _ = split_by_scope(docs)
    cus = sorted(set(by_cu) | set(customers or []))
    pages = [('index.md', lambda old: build_index(docs, old, cus)),
             ('map.md', lambda old: build_map(store, general, old))]
    for cu in cus:
        mine = by_cu.get(cu, [])
        pages.append((f'{SC.CUSTOMERS_DIR}/{cu}/index.md', lambda old, cu=cu, mine=mine: build_customer_index(cu, mine, old)))
        pages.append((f'{SC.CUSTOMERS_DIR}/{cu}/map.md', lambda old, cu=cu, mine=mine: build_map(
            store, mine, old, _sheet_rows_for(sheet_rows, cu, sheet_index), customer=cu, extra=_linked_general(store, mine, general))))
    changed = []
    for path, builder in pages:
        old, rev = store.read(path) if store.exists(path) else (None, None)
        new = builder(old)
        if new != old:
            store.write(path, new, rev, who, '색인 · 지도 다시 만들기')
            changed.append(path)
    return changed
