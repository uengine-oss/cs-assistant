#!/usr/bin/env python3
"""세 장면 자동 시험(M8) — 실제 예제 시트 · 위키 · 가상 영업 시트와 실제 모델(claude -p)로 PO 시나리오를 처음부터 끝까지 돈다. 고객 데이터는 모두 가상.

    python3 tools/e2e_scenes.py                        # 계획만(아무것도 쓰지 않음)
    python3 tools/e2e_scenes.py --execute              # 장면 1~4 실행(예제 시트 · 위키 · 가상 영업 시트에 씀)
    python3 tools/e2e_scenes.py --execute --send-dev   # + 장면 5: 개발로 보내기를 「[시험]」 표시로 **한 번만** 실제 전송(공장 「영업 받은 사건」 한 줄)

장면 1 사이트 질문 → 판 올리기 답(질문 큐 → 폴러 → 모델 답 · 근거) / 장면 2 현장 사례 남기기(접수함 → 지원이력 현장등록 · 영업 이슈 IS-0101 연결) /
장면 3 CS 확정(`_inbox` 초안 → 검토 줄 → 모델 계획 · 되읽기 → 계획 번호 → 위키 원문 · 색인 · 지도) / 장면 4 영업 쪽에 상태 비침(cs-in · sales-out) /
장면 5 필요하면 개발로 보내기. 각 장면의 증거(행 번호 · ID · 시각)를 표로 낸다. 설정: cs-agent.json(sheet_id · wiki_folder_id · sales_sheet_id).
"""
import argparse
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import config as CFG  # noqa: E402
from cscore import confirm as C  # noqa: E402
from cscore import devsend, mirror, runner  # noqa: E402
from cscore import judge as J  # noqa: E402
from cscore import scope as SC  # noqa: E402
from cscore.drive import DriveWikiStore, GoogleDrive  # noqa: E402
from cscore.google import GoogleSheets, token_account  # noqa: E402
from cscore.poller import Poller, wiki_changelog_hook  # noqa: E402
from cscore.sheet import SheetTool  # noqa: E402

DRAFT = """---
id: e2e-st0003-lock-wait
type: case
title: 4.3 올리기 중 연동 배치 잠금으로 마이그레이션 멈춤
summary: 야간 연동 배치가 작업지시 테이블을 잡아 마이그레이션이 멈춤 — 연동을 먼저 멈추고 끝냄
sites: [ST-0003]
products: [제품A]
versions: ["4.2", "4.3"]
related: []
source: drive
status: draft
updated: %s
origin: 원격
reporter: 시험 김작업(가상)
---

4.3 올리기 4단계 마이그레이션이 멈춰 있었다. 야간 연동 배치가 작업지시 테이블을 잡고 있었고, 연동을 먼저 멈추자 진행됐다.
다음 작업자는 3단계에서 연동 서비스도 함께 멈추고, 4단계 전에 테이블을 잡은 연결이 없는지 본다(SP 번호는 지원이력 참고).
"""


def now_kst():
    return time.strftime('%Y-%m-%dT%H:%M:%S+09:00', time.gmtime(time.time() + 9 * 3600))


class Scenes:
    def __init__(self, cfg):
        self.cfg = cfg
        api = GoogleSheets()
        self.api = api
        self.tool = SheetTool(api, cfg['sheet_id'], mode='local', who='e2e-scenes')
        self.remote = SheetTool(api, cfg['sheet_id'], mode='remote_append', who='')
        self.model = runner.make_model(ROOT)
        self.judge = J.make_judge(self.model)
        self.store = DriveWikiStore(GoogleDrive(), cfg['wiki_folder_id'], on_change=wiki_changelog_hook(self.tool))
        self.poller = Poller(self.tool, self.store, self.model, secret_judge=self.judge, owner='e2e', scope_judge=SC.make_scope_judge(self.model))
        self.rows = []

    def step(self, scene, what, fn):
        t0 = time.time()
        try:
            ev = fn()
            self.rows.append({'scene': scene, 'what': what, 'ok': True, 'evidence': ev, 'secs': round(time.time() - t0, 1)})
            print(f'[장면 {scene}] {what} — 통과 ({self.rows[-1]["secs"]}초) · {ev}', flush=True)
        except Exception as e:  # 한 단계가 실패하면 멈춘다(뒤 장면이 앞 장면 결과에 기대므로)
            self.rows.append({'scene': scene, 'what': what, 'ok': False, 'evidence': f'{type(e).__name__}: {str(e)[:200]}', 'secs': round(time.time() - t0, 1)})
            print(f'[장면 {scene}] {what} — 실패: {e}', flush=True)
            raise

    # ---- 장면 1 ----
    def scene1(self):
        q = '다라물산 김해 1공장 ST-0003 을 4.3 으로 올리려는데, DB 쪽에서 걸리는 것과 지난 비슷한 사례가 있으면 알려 줘.'
        r = {}

        def ask():
            res = self.remote.add('질문', {'접수자': '시험 김작업', '출처': '대화', '등급': '읽기', '질문': q})
            r['id'], r['row'] = res['id'], res['row']
            return f'질문 {res["id"]} · 질문 탭 {res["row"]}행'

        def answer():
            n = self.poller.poll_questions()
            row = next(x for _, x in self.tool.rows('질문')[1] if x['질문ID'] == r['id'])
            assert n >= 1 and row['상태'] == '답함', row
            lines = [x for x in str(row['답']).splitlines() if x.strip()]
            basis = [x for x in str(row['근거']).splitlines() if x.strip()]
            assert basis and any(b.startswith(('ST-', 'SP-')) or b.endswith('.md') for b in basis), basis
            r['answer'], r['basis'] = row['답'], basis
            return f'답 {len(lines)}줄 · 근거 {len(basis)}줄({", ".join(basis[:4])})'
        self.step(1, '사이트 질문을 질문 큐에 덧붙임(AI CTO 대신)', ask)
        self.step(1, '폴러 → 모델 답(근거 줄 포함)', answer)
        return r

    # ---- 장면 2 ----
    def scene2(self):
        r = {}

        def intake():
            res = self.remote.add('접수함', {'접수자': '시험 김작업', '사이트ID': 'ST-0003', '날짜': now_kst()[:10], '판': '4.2',
                                            '증상': '[시험] 4.3 올리기 중 연동 배치가 테이블을 잡아 마이그레이션이 멈춤',
                                            '원인': '야간 연동 배치', '조치': '연동 배치를 먼저 멈추고 마이그레이션을 다시 실행해 끝냄',
                                            '남은 위험': '연동을 다시 켤 때 밀린 건이 몰릴 수 있음', '이슈ID': 'IS-0101'})
            r['intake_row'] = res['row']
            return f'접수함 {res["row"]}행(이슈ID IS-0101)'

        def moved():
            self.poller.poll_inbox()
            row = self.tool.rows('접수함')[1]
            hit = next(x for i, x in row if i == r['intake_row'])
            assert hit['처리'] == '처리됨', hit
            sp = hit['처리 메모'].split(' · ')[0]
            rec = next(x for _, x in self.tool.rows('지원이력')[1] if x['지원ID'] == sp)
            assert rec['상태'] == '현장등록' and rec['이슈ID'] == 'IS-0101', rec
            r['sp'] = sp
            return f'지원이력 {sp}(현장등록 · 이슈 IS-0101) · 접수함 처리됨'
        self.step(2, '현장 사례를 접수함에 덧붙임(대시보드 「이슈 올리기」 경로)', intake)
        self.step(2, '폴러가 비밀 값 판단 뒤 지원이력으로 옮김', moved)
        return r

    # ---- 장면 3 ----
    def scene3(self):
        r = {}

        def draft():
            path = '_inbox/e2e-st0003-lock-wait.md'
            if not (self.store.exists(path) and any(d[0] == path for d in C.list_drafts(self.store))):    # 앞 실행이 만든 확정 전 초안이 있으면 다시 쓴다
                path, rev = self.store.append_inbox('e2e-st0003-lock-wait', DRAFT % now_kst()[:10], who='시험 김작업', why='현장 초안(시험)')
            r['draft'] = path
            self.poller.poll_wiki_inbox()
            jobs = [x for _, x in self.tool.rows('작업')[1] if x['종류'] == '위키검토' and path in str(x['결과'])]
            assert jobs and '비밀 값 검사 통과' in jobs[-1]['결과'], jobs
            return f'{path} · 검토 줄: {jobs[-1]["결과"][:70]}'

        def plan():
            p = C.make_plan(self.store, r["draft"], self.model, self.judge, index=SC.SheetIndex.from_tool(self.tool))
            r['plan'] = p
            assert p.action == 'merge' or not self.store.exists(p.target)
            return f'계획 {p.action} → {p.target} · 번호 {p.token}'

        def apply():
            p = r['plan']
            out = C.apply(self.store, self.tool, p, p.token, self.judge, 'CS 담당(시험)', now_kst()[:10])
            assert self.store.exists(p.target) and 'index.md' in out['rebuilt']
            assert not [d for d in C.list_drafts(self.store) if d[0] == r['draft']]
            return f'원문 {p.target} {"새로 만듦" if p.action == "create" else "에 합침"} · 다시 만든 것 {", ".join(out["rebuilt"])} · 초안 확정 표시'
        self.step(3, '원격 초안을 위키 `_inbox/` 에 덧붙임 → 검토 줄', draft)
        self.step(3, 'CS 담당 확정 계획(모델) + 되읽기', plan)
        print(C.readback(r['plan'], self.store), flush=True)
        self.step(3, '계획 번호로 확인 → 위키 원문 · 색인 · 지도', apply)
        return r

    # ---- 장면 4 ----
    def scene4(self, sp):
        sales, now = self.cfg['sales_sheet_id'], now_kst()

        def cs_in():
            a = mirror.sync_customers(self.api, self.cfg['sheet_id'], self.api, sales, now)
            b = mirror.sync_issues(self.api, self.cfg['sheet_id'], self.api, sales, now)
            return f'고객거울 {a}행 변경 · 이슈거울 {b}행 변경'

        def out():
            plan = mirror.compute_sales_updates(self.api, self.cfg['sheet_id'], self.api, sales, now)
            n = mirror.apply_sales_updates(self.api, sales, plan)
            _, rs = mirror.table(self.api, sales, '이슈')
            row = next(x for _, x in rs if x.get('이슈 ID') == 'IS-0101')
            assert sp in row.get('CS 이력', ''), row
            return f'영업 시트 IS-0101 행: CS 이력 「{row["CS 이력"]}」 · 상태 「{row["CS 상태"]}」 · 요약 「{row["CS 요약"]}」(이번에 쓴 행 {n})'
        self.step(4, '영업·공장 시트를 읽어 CS 거울을 맞춤(cs-in)', cs_in)
        self.step(4, '영업 시트 「이슈」 에 CS 이력 · 상태 · 요약을 비춤(sales-out — 영업 비서 몫)', out)

    # ---- 장면 5 ----
    def scene5(self):
        fid = json.load(open(os.path.expanduser('~/.config/change-board/sheet.json')))['spreadsheetId']
        email = token_account()
        out = {}

        def send():
            text = '[시험] 야간 연동 배치가 작업지시 테이블을 잡아 4.3 올리기가 멈춰요. 연동 배치와 판 올리기가 부딪치지 않게 고쳐 주세요.'
            p = devsend.plan(self.tool, 'ST-0003', text, issue='IS-0101', agent_email=email, now_iso=now_kst())
            row = devsend.send(self.api, fid, self.tool, p)
            r = p['row']
            fp = hashlib.sha1((json.dumps(['영업 받은 사건'] + [x.strip() for x in r[:5]], ensure_ascii=False) + '#0').encode('utf-8')).hexdigest()
            out['fp'] = fp
            out['row'] = row
            return f'공장 「영업 받은 사건」 {row}행에 덧붙임 · 지문 {fp} · 글 첫머리 「[시험]」(공장 처리는 다음 단계에서 확인)'
        self.step(5, '개발로 보내기(한 번만 — 「[시험]」 표시)', send)

        def factory_result():
            """통과 기준 = 줄을 썼다가 아니라 **공장 수집기의 처리 결과**(「영업 받은 사건」 G 칸)가 「접수」로 시작하는 것.
            거절(역할 없음 · 모르는 종류 …)이면 실패. 수집기는 1분마다 도니 최대 4분 기다린다."""
            deadline = time.time() + 240
            last = ''
            while time.time() < deadline:
                v = self.api.values_get(fid, '영업 받은 사건')
                r = v[out['row'] - 1] if len(v) >= out['row'] else []
                last = str(r[6]).strip() if len(r) > 6 else ''
                if last:
                    break
                time.sleep(15)
            assert last, '공장 수집기가 4분 안에 처리하지 않았어요(수집기가 꺼져 있나요?)'
            assert last.startswith('접수'), f'공장이 받지 않았어요 — 처리 결과 「{last}」'
            out['result'] = last
            return f'공장 처리 결과 「{last}」'
        self.step(5, '공장 수집기의 처리 결과가 「접수」인지 확인', factory_result)
        return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--execute', action='store_true')
    ap.add_argument('--send-dev', action='store_true')
    ap.add_argument('--out', default='')
    ap.add_argument('--only', default='', help='예: 3,4 — 앞 실행이 중간에 멈췄을 때 이어서(장면 4 는 --sp 로 지원이력 번호를 준다)')
    ap.add_argument('--sp', default='', help='장면 2 가 만든 지원이력 번호(--only 에 2 가 없을 때)')
    a = ap.parse_args(argv)
    cfg = CFG.load(ROOT, required=True)
    if not a.execute:
        print('계획: 장면 1(질문 → 답) · 2(사례 → 지원이력) · 3(초안 → 확정) · 4(영업 쪽 비침)' + (' · 5(개발로 보내기 1회)' if a.send_dev else ''))
        print('(계획만 — 실행하려면 --execute. 예제 시트 · 위키 · 가상 영업 시트에 쓰고 실제 모델을 부른다)')
        return 0
    s = Scenes(cfg)
    result = {}
    try:
        only = set(a.only.split(',')) if a.only else {'1', '2', '3', '4'}
        sp = a.sp
        if '1' in only:
            s.scene1()
        if '2' in only:
            sp = s.scene2()['sp']
        if '3' in only:
            s.scene3()
        if '4' in only:
            s.scene4(sp)
        if a.send_dev:
            result['dev'] = s.scene5()
    except Exception:
        pass
    ok = all(r['ok'] for r in s.rows) and bool(s.rows)
    print('\n| 장면 | 단계 | 결과 | 증거 | 초 |\n|---|---|---|---|---|')
    for r in s.rows:
        print(f"| {r['scene']} | {r['what']} | {'통과' if r['ok'] else '실패'} | {str(r['evidence']).replace('|', '/')} | {r['secs']} |")
    if a.out:
        json.dump({'rows': s.rows, **result}, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
