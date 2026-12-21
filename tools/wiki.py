#!/usr/bin/env python3
"""CS 위키 도구(로컬 폴더) — 읽기만 하는 것(lint · links)과 계산해 쓰는 것(init · build)을 나눈다.

    python3 tools/wiki.py init <위키 폴더>              # 폴더 꼴 만들기(이미 있으면 건드리지 않음) + index.md · map.md
    python3 tools/wiki.py seed <위키 폴더>              # 가상 예제 문서를 복사(빈 폴더에만) 하고 색인 · 지도 만들기
    python3 tools/wiki.py build <위키 폴더>             # index.md · map.md 다시 만들기(바뀐 것만 씀)
    python3 tools/wiki.py lint <위키 폴더> [--sheet-json seed/sheet.json] [--json]   # 점검(읽기만) — 오류가 있으면 종료 코드 1
    python3 tools/wiki.py lint                          # 폴더를 주지 않으면 cs-agent.json 의 위키 드라이브 폴더를 읽어 점검(읽기만)
    python3 tools/wiki.py links <위키 폴더> <문서 경로>   # 문서가 건 링크(문법 읽기)
    python3 tools/wiki.py links - <문서 경로>             # `-` = cs-agent.json 의 위키 드라이브 폴더
    python3 tools/wiki.py list [-]                      # 문서 목록(경로 · 범위 · 종류 · 제목 · 요약 · 사이트) — 범위가 걸리면 범위 안만
    python3 tools/wiki.py show - <문서 경로>              # 문서 글 전체 — 범위 밖 문서는 거절

고객 범위(board/cs-customer-wiki-model): 환경 변수 CS_SCOPE=CU-nnnn 이면 그 고객사 전용 + 일반 문서만, CS_SCOPE=general 이면 일반만
보여 주고(폴러가 질문마다 건다), 범위가 걸리면 설정된 위키 하나만 읽는다(폴더를 따로 줄 수 없음). lint · init · seed · build 는 범위가
걸린 질문에서 하지 않는다. CS_WIKI_ROOT=<로컬 폴더> 이면 `-` 가 드라이브 대신 그 폴더(평가 묶음).
"""
import argparse
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cscore import index as IDX  # noqa: E402
from cscore import lint as LINT  # noqa: E402
from cscore import scope as SC  # noqa: E402
from cscore import wiki as W  # noqa: E402
from cscore.lint import collect_links  # noqa: E402
from cscore.store import LocalWikiStore  # noqa: E402


def sheet_info(path):
    if not path:
        return None, None, None
    d = json.load(open(path, encoding='utf-8'))
    sites = {r['사이트ID'] for r in d.get('사이트', [])}
    ids = set(sites) | {r['지원ID'] for r in d.get('지원이력', [])} | {r['CZ ID'] for r in d.get('커스터마이징', [])} \
        | {r['IN ID'] for r in d.get('연동', [])} | {r['고객ID'] for r in d.get('고객거울', [])}
    rows = {r['사이트ID']: r for r in d.get('사이트', [])}
    rows.update({r['지원ID']: r for r in d.get('지원이력', [])})
    return sites, ids, rows


def drive_store():
    """cs-agent.json 의 위키 드라이브 폴더(읽기용 — lint · links). CS_WIKI_ROOT 가 있으면 그 로컬 폴더."""
    if os.environ.get('CS_WIKI_ROOT'):
        return LocalWikiStore(os.environ['CS_WIKI_ROOT'])
    from cscore.drive import DriveWikiStore, GoogleDrive
    from cscore import config as CFG
    cfg = CFG.load(ROOT)
    if not cfg.get('wiki_folder_id'):
        print(f'오류: 위키 폴더를 주거나 {CFG.path(ROOT)}(wiki_folder_id)이 있어야 합니다', file=sys.stderr)
        raise SystemExit(2)
    return DriveWikiStore(GoogleDrive(), cfg['wiki_folder_id'])


def _doc_line(d, scope_kind):
    kind, cu = scope_kind
    sites = ','.join(d.meta.get('sites') or [])
    return (f'{d.path}\t{"일반" if kind == "general" else (cu or "범위 없음")}\t{d.meta.get("type", "")}\t{d.title}\t'
            f'{d.meta.get("summary", "")}\t{sites}\t{d.meta.get("status", "")}')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd')
    ap.add_argument('root', nargs='?', default='-', help='위키 폴더(로컬). 생략하거나 - 이면 cs-agent.json 의 wiki_folder_id(드라이브)')
    ap.add_argument('doc', nargs='?')
    ap.add_argument('--sheet-json')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    scope = SC.current()
    if scope is not None:
        if a.cmd not in ('list', 'show', 'links'):
            print(f'오류: 범위({scope or "일반"})가 걸린 질문에서는 「{a.cmd}」 를 하지 않아요 — CS 담당이 이 맥에서', file=sys.stderr)
            return 3
        if a.root != '-':
            print('오류: 범위가 걸린 질문에서는 설정된 위키만 읽어요(폴더를 따로 줄 수 없어요)', file=sys.stderr)
            return 3
    store = drive_store() if a.root == '-' else LocalWikiStore(a.root)
    if a.root == '-' and a.cmd in ('init', 'seed', 'build') and not os.environ.get('CS_WIKI_ROOT'):
        print('오류: 드라이브 위키에는 init · seed · build 를 이 도구로 하지 않습니다(읽기 점검만)', file=sys.stderr)
        return 2
    sites, ids, rows = sheet_info(a.sheet_json)
    index = sheet_index(a.sheet_json)
    if a.cmd in ('init', 'seed'):
        if a.cmd == 'seed':
            if store.list_paths():
                print('오류: 폴더가 비어 있지 않아 예제를 복사하지 않습니다', file=sys.stderr)
                return 1
            shutil.copytree(os.path.join(ROOT, 'seed', 'wiki'), a.root, dirs_exist_ok=True)
        else:
            W.init_folders(store)
        print('바뀐 것:', IDX.rebuild(store, 'wiki.py', rows, sheet_index=index) or '없음')
    elif a.cmd == 'build':
        print('바뀐 것:', IDX.rebuild(store, 'wiki.py', rows, sheet_index=index) or '없음')
    elif a.cmd == 'lint':
        r = LINT.lint(store, sites, ids, sheet_index=index)
        if a.json:
            print(json.dumps(r, ensure_ascii=False, indent=1))
        else:
            for i in r['errors'] + r['warnings']:
                print(f'[{"오류" if i["level"] == "error" else "주의"}] {i["path"]}: {i["why"]}')
            for s in r['skipped']:
                print(f'[건너뜀] {s} (판단 함수 없음)')
            print('이상 없음' if r['ok'] else f'오류 {len(r["errors"])}건')
        return 0 if r['ok'] else 1
    elif a.cmd == 'list':
        docs = [d for d in W.load_docs(store, include_inbox=True) if not d.error and SC.visible(d.path, d.meta, scope)]
        print(f'(범위: {"전체 — 이 맥의 CS 담당" if scope is None else ("고객 " + scope + " 전용 + 일반" if scope else "일반만")})')
        print('경로\t범위\t종류\t제목\t요약\t사이트\t상태')
        for d in docs:
            print(_doc_line(d, SC.doc_scope(d.path, d.meta)))
    elif a.cmd in ('show', 'links'):
        if not a.doc:
            print('오류: 문서 경로가 필요해요', file=sys.stderr)
            return 2
        if not store.exists(a.doc):
            print(f'오류: 없는 문서예요: {a.doc}', file=sys.stderr)
            return 1
        d = W.load_doc(store, a.doc)
        if not SC.visible(d.path, d.meta, scope):
            print(f'오류(범위): 「{a.doc}」 는 이 질문의 범위({scope or "일반"}) 밖이에요 — 다른 고객사 문서는 쓰지 않아요', file=sys.stderr)
            return 3
        if a.cmd == 'show':
            text, _ = store.read(a.doc)
            print(text)
        else:
            for p, raw, kind, rel in collect_links(d):
                if p is not None and scope is not None and store.exists(p) and not SC.visible(p, W.load_doc(store, p).meta, scope):
                    continue                      # 범위 밖 문서로 가는 링크는 보이지 않는다
                print(f'{kind}\t{rel}\t{raw}\t→ {p}')
    else:
        print(f'모르는 명령: {a.cmd}', file=sys.stderr)
        return 2
    return 0


def sheet_index(path):
    if not path:
        return None
    d = json.load(open(path, encoding='utf-8'))
    return SC.SheetIndex(d)


if __name__ == '__main__':
    sys.exit(main())
