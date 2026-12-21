#!/usr/bin/env python3
"""개발로 보내기 — CS 담당이 정한 결함을 공장 시트 「영업 받은 사건」 에 propose 로 덧붙인다(기본은 계획만).

    python3 tools/send_dev.py ST-0003 --text "<이름 없이 요청 글>" [--issue IS-0123] [--kind 개발|조사|데모] [--execute]

cs-agent.json: factory_sheet_id · agent_email(공장 「역할」 탭에 sales · cs 로 등록된 CS 오케스트레이터 계정) · factory_repo(기본 auto).
오케스트레이터가 스스로 보내지 않는다 — CS 담당이 이 맥에서 정한다(CLAUDE.md).
"""
import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import config as CFG  # noqa: E402
from cscore import devsend  # noqa: E402
from cscore.sheet import SheetTool  # noqa: E402


def main(argv=None, cs_api=None, factory_api=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('site')
    ap.add_argument('--text', required=True)
    ap.add_argument('--issue', default='')
    ap.add_argument('--kind', default='개발')
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args(argv)
    cfg = CFG.load(ROOT)
    if cs_api is None:
        from cscore.google import GoogleSheets
        cs_api = GoogleSheets()
        factory_api = factory_api or cs_api
    tool = SheetTool(cs_api, cfg['sheet_id'], mode='local', who='cs-orchestrator')
    ts = time.strftime('%Y-%m-%dT%H:%M:%S+09:00', time.gmtime(time.time() + 9 * 3600))
    try:
        plan = devsend.plan(tool, a.site, a.text, a.kind, a.issue, cfg.get('agent_email', ''), cfg.get('factory_repo') or 'auto', ts)
    except devsend.DevSendError as e:
        print('오류:', e, file=sys.stderr)
        return 1
    print('보낼 줄(공장 「영업 받은 사건」):\n  ' + ' | '.join(plan['row'][:4]) + '\n' + plan['body'])
    if not a.execute:
        print('\n(계획만 — 보내려면 --execute)')
        return 0
    if not cfg.get('factory_sheet_id'):
        print('오류: cs-agent.json 에 factory_sheet_id 가 없습니다', file=sys.stderr)
        return 1
    print('공장 영업 받은 사건', devsend.send(factory_api, cfg['factory_sheet_id'], tool, plan), '행에 덧붙임')
    return 0


if __name__ == '__main__':
    sys.exit(main())
