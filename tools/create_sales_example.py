#!/usr/bin/env python3
"""예제용 **가상 영업 시트** 「영업 관리(예제)」 만들기 — 실제 영업 시트(실제 고객 이름) 대신 CS 예제 · 영상에 쓴다(위임 판단 — record).

    python3 tools/create_sales_example.py [--suffix '(예제)']            # 계획만(쓰기 없음)
    python3 tools/create_sales_example.py --execute                     # 「영업(예제)」 폴더에 시트를 만들고 가상 씨앗을 넣고 cs-agent.example.json 에 sales_sheet_id 를 적음

탭 「고객」 · 「이슈」 의 칸은 영업 비서 `feat/factory-link-phase1` 판과 같다(이슈 ID · 고객 ID · 개발 상태 …). 씨앗은 가상 고객 둘 · 이슈 셋(seed/sales-sheet.json).
폴더는 create_example.py 가 만든 「영업(예제)」 — 위키 폴더에서 부모를 따라가 찾는다(cs-agent.example.json 의 wiki_folder_id).
다음 단계: `python3 tools/mirror.py cs-in` → `python3 tools/mirror.py sales-out --execute`(영업 시트에 쓰는 것은 이 예제 시트뿐).
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import config as CFG  # noqa: E402
from cscore import layout  # noqa: E402

TITLE = '영업 관리'
HEADS = {
    '고객': ['고객명', '업종', '지역', '담당 영업', '고객 담당자', '연락처', '메모', '등록일', '고객 ID'],
    '이슈': ['등록일', '고객명', '이슈', '구분', '담당', '상태', '출처', '이슈 ID', '고객 ID', '영업기회 ID', 'change', '개발 상태'],
}


def main(argv=None, api=None, drive=None, out_dir=ROOT):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--suffix', default='(예제)')
    ap.add_argument('--execute', action='store_true')
    a = ap.parse_args(argv)
    seed = json.load(open(os.path.join(ROOT, 'seed', 'sales-sheet.json'), encoding='utf-8'))
    for tab, head in HEADS.items():
        bad = {k for it in seed[tab] for k in it if k not in head}
        if bad:
            print(f'오류: 씨앗 「{tab}」 에 없는 칸 {sorted(bad)}', file=sys.stderr)
            return 1
    if not a.execute:
        print(f'계획: 「영업{a.suffix}」 폴더에 「{TITLE}{a.suffix}」 시트 — 탭 ' + ' · '.join(f'{t}({len(seed[t])}행)' for t in HEADS))
        print('(계획만 — 만들려면 --execute)')
        return 0
    cfgp = os.path.join(out_dir, CFG.EXAMPLE)
    cfg = json.load(open(cfgp, encoding='utf-8'))
    if api is None:
        from cscore.google import GoogleSheets
        api = GoogleSheets()
    if drive is None:
        from cscore.drive import GoogleDrive
        drive = GoogleDrive()
    p = layout.plan(cfg.get('groups', {}), a.suffix)
    ids = layout.discover(drive, p, cfg['wiki_folder_id'])
    folder = ids.get('영업' + a.suffix)
    if not folder:
        print('오류: 「영업' + a.suffix + '」 폴더를 못 찾았습니다(create_example.py 를 먼저)', file=sys.stderr)
        return 1
    sid = api.create_spreadsheet(f'{TITLE}{a.suffix}', folder)
    first = api.get_meta(sid)['sheets'][0]['title']
    for tab, head in HEADS.items():
        api.batch_update(sid, [{'addSheet': {'properties': {'title': tab}}}])
        api.values_append(sid, tab, [head] + [[it.get(h, '') for h in head] for it in seed[tab]])
    meta = api.get_meta(sid)
    if first not in HEADS and len(meta['sheets']) > 1:
        sheet = next(s for s in meta['sheets'] if s['title'] == first)
        api.batch_update(sid, [{'deleteSheet': {'sheetId': sheet['sheetId']}}])      # 비어 있는 기본 탭
    cfg['sales_sheet_id'] = sid
    CFG.save(cfg, cfgp)
    print('가상 영업 시트 ID:', sid, f'· {CFG.EXAMPLE} 에 sales_sheet_id 를 적었습니다')
    return 0


if __name__ == '__main__':
    sys.exit(main())
