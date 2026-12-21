#!/usr/bin/env python3
"""회사 작업 공간 만들기(빈 데이터) — change factory-sales-cs-live. 기본은 계획만 출력하고 구글에 아무것도 쓰지 않는다.

    python3 tools/create_workspace.py [--groups <그룹 파일>] [--top '업무 공간']       # 계획(쓰기 없음)
    python3 tools/create_workspace.py --execute [--groups <그룹 파일>] [--parent <앱이 만든 폴더 ID>]

만드는 것(design D15 의 도메인 폴더를 회사판으로 — 예제 create_example.py 와 같은 배치, 이름에 「(예제)」가 없음):

    업무 공간/
    ├─ 공장/   (공장 문서 자리 — 공장 change 보드 시트는 수집기 것을 그대로 둔다)
    ├─ 영업/   「영업 관리」 시트(설정, 고객, 변경기록)
    │          「영업 회의록」 · 「영업 음성」 · 「영업 문서」 폴더(영업 비서가 녹음 · 답 음성 · 제안서를 올리는 곳)
    └─ CS/     「CS 관리」 시트(탭 · 칸 · 드롭다운 · 보호만 — 씨앗 없음)
               「CS 위키」 폴더: index.md · general/(일반 위키) · customers/(고객사 전용 — customers/<고객ID>/) · _inbox/(현장 초안)

  공유: 그룹 파일(git 밖 · JSON {factory, sales, cs, cs_agent, po, sales_assistant, aicto, field: [메일…]})대로 폴더 · 시트 파일에 건다
        (cscore/layout.py 의 표). 그룹 파일이 없으면 소유자(토큰 계정)만 — 나중에 `python3 tools/sheet.py apply-accounts --groups <파일>`.
  설정: 끝에 cs-agent.json(workspace=company · 시트 · 폴더 ID · 계정 — .gitignore)을 쓴다. 이미 있던 cs-agent.json 이 예제 설정이면
        cs-agent.example.json 으로 옮겨 남긴다(시연 때 CS_AGENT_CONFIG=cs-agent.example.json).
  멱등: cs-agent.json 이 이미 회사 설정이면 그 ID 들을 다시 쓰고 빠진 폴더 · 시트 · 파일만 만든다(시트는 형식만 맞춤 — migrate).

구글 로그인은 공장 수집기와 같은 OAuth 클라이언트(~/.config/change-board/token.json — A-1220-30). 범위는 drive.file · spreadsheets 라
부모를 주지 않으면 앱이 내 드라이브 최상위에 「업무 공간」를 직접 만든다(그 아래는 모두 앱 소유라 범위가 충분하다).
계정 주소 · ID 는 이 파일 · git 에 없다.
"""
import argparse
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import config as CFG  # noqa: E402
from cscore import index as IDX  # noqa: E402
from cscore import layout, setup as setup_mod  # noqa: E402

TOP = '업무 공간'
SALES_SHEET = '영업 관리'
SALES_FOLDERS = {'회의록 폴더': '영업 회의록', '음성 폴더': '영업 음성', '문서 폴더': '영업 문서'}   # 영업 비서 「설정」 탭 항목 · 폴더 이름
WIKI_DIRS = ('general', 'customers')            # board/cs-customer-wiki-model — 일반 · 고객사 전용(customers/<고객ID>/)
INDEX_HEAD = ('# CS 위키 색인\n\n모든 문서의 입구예요. 누구에게나 맞는 문서는 `general/`, 한 고객사에만 맞는 문서는 `customers/<고객ID>/` 에 둬요.\n'
              '이 머리말은 사람이 고쳐도 되고, 아래 자동 구간만 다시 만들어져요.\n')


def load_groups(path, cfg):
    if path:
        return json.load(open(path, encoding='utf-8'))
    return cfg.get('groups', {}) if cfg.get('workspace') == 'company' else {}


def first(groups, g):
    v = groups.get(g, [])
    return v if isinstance(v, str) else (v[0] if v else '')


def index_text(today=None):
    import datetime
    return IDX.build_index([], old_text=INDEX_HEAD).replace('updated: 1970-01-01', f'updated: {today or datetime.date.today().isoformat()}', 1)


def plan(groups, top=TOP):
    p = layout.plan(groups, '')
    return {'top': top, 'folders': p['folders'], 'subfolders': p['subfolders'],
            'wiki': {'files': ['index.md'], 'dirs': list(WIKI_DIRS) + [layout.INBOX_NAME]},
            'sheets': {f'CS/{layout.SHEET_NAME}': '탭 · 칸 · 드롭다운 · 보호(씨앗 없음)',
                       f'영업/{SALES_SHEET}': '설정과 새 고객·변경기록 탭'},
            'sales_folders': [f'영업/{n}' for n in SALES_FOLDERS.values()],
            'shares': p['shares']}


def _print_plan(pl, cfg_path, cfg, move_to):
    print(f'계획: 「{pl["top"]}」 아래')
    for f in pl['folders']:
        print(f'  - {f}/')
    for k, subs in pl['subfolders'].items():
        for s in subs:
            print(f'  - {k}/{s}/')
    for d in pl['wiki']['dirs']:
        if d != layout.INBOX_NAME:
            print(f'  - CS/{layout.WIKI_NAME}/{d}/')
    print(f'  - CS/{layout.WIKI_NAME}/index.md (색인만 — 문서 0개)')
    for k, v in pl['sheets'].items():
        print(f'  - 시트 {k}: {v}')
    for f in pl['sales_folders']:
        print(f'  - {f}/')
    print(f'공유 {len(pl["shares"])}건' + ('' if pl['shares'] else ' — 그룹 파일 없음: 소유자만(나중에 sheet.py apply-accounts --groups <파일>)'))
    for s in pl['shares']:
        print(f'  - {s["target"]}: {s["group"]} {s["role"]}')
    if cfg.get('workspace') == 'company':
        print(f'설정: {cfg_path} 가 이미 회사 설정 — 있는 ID 를 다시 쓰고 빠진 것만 만든다')
    else:
        print(f'설정: {cfg_path} (workspace=company)' + (f' · 있던 예제 설정은 {move_to} 로 옮김' if move_to else ''))


def _move_target(cfg_path, cfg, root):
    """있던 cs-agent.json 이 예제 설정이면 옮길 곳(cs-agent.example.json). 회사 설정이거나 파일이 없으면 None."""
    if not os.path.exists(cfg_path) or cfg.get('workspace') == 'company':
        return None
    return os.path.join(root, CFG.EXAMPLE)


def company_domain(arg, groups):
    if arg:
        return arg
    mail = first(groups, 'cs') or first(groups, 'po') or first(groups, 'cs_agent')
    if '@' in mail:
        return mail.split('@')[-1]
    from cscore import google
    acc = google.token_account()
    return acc.split('@')[-1] if '@' in acc else ''


def _sales_sheet(api, folder_id, folder_ids, existing=None):
    """「영업 관리」 시트 — 비어 있는 첫 탭을 「설정」으로 바꾸고 폴더 ID와 새 고객 원장 머리글을 준비한다."""
    sid = existing or api.create_spreadsheet(SALES_SHEET, folder_id)
    meta = api.get_meta(sid)
    titles = [s['title'] for s in meta['sheets']]
    if '설정' not in titles:
        first_tab = meta['sheets'][0]
        if not any(any(str(c).strip() for c in r) for r in (api.values_get(sid, first_tab['title']) or [])):
            api.batch_update(sid, [{'updateSheetProperties': {'properties': {'sheetId': first_tab['sheetId'], 'title': '설정'}, 'fields': 'title'}}])
        else:
            api.batch_update(sid, [{'addSheet': {'properties': {'title': '설정'}}}])
    rows = api.values_get(sid, '설정') or []
    if not rows:
        api.values_set(sid, '설정', 1, ['항목', '값'])
        rows = [['항목', '값']]
    have = {str(r[0]).strip() for r in rows[1:] if r}
    add = [[k, folder_ids[k]] for k in SALES_FOLDERS if k in folder_ids and k not in have]
    if add:
        api.values_append(sid, '설정', add)
    # New workbooks need no external sales agent. Never migrate an existing ledger here.
    if not existing:
        from cscore.sales_customer import LEGACY, ID
        for title, head in [('고객', LEGACY + [ID]), ('변경기록', ['시각', '작업', '탭', '행', '내용'])]:
            api.batch_update(sid, [{'addSheet': {'properties': {'title': title}}}])
            api.values_set(sid, title, 1, head)
    return sid


def main(argv=None, api=None, drive=None, root=ROOT):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--groups', help='그룹 파일(git 밖 JSON) — 없으면 소유자만')
    ap.add_argument('--top', default=TOP)
    ap.add_argument('--parent', help='「업무 공간」를 둘 폴더(앱이 만든 폴더). 없으면 내 드라이브 최상위')
    ap.add_argument('--domain', help='회사 도메인(점검용) — 없으면 그룹의 cs · po 메일이나 토큰 계정에서')
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args(argv)
    cfg_path = os.path.join(root, CFG.DEFAULT)
    cfg = json.load(open(cfg_path, encoding='utf-8')) if os.path.exists(cfg_path) else {}
    groups = load_groups(a.groups, cfg)
    pl = plan(groups, a.top)
    move_to = _move_target(cfg_path, cfg, root)
    if not a.execute:
        _print_plan(pl, cfg_path, cfg, move_to)
        print('\n(계획만 — 구글에 쓰려면 --execute)')
        return 0
    if api is None:
        from cscore.google import GoogleSheets
        api = GoogleSheets()
    if drive is None:
        from cscore.drive import GoogleDrive
        drive = GoogleDrive()
    company = cfg if cfg.get('workspace') == 'company' else {}
    if move_to:
        if os.path.exists(move_to):
            print(f'멈춤: {cfg_path} 가 예제 설정인데 {move_to} 도 이미 있어요 — 무엇을 남길지 사람이 정한 뒤 다시', file=sys.stderr)
            return 2
        shutil.move(cfg_path, move_to)
        print(f'예제 설정을 옮김: {os.path.basename(cfg_path)} → {os.path.basename(move_to)}')

    top = company.get('top_folder_id') or drive.mkdir(a.top, a.parent)
    p = layout.plan(groups, '')
    ids = layout.apply(drive, p, top)                       # 공장 · 영업 · CS · CS/CS 위키 · CS 위키/_inbox (+ 폴더 공유)
    wiki_key = f'CS/{layout.WIKI_NAME}'
    for d in WIKI_DIRS:
        ids[f'{wiki_key}/{d}'] = layout.ensure_folder(drive, d, ids[wiki_key])
    sales_dirs = {k: layout.ensure_folder(drive, name, ids['영업']) for k, name in SALES_FOLDERS.items()}

    accounts = setup_mod.accounts_from_groups(groups)
    sid = company.get('sheet_id')
    if sid:
        print('\n'.join(setup_mod.migrate(api, sid, accounts)) or 'CS 관리: 이미 형식대로')
    else:
        sid = setup_mod.init(api, layout.SHEET_NAME, ids['CS'], accounts)       # 씨앗 없음
        print('CS 관리: 새 시트(빈 데이터)')
    layout.share_file(drive, p, f'CS/{layout.SHEET_NAME}', sid)

    from cscore.drive import DriveWikiStore
    store = DriveWikiStore(drive, ids[wiki_key])
    if store.exists('index.md'):
        print('CS 위키: index.md 있음 — 그대로')
    else:
        store.write('index.md', index_text(), who='create_workspace', why='회사 위키 처음 만들기')
        print('CS 위키: index.md 만듦(문서 0개) · general/ · customers/ · _inbox/')

    ssid = _sales_sheet(api, ids['영업'], sales_dirs, company.get('sales_sheet_id'))
    print('영업 관리: 설정 완료. 고객·변경기록 탭의 접근 권한을 확인하세요.')

    domain = company_domain(a.domain, groups)
    out = {**company, 'workspace': 'company', 'top_folder_id': top,
           'folder_ids': {k: ids[k] for k in ('공장', '영업', 'CS')},
           'sheet_id': sid, 'wiki_folder_id': ids[wiki_key], 'sales_sheet_id': ssid,
           'sales_folder_ids': sales_dirs, 'company_domain': domain, 'accounts': accounts, 'groups': groups}
    CFG.save(out, cfg_path)
    errs = layout.check(drive, {k: v for k, v in ids.items() if '/' not in k or k == wiki_key}, p, domain)
    print('폴더 점검:', '이상 없음' if not errs else errs)
    print('설정:', cfg_path, '(시트 · 폴더 ID 는 이 파일에 — 화면에 찍지 않음)')
    print('다음: docs/maintenance.md를 따라 CS 권한 확인 후 python3 poller/poll.py run')
    return 0 if not errs else 1


if __name__ == '__main__':
    sys.exit(main())
