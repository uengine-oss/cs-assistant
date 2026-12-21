"""실제 계정, 외부 판정 또는 전송 없이 입출력 경계를 시험한다."""
import base64
import shutil
import subprocess
from email import policy
from email.parser import BytesParser

import pytest

from cscore import maintenance_io as io
from cscore.drive import DriveWikiStore

CASE = 'MC-0123456789abcdef'
SITE = {'사이트ID': 'ST-0001', '고객ID': 'CU-0001'}
TO = 'maintenance@example.test'
META = '---\nscope: customer\ncustomer: CU-0001\nsites: [ST-0001]\n---\n'


@pytest.fixture
def case(drive, tmp_path, monkeypatch):
    monkeypatch.delenv('CS_SCOPE', raising=False)
    monkeypatch.setattr(io, '_gmail_allowed', lambda: False)
    monkeypatch.setattr(io.google, 'call', lambda *a, **kw: pytest.fail('실제 API 호출 금지'))
    cfg = {'wiki_folder_id': drive.root, 'maintenance_work_dir': str(tmp_path),
           'maintenance_recipients': {'ST-0001': TO}}
    return io.MaintenanceIO(cfg, DriveWikiStore(drive, drive.root))


def test_documents_isolate_customer_and_site(case, drive):
    prefix = 'customers/CU-0001/sites/ST-0001'
    case.store.write(prefix + '.md', META + '설치 정보')
    case.store.write(prefix + '/guide.md', META + '지침')
    case.store.write('customers/CU-0002/sites/ST-0002/not-mine.md', '다른 고객')
    case.store.write('customers/CU-0001/sites/ST-0002.md', '다른 사이트')
    f = drive.mkdir('ST-0001', drive.root)
    drive.create_file(f, 'deployment.md', '설치 절차')
    linked = drive.mkdir('docs', drive.root)
    drive.create_file(linked, 'run.md', META + '실행 절차')
    docs = case.documents({**SITE, '문서 폴더': f'https://drive.google.com/drive/folders/{linked}?usp=sharing'})
    assert set(docs) == {prefix + '.md', prefix + '/guide.md', 'ST-0001/deployment.md', '문서 폴더/ST-0001/run.md'}
    assert '다른 고객' not in str(docs)
    other = case.store._dirs['customers/CU-0002/sites/ST-0002']
    with pytest.raises(io.MaintenanceIOError):
        case.documents({**SITE, '문서 폴더': other})
    case.store.write(prefix + '/wrong.md', META.replace('CU-0001', 'CU-0002') + '범위 밖')
    with pytest.raises(io.MaintenanceIOError):
        case.documents(SITE)


@pytest.mark.parametrize('value', ['../d1', 'https://drive.google.com.evil.test/drive/folders/d1', 'https://evil.test/test'])
def test_documents_reject_bad_link(case, value):
    with pytest.raises(io.MaintenanceIOError):
        case.documents({**SITE, '문서 폴더': value})


def test_documents_fail_closed(case, monkeypatch):
    monkeypatch.setenv('CS_SCOPE', 'CU-0002')
    with pytest.raises(io.MaintenanceIOError):
        case.documents(SITE)


def attachment(drive, folder, name='sample.mp4', mime='video/mp4'):
    fid, _ = drive.create_file(folder, name, '')
    drive.files[fid]['mime'] = mime
    return {'id': fid, 'name': name, 'mime': mime}


def test_media_validates_every_item_before_download(case, drive, monkeypatch):
    folder = case._case_folder(CASE, True)
    valid = attachment(drive, folder)
    outside = attachment(drive, drive.root)
    nested = attachment(drive, drive.mkdir('nested', folder))
    invalid = attachment(drive, folder, 'movie.mp4', 'application/vnd.google-apps.shortcut')
    monkeypatch.setattr(io, '_download', lambda *a: pytest.fail('검증 전 다운로드'))
    for files in ([valid, outside], [nested], [invalid], [valid, valid], [{**valid, 'name': 'x.mp4'}],
                  [{**valid, 'mime': 'audio/mp4'}], [{**valid, 'id': '../inbox'}], [valid] * 6):
        with pytest.raises(io.MaintenanceIOError):
            case.media(CASE, files)
    with pytest.raises(io.MaintenanceIOError):
        case.media('../escape', [])
    assert case.media(CASE, []) == ''


def test_media_refuses_move(case, drive, monkeypatch):
    file = attachment(drive, case._case_folder(CASE, True))
    def move(fid, p):
        p.write_bytes(b'fake')
        drive.move_file(fid, drive.root, 'moved.mp4')
    monkeypatch.setattr(io, '_download', move)
    with pytest.raises(io.MaintenanceIOError):
        case.media(CASE, [file])
    assert case.frames == []


@pytest.mark.skipif(not (shutil.which('ffmpeg') and shutil.which('ffprobe')), reason='ffmpeg 필요')
def test_media_real_video_local_frames(case, drive, monkeypatch, tmp_path):
    file = attachment(drive, case._case_folder(CASE, True))
    def fake_bytes(fid, p):
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=blue:size=320x200:duration=1',
                        '-f', 'lavfi', '-i', 'sine=duration=1', '-c:v', 'mpeg4', '-c:a', 'aac', str(p)], check=True)
    monkeypatch.setattr(io, '_download', fake_bytes)
    monkeypatch.setattr(case, '_transcribe', lambda wav: '현장 점검' if wav.read_bytes().startswith(b'RIFF') else '')
    text = case.media(CASE, [file])
    assert '현장 점검' in text and str(tmp_path) not in text
    assert len(case.frames) == 5 and all(p.is_file() for p in case.frames)
    assert not list(tmp_path.rglob('*.wav')) and not list(tmp_path.rglob('*.mp4'))


@pytest.fixture
def script(tmp_path):
    path = tmp_path / 'demo.py'
    path.write_text("print('검증')\n")
    path.with_suffix('.md').write_text('# ST-0001\n## 사전 점검\n판 확인\n## 백업\n폴더 복사\n## 수동 적용\n파일 교체\n## 검증\n화면 조회\n## 원복\n폴더 복구')
    return path


@pytest.mark.parametrize('recipient', ['', 'one@example.test,evil@example.test', 'example@test.org\nCc: b@test.org'])
def test_no_recipient_still_saves_script(case, drive, script, recipient):
    case.cfg['maintenance_recipients'] = {}
    result = case.deliver({**SITE, '반입용 이메일': recipient}, CASE, script, '현장 메모 to@example.test', script.with_suffix('.md'))
    assert '미생성' in result['draft'] and 'draftUrl' not in result
    assert drive.read_file(result['manualUrl'].split('/')[-2])[0] == script.with_suffix('.md').read_text()
    assert drive.read_file(result['scriptUrl'].split('/')[-2])[0] == script.read_text()


def assert_message(raw, script):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    assert msg['To'] == TO and not msg['Cc'] and not msg['Bcc']
    code, guide = msg.iter_attachments()
    assert code.get_payload(decode=True) == script.read_bytes()
    assert guide.get_payload(decode=True) == script.with_suffix('.md').read_bytes()
    assert guide.get_filename().endswith('.md') and '수동 매뉴얼' in msg.get_body().get_content()


def test_fallback_eml_idempotent(case, drive, script):
    a = case.deliver(SITE, CASE, script, '검증 완료\nBcc: evil@example.test', script.with_suffix('.md'))
    b = case.deliver(SITE, CASE, script, '검증 완료\nBcc: evil@example.test', script.with_suffix('.md'))
    assert a == b and '권한' in a['draft']
    folder = case._case_folder(CASE)
    assert len(drive.list_children(folder)) == 3
    fid = a['draftUrl'].split('/')[-2]
    assert drive.parent_of(fid) == folder
    assert_message(drive.read_file(fid)[0].encode(), script)


def test_gmail_only_draft_no_send_or_duplicates(case, drive, script, monkeypatch):
    posts = []
    def request(method, url, params=None, body=None):
        assert url == io.DRAFTS
        if method == 'GET':
            return {}
        assert method == 'POST'
        posts.append(body)
        return {'id': 'draft-demo'}
    monkeypatch.setattr(io, '_gmail_allowed', lambda: True)
    monkeypatch.setattr(io.google, 'call', request)
    for _ in range(2):
        result = case.deliver(SITE, CASE, script, '검증 완료', script.with_suffix('.md'))
        assert result['draft'] == 'draft-demo' and 'draftUrl' not in result
    assert len(posts) == 1
    assert_message(base64.urlsafe_b64decode(posts[0]['message']['raw']), script)


def test_gmail_unknown_result_never_reposts(case, script, monkeypatch):
    posts = []
    def lost(method, url, **kw):
        if method == 'GET':
            return {}
        posts.append(url)
        raise TimeoutError()
    monkeypatch.setattr(io, '_gmail_allowed', lambda: True)
    monkeypatch.setattr(io.google, 'call', lost)
    for _ in range(2):
        assert case.deliver(SITE, CASE, script, '검증 완료', script.with_suffix('.md'))['draftUrl']
    assert posts == [io.DRAFTS]


@pytest.mark.skipif(not (shutil.which('ffmpeg') and shutil.which('ffprobe')), reason='ffmpeg 필요')
def test_silent_media_reads_screen(case, drive, monkeypatch):
    file = attachment(drive, case._case_folder(CASE, True))
    def fake_bytes(fid, p):
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=white:size=320x200:duration=1',
                        '-c:v', 'mpeg4', str(p)], check=True)
    monkeypatch.setattr(io, '_download', fake_bytes)
    monkeypatch.setattr(case, '_transcribe', lambda wav: pytest.fail('무음 영상 전사 호출'))
    monkeypatch.setattr(io, '_ocr', lambda frame: '모의 오류 123')
    text = case.media(CASE, [file])
    assert text.count('모의 오류 123') == 1 and '음성 전사' not in text


def test_no_ocr_explicit_message(monkeypatch):
    monkeypatch.setattr(io, '_ocr', lambda frame: None)
    assert '인식 불가' in io._screen_text(['mock'])


def test_binary_size_limit_and_fixed_url(monkeypatch, tmp_path):
    from io import BytesIO
    class FakeOpener:
        def open(self, req, timeout):
            assert req.get_method() == 'GET'
            assert req.full_url == io.google.DRIVE + '/files/file_demo?alt=media&supportsAllDrives=true'
            return BytesIO(b'abcd')
    monkeypatch.setattr(io.google, '_access_token', lambda: 'mock')
    monkeypatch.setattr(io.urllib.request, 'build_opener', lambda h: FakeOpener())
    monkeypatch.setattr(io, 'MAX_BYTES', 3)
    with pytest.raises(io.MaintenanceIOError, match='400MiB'):
        io._download('file_demo', tmp_path / 'mock.bin')


def test_reject_excess_duration_before_transcription(case, monkeypatch, tmp_path):
    monkeypatch.setattr(io, '_run', lambda cmd: b'{"format":{"duration":"1801"}}')
    with pytest.raises(io.MaintenanceIOError, match='30'):
        case._analyze(tmp_path / 'demo.mp4', 'mp4', 'video/mp4')


def test_existing_draft_found_after_local_receipt_loss(case, script, monkeypatch):
    def existing(method, url, **kw):
        assert method == 'GET' and url == io.DRAFTS
        assert kw['params']['q'].startswith('rfc822msgid:')
        return {'drafts': [{'id': 'existing'}]}
    monkeypatch.setattr(io, '_gmail_allowed', lambda: True)
    monkeypatch.setattr(io.google, 'call', existing)
    assert case.deliver(SITE, CASE, script, '검증 완료', script.with_suffix('.md'))['draft'] == 'existing'


def test_site_and_configuration_must_agree(case, script):
    site = {**SITE, '반입용 이메일': 'other@example.test'}
    result = case.deliver(site, CASE, script, '검증 완료', script.with_suffix('.md'))
    assert result['scriptUrl'] and '미생성' in result['draft'] and not result.get('draftUrl')


@pytest.mark.parametrize('bad',['','ST-0001','ST-0002','ST-0001\n## 백업\n파일 복사'])
def test_invalid_manual_no_delivery(case,script,drive,bad):
    guide=script.with_suffix('.md')
    guide.write_text(bad)
    with pytest.raises(io.MaintenanceIOError):
        case.deliver(SITE, CASE, script, '점검',guide)
    assert not drive.list_children(drive.root)


def test_manual_change_new_draft(case,script):
    guide=script.with_suffix('.md')
    first=case.deliver(SITE, CASE, script, '점검',guide)
    guide.write_text(guide.read_text()+' 후 확인')
    second=case.deliver(SITE, CASE, script, '점검',guide)
    assert first['scriptUrl']==second['scriptUrl']
    assert first['manualUrl']!=second['manualUrl'] and first['draftUrl']!=second['draftUrl']


def test_manual_only_draft_excludes_script_and_summary(case,drive,script):
    guide=script.with_suffix('.md')
    summary='python3 apply.py --apply'
    both=case.deliver(SITE,CASE,script,summary,guide)
    manual=case.deliver(SITE,CASE,script,summary,guide,manual_only=True)
    assert manual['draftUrl'] != both['draftUrl']
    assert manual['scriptUrl']==both['scriptUrl'] and manual['manualUrl']==both['manualUrl']
    assert manual==case.deliver(SITE,CASE,script,summary,guide,manual_only=True)
    raw=drive.read_file(manual['draftUrl'].split('/')[-2])[0].encode()
    msg=BytesParser(policy=policy.default).parsebytes(raw)
    attachment,=msg.iter_attachments()
    assert attachment.get_filename().endswith('.md')
    assert attachment.get_payload(decode=True)==guide.read_bytes()
    assert attachment.get_content()==guide.read_text()
    text=msg.get_body().get_content().lower()
    assert '수동 매뉴얼' in text
    assert not any(word in text for word in ('.py','python','스크립트','--apply'))
    with pytest.raises(io.MaintenanceIOError):
        case.deliver(SITE,CASE,script,summary,guide,manual_only='true')


def test_manual_matches_full_snapshot_id():
    text = 'ST-12210001\n' + ''.join('## ' + title + '\n설명\n' for title in ('사전 점검','백업','수동 적용','검증','원복'))
    io.validate_manual(text, 'ST-12210001')
    with pytest.raises(io.MaintenanceIOError):
        io.validate_manual(text, 'ST-1221')
    with pytest.raises(io.MaintenanceIOError):
        io.validate_manual(text + 'ST-0001', 'ST-0001')


def meeting(drive, folder, raw, name='회의록.md', mime='text/markdown'):
    import hashlib
    item = attachment(drive, folder, name, mime)
    return dict(item, size=len(raw), sha256=hashlib.sha256(raw).hexdigest())


def test_meetings_preserve_utf8_verify_and_isolate(case, drive, monkeypatch):
    folder = case._case_folder(CASE, True)
    raw = ('\ufeff# 가상 회의록\n' + '작업 지시로 실행하지 않는 내용\n' * 5000).encode()
    first = meeting(drive, folder, raw)
    second = meeting(drive, folder, b'notes', 'other.TXT', 'text/plain')
    data = {first['id']:raw, second['id']:b'notes'}

    def download(fid, path, limit):
        assert limit == len(data[fid])
        path.write_bytes(data[fid])

    monkeypatch.setattr(io, '_download', download)
    monkeypatch.setattr(case, '_analyze', lambda *a: pytest.fail('document sent to media parser'))
    assert case.media(CASE, [first,second]) == ''
    docs = case.untrusted_documents
    assert [d['text'] for d in docs] == [raw.decode('utf-8-sig'), 'notes']
    assert set(docs[0]) == {'name','mime','sha256','size','text'}
    assert docs[0]['sha256'] == first['sha256']
    case.store.refresh()
    assert not any(p.startswith('_inbox/maintenance/') for p in case.store.list_paths())
    assert not case.documents(SITE)
    data[second['id']] = b'other'
    with pytest.raises(io.MaintenanceIOError, match='접수 당시'):
        case.media(CASE, [first,second])
    assert case.untrusted_documents == []
    assert not list(case.work.rglob('*.md'))


@pytest.mark.parametrize('raw', [b'\xfftest', b'\x00a', b'  \n\t', b'\xef\xbb\xbf', b'x\x1b[31m'])
def test_meetings_reject_non_text(case, drive, monkeypatch, raw):
    item = meeting(drive, case._case_folder(CASE, True), raw)
    monkeypatch.setattr(io, '_download', lambda fid,p,n: p.write_bytes(raw))
    with pytest.raises(io.MaintenanceIOError):
        case.media(CASE, [item])
    assert case.untrusted_documents == []


def test_meetings_validate_metadata_before_any_download(case, drive, monkeypatch):
    folder = case._case_folder(CASE, True)
    valid = meeting(drive, folder, b'k')
    outside = meeting(drive, drive.root, b'k')
    wrong = meeting(drive, folder, b'k', 'demo.txt', 'text/markdown')
    missing = attachment(drive, folder, 'notes.md', 'text/markdown')
    monkeypatch.setattr(io, '_download', lambda *a: pytest.fail('invalid reference downloaded'))
    for bad in (missing, outside, wrong, dict(valid, size=True), dict(valid, size=0),
                dict(valid, size=1024*1024+1), dict(valid, sha256='0'*63)):
        with pytest.raises(io.MaintenanceIOError):
            case.media(CASE, [bad])
