#!/usr/bin/env python3
"""역할 시험(실제 쓰기) — 요청 칸만 쓰는 계정이 정말 요청 칸만 쓰는지 표로 낸다.

    python3 tools/role_test.py --email <시험 계정 메일> --browser         # 공용 9555 Chrome 에 내 탭 하나로 편집해 본다
    python3 tools/role_test.py --cleanup                                  # 시험이 넣은 행 비우기(접수자 「역할시험」)
    python3 tools/role_test.py --email <메일> --browser --cleanup         # 시험 → 결과 표 → 바로 비우기

- 소유 계정(수집기 토큰)으로 시트를 읽어 「반영 여부」 를 보고, 브라우저가 본 「보호된 셀」 경고와 함께 표로 낸다.
- 계정은 번호(u/0 · u/1)가 아니라 authuser=<메일> 로 고른다. 로그인 · 계정 선택 화면이 나오면 멈추고 보고한다(다른 계정 화면을 띄우지 않음).
- 내 탭 하나만 열고 끝나면 그 탭만 닫는다(다른 탭은 건드리지 않음). 시험 중에는 폴러를 돌리지 않는다.
- 진짜 브라우저 편집(CdpBrowser)은 진짜 화면에 대해 아직 한 번도 돌려 보지 않았다(승인 실행에서 확인).
"""
import argparse
import json
import os
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import config as CFG  # noqa: E402
from cscore import roletest  # noqa: E402
from cscore.google import GoogleSheets  # noqa: E402

CDP = 'http://127.0.0.1:9555'


SHOT_DIR = '/tmp/cb/roletest'
WARN_WORDS = ('보호된', '보호되어', '수정할 수 없', '편집 권한', 'protected', "can't edit", 'cannot edit')


class CdpBrowser:
    """공용 9555 Chrome 에 탭 하나를 열어 시트 화면에서 셀을 편집한다(앞으로 가져오기 · 포커스 에뮬레이션 · 확인 창 닫기 ·
    이름 상자로 셀 고르기). 사례마다 사진을 /tmp/cb/roletest/<사례>.png 로 남긴다. 보호 경고 글이 보이면 edit 가 True."""

    def __init__(self, sid, email, gids=None, shot_dir=SHOT_DIR):
        import websocket
        self.sid, self.email, self.shot_dir = sid, email, shot_dir
        os.makedirs(shot_dir, exist_ok=True)
        self.tab = json.loads(urllib.request.urlopen(urllib.request.Request(CDP + '/json/new?about:blank', method='PUT')).read())
        self.ws = websocket.create_connection(self.tab['webSocketDebuggerUrl'], timeout=60, suppress_origin=True)
        self.n = 0
        self.ready = False

    # ---- CDP 기본 ----
    def cmd(self, method, **params):
        self.n += 1
        self.ws.send(json.dumps({'id': self.n, 'method': method, 'params': params}))
        while True:
            m = json.loads(self.ws.recv())
            if m.get('id') == self.n:
                return m

    def js(self, expr):
        return self.cmd('Runtime.evaluate', expression=expr, returnByValue=True).get('result', {}).get('result', {}).get('value')

    def shot(self, name):
        import base64
        try:
            d = self.cmd('Page.captureScreenshot', format='png')['result']['data']
            with open(os.path.join(self.shot_dir, name + '.png'), 'wb') as f:
                f.write(base64.b64decode(d))
        except Exception:
            pass

    def click_xy(self, x, y):
        for t in ('mousePressed', 'mouseReleased'):
            self.cmd('Input.dispatchMouseEvent', type=t, x=x, y=y, button='left', clickCount=1)

    def click_text(self, txt, sel='[role=button],button,[role=tab],.docs-sheet-tab'):
        r = self.js('(()=>{const t=%s;const e=Array.from(document.querySelectorAll(%s)).find(e=>(e.innerText||"").trim()===t&&e.offsetParent);'
                    'if(!e)return null;const b=e.getBoundingClientRect();return [b.x+b.width/2,b.y+b.height/2]})()' % (json.dumps(txt), json.dumps(sel)))
        if not r:
            return False
        self.click_xy(*r)
        return True

    def key(self, name, code, vk, mod=0):
        for t in ('keyDown', 'keyUp'):
            self.cmd('Input.dispatchKeyEvent', type=t, key=name, code=code, windowsVirtualKeyCode=vk, modifiers=mod)

    def type_text(self, text):
        for ch in text:
            self.cmd('Input.dispatchKeyEvent', type='keyDown', key=ch, text=ch, unmodifiedText=ch)
            self.cmd('Input.dispatchKeyEvent', type='keyUp', key=ch)

    def body_lines(self):
        return set(str(self.js('document.body.innerText') or '').splitlines())

    def check_login(self):
        if 'accounts.google.com' in str(self.js('location.href') or ''):
            raise roletest.StopLogin('로그인 · 계정 선택 화면 — 멈춤')

    # ---- 준비 ----
    def prepare(self):
        if self.ready:
            return
        self.cmd('Page.bringToFront')
        self.cmd('Emulation.setFocusEmulationEnabled', enabled=True)           # 새 탭은 포커스가 없어 키 입력이 격자에 안 닿는다
        self.cmd('Page.navigate', url=f'https://docs.google.com/spreadsheets/d/{self.sid}/edit?authuser={self.email}')
        for _ in range(60):
            time.sleep(1)
            self.check_login()
            if self.js('document.readyState') == 'complete' and self.js('!!document.querySelector("#t-name-box")'):
                break
        else:
            raise roletest.StopLogin('시트 화면이 열리지 않음(권한 없음 · 다른 화면)')
        time.sleep(3)
        who = str(self.js('Array.from(document.querySelectorAll("[aria-label]")).map(e=>e.getAttribute("aria-label")).find(x=>x.indexOf("Google")===0&&x.indexOf("@")>0)||""'))
        if who and self.email.lower() not in who.lower():
            raise roletest.StopLogin('다른 계정으로 열림 — 멈춤')
        for _ in range(3):                                                       # 「현재 <계정> 로 로그인」 확인 창 · 말풍선
            if '로그인되어 있습니다' in str(self.js('document.body.innerText') or ''):
                self.click_text('확인')                                          # 「계정 변경」 은 누르지 않는다
            self.click_text('닫기')
            time.sleep(0.7)
        self.ready = True

    def select_tab(self, tab):
        if not self.click_text(tab, '.docs-sheet-tab'):
            raise RuntimeError(f'시트 탭을 못 찾음: {tab}')
        time.sleep(1.5)

    def goto_cell(self, a1):
        r = self.js('(()=>{const b=document.querySelector("#t-name-box").getBoundingClientRect();return [b.x+b.width/2,b.y+b.height/2]})()')
        self.click_xy(*r)
        time.sleep(0.3)
        self.key('a', 'KeyA', 65, 4)                                              # 이름 상자 전체 선택(⌘A)
        self.cmd('Input.insertText', text=a1)
        self.key('Enter', 'Enter', 13)
        time.sleep(0.8)

    def edit(self, tab, row, col, values, shot=None):
        from cscore.schema import col_letter
        self.prepare()
        self.select_tab(tab)
        self.goto_cell(f'{col_letter(col)}{row}')
        warned = False
        for v in values:
            before = self.body_lines()
            if v is not None:
                self.type_text(str(v))                                             # 글자마다 keyDown(text) — 격자가 편집을 시작함(Enter · insertText 는 안 먹음, 2026-12-20 확인)
                time.sleep(0.2)
                self.key('Tab', 'Tab', 9)                                          # 확정 + 오른쪽 칸
            else:
                self.key('Tab', 'Tab', 9)
            time.sleep(0.5)
            new = ' '.join(self.body_lines() - before).lower()
            if any(w.lower() in new for w in WARN_WORDS):
                warned = True
                self.shot((shot or 'edit') + '-warn')
                self.key('Escape', 'Escape', 27)
        time.sleep(0.5)
        if shot:
            self.shot(shot)
        return warned

    def close(self):
        try:
            self.ws.close()
        finally:
            try:
                urllib.request.urlopen(CDP + '/json/close/' + self.tab['id'])
            except Exception:
                pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--email')
    ap.add_argument('--browser', action='store_true')
    ap.add_argument('--cleanup', action='store_true')
    ap.add_argument('--sheet')
    a = ap.parse_args(argv)
    cfg = CFG.load(ROOT, required=True)
    sid = a.sheet or cfg['sheet_id']
    api = GoogleSheets()
    rc = 0
    if a.browser:
        if not a.email:
            print('오류: --email 필요', file=sys.stderr)
            return 2
        b = CdpBrowser(sid, a.email)
        try:
            res = roletest.run(api, sid, b, time.strftime('%Y-%m-%dT%H:%M:%S+09:00'))
        except roletest.StopLogin as e:
            print('STOP:', e)
            return 3
        finally:
            b.close()
        print(roletest.table(res))
        rc = 0 if all(r['ok'] for r in res) else 1
    if a.cleanup:
        print('비운 곳:', roletest.cleanup(api, sid) or '없음')
    return rc


if __name__ == '__main__':
    sys.exit(main())
