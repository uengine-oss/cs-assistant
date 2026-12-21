#!/usr/bin/env python3
"""고객사 전용 / 일반 위키로 옮기기(board/cs-customer-wiki-model) — 기본은 계획만 출력하고 아무것도 쓰지 않는다.

    CS_AGENT_CONFIG=cs-agent.example.json python3 tools/migrate_customer_wiki.py              # 예제 시트 · 위키 드라이브 계획(읽기만)
    CS_AGENT_CONFIG=cs-agent.example.json python3 tools/migrate_customer_wiki.py --execute    # 실행(예제 — 가상 데이터)
    python3 tools/migrate_customer_wiki.py --wiki <로컬 폴더> --sheet-json <시트 JSON> [--execute] [--sheet-json-out <파일>]

하는 일(계획에 모두 보임): 시트 형식 맞춤(설치이력 · 고객상세 · 계약거울 탭, 사이트 환경 칸 · 커스터마이징 상태 칸 — 빠진 것만) →
위키 문서를 general/ · customers/<CU>/ 로 옮기고 앞머리 scope · customer 를 넣고 상대 링크를 새 자리에 맞춤 → 고객 개요
customers/<CU>/customer.md → 설치이력 첫 줄(지원이력의 올린 판 + 사이트 「설치 판」) · 고객상세 빈 줄 · 시트의 위키 경로 칸 고침 →
설정 탭 「위키 폴더 …」(드라이브 폴더 ID) → 색인 · 지도 다시 만들기. 지우지 않는다(드라이브는 옮기기만). 두 번째 실행은 할 일 0.
공유(고객사 폴더는 CS 와 그 고객 담당만)는 따로: `python3 tools/sheet.py apply-accounts --groups <파일> --dry-run`.

회사 작업 공간(cs-agent.json 의 workspace=company — 실제 고객 데이터)에는 --company 를 함께 주지 않으면 실행하지 않는다(운영 단계 · 승인 뒤).
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import config as CFG  # noqa: E402
from cscore import migrate_wiki as MW  # noqa: E402
from cscore import schema as S  # noqa: E402
from cscore import setup as setup_mod  # noqa: E402
from cscore.sheet import SheetTool  # noqa: E402
from cscore.store import LocalWikiStore  # noqa: E402

DUMP_SKIP = ('질문', '작업', '변경기록')


def dump_sheet(api, sid, path):
    out = {}
    for tab, head in S.TABS.items():
        if tab in DUMP_SKIP:
            continue
        rows = api.values_get(sid, tab)[1:]
        items = [{h: r[j] for j, h in enumerate(head) if j < len(r) and str(r[j]) != ''} for r in rows if any(str(c).strip() for c in r)]
        if items:
            out[tab] = items
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
        f.write('\n')


def build_local(a):
    from cscore.fakes import FakeSheets
    api = FakeSheets()
    sid = setup_mod.init(api, 'CS 관리(로컬)', None, {})
    setup_mod.seed(api, sid, a.sheet_json)
    return api, sid, LocalWikiStore(a.wiki), {}


def build_google(cfg):
    from cscore.drive import DriveWikiStore, GoogleDrive
    from cscore.google import GoogleSheets
    from cscore.poller import wiki_changelog_hook
    api = GoogleSheets()
    tool = SheetTool(api, cfg['sheet_id'], mode='local', who='migrate-customer-wiki')
    store = DriveWikiStore(GoogleDrive(), cfg['wiki_folder_id'], on_change=wiki_changelog_hook(tool, 'migrate-customer-wiki'))
    return api, cfg['sheet_id'], store, cfg.get('accounts', {})


def main(argv=None, api=None, store=None, sid=None, today=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--execute', action='store_true')
    ap.add_argument('--wiki')
    ap.add_argument('--sheet-json')
    ap.add_argument('--sheet-json-out')
    ap.add_argument('--company', action='store_true', help='회사 작업 공간(실제 데이터)에 실행해도 된다는 확인')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    accounts = {}
    if api is None:
        if a.wiki or a.sheet_json:
            if not (a.wiki and a.sheet_json):
                print('오류: 로컬로 돌릴 때는 --wiki 와 --sheet-json 을 함께 주세요', file=sys.stderr)
                return 2
            api, sid, store, accounts = build_local(a)
        else:
            cfg = CFG.load(ROOT)
            if not cfg.get('sheet_id') or not cfg.get('wiki_folder_id'):
                print(f'오류: {CFG.path(ROOT)} 에 sheet_id · wiki_folder_id 가 없어요(예제는 CS_AGENT_CONFIG=cs-agent.example.json)', file=sys.stderr)
                return 2
            if cfg.get('workspace') == 'company' and a.execute and not a.company:
                print('오류: 회사 작업 공간(실제 데이터)이에요 — 운영 단계 승인 뒤 --company 를 함께 주세요. 계획만 보려면 --execute 를 빼세요', file=sys.stderr)
                return 2
            api, sid, store, accounts = build_google(cfg)
            print(f'(설정 {os.path.basename(CFG.path(ROOT))} · 시트 {sid[:6]}… · 위키 폴더 {cfg["wiki_folder_id"][:6]}…)')
    tool = SheetTool(api, sid, mode='local', who='migrate-customer-wiki')
    plan = MW.plan(store, tool, api, sid, accounts)
    if a.json and not a.execute:
        print(json.dumps(plan.to_dict(), ensure_ascii=False, indent=1))
        return 0
    print('\n'.join(MW.report(plan)))
    if not a.execute:
        print('(계획만 — 아무것도 쓰지 않았어요. 실행하려면 --execute)')
        return 0
    import datetime
    done = MW.execute(plan, store, tool, api, sid, accounts, who='migrate-customer-wiki',
                      today=today or datetime.date.today().isoformat())
    print('--- 한 일 ---')
    print('\n'.join(done) or '없음')
    again = MW.plan(store, tool, api, sid, accounts)
    print('다시 계획: ' + ('할 일 없음(멱등)' if again.empty() else f'남은 일 있음 — {MW.report(again)[-1]}'))
    if a.sheet_json_out:
        dump_sheet(api, sid, a.sheet_json_out)
        print(f'시트 JSON: {a.sheet_json_out}')
    return 0 if not plan.unresolved else 1


if __name__ == '__main__':
    sys.exit(main())
