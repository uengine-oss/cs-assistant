#!/usr/bin/env python3
"""CS 시트 도구(명령줄).

    python3 tools/sheet.py plan   --sheet <ID>                       # 형식과 다른 곳(읽기만)
    python3 tools/sheet.py init   --title "CS 관리(예제)" [--parent <폴더ID>] [--seed seed/sheet.json]   # 새 시트(구글에 씀 — 승인 뒤)
    python3 tools/sheet.py migrate --sheet <ID> [--dry-run]           # 있는 시트를 지금 형식으로(빠진 것만 더함)
    python3 tools/sheet.py seed   --sheet <ID> [--file seed/sheet.json]
    python3 tools/sheet.py read 지원이력 [--where 사이트ID=ST-0003] [--find 인덱스] [--json]
    python3 tools/sheet.py add 지원이력 '{"사이트ID": "ST-0003", ...}'
    python3 tools/sheet.py update 지원이력 5 '{"처리상태": "해결"}'
    python3 tools/sheet.py cancel 지원이력 5
    python3 tools/sheet.py layout [--suffix '(예제)']                  # 도메인 폴더 · 공유 계획(읽기만 — 구글에 쓰지 않음)
    python3 tools/sheet.py apply-accounts --groups <파일> [--dry-run] [--prune]  # 이미 있는 예제에 계정 · 그룹 다시 적용(보호 편집자 · 시트 공유 · 폴더 공유, 멱등)
                                                                    #   고객사 폴더 customers/<CU>/ 는 groups 의 customer_owners {CU: [메일]} 만 보기
                                                                    #   --prune: 표에 없는 직접 공유를 지운다(예: 옛 표의 영업 → CS 폴더 보기)
    python3 tools/sheet.py check [--wiki <폴더>] [--domain 회사.com]  # 연결 끊김 · 중복 ID · 공유 설정(읽기만)

설정: 폴더의 cs-agent.json(회사 — 예제는 CS_AGENT_CONFIG=cs-agent.example.json) {sheet_id, wiki_folder_id, company_domain, accounts:{cs, aicto, field}, groups:{factory, sales, cs, po, sales_assistant}} 또는 --sheet.
환경 변수 CS_ASKER = 변경기록에 남을 요청자. CS_SHEET_MODE=remote_append 이면 새 행 덧붙이기만 허용.
CS_SCOPE=CU-nnnn 이면 그 고객의 행과 공용 탭(릴리즈거울 · 설정)만, CS_SCOPE=general 이면 공용 탭만 읽고 쓴다(폴러가 질문마다 건다 —
board/cs-customer-wiki-model). CS_SHEET_FILE=<JSON> 이면 구글 대신 그 파일을 읽기 전용 시트로 읽는다(평가 묶음).
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import config as CFG  # noqa: E402
from cscore import setup as setup_mod  # noqa: E402
from cscore import scope as SC  # noqa: E402
from cscore.google import GoogleSheets  # noqa: E402
from cscore.sheet import PermissionDenied, SheetError, SheetTool  # noqa: E402


def load_cfg():
    return CFG.load(ROOT)


def apply_accounts_cmd(a, cfg, api, drive, sid):
    """이미 있는 예제에 그룹 파일의 계정을 적용한다. --dry-run 은 바꿀 것만 출력하고 아무것도 쓰지 않는다. 두 번 돌려도 두 번째는 0건."""
    from cscore import layout
    groups = json.load(open(a.groups, encoding='utf-8')) if a.groups else cfg.get('groups', {})
    if not groups:
        print('오류: --groups 파일(또는 cs-agent.json 의 groups)이 필요합니다', file=sys.stderr)
        return 2
    if drive is None:
        from cscore.drive import GoogleDrive
        drive = GoogleDrive()
    owner = cfg.get('owner') or google_account()
    # 고객사 폴더(customers/<CU>/)는 시트 「고객거울」 의 고객마다 — 담당은 groups 의 customer_owners.
    # 읽기 오류를 빈 목록으로 삼키지 않는다(--prune 이 고객사 폴더 공유를 표에 없다고 지울 수 있음)
    customers = sorted(SC.SheetIndex.from_tool(SheetTool(api, sid)).customers)
    p = layout.plan(groups, a.suffix, customers)
    todo = []
    for why in setup_mod.apply_accounts(api, sid, setup_mod.accounts_from_groups(groups), owner, dry_run=True):
        todo.append(('시트 보호', why))
    if cfg.get('wiki_folder_id'):
        ids = layout.discover(drive, p, cfg['wiki_folder_id'])
        cs_name = next(n for n in p['folders'] if n.startswith('CS'))
        acts, notes = layout.diff_shares(drive, p, ids, sid, f'{cs_name}/{layout.SHEET_NAME}{a.suffix}', prune=a.prune)
        for x in acts:
            what = {'new': '더함', 'role': '역할 바꿈', 'remove': '지움(표에 없음)'}[x['op']]
            todo.append(('공유', f"{x['target']}: {x['role']} 공유 {what}({x['email']})"))
        for n in notes:
            todo.append(('안내', n))
    else:
        acts = []
        todo.append(('안내', 'wiki_folder_id 가 없어 폴더 공유는 건너뜀'))
    changes = [t for t in todo if t[0] != '안내']
    for kind, line in todo:
        print(f'[{kind}] {line}')
    if a.dry_run:
        print(f'(dry-run) 바꿀 것 {len(changes)}건 — 아무것도 쓰지 않았습니다')
        return 0
    setup_mod.apply_accounts(api, sid, setup_mod.accounts_from_groups(groups), owner)
    layout.apply_shares(drive, acts)
    print(f'적용 {len(changes)}건')
    return 0


def google_account():
    from cscore import google
    return google.token_account()


def main(argv=None, api=None, drive=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd')
    ap.add_argument('args', nargs='*')
    ap.add_argument('--sheet')
    ap.add_argument('--title', default='CS 관리')
    ap.add_argument('--parent')
    ap.add_argument('--seed', '--file', dest='seed')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--where', action='append', default=[])
    ap.add_argument('--find')
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--wiki')
    ap.add_argument('--domain')
    ap.add_argument('--suffix', default='')
    ap.add_argument('--groups')
    ap.add_argument('--prune', action='store_true')
    a = ap.parse_args(argv)
    cfg = load_cfg()
    scope = SC.current()
    if os.environ.get('CS_SHEET_FILE') and api is None:
        from cscore.jsonsheet import JsonSheets
        api, a.sheet = JsonSheets(os.environ['CS_SHEET_FILE']), 'json-file'
    api = api or GoogleSheets()
    sid = a.sheet or cfg.get('sheet_id')
    accounts = cfg.get('accounts', {})
    if scope is not None and a.cmd not in ('read', 'add', 'update'):
        print(f'오류: 범위({scope or "일반"})가 걸린 질문에서는 「{a.cmd}」 를 하지 않아요 — CS 담당이 이 맥에서', file=sys.stderr)
        return 3
    try:
        if a.cmd == 'init':
            sid = setup_mod.init(api, a.title, a.parent, accounts)
            print('시트 ID:', sid)
            if a.seed:
                print('\n'.join(setup_mod.seed(api, sid, a.seed)))
            return 0
        if a.cmd == 'apply-accounts':
            return apply_accounts_cmd(a, cfg, api, drive, sid)
        if a.cmd == 'layout':
            from cscore import layout
            print(json.dumps(layout.plan(cfg.get('groups', {}), a.suffix), ensure_ascii=False, indent=1))
            return 0
        if not sid:
            print('오류: --sheet 또는 cs-agent.json 의 sheet_id 가 필요합니다', file=sys.stderr)
            return 2
        if a.cmd == 'plan':
            print(json.dumps(setup_mod.plan(api, sid), ensure_ascii=False, indent=1))
            return 0
        if a.cmd == 'migrate':
            print('\n'.join(setup_mod.migrate(api, sid, accounts, dry_run=a.dry_run)) or '이미 형식대로입니다')
            return 0
        if a.cmd == 'seed':
            print('\n'.join(setup_mod.seed(api, sid, a.seed or os.path.join(ROOT, 'seed', 'sheet.json'))))
            return 0
        t = SheetTool(api, sid, mode=os.environ.get('CS_SHEET_MODE', 'local'), who=os.environ.get('CS_ASKER', ''), scope=scope)
        if a.cmd == 'read':
            where = dict(w.split('=', 1) for w in a.where)
            rs = t.read(a.args[0], where=where, find=a.find)
            if a.json:
                print(json.dumps([{'행': i, **r} for i, r in rs], ensure_ascii=False))
            else:
                for i, r in rs:
                    print(f'[행 {i}] ' + ' | '.join(f'{k}={v}' for k, v in r.items() if str(v).strip()))
        elif a.cmd == 'add':
            print(json.dumps(t.add(a.args[0], json.loads(a.args[1])), ensure_ascii=False))
        elif a.cmd == 'update':
            print(json.dumps(t.update(a.args[0], int(a.args[1]), json.loads(a.args[2])), ensure_ascii=False))
        elif a.cmd == 'cancel':
            print(json.dumps(t.cancel(a.args[0], int(a.args[1])), ensure_ascii=False))
        elif a.cmd == 'check':
            wiki_exists = None
            if a.wiki:
                wiki_exists = lambda p: os.path.exists(os.path.join(a.wiki, p))
            r = t.check(wiki_exists=wiki_exists, company_domain=a.domain or cfg.get('company_domain', ''),
                        allowed_external=[v for v in accounts.values() if v], wiki_folder_id=cfg.get('wiki_folder_id'))
            for e in r['errors']:
                print(f'[오류] {e["tab"]} {e["row"]}행: {e["why"]}')
            for w in r['warnings']:
                print('[주의]', w)
            print('이상 없음' if r['ok'] else f'오류 {len(r["errors"])}건')
            return 0 if r['ok'] else 1
        else:
            print(f'모르는 명령: {a.cmd}', file=sys.stderr)
            return 2
    except PermissionDenied as e:
        print('오류(범위 · 권한):', e, file=sys.stderr)
        return 3
    except SheetError as e:
        print('오류:', e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
