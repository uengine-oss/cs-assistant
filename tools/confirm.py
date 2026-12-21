#!/usr/bin/env python3
"""CS 담당의 초안 확정 — 이 맥에서만(큐 질문으로는 못 한다). 되읽기 → 확인 → 쓰기.

    python3 tools/confirm.py list                          # 확정 · 거절 전 `_inbox/` 초안
    python3 tools/confirm.py show <초안 경로>               # 모델이 올릴 계획을 세우고 되읽기 글 + 계획 번호를 보인다(아직 아무것도 쓰지 않음)
    python3 tools/confirm.py apply <계획 번호> --yes        # 되읽기를 확인했을 때만: 비밀 값 검사를 다시 하고 쓴다 · 색인 · 지도 · 변경기록 · 초안 확정 표시
    python3 tools/confirm.py reject <초안 경로> --reason …  # 초안 거절 표시(지우지 않음)

--yes 없이 apply 를 부르면 계획만 다시 보이고 쓰지 않는다. 계획은 out/plans/<번호>.json 에 저장한다(초안 · 기존 문서가 그사이 바뀌면 apply 가 거절).
비밀 값 · 연락처 판단은 모델(judge.py)이 한다 — 판단을 못 하면 쓰지 않는다. 설정: cs-agent.json(sheet_id · wiki_folder_id).
"""
import argparse
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import config as CFG  # noqa: E402
from cscore import confirm as C  # noqa: E402
from cscore import judge as J  # noqa: E402
from cscore import scope as SC  # noqa: E402
from cscore.sheet import SheetTool  # noqa: E402


def build(cfg):
    from cscore import runner
    from cscore.drive import DriveWikiStore, GoogleDrive
    from cscore.google import GoogleSheets
    from cscore.poller import wiki_changelog_hook
    tool = SheetTool(GoogleSheets(), cfg['sheet_id'], mode='local', who='cs-confirm')
    store = DriveWikiStore(GoogleDrive(), cfg['wiki_folder_id'], on_change=wiki_changelog_hook(tool))
    model = runner.make_model(ROOT)
    return store, tool, model


def main(argv=None, store=None, tool=None, model=None, who=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['list', 'show', 'apply', 'reject'])
    ap.add_argument('arg', nargs='?')
    ap.add_argument('--yes', action='store_true')
    ap.add_argument('--reason', default='')
    ap.add_argument('--out', default=os.path.join(ROOT, 'out', 'plans'))
    a = ap.parse_args(argv)
    if store is None:
        cfg = CFG.load(ROOT, required=True)
        store, tool, model = build(cfg)
    judge = J.make_judge(model)
    who = who or os.environ.get('CS_ASKER') or 'cs-담당'
    today = time.strftime('%Y-%m-%d', time.gmtime(time.time() + 9 * 3600))
    try:
        if a.cmd == 'list':
            for p, rev, meta in C.list_drafts(store):
                print(f'{p}  ({meta.get("title", "제목 없음")} · 접수자 {meta.get("reporter", meta.get("owner", "?"))})')
            return 0
        if a.cmd == 'show':
            plan = C.make_plan(store, a.arg, model, judge, index=SC.SheetIndex.from_tool(tool) if tool is not None else None)
            os.makedirs(a.out, exist_ok=True)
            open(os.path.join(a.out, plan.token + '.json'), 'w', encoding='utf-8').write(plan.to_json())
            print(C.readback(plan, store))
            return 0
        if a.cmd == 'apply':
            p = os.path.join(a.out, f'{a.arg}.json')
            if not os.path.exists(p):
                print('오류: 그 계획 번호의 계획이 없어요 — show 로 먼저 되읽기를 보세요', file=sys.stderr)
                return 1
            plan = C.Plan.from_json(open(p, encoding='utf-8').read())
            if not a.yes:
                print(C.readback(plan, store))
                print('\n(되읽기만 보였어요 — 확정하려면 --yes)')
                return 0
            r = C.apply(store, tool, plan, a.arg, judge, who, today)
            print(f'확정했어요 → {r["target"]} · 다시 만든 것: {", ".join(r["rebuilt"]) or "없음"}')
            return 0
        C.reject(store, tool, a.arg, a.reason or '이유 없음', who, today)
        print('거절 표시했어요(초안은 지우지 않았어요).')
        return 0
    except (C.ConfirmError, J.JudgeError) as e:
        print('오류:', e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
