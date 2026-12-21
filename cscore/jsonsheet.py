"""읽기 전용 시트 — JSON 파일 {탭: [행 dict]} 을 시트 API 처럼 읽는다(평가 묶음 · 로컬 계획). 쓰기는 모두 거절한다.

`tools/sheet.py` 는 환경 변수 CS_SHEET_FILE 이 있으면 구글 대신 이것을 쓴다 — 실제 모델 평가(eval_scope.py)가 구글 없이
모델의 도구 호출을 가상 데이터로 돌릴 때 쓴다. 칸 순서는 schema.TABS 를 따른다.
"""
from __future__ import annotations

import json

from . import schema as S
from .sheet import SheetError


class ReadOnlySheet(SheetError):
    pass


class JsonSheets:
    def __init__(self, path):
        with open(path, encoding='utf-8') as f:
            self.data = json.load(f)

    def values_get(self, sid, tab):
        rows = self.data.get(tab)
        head = S.TABS.get(tab)
        if rows is None:
            return [list(head)] if head else []
        head = head or list(rows[0].keys()) if rows else (head or [])
        return [list(head)] + [[r.get(h, '') for h in head] for r in rows]

    def _deny(self, *a, **k):
        raise ReadOnlySheet('읽기 전용 시트(JSON 파일)예요 — 쓰지 않아요')

    values_append = values_set = values_clear = batch_update = create_spreadsheet = _deny

    def get_meta(self, sid):
        return {'title': 'json', 'sheets': [{'title': t, 'sheetId': i, 'rowCount': len(v) + 1, 'frozen': 1, 'protectedRanges': [], 'validations': []}
                                            for i, (t, v) in enumerate(self.data.items())]}

    def permissions_list(self, file_id):
        return []

    def drive_restrictions(self, file_id):
        return None
