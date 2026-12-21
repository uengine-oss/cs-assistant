#!/usr/bin/env python3
"""Local CS lookup. --refresh updates the private cache. --query emits candidates only."""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cscore import config, scope, site_directory as directory
from cscore.google import GoogleSheets
from cscore.sheet import SheetTool


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh', action='store_true')
    parser.add_argument('--query')
    parser.add_argument('question', nargs='?')
    args = parser.parse_args(argv)
    question = args.query or args.question
    if question == "-":
        question = sys.stdin.read(4001).strip()
    if not args.refresh and not question:
        parser.error('검색할 질문 또는 --refresh를 지정하세요.')
    try:
        if os.getenv('CS_SHEET_MODE', 'local') != 'local':
            raise PermissionError()
        if args.refresh:
            cfg = config.load(required=True)
            if cfg.get('workspace') != 'company' or scope.current() is not None or not cfg.get('sheet_id'):
                raise PermissionError()
            entries = directory.refresh(SheetTool(GoogleSheets(), cfg['sheet_id']))
        else:
            entries = directory.load()
        result = directory.search(entries, question) if question else {'count':len(entries)}
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception:
        print('사이트 목록을 확인할 수 없습니다. CS 담당자가 권한과 동기화 상태를 확인하세요.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
