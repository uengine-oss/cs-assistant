"""위키 문서 규칙 — 앞머리 필드 · 종류 · 폴더 · 문서 읽어 오기.

꼴(board/cs-customer-wiki-model): 일반 `general/<종류 폴더>/…` · 고객사 전용 `customers/<CU>/…`(고객 개요 `customer.md` + 종류 폴더) ·
초안 `_inbox/` · 계산 결과 루트 `index.md` · `map.md` 와 `customers/<CU>/index.md` · `map.md`. 앞머리 `scope`(general | customer) ·
`customer`(scope customer 일 때 CU-) 가 경로와 같은 말을 해야 범위가 정해진다(cscore/scope.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import frontmatter as FM
from . import scope as SC
from .store import INBOX

TYPES = ['site', 'playbook', 'case', 'integration', 'release', 'index', 'customer', 'customization', 'tech-note']
SCOPES = ['general', 'customer']
STATUSES = ['draft', 'field-reported', 'verified', 'stale']
SOURCES = ['drive', 'github', 'sheet']
RELS = ['upgrade-of', 'affects', 'see-also', 'caused-by', 'site-of']
REQUIRED = ['id', 'type', 'title', 'summary', 'scope', 'sites', 'products', 'versions', 'related', 'source', 'status', 'updated']
LIST_FIELDS = ['sites', 'products', 'versions', 'related']
TYPE_FOLDER = {'site': 'sites', 'playbook': 'playbooks', 'case': 'cases', 'integration': 'integrations', 'release': 'releases',
               'customization': 'customizations', 'tech-note': 'tech'}
GENERAL_TYPES = ('playbook', 'release', 'integration')        # 누구에게나 맞는 것: 판 올리기 절차 · 판별 주의 · 공통 해결법 · 표준 연동
CUSTOMER_TYPES = ('customer', 'site', 'case', 'integration', 'customization', 'tech-note', 'playbook')   # 그 고객 · 사이트에만 맞는 것
CUSTOMER_DOC = 'customer.md'
FOLDERS = [SC.GENERAL_DIR, SC.CUSTOMERS_DIR, INBOX]
TYPE_LABEL = {'site': '사이트', 'playbook': '절차 · 기법(playbook)', 'case': '사례', 'integration': '연동', 'release': '릴리즈 주의',
              'customer': '고객 개요', 'customization': '커스터마이징', 'tech-note': '기술 기록'}
GENERATED = ('index.md', 'map.md')          # 루트 계산 결과(고객사 색인 · 지도는 scope.is_generated 가 함께 가린다)


def expected_dir(meta):
    """앞머리(scope · customer · type)가 말하는 폴더 — 'general/playbooks/' · 'customers/CU-0001/sites/' · 고객 개요는 'customers/CU-0001/'.
    맞는 폴더가 없으면(일반에 사이트 문서 등) None."""
    meta = meta or {}
    t = meta.get('type')
    kind, cu = SC.meta_scope(meta)
    if kind == 'general' and t in GENERAL_TYPES:
        return f'{SC.GENERAL_DIR}/{TYPE_FOLDER[t]}/'
    if kind == 'customer' and t in CUSTOMER_TYPES:
        return f'{SC.CUSTOMERS_DIR}/{cu}/' if t == 'customer' else f'{SC.CUSTOMERS_DIR}/{cu}/{TYPE_FOLDER[t]}/'
    return None


def in_place(path, meta):
    """경로가 앞머리가 말하는 폴더에 있나(고객 개요는 `customers/<CU>/customer.md` 하나)."""
    d = expected_dir(meta)
    if d is None:
        return False
    if (meta or {}).get('type') == 'customer':
        return path == d + CUSTOMER_DOC
    return path.startswith(d) and '/' not in path[len(d):]


@dataclass
class Doc:
    path: str
    meta: dict = field(default_factory=dict)
    body: str = ''
    rev: str = ''
    error: str = ''

    @property
    def id(self):
        return self.meta.get('id', '')

    @property
    def title(self):
        return self.meta.get('title') or self.path

    def related(self):
        """[(대상 경로(상대), 관계 종류)] — 앞머리 related 항목 중 꼴이 맞는 것."""
        out = []
        for r in self.meta.get('related', []) or []:
            if isinstance(r, dict) and r.get('to'):
                out.append((r['to'], r.get('rel', '')))
        return out


def load_doc(store, path):
    text, rev = store.read(path)
    d = Doc(path=path, rev=rev)
    try:
        meta, body = FM.parse(text)
    except FM.FrontmatterError as e:
        d.error, d.body = f'앞머리를 읽을 수 없어요: {e}', text
        return d
    if meta is None:
        d.error, d.body = '앞머리가 없어요', text
        return d
    d.meta, d.body = meta, body
    return d


def load_docs(store, include_inbox=False, include_generated=False):
    """위키 폴더의 문서들. 색인 · 지도(루트 · 고객사) · `_inbox/` 는 기본으로 뺀다(색인 · 지도 · 고아 점검에서 초안 제외)."""
    docs = []
    for p in store.list_paths():
        if SC.is_generated(p) and not include_generated:
            continue
        if p.rsplit('/', 1)[-1] == 'README.md':      # 폴더 안내
            continue
        if p.split('/')[0] == INBOX and not include_inbox:
            continue
        docs.append(load_doc(store, p))
    return docs


def init_folders(store, clock=None):
    """처음 만들 때: 폴더 꼴(빈 폴더는 .md 가 있어야 남으므로 폴더 안내 문서) — 이미 있으면 건드리지 않는다. 돌려주는 값: 만든 경로."""
    made = []
    for folder in FOLDERS:
        keep = f'{folder}/README.md'
        if not store.exists(keep):
            meta = {'id': f'readme-{folder.strip("_")}', 'type': 'index', 'title': f'{folder} 폴더 안내',
                    'summary': GUIDE[folder], 'scope': 'general', 'sites': [], 'products': [], 'versions': [], 'related': [],
                    'source': 'drive', 'status': 'verified', 'updated': '2026-12-20'}
            store.write(keep, FM.dump(meta, f'\n{GUIDE[folder]}\n'), None, 'init', '폴더 만들기')
            made.append(keep)
    return made


GUIDE = {
    SC.GENERAL_DIR: '일반 위키 — 누구에게나 맞는 지식(판 올리기 절차 `playbooks/` · 판별 주의 `releases/` · 표준 연동 `integrations/`). '
                    '앞머리 `scope: general`, 사이트 · 고객 이름을 쓰지 않는다. 모든 질문의 근거가 된다.',
    SC.CUSTOMERS_DIR: '고객사 전용 위키 — 고객 하나에 폴더 하나(`customers/CU-nnnn/`): 고객 개요 `customer.md` · `sites/ST-nnnn.md` · `cases/` · '
                      '`customizations/` · `integrations/` · `tech/`(기술 기록) · `playbooks/`(그 고객만의 절차). 앞머리 `scope: customer` · '
                      '`customer: CU-nnnn`. 그 고객 질문에만 근거가 되고, 폴더는 CS 와 그 고객 담당 영업만 본다.',
    INBOX: '검토 전 초안 — 원격이 새 파일만 덧붙인다. 색인 · 지도에 넣지 않는다. 확정은 CS 담당이 이 맥에서(어느 범위 · 폴더로 올릴지 함께 정함).',
}
