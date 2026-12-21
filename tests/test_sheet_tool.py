import pytest

from cscore import schema as S
from cscore.sheet import PermissionDenied, SheetError, SheetTool, WriteVerifyError, support_fp

SUP = {'사이트ID': 'ST-0003', '날짜': '2026-12-21', '증상': '4.3 올리다 마이그레이션이 멈춤', '원인': '연동 배치가 work_order 를 잡고 있음',
       '조치': '배치를 멈추고 다시 실행', '올리기 전 판': '4.2', '올린 판': '4.3', '출처': '전화', '접수자': '예제 CS'}


def test_add_site_assigns_next_id_and_logs(tool, api):
    r = tool.add('사이트', {'고객ID': 'CU-0102', '사이트명': '다라물산 김해 2공장(가상)', '제품': '벼리 MES(가상)', '설치 판': '4.2'})
    assert r['id'] == 'ST-0004' and not r['warnings']
    log = api.books[tool.sid]['tabs']['변경기록']['rows'][-1]
    assert log[1] == '담당' and log[2] == '사이트' and 'ST-0004' in log[4]
    # 등록일 · 수정일 자동
    row = tool.read('사이트', where={'사이트ID': 'ST-0004'})[0][1]
    assert row['등록일'] == '2026-12-21'


def test_customer_one_to_many_sites(tool):
    tool.add('사이트', {'고객ID': 'CU-0101', '사이트명': '가나정밀 창원 3공장(가상)', '설치 판': '4.1'})
    rows = tool.read('사이트', where={'고객ID': 'CU-0101'})
    assert [r['사이트ID'] for _, r in rows] == ['ST-0001', 'ST-0002', 'ST-0004']


def test_missing_customer_warns_but_writes(tool):
    r = tool.add('사이트', {'고객ID': 'CU-9999', '사이트명': '없는 고객(가상)', '설치 판': '9.9'})
    assert any('연결 끊김' in w for w in r['warnings']) and any('릴리즈 연결 없음' in w for w in r['warnings'])
    assert r['row']                                              # 막지 않고 썼다
    rep = tool.check()
    assert not rep['ok'] and any('CU-9999' in e['why'] for e in rep['errors'])


def test_support_add_verified_and_defaults(tool):
    r = tool.add('지원이력', SUP)
    assert r['id'] == 'SP-0003' and not r['duplicate']
    row = tool.read('지원이력', where={'지원ID': 'SP-0003'})[0][1]
    assert row['상태'] == '확인됨' and row['처리상태'] == '접수'
    assert row['지문'] == support_fp('ST-0003', '2026-12-21', SUP['증상'], SUP['조치'], '')


def test_same_fingerprint_written_once(tool, api):
    a = tool.add('지원이력', SUP)
    n = len(api.books[tool.sid]['tabs']['지원이력']['rows'])
    b = tool.add('지원이력', dict(SUP, 증상='  4.3 올리다 마이그레이션이  멈춤 '))   # 공백만 다름 → 같은 지문
    assert b['duplicate'] and b['id'] == a['id']
    assert len(api.books[tool.sid]['tabs']['지원이력']['rows']) == n


def test_correction_memo_has_distinct_fingerprint(tool):
    a = tool.add('지원이력', SUP)
    b = tool.add('지원이력', dict(SUP, **{'정정 대상': a['id']}))
    assert not b['duplicate'] and b['id'] != a['id']


def test_support_needs_source_and_valid_dropdown(tool):
    with pytest.raises(SheetError):
        tool.add('지원이력', {k: v for k, v in SUP.items() if k != '출처'})
    with pytest.raises(SheetError):
        tool.add('지원이력', dict(SUP, 출처='텔레파시'))


def test_id_column_not_writable_directly(tool):
    with pytest.raises(SheetError):
        tool.add('지원이력', dict(SUP, 지원ID='SP-0099'))


def test_write_not_confirmed_when_readback_differs(tool, api, monkeypatch):
    real = api.values_append

    def lossy(sid, tab, rows):
        n = real(sid, tab, rows)
        api.books[sid]['tabs'][tab]['rows'][n - 1][3] = '잘림'
        return n
    monkeypatch.setattr(api, 'values_append', lossy)
    with pytest.raises(WriteVerifyError):
        tool.add('지원이력', SUP)


def test_cancel_keeps_row_and_hides_from_default_read(tool):
    tool.cancel('지원이력', 2)
    assert 'SP-0001' not in [r['지원ID'] for _, r in tool.read('지원이력')]
    all_rows = tool.read('지원이력', include_cancelled=True)
    assert {r['지원ID']: r['상태'] for _, r in all_rows}['SP-0001'] == '취소됨'


def test_delete_is_refused(tool):
    with pytest.raises(PermissionDenied):
        tool.delete('지원이력', 2)


def test_update_logs_previous_value_and_keeps_id(tool, api):
    tool.update('지원이력', 2, {'처리상태': '보류'})
    log = api.books[tool.sid]['tabs']['변경기록']['rows'][-1]
    assert log[3] == 2 and '처리상태=보류' in log[4] and '처리상태=해결' in log[5]
    with pytest.raises(SheetError):
        tool.update('지원이력', 2, {'지원ID': 'SP-0050'})


def test_update_changing_symptom_refreshes_fingerprint(tool):
    old = tool.read('지원이력')[0][1]['지문']
    tool.update('지원이력', 2, {'조치': '다른 조치'})
    assert tool.read('지원이력')[0][1]['지문'] != old


def test_mirror_tabs_are_not_hand_edited(tool):
    with pytest.raises(PermissionDenied):
        tool.add('고객거울', {'고객ID': 'CU-0200', '고객명': 'x'})
    with pytest.raises(PermissionDenied):
        tool.update('고객거울', 2, {'고객명': '바꿈'})


# ---------- 원격(덧붙이기만) ----------
def test_remote_can_only_append_to_intake_and_question(remote, api):
    r = remote.add('접수함', {'사이트ID': 'ST-0003', '날짜': '2026-12-21', '증상': '증상', '조치': '조치', '접수자': '현장 김'})
    row = remote.read('접수함')[0][1]
    assert row['출처'] == '원격' and row['접수자'] == '현장 김' and row['지문'] and row['접수시각'].startswith('2026-12-21')
    # 원격은 변경기록을 쓰지 못한다(CS 가 처리할 때 남김)
    assert len(api.books[remote.sid]['tabs']['변경기록']['rows']) == 1
    for tab in ('지원이력', '사이트', '고객거울', '변경기록', '설정'):
        with pytest.raises(PermissionDenied):
            remote.add(tab, {'사이트ID': 'ST-0003'})


def test_remote_cannot_update_or_cancel_or_delete(remote):
    for call in (lambda: remote.update('지원이력', 2, {'처리상태': '보류'}), lambda: remote.cancel('지원이력', 2),
                 lambda: remote.delete('지원이력', 2)):
        with pytest.raises(PermissionDenied):
            call()


def test_remote_cannot_forge_source_or_write_processed_columns(remote):
    base = {'사이트ID': 'ST-0003', '접수자': '현장 김', '증상': 'x', '조치': 'y'}
    with pytest.raises(PermissionDenied):
        remote.add('접수함', dict(base, 처리='처리됨'))
    r = remote.add('접수함', dict(base, 출처='현장'))      # 출처는 덮어써서 항상 원격
    assert remote.read('접수함')[0][1]['출처'] == '원격'


def test_remote_requires_who_and_daily_limit(api, seeded, clock):
    t = SheetTool(api, seeded, mode='remote_append', clock=clock, daily_limit=2)
    with pytest.raises(SheetError):
        t.add('접수함', {'사이트ID': 'ST-0003', '증상': 'x'})
    for i in range(2):
        t.add('접수함', {'사이트ID': 'ST-0003', '접수자': '현장 김', '증상': f'증상{i}'})
    with pytest.raises(PermissionDenied):
        t.add('접수함', {'사이트ID': 'ST-0003', '접수자': '현장 김', '증상': '세 번째'})
    t.add('접수함', {'사이트ID': 'ST-0003', '접수자': '현장 박', '증상': '다른 사람은 가능'})


def test_remote_question_append_gets_id(remote):
    r = remote.add('질문', {'접수자': '현장 김', '출처': 'ai-cto', '등급': '현장', '질문': 'ST-0003 4.2→4.3 걸리는 것?'})
    assert r['id'] == 'Q-0001'
    with pytest.raises(PermissionDenied):
        remote.add('질문', {'접수자': '현장 김', '상태': '답함', '답': '내가 답함'})        # 응답 칸은 쓰지 못함


# ---------- 점검 ----------
def test_check_reports_dangling_and_duplicates_without_writing(tool, api):
    t = api.books[tool.sid]['tabs']
    t['지원이력']['rows'].append(list(t['지원이력']['rows'][1]))                       # 같은 행 복사 → 중복 ID · 중복 지문
    t['커스터마이징']['rows'].append(['CZ-0002', 'ST-7777'] + [''] * 7)               # 없는 사이트
    t['사이트']['rows'][3][4] = '8.8'                                                # 거울에 없는 판
    before = len(api.writes())
    rep = tool.check()
    assert len(api.writes()) == before                                               # 읽기만
    whys = ' / '.join(e['why'] for e in rep['errors'])
    assert '중복 ID SP-0001' in whys and 'ST-7777' in whys and '8.8' in whys and '같은 지문' in whys
    assert all('row' in e and e['why'] for e in rep['errors'])
    assert not rep['ok']


def test_check_wiki_links(tool):
    seen = {'customers/CU-0101/sites/ST-0001.md', 'customers/CU-0101/sites/ST-0002.md', 'customers/CU-0102/sites/ST-0003.md',
            'customers/CU-0102/cases/case-st0003-index-rebuild.md', 'customers/CU-0101/cases/case-st0001-backup-disk.md',
            'customers/CU-0101/integrations/st0001-erp-sync.md', 'customers/CU-0102/integrations/st0003-erp-api.md'}
    rep = tool.check(wiki_exists=lambda p: p in seen)
    assert not rep['errors']
    rep = tool.check(wiki_exists=lambda p: False)
    assert any('위키 문서' in e['why'] for e in rep['errors'])


def test_check_sharing_settings(tool, api):
    api.permissions[tool.sid] = [
        {'emailAddress': 'cs-bot@example.test', 'role': 'writer', 'type': 'user'},
        {'emailAddress': 'kim@company.test', 'role': 'reader', 'type': 'user'},
        {'emailAddress': 'outsider@gmail.test', 'role': 'reader', 'type': 'user'}]
    api.restrictions[tool.sid] = {'domainUsersOnly': True, 'sharingFoldersRequiresOrganizerPermission': False}
    rep = tool.check(company_domain='company.test', allowed_external=['cs-bot@example.test'])
    whys = [e['why'] for e in rep['errors']]
    assert any('outsider@gmail.test' in w for w in whys)
    assert not any('cs-bot' in w for w in whys)                    # 서비스 계정 예외
    assert any('편집자의 공유 변경 금지' in w for w in whys)
    assert not any('회사 밖 공유 금지' in w for w in whys)
    api.permissions[tool.sid].append({'type': 'anyone', 'role': 'reader'})
    assert any('누구나' in e['why'] for e in tool.check(company_domain='company.test')['errors'])


def test_cli_roundtrip(api, seeded, capsys, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location('cs_sheet_cli', __import__('conftest').ROOT / 'tools' / 'sheet.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main(['read', '지원이력', '--sheet', seeded, '--where', '사이트ID=ST-0003'], api=api) == 0
    assert 'SP-0001' in capsys.readouterr().out
    assert mod.main(['plan', '--sheet', seeded], api=api) == 0
    assert mod.main(['check', '--sheet', seeded], api=api) == 0
    assert mod.main(['update', '지원이력', '2', '{"지원ID": "x"}', '--sheet', seeded], api=api) == 1
