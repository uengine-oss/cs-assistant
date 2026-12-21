#!/usr/bin/env python3
"""CS 폴러 — 질문 큐 · 접수함 · 위키 `_inbox` 를 한 바퀴씩.

    python3 poller/poll.py once      # 한 바퀴(진짜 구글 — 승인 뒤. 시험은 tests/test_poller.py 가 가짜로)
    python3 poller/poll.py run       # POLL_SECONDS(기본 10)마다 되풀이, 잠금 파일로 하나만

설정: 폴더의 cs-agent.json {sheet_id, wiki_folder_id}(회사 작업 공간). 예제로 돌리려면 CS_AGENT_CONFIG=cs-agent.example.json. 사람 화면(웹)은 이 저장소에 없다 — 공장 대시보드 「현장 · CS」 메뉴가 맡는다.
"""
import fcntl
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import config as CFG  # noqa: E402
from cscore import judge as judge_mod  # noqa: E402
from cscore import runner  # noqa: E402
from cscore import scope as SC  # noqa: E402
from cscore.drive import DriveWikiStore, GoogleDrive  # noqa: E402
from cscore.google import GoogleSheets  # noqa: E402
from cscore.site_registration import Registration
from cscore.maintenance_start import MaintenanceStart
from cscore.poller import Poller, wiki_changelog_hook  # noqa: E402
from cscore.sheet import SheetTool  # noqa: E402


def build(cfg, background=False):
    tool = SheetTool(GoogleSheets(), cfg['sheet_id'], mode='local', who='cs-orchestrator')
    store = None
    if cfg.get('wiki_folder_id'):
        store = DriveWikiStore(GoogleDrive(), cfg['wiki_folder_id'], on_change=wiki_changelog_hook(tool))
    model = runner.make_model(ROOT)
    # 비밀 값 · 연락처 판단은 모델이 한다(judge.py) — 판단을 못 하면 접수함 행은 「검토필요」 로 보류하고 옮기지 않는다
    # 질문이 어느 고객 · 사이트 이야기인지도 모델이 정한다(scope.py — 시트 값으로 검증 · 판단 못 하면 일반만)
    return Poller(tool, store, model, secret_judge=judge_mod.make_judge(model), owner=f'cs-{os.getpid()}',
                  scope_judge=SC.make_scope_judge(model),
                  registration=Registration(tool,store) if cfg.get('workspace')=='company' else None,
                  maintenance_start=MaintenanceStart(background=background) if cfg.get('workspace') == 'company' else None)


def main():
    cfg = CFG.load(ROOT, required=True)
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'once'
    os.makedirs(os.path.join(ROOT, 'logs'), exist_ok=True)
    lock = open(os.path.join(ROOT, 'logs', CFG.lock_name(ROOT)), 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('이미 다른 폴러가 돌고 있습니다.')
        return 1
    p = build(cfg, background=cmd == "run")
    base = int(os.environ.get('POLL_SECONDS', '10'))
    wait = base
    while True:
        try:
            print(time.strftime('%m-%d %H:%M:%S'), p.once(), flush=True)
            wait = base
        except Exception as e:      # 시트 한도(429 — 다시 보내기를 다 써도) · 네트워크: 죽지 않고 물러섰다 다시(최대 10분). 표준 오류 한 줄 = 하위 오케스트레이터 감시의 「오류」
            if cmd == 'once':
                raise
            print(time.strftime('%m-%d %H:%M:%S'), f'물러섬 — {type(e).__name__}: {str(e)[:200]}', file=sys.stderr, flush=True)
            wait = min(max(wait * 2, 60), 600)
        if cmd == 'once':
            return 0
        time.sleep(wait)


if __name__ == '__main__':
    sys.exit(main())
