#!/usr/bin/env python3
"""예제 만들기(진짜 구글에 씀 — 승인 뒤 오케스트레이터가 돌린다). 기본은 계획만 출력하고 구글에 아무것도 쓰지 않는다.

    python3 tools/create_example.py [--groups groups.json] [--suffix '(예제)']              # 계획(쓰기 없음)
    python3 tools/create_example.py --execute [--parent <앱이 만든 폴더 ID>] [--groups groups.json]

만드는 것(design 8-1a · D15, PO A-1220-30 · A-1220-31):
  예제 최상위 폴더 아래 `공장(예제)/` · `영업(예제)/` · `CS(예제)/`, CS 폴더 안에 「CS 관리(예제)」 시트와 「CS 위키(예제)」 폴더(씨앗 문서 · 색인 · 지도).
  폴더 공유: 공장 = factory · po 편집 / 영업 = sales · po · 영업 비서 편집 / CS = cs · po 편집, sales 보기.
  시트 파일 공유: 영업 비서 계정만 편집(원천 탭은 시트 보호로 막고 접수함 요청 칸만 풀림) — 영업 담당 개인은 보기만(폴더 권한).
  끝에 cs-agent.example.json(sheet_id · wiki_folder_id · 계정 — gitignore)을 쓰고 점검을 한 번 돈다.
  (회사 작업 공간 「업무 공간」는 tools/create_workspace.py 가 만들고 cs-agent.json 을 쓴다. 예제로 폴러를 돌릴 때는
   CS_AGENT_CONFIG=cs-agent.example.json — change factory-sales-cs-live)

계정 주소는 이 파일 · git 에 없다: --groups 파일(JSON {factory, sales, cs, cs_agent, po, sales_assistant, aicto, field: [메일…]}) 또는 cs-agent.example.json 의 groups.
구글 로그인은 공장 수집기와 같은 OAuth 클라이언트(~/.config/change-board/token.json — A-1220-30). 범위는 drive.file · spreadsheets 라
부모를 주지 않으면 앱이 내 드라이브 최상위에 예제 최상위 폴더를 직접 만든다(그 아래는 모두 앱 소유라 범위가 충분하다).
"""
import argparse
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import config as CFG  # noqa: E402
from cscore import index as IDX  # noqa: E402
from cscore import layout, setup as setup_mod  # noqa: E402
from cscore.drive import DriveWikiStore, sync  # noqa: E402
from cscore.sheet import SheetTool  # noqa: E402
from cscore.store import LocalWikiStore  # noqa: E402

TOP = 'CS 도메인 예제'


def load_groups(path):
    if path:
        return json.load(open(path, encoding='utf-8'))
    p = os.path.join(ROOT, CFG.EXAMPLE)
    return json.load(open(p, encoding='utf-8')).get('groups', {}) if os.path.exists(p) else {}


def first(groups, g):
    v = groups.get(g, [])
    return (v if isinstance(v, str) else (v[0] if v else ''))


def main(argv=None, api=None, drive=None, out_dir=ROOT):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--groups')
    ap.add_argument('--suffix', default='(예제)')
    ap.add_argument('--parent')
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args(argv)
    groups = load_groups(a.groups)
    p = layout.plan(groups, a.suffix)
    if not a.execute:
        print(json.dumps(p, ensure_ascii=False, indent=1))
        print('\n(계획만 — 구글에 쓰려면 --execute)')
        return 0
    if api is None:
        from cscore.google import GoogleSheets
        api = GoogleSheets()
    if drive is None:
        from cscore.drive import GoogleDrive
        drive = GoogleDrive()
    parent = a.parent or drive.mkdir(TOP + a.suffix, None)
    ids = layout.apply(drive, p, parent)
    cs_name = 'CS' + a.suffix
    accounts = setup_mod.accounts_from_groups(groups)
    sid = setup_mod.init(api, f'{layout.SHEET_NAME}{a.suffix}', ids[cs_name], accounts)
    print('\n'.join(setup_mod.seed(api, sid, os.path.join(ROOT, 'seed', 'sheet.json'))))
    layout.share_file(drive, p, f'{cs_name}/{layout.SHEET_NAME}{a.suffix}', sid)
    wiki_id = ids[f'{cs_name}/{layout.WIKI_NAME}{a.suffix}']
    tmp = tempfile.mkdtemp()
    try:
        shutil.copytree(os.path.join(ROOT, 'seed', 'wiki'), os.path.join(tmp, 'w'))
        local = LocalWikiStore(os.path.join(tmp, 'w'))
        IDX.rebuild(local)
        print('위키:', {k: len(v) for k, v in sync(local, DriveWikiStore(drive, wiki_id), who='create_example').items()})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    cfg = {'sheet_id': sid, 'wiki_folder_id': wiki_id, 'company_domain': (first(groups, 'cs').split('@')[-1] if first(groups, 'cs') else ''),
           'accounts': accounts, 'groups': groups}
    cfg['workspace'] = 'example'
    path = CFG.save(cfg, os.path.join(out_dir, CFG.EXAMPLE))
    errs = layout.check(drive, ids, p, cfg['company_domain'])
    print('폴더 점검:', '이상 없음' if not errs else errs)
    print('시트 ID:', sid, '· 위키 폴더 ID:', wiki_id, '· 설정:', path)
    return 0 if not errs else 1


if __name__ == '__main__':
    sys.exit(main())
