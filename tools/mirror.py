#!/usr/bin/env python3
"""거울 동기화(각자 자기 장부만 쓴다).

    python3 tools/mirror.py cs-in [--sales-sheet <ID>] [--factory-sheet <ID>] [--dry-run]
        영업 시트(고객 · 이슈)와 공장 시트(릴리즈)를 읽기만 해 CS 시트의 「고객거울」 · 「이슈거울」 · 「릴리즈거울」 을 맞춘다(CS 시트에만 쓴다).
    python3 tools/mirror.py sales-out [--sales-sheet <ID>]  [--execute]
        CS 지원이력의 상태 · 요약을 영업 시트 「이슈」 탭의 CS 거울 칸(CS 이력 · CS 상태 · CS 요약 · CS 확인 시각)에 비춘다.
        **영업 비서가 자기 토큰으로 돌리는 명령**이다(영업 장부에는 영업 비서만 쓴다). 기본은 계획만 출력하고, --execute 일 때만 쓴다.

시트 ID 는 cs-agent.json 의 sales_sheet_id · factory_sheet_id 또는 인자. 영업 · 공장 시트에는 CS 가 쓰지 않는다(cs-in 은 읽기만).
"""
import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import config as CFG  # noqa: E402
from cscore import mirror  # noqa: E402


def now_iso():
    return time.strftime('%Y-%m-%dT%H:%M:%S+09:00', time.gmtime(time.time() + 9 * 3600))


def main(argv=None, cs_api=None, sales_api=None, factory_api=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['cs-in', 'sales-out'])
    ap.add_argument('--sheet')
    ap.add_argument('--sales-sheet')
    ap.add_argument('--factory-sheet')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args(argv)
    cfg = CFG.load(ROOT)
    sid = a.sheet or cfg.get('sheet_id')
    sales = a.sales_sheet or cfg.get('sales_sheet_id')
    fact = a.factory_sheet or cfg.get('factory_sheet_id')
    if cs_api is None or sales_api is None or factory_api is None:
        from cscore.google import GoogleSheets
        cs_api = cs_api or GoogleSheets()
        sales_api = sales_api or cs_api
        factory_api = factory_api or cs_api
    ts = now_iso()
    if a.cmd == 'cs-in':
        todo = []
        if sales:
            todo += [('고객거울', mirror.sync_customers, sales_api, sales), ('이슈거울', mirror.sync_issues, sales_api, sales),
                     ('계약거울', mirror.sync_contracts, sales_api, sales)]      # 영업 「계약」 탭이 없으면 건너뜀
        if fact:
            todo.append(('릴리즈거울', mirror.sync_releases, factory_api, fact))
        if not todo:
            print('오류: --sales-sheet · --factory-sheet 중 하나는 필요합니다', file=sys.stderr)
            return 2
        for name, fn, api, other in todo:
            if a.dry_run:
                print(f'(dry-run) {name}: 읽기만 했고 쓰지 않았습니다')
                continue
            try:
                n = fn(cs_api, sid, api, other, ts)
            except Exception as e:                       # 공장 「릴리즈」 탭이 없으면(수집기 배포 전) 그 거울만 건너뛰고 알린다 — 멈추지 않음
                if name != '릴리즈거울':
                    raise
                print(f'{name}: 건너뜀(공장 「릴리즈」 탭을 못 읽음 — 수집기 배포 전일 수 있음)')
                continue
            if n is None:
                print(f'{name}: 건너뜀(공장 「릴리즈」 탭이 아직 없음 — 수집기 배포 전)')
                continue
            print(f'{name}: ' + (f'{n}행으로 맞춤' if n else '이미 같음(쓰기 0)'))
        return 0
    if not sales:
        print('오류: --sales-sheet 가 필요합니다', file=sys.stderr)
        return 2
    plan = mirror.compute_sales_updates(cs_api, sid, sales_api, sales, ts)
    for c in plan['add_columns']:
        print(f'[영업 「이슈」 탭] 머리글 칸 더함: {c}')
    for row, want in plan['updates']:
        print(f'[영업 「이슈」 {row}행] ' + ' · '.join(f'{k}={v}' for k, v in want.items() if k != 'CS 확인 시각'))
    if not a.execute:
        print(f'(계획만) 칸 {len(plan["add_columns"])} · 행 {len(plan["updates"])} — 쓰려면 영업 비서가 --execute')
        return 0
    print(f'쓴 행: {mirror.apply_sales_updates(sales_api, sales, plan)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
