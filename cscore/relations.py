"""관계 종류 제안 · 확인 — 모델이 후보를 내고 사람이 되읽기에서 확인한 것만 앞머리 related 에 쓴다.

여기에는 뜻 판단이 없다. 모델(주입)이 `{to, rel, why}` 를 내면 꼴(대상 문서가 있는가 · rel 이 허용 목록인가 · 이미 있는가)만 확인한다.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import frontmatter as FM
from . import links as L
from . import scope as SC
from . import wiki as W


def in_reach(doc, other):
    """관계를 걸어도 되는 상대인가(board/cs-customer-wiki-model): 일반 문서는 일반끼리만, 고객사 문서는 같은 고객사 + 일반.
    일반 → 고객사 링크는 다른 고객 담당에게 경로 · 제목이 새므로 후보에서도 뺀다."""
    k, c = SC.doc_scope(doc.path, doc.meta)
    ok, oc = SC.doc_scope(other.path, other.meta)
    if ok == 'general':
        return k in ('general', 'customer')
    if ok == 'customer':
        return k == 'customer' and oc == c
    return False


@dataclass
class Proposal:
    to: str
    rel: str
    why: str = ''
    confirmed: bool = False


def build_prompt(doc, others):
    """모델에게 줄 자료(사전). 문서의 앞머리 요약과 본문 앞부분, 후보 문서들의 요약."""
    return {
        'task': '이 문서와 관계가 있는 다른 문서를 골라 관계 종류를 제안하세요. 확신이 없으면 비우세요.',
        'allowed_rels': W.RELS,
        'doc': {'path': doc.path, 'meta': doc.meta, 'body': doc.body[:4000]},
        'candidates': [{'path': o.path, 'id': o.id, 'type': o.meta.get('type'), 'title': o.title, 'summary': o.meta.get('summary', '')}
                       for o in others if o.path != doc.path and in_reach(doc, o)],
    }


def propose(doc, others, model):
    """돌려주는 값: (제안 목록, 버린 것의 이유 목록). 제안은 모두 confirmed=False."""
    paths = {o.path for o in others if o.path != doc.path and in_reach(doc, o)}
    have = {L.resolve(doc.path, to) for to, _ in doc.related()}
    props, dropped = [], []
    for c in model(build_prompt(doc, others)) or []:
        to, rel = (c or {}).get('to', ''), (c or {}).get('rel', '')
        if to not in paths:
            dropped.append(f'없는 문서: {to}')
        elif rel not in W.RELS:
            dropped.append(f'허용되지 않은 관계 종류: {rel}')
        elif to in have or any(p.to == to for p in props):
            dropped.append(f'이미 있는 관계: {to}')
        else:
            props.append(Proposal(to, rel, c.get('why', '')))
    return props, dropped


def rel_path(from_path, to_path):
    import posixpath
    return posixpath.relpath(to_path, posixpath.dirname(from_path) or '.')


def apply_confirmed(store, path, proposals, confirmed_by, today, who='orchestrator'):
    """사람이 확인한(confirmed=True) 것만 `related` 에 쓴다. 돌려주는 값: 쓴 Proposal 목록."""
    if not confirmed_by:
        raise ValueError('확인한 사람(confirmed_by)이 필요해요')
    ok = [p for p in proposals if p.confirmed]
    if not ok:
        return []
    text, rev = store.read(path)
    meta, body = FM.parse(text)
    rel = list(meta.get('related') or [])
    for p in ok:
        rel.append({'to': rel_path(path, p.to), 'rel': p.rel})
    meta['related'], meta['updated'] = rel, today
    store.write(path, FM.dump(meta, body), rev, who, f'관계 확인({confirmed_by}): ' + ', '.join(f'{p.rel}→{p.to}' for p in ok))
    return ok


class SecretFound(Exception):
    def __init__(self, reasons):
        super().__init__('; '.join(reasons))
        self.reasons = reasons


def guard_secrets(text, judge):
    """쓰기 전 비밀 값 판단(모델 주입). 의심되면 SecretFound — 쓰지 않고 이유를 되읽기에서 사람에게 알린다."""
    reasons = judge(text) or []
    if reasons:
        raise SecretFound(reasons)
