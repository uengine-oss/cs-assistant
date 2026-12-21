"""도메인 폴더 배치(design 8-1a, D15) — 회사 공유 드라이브의 `공장/` · `영업/` · `CS/` 와 폴더별 공유 목록.

계획(plan) → 적용(apply, 승인 뒤) → 점검(check, 읽기만). 계정은 그룹 이름(factory · sales · cs · po)으로 받고
메일은 설정 파일(cs-agent.json 의 groups)에만 둔다(git 에 쓰지 않음). 구글 호출은 주입하는 drive 객체로 한다.

폴더 권한:  공장 = 공장 역할(factory · po) 편집 · 영업 = sales + po + 영업 비서 편집 ·
  CS = CS 오케스트레이터 계정(cs_agent)만 편집, cs · po 는 보기(사람은 원천을 쓰지 않는다).
고객사 전용 / 일반(board/cs-customer-wiki-model): 드라이브는 폴더 공유가 아래로 물려 내려가고 아래에서 끊을 수 없으므로 영업(sales)은
  CS 폴더 전체를 보지 않는다. 대신 「CS 관리」 시트 파일(보기 — D14) · 위키 `general/` 폴더 · 루트 `index.md` · `map.md`(일반 문서와 고객 ID 만 실림)를
  보기로 받고, 고객사 폴더 `customers/<CU>/` 는 **그 고객의 담당 영업만** 보기로 받는다(groups 의 customer_owners: {CU: [메일]}).
예외 편집(Q-1220-03 · A-1220-31): `CS 위키/_inbox/` 폴더는 현장(field), 「CS 관리」 시트 파일은 영업 비서 · 현장 —
접수함 · 질문 요청 칸만 열리고 원천 탭은 시트 보호로 막는다(보호 범위 편집자는 파일 편집 권한이 있어야 하므로).
"""
from __future__ import annotations

from . import scope as SC

WIKI_NAME = 'CS 위키'
SHEET_NAME = 'CS 관리'
EDIT, VIEW = '편집', '보기'

# (폴더, [(그룹, 권한)])
FOLDER_RULES = [
    ('공장', [('factory', EDIT), ('po', EDIT)]),
    ('영업', [('sales', EDIT), ('po', EDIT), ('sales_assistant', EDIT)]),
    ('CS', [('cs_agent', EDIT), ('cs', VIEW), ('po', VIEW)]),        # 영업은 폴더 전체가 아니라 아래 파일 · 일반 폴더 · 자기 고객 폴더만
]
# 파일 단위 공유(폴더 권한 말고)
FILE_RULES = [('CS', SHEET_NAME, [('sales_assistant', EDIT), ('field', EDIT), ('sales', VIEW)])]
INBOX_NAME = '_inbox'
# 위키 안(board/cs-customer-wiki-model): 일반 폴더 · 루트 색인 · 지도는 영업 모두가 보기, 고객사 폴더는 그 고객 담당만
WIKI_DIR_RULES = [(SC.GENERAL_DIR, [('sales', VIEW)])]
WIKI_FILE_RULES = [(name, [('sales', VIEW)]) for name in SC.ROOT_PAGES]
CUSTOMER_OWNERS = 'customer_owners'


def _members(groups, g):
    v = groups.get(g, [])
    return [v] if isinstance(v, str) else list(v)


def _owners(groups):
    v = groups.get(CUSTOMER_OWNERS) or {}
    return {cu: ([m] if isinstance(m, str) else list(m)) for cu, m in v.items() if SC.is_customer_id(cu)}


def plan(groups, suffix='', customers=None):
    """{'folders': [이름…], 'subfolders': {부모: [이름]}, 'shares': [{target, group, email, role}]}. 구글에는 아무것도 쓰지 않는다.
    customers: 고객사 폴더를 둘 고객 ID 들(시트 「고객거울」) — groups 의 customer_owners 에 있는 고객도 더한다."""
    names = {f: f + suffix for f, _ in FOLDER_RULES}
    shares = []
    for folder, rules in FOLDER_RULES:
        for g, role in rules:
            for email in _members(groups, g):
                shares.append({'target': names[folder], 'group': g, 'email': email, 'role': role})
    for folder, fname, rules in FILE_RULES:
        for g, role in rules:
            for email in _members(groups, g):
                shares.append({'target': f'{names[folder]}/{fname}{suffix}', 'group': g, 'email': email, 'role': role})
    wiki = f'{names["CS"]}/{WIKI_NAME}{suffix}'
    for email in _members(groups, 'field'):
        shares.append({'target': f'{wiki}/{INBOX_NAME}', 'group': 'field', 'email': email, 'role': EDIT})
    for d, rules in WIKI_DIR_RULES:
        for g, role in rules:
            for email in _members(groups, g):
                shares.append({'target': f'{wiki}/{d}', 'group': g, 'email': email, 'role': role})
    for f, rules in WIKI_FILE_RULES:
        for g, role in rules:
            for email in _members(groups, g):
                shares.append({'target': f'{wiki}/{f}', 'group': g, 'email': email, 'role': role})
    owners = _owners(groups)
    cus = sorted(set(c for c in (customers or []) if SC.is_customer_id(c)) | set(owners))
    for cu in cus:
        for email in owners.get(cu, []):
            shares.append({'target': f'{wiki}/{SC.CUSTOMERS_DIR}/{cu}', 'group': f'{CUSTOMER_OWNERS}:{cu}', 'email': email, 'role': VIEW})
    shares = _merge_roles(shares)
    sub = {names['CS']: [WIKI_NAME + suffix], wiki: [INBOX_NAME, SC.GENERAL_DIR, SC.CUSTOMERS_DIR]}
    if cus:
        sub[f'{wiki}/{SC.CUSTOMERS_DIR}'] = cus
    return {'folders': list(names.values()), 'subfolders': sub, 'shares': shares}


OWNER = '소유'


def _merge_roles(shares):
    """같은 대상 · 같은 메일이 여러 그룹에 있으면 더 센 역할(편집) 하나로 합친다."""
    out = {}
    for s in shares:
        k = (s['target'], s['email'])
        if k not in out or (s['role'] == EDIT and out[k]['role'] != EDIT):
            out[k] = dict(s)
    return list(out.values())


def apply(drive, p, parent):
    """폴더를 만들고(있으면 재사용) 폴더 공유를 건다. 돌려주는 값: {이름: 폴더 ID}. 시트 파일 공유는 시트가 만들어진 뒤 share_file 로."""
    ids = {}
    for name in p['folders']:
        ids[name] = _ensure(drive, name, parent)
    for parent_key, subs in p['subfolders'].items():          # 위에서 아래로(부모가 먼저)
        for sub in subs:
            ids[f'{parent_key}/{sub}'] = _ensure(drive, sub, ids[parent_key])
    for s in p['shares']:
        if s['target'] in ids and not _is_owner(drive, ids[s['target']], s['email']):
            drive.share(ids[s['target']], s['email'], s['role'])
    return ids


def share_file(drive, p, target, file_id):
    """시트 같은 파일 하나에 거는 공유(계획의 `폴더/파일` 대상)."""
    for s in p['shares']:
        if s['target'] == target and not _is_owner(drive, file_id, s['email']):
            drive.share(file_id, s['email'], s['role'])


def _is_owner(drive, file_id, email):
    """소유자 본인은 공유하지 않는다(이미 모든 권한)."""
    return any(x['email'] == email and x['role'] == OWNER for x in drive.permissions(file_id))


def ensure_folder(drive, name, parent):
    """이름이 같은 하위 폴더가 있으면 그 ID, 없으면 만든다(멱등)."""
    return _ensure(drive, name, parent)


def _ensure(drive, name, parent):
    for c in drive.list_children(parent):
        if c['name'] == name:
            return c['id']
    return drive.mkdir(name, parent)


def check(drive, ids, p, company_domain=''):
    """읽기만. 폴더 공유가 표와 어긋나면 보고: 빠진 사람 · 보기여야 하는데 편집 · 회사 밖 계정 · 표에 없는 계정."""
    errors = []
    for name in [n for n in ids]:
        want = {s['email']: s['role'] for s in p['shares'] if s['target'] == name}
        perms = drive.permissions(ids[name])
        owners = {x['email'] for x in perms if x['role'] == OWNER}                       # 소유자는 표 밖(본인)
        have = {x['email']: x['role'] for x in perms if x['role'] != OWNER}
        direct = {x['email'] for x in perms if x['role'] != OWNER and not x.get('inherited')}     # 물려받은 공유는 이 폴더의 표 밖 항목으로 세지 않는다
        for email, role in want.items():
            if email in owners:
                continue
            if email not in have:
                errors.append(f'{name}: {email} 에게 {role} 공유가 없어요')
            elif have[email] != role:
                errors.append(f'{name}: {email} 는 {role} 여야 하는데 {have[email]} 로 공유되어 있어요' + (' — 영업은 보기만' if role == VIEW else ''))
        for email in have:
            if email not in want and email in direct:
                errors.append(f'{name}: 표에 없는 공유 {email}')
            if company_domain and not email.endswith('@' + company_domain):
                errors.append(f'{name}: 회사 밖 계정 {email}')
    return errors


# ---- 이미 있는 예제에 계정 · 그룹 다시 적용(멱등) ----
def discover(drive, p, wiki_folder_id):
    """위키 폴더에서 부모를 따라가 폴더 ID 들을 찾는다: 위키 → CS 폴더 → 최상위 → 공장 · 영업 폴더, 위키 아래 _inbox. 없으면 그 폴더는 빠진다."""
    cs_name = next(n for n in p['folders'] if n.startswith('CS'))
    wiki_key = next(parent + '/' + sub for parent, subs in p['subfolders'].items() if parent == cs_name for sub in subs)
    ids = {wiki_key: wiki_folder_id}
    cs_id = drive.parent_of(wiki_folder_id)
    ids[cs_name] = cs_id
    top = drive.parent_of(cs_id)
    for n in p['folders']:
        if n == cs_name:
            continue
        hit = next((c['id'] for c in drive.list_children(top) if c['name'] == n), None)
        if hit:
            ids[n] = hit
    for c in drive.list_children(wiki_folder_id):
        if c['name'] in (INBOX_NAME, SC.GENERAL_DIR, SC.CUSTOMERS_DIR) or c['name'] in SC.ROOT_PAGES:
            ids[f'{wiki_key}/{c["name"]}'] = c['id']
    if f'{wiki_key}/{SC.CUSTOMERS_DIR}' in ids:
        for c in drive.list_children(ids[f'{wiki_key}/{SC.CUSTOMERS_DIR}']):
            if SC.is_customer_id(c['name']):
                ids[f'{wiki_key}/{SC.CUSTOMERS_DIR}/{c["name"]}'] = c['id']
    return ids


def diff_shares(drive, p, ids, sheet_id=None, sheet_target=None, prune=False):
    """계획의 공유와 지금 공유의 차이(읽기만): [{'op': 'new'|'role'|'remove', 'file', 'target', 'email', 'role', 'perm'}] 와 안내.
    표에 없는 직접 공유는 기본으로 알리기만 하고, prune=True 일 때만 지울 것(remove)으로 낸다(물려받은 공유는 그 폴더에서 지움)."""
    targets = dict(ids)
    if sheet_id and sheet_target:
        targets[sheet_target] = sheet_id
    acts, notes = [], []
    for target, fid in targets.items():
        perms = drive.permissions(fid)
        owners = {x['email'] for x in perms if x['role'] == OWNER}
        have = {x['email']: x for x in perms if x['role'] != OWNER and not x.get('inherited')}
        inh = {x['email']: x for x in perms if x['role'] != OWNER and x.get('inherited')}      # 폴더에서 물려받음
        want = {s['email']: s['role'] for s in p['shares'] if s['target'] == target}
        for email, role in want.items():
            if email in owners:
                continue
            cur = have.get(email)
            if cur is None and email in inh and (inh[email]['role'] == role or inh[email]['role'] == EDIT):
                continue                                  # 물려받은 권한이 이미 충분(편집은 보기를 포함)
            if cur is None:
                acts.append({'op': 'new', 'file': fid, 'target': target, 'email': email, 'role': role})
            elif cur['role'] != role:
                acts.append({'op': 'role', 'file': fid, 'target': target, 'email': email, 'role': role, 'perm': cur['id']})
        for email in have:
            if email not in want:
                if prune:
                    acts.append({'op': 'remove', 'file': fid, 'target': target, 'email': email, 'role': have[email]['role'], 'perm': have[email]['id']})
                else:
                    notes.append(f'{target}: 표에 없는 공유(지우지 않음 — 지우려면 --prune) {email}')
    return acts, notes


def apply_shares(drive, acts):
    for a in acts:
        if a['op'] == 'new':
            drive.share(a['file'], a['email'], a['role'])
        elif a['op'] == 'remove':
            drive.unshare(a['file'], a['perm'])
        else:
            drive.set_role(a['file'], a['perm'], a['role'])
