"""현장 유지보수의 사이트 자료, 사건별 녹화, 반입 스크립트와 메일 초안. 발송·공유 API는 쓰지 않는다."""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import math
import re
import subprocess
import tempfile
import urllib.request
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path
from urllib.parse import urlsplit

from . import config, frontmatter, google, scope, shapes
from .drive import FOLDER, GoogleDrive

MAX_BYTES = 400 * 1024 * 1024
MAX_FILES = 5
MAX_DOCUMENT_BYTES = 1024 * 1024
DOCUMENTS = {'md': 'text/markdown', 'txt': 'text/plain'}
MAX_SECONDS = 1800
DRAFTS = 'https://gmail.googleapis.com/gmail/v1/users/me/drafts'
# 파일 이름으로 디먹서를 고정한다. 재생 목록이나 외부 URL은 입력으로 사용하지 않는다.
FORMATS = {
    'mp4': ('mov', 'video/mp4'), 'mov': ('mov', 'video/quicktime'),
    'webm': ('matroska', 'video/webm', 'audio/webm'),
    'm4a': ('mov', 'audio/mp4', 'audio/x-m4a', 'audio/m4a'),
    'mp3': ('mp3', 'audio/mpeg', 'audio/mp3'), 'wav': ('wav', 'audio/wav', 'audio/x-wav'),
    'ogg': ('ogg', 'audio/ogg', 'application/ogg'),
}


class MaintenanceIOError(RuntimeError):
    pass


def _require(ok, message):
    if not ok:
        raise MaintenanceIOError(message)


def _id(value):
    _require(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,200}', value), 'Drive 파일 ID를 확인하세요.')
    return value


def _site(row):
    sid, cu = (str(row.get(k) or '').strip() for k in ('사이트ID', '고객ID'))
    _require(re.fullmatch('ST-[0-9]{4}', sid) and re.fullmatch('CU-[0-9]{4}', cu)
             and scope.current() in (None, cu), '사이트와 고객 범위를 확인하세요.')
    return sid, cu


def validate_manual(text, sid):
    """Validate structure and site binding. The operator reviews the actual steps."""
    _require(isinstance(text, str) and 0 < len(text.encode('utf-8')) <= 2_000_000
             and '\x00' not in text and not shapes.findings(text), '수동 매뉴얼의 내용과 크기를 확인하세요.')
    _require(re.fullmatch(r'ST-[0-9]{4,12}', sid) and set(re.findall(r'ST-[0-9]+', text)) == {sid}, '수동 매뉴얼의 대상 사이트를 확인하세요.')
    blocks = re.split(r'^#{1,6}[ \t]+', text, flags=re.M)[1:]
    sections = [block.partition('\n') for block in blocks]
    for title in ('사전 점검', '백업', '수동 적용', '검증', '원복'):
        _require(any(title in heading and body.strip() for heading, _, body in sections),
                 '수동 매뉴얼의 필수 항목을 확인하세요. ' + title)


def _case(value):
    _require(isinstance(value, str) and re.fullmatch('MC-[a-f0-9]{16}', value), '잘못된 사건 ID입니다.')
    return value


def _folder_id(value):
    u = urlsplit(value)
    if u.scheme:
        _require(u.scheme == 'https' and u.netloc == 'drive.google.com'
                 and re.fullmatch(r'/drive/(?:u/[0-9]+/)?folders/[\w-]+/?', u.path), '사이트 문서 폴더 주소를 확인하세요.')
        value = u.path.rstrip('/').split('/')[-1]
    return _id(value)


def _download(fid, target, limit=None):
    url = f'{google.DRIVE}/files/{_id(fid)}?alt=media&supportsAllDrives=true'
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + google._access_token()})
    # 인증 헤더를 다른 호스트로 보내는 리디렉션도 허용하지 않는다.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    with urllib.request.build_opener(NoRedirect).open(req, timeout=90) as src, target.open('xb') as dst:
        while True:
            chunk = src.read(1024 * 1024)
            if not chunk:
                break
            _require(dst.tell() + len(chunk) <= MAX_BYTES, '첨부당 400MiB를 초과했습니다.')
            if limit is not None:
                _require(dst.tell() + len(chunk) <= limit, '회의록의 접수된 크기를 초과했습니다.')
            dst.write(chunk)


def _run(args, timeout=180):
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, check=True).stdout


def _ocr(frame):
    """내장 Vision 우선. 지원하지 않는 호스트에서는 설치된 로컬 Tesseract만 사용한다."""
    try:
        import Vision
        from Foundation import NSURL
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLanguages_(['ko-KR', 'en-US'])
        request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        request.setUsesCPUOnly_(True)
        image = Vision.VNImageRequestHandler.alloc().initWithURL_options_(NSURL.fileURLWithPath_(str(frame)), {})
        ok, _ = image.performRequests_error_([request], None)
        if ok:
            return '\n'.join(str(x.topCandidates_(1)[0].string()) for x in request.results() or [])
    except Exception:
        pass
    try:
        return _run(['tesseract', str(frame.resolve()), 'stdout', '-l', 'kor+eng', '--psm', '6'], 20).decode().strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None


def _screen_text(frames):
    seen = set()
    sections = []
    for i, frame in enumerate(frames, 1):
        value = _ocr(frame)
        if value is None:
            sections.append('화면 글자 인식 불가 · 로컬 Vision 또는 한국어 Tesseract 환경을 확인하세요.')
            break
        if value.strip() and value not in seen:
            sections.append(f'화면 {i} 글자\n{value[:600]}')
            seen.add(value)
    return '\n'.join(sections) or '주요 화면에서 읽을 수 있는 글자를 찾지 못했습니다.'


def _gmail_allowed():
    with open(google.TOKEN, encoding='utf-8') as f:
        t = json.load(f)
    scopes = t.get('scopes') or t.get('scope') or []
    return bool(set(scopes.split() if isinstance(scopes, str) else scopes) &
                {'https://www.googleapis.com/auth/gmail.compose', 'https://www.googleapis.com/auth/gmail.modify',
                 'https://mail.google.com/'})


class MaintenanceIO:
    def __init__(self, cfg, store):
        self.cfg, self.store = cfg, store
        self.api = getattr(store, 'api', None)
        self.root = cfg.get('wiki_folder_id')
        self.work = Path(cfg.get('maintenance_work_dir') or Path(config.ROOT) / 'out' / 'maintenance').resolve()
        self.frames = []
        self.untrusted_documents = []
        self._model = None

    def _children(self, parent):
        _require(self.api and self.root and self.root == self.store.root, 'CS 위키 Drive 설정을 확인하세요.')
        entries = self.api.list_children(_id(parent))
        _require(len(entries) < 1000, '폴더 항목이 너무 많아 파일 소속을 확인하지 못했습니다.')
        return entries

    def _folder(self, parts, create=False):
        parent = self.root
        for part in parts:
            hits = [x for x in self._children(parent) if x['name'] == part]
            if not hits:
                if not create:
                    return None
                parent = self.api.mkdir(part, parent)
                continue
            _require(len(hits) == 1 and hits[0]['mimeType'] == FOLDER, '사건 또는 사이트 폴더가 중복되거나 잘못됐습니다.')
            parent = _id(hits[0]['id'])
        return parent

    def _case_folder(self, case_id, create=False):
        fid = self._folder(('_inbox', 'maintenance', _case(case_id)), create)
        _require(fid, '사건 폴더가 보이지 않습니다. Drive 앱과 공유 권한을 확인하세요.')
        return fid

    def documents(self, site):
        sid, cu = _site(site)
        prefix = f'customers/{cu}/sites/{sid}'
        result = {}

        def add(path, text, wiki=False):
            _require(len(result) < 100 and len(text) <= 1_000_000, '사이트 자료의 문서 수 또는 크기를 확인하세요.')
            try:
                meta, _ = frontmatter.parse(text.lstrip('\ufeff'))
            except frontmatter.FrontmatterError:
                raise MaintenanceIOError('사이트 문서 앞머리를 확인하세요.') from None
            if wiki or meta is not None:
                _require(scope.meta_scope(meta) == ('customer', cu), '문서의 고객 범위가 사이트와 다릅니다.')
                sites = meta.get('sites') or []
                _require(not sites or sid in (sites if isinstance(sites, list) else [sites]), '문서의 사이트가 다릅니다.')
            _require(path not in result, '같은 경로에 문서가 둘 이상 있습니다.')
            result[path] = text

        if self.store:
            for path in self.store.list_paths():
                if path == prefix + '.md' or path.startswith(prefix + '/'):
                    _require('..' not in path.split('/') and '\\' not in path, '사이트 문서 경로 오류입니다.')
                    add(path, self.store.read(path)[0], wiki=True)

        def collect(fid, label, depth=0):
            _require(depth <= 6, '사이트 자료의 폴더 깊이를 확인하세요.')
            for entry in self._children(fid):
                name = entry['name']
                _require(name not in ('', '.', '..') and '/' not in name and '\\' not in name, '문서 이름을 확인하세요.')
                if entry['mimeType'] == FOLDER:
                    if name.startswith(('CU-', 'ST-')) and name not in (cu, sid):
                        continue
                    collect(entry['id'], label + '/' + name, depth + 1)
                elif name.lower().endswith('.md') and entry['mimeType'] in ('text/markdown', 'text/plain', 'text/x-markdown'):
                    add(label + '/' + name, self.api.read_file(_id(entry['id']))[0])

        if self.api:
            linked = str(site.get('문서 폴더') or '').strip()
            folder = self._folder((sid,))
            if folder:
                collect(folder, sid)
            if linked:
                fid = _folder_id(linked)
                if fid != folder and fid != self._folder(('customers', cu, 'sites', sid)):
                    # 시트 링크가 잘못돼 다른 고객의 폴더를 가리킬 때 그 아래의 파일은 읽지 않는다.
                    for path, known in getattr(self.store, '_dirs', {}).items():
                        if known != fid:
                            continue
                        parts = path.split('/')
                        if parts[0] == 'customers':
                            _require(path.startswith(prefix + '/'), '문서 폴더가 해당 고객의 사이트 밖에 있습니다.')
                        _require(parts[0] not in ('_inbox', 'general') and
                                 not any(re.fullmatch('ST-[0-9]{4}', part) and part != sid for part in parts),
                                 '다른 사이트의 문서 폴더입니다.')
                    _require(fid != self.root, '문서 폴더는 사이트 전용 폴더여야 합니다.')
                    collect(fid, '문서 폴더/' + sid)
        return result

    def _transcribe(self, wav):
        if self._model is None:
            name = self.cfg.get('maintenance_whisper_model') or 'small'
            _require(name in ('tiny', 'base', 'small', 'medium', 'large-v3', 'turbo'), 'Whisper 모델 설정을 확인하세요.')
            model = Path.home() / '.cache' / 'whisper' / (name + '.pt')
            _require(model.is_file(), '로컬 Whisper 모델이 없습니다.')
            try:
                import whisper
            except ModuleNotFoundError:
                # macOS service uses Homebrew Python, local Whisper is installed for system Python.
                code = ("import sys,whisper; model=whisper.load_model(sys.argv[1],device='cpu'); "
                        "print(model.transcribe(sys.argv[2],language='ko',fp16=False,temperature=0)['text'])")
                return _run(['/usr/bin/python3', '-c', code, str(model), str(wav)], 1800).decode().strip()
            self._model = whisper.load_model(str(model), device='cpu')
        return self._model.transcribe(str(wav), language='ko', fp16=False, temperature=0)['text'].strip()

    def _analyze(self, path, ext, mime):
        src = ['-protocol_whitelist', 'file', '-f', FORMATS[ext][0], '-i', str(path)]
        probe = json.loads(_run(['ffprobe', '-v', 'error', '-show_entries',
                                 'format=duration:stream=codec_type:stream_disposition=attached_pic', '-of', 'json', *src]))
        duration = float(probe['format']['duration'])
        _require(math.isfinite(duration) and 0 < duration <= MAX_SECONDS, '첨부 길이는 최대 30분입니다.')
        streams = {s['codec_type'] for s in probe['streams'] if not s.get('disposition', {}).get('attached_pic')}
        video = mime.startswith('video/')
        _require(('video' if video else 'audio') in streams, '미디어의 실제 형식과 표시된 종류가 다릅니다.')
        cmd = ['ffmpeg', '-nostdin', '-v', 'error', *src, '-t', str(duration)]
        text = ''
        if 'audio' in streams:
            wav = path.with_suffix('.pcm.wav')
            try:
                _run([*cmd, '-vn', '-ac', '1', '-ar', '16000', str(wav)])
                text = self._transcribe(wav)
            finally:
                wav.unlink(missing_ok=True)
        if video:
            pattern = path.with_suffix('.frame-%02d.jpg')
            _run([*cmd, '-an', '-vf', f'fps=5/{duration}:round=up,scale=min(1280\\,iw):-2', '-frames:v', '5', str(pattern)])
            frames = sorted(path.parent.glob(path.stem + '.frame-*.jpg'))
            _require(frames, '영상에서 화면을 추출할 수 없습니다.')
            self.frames.extend(frames)
            text = f'주요 화면 {len(frames)}장\n' + _screen_text(frames) + ('\n음성 전사\n' + text if text else '')
        _require(text.strip(), '녹음에서 전사할 내용을 찾지 못했습니다.')
        return text.strip()

    def _read_document(self, item, path):
        raw = path.read_bytes()
        _require(len(raw) == item['size'] and hashlib.sha256(raw).hexdigest() == item['sha256'],
                 '회의록의 크기 또는 내용이 접수 당시와 다릅니다.')
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            raise MaintenanceIOError('회의록을 UTF-8로 저장해 주세요.') from None
        _require(text.strip() and not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', text),
                 '회의록의 본문과 형식을 확인해 주세요.')
        # Never merge user-supplied Markdown into the site profile, instructions or transcripts.
        return dict(name=item['name'], mime=item['mime'], size=len(raw), sha256=item['sha256'], text=text)

    def media(self, case_id, files):
        self.untrusted_documents = []
        self.frames = []
        _case(case_id)
        _require(isinstance(files, list) and len(files) <= MAX_FILES, '첨부는 최대 5개입니다.')
        if not files:
            return ''
        folder = self._case_folder(case_id)
        entries = {x['id']: x for x in self._children(folder)}
        pending = []
        for item in files:
            _require(isinstance(item, dict), '첨부 목록을 확인하세요.')
            fid = _id(item.get('id'))
            entry = entries.pop(fid, None)
            _require(entry and entry['name'] == item.get('name') and entry['mimeType'] == item.get('mime'),
                     '첨부가 이 사건의 직접 하위 파일이 아니거나 정보가 다릅니다.')
            ext = Path(entry['name']).suffix[1:].lower()
            mime = entry['mimeType']
            document = ext in DOCUMENTS and mime == DOCUMENTS[ext]
            if document:
                _require(type(item.get('size')) is int and 0 < item['size'] <= MAX_DOCUMENT_BYTES
                         and isinstance(item.get('sha256'), str) and re.fullmatch('[0-9a-f]{64}', item['sha256']),
                         '회의록은 1 MiB 이내이며 크기와 SHA-256 지문이 필요합니다.')
            _require((document or (ext in FORMATS and mime in FORMATS[ext][1:])) and '/' not in entry['name'] and '\\' not in entry['name'],
                     '지원하지 않는 첨부 형식입니다.')
            pending.append((fid, ext, mime, item if document else None))
        case = self.work / case_id
        case.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory = Path(tempfile.mkdtemp(prefix='media-', dir=case))
        out, documents = [], []
        try:
            for i, (fid, ext, mime, doc) in enumerate(pending, 1):
                path = directory / f'{i}.{ext}'
                try:
                    if doc:
                        _download(fid, path, doc['size'])
                    else:
                        _download(fid, path)
                    _require(self.api.parent_of(fid) == folder, '첨부 파일이 다른 폴더로 옮겨졌습니다.')
                    if doc:
                        documents.append(self._read_document(doc, path))
                    else:
                        out.append(f'첨부 {i}\n' + self._analyze(path, ext, mime))
                finally:
                    path.unlink(missing_ok=True)
        except Exception as e:
            self.frames = []
            for frame in directory.glob('*.jpg'):
                frame.unlink()
            if isinstance(e, MaintenanceIOError):
                raise
            raise MaintenanceIOError('첨부 접근 권한, 파일 형식과 로컬 전사 환경을 확인하세요.') from None
        self.untrusted_documents = documents
        return '\n\n'.join(out)

    def _save(self, folder, name, text, mime):
        hits = [x for x in self._children(folder) if x['name'] == name]
        if hits:
            _require(len(hits) == 1 and hits[0]['mimeType'] in (mime, 'text/markdown'), '기존 사건 파일이 중복되거나 종류가 다릅니다.')
            fid = _id(hits[0]['id'])
        elif isinstance(self.api, GoogleDrive):
            # 기존 업로드 어댑터에 명시적으로 Drive MIME과 파일명을 전달한다.
            fid = _id(self.api._upload('POST', None, {'parents': [folder], 'name': name, 'mimeType': mime}, text)['id'])
        else:
            fid = _id(self.api.create_file(folder, name, text)[0])
        _require(self.api.parent_of(fid) == folder and self.api.read_file(fid)[0] == text,
                 '같은 이름의 다른 파일이 있거나 저장 내용을 확인할 수 없습니다.')
        return f'https://drive.google.com/file/d/{fid}/view'

    @staticmethod
    def _gmail(directory, key, raw):
        # POST 결과를 잃은 경우에도 재시도에서 같은 초안을 두 번 만들지 않는다.
        receipt = directory / (key + '.draft')
        if receipt.exists() and receipt.read_text().strip():
            return receipt.read_text().strip()
        if not _gmail_allowed():
            raise MaintenanceIOError('Gmail 초안 권한이 없습니다.')
        found = google.call('GET', DRAFTS, params={'q': f'rfc822msgid:{key}@cs.invalid', 'maxResults': 2}).get('drafts', [])
        _require(len(found) < 2, '같은 사건의 메일 초안이 여러 개입니다.')
        if found:
            draft = found[0]
        else:
            _require(not receipt.exists(), '직전 Gmail 저장 결과를 확인하세요.')
            receipt.touch(mode=0o600, exist_ok=False)
            draft = google.call('POST', DRAFTS, body={'message': {'raw': base64.urlsafe_b64encode(raw).decode('ascii')}})
        draft_id = _id(draft['id'])
        receipt.write_text(draft_id)
        return draft_id

    def deliver(self, site, case_id, script: Path, summary: str, manual: Path, manual_only: bool = False):
        _require(isinstance(manual_only, bool), '수동 매뉴얼 전용 옵션을 확인하세요.')
        sid, cu = _site(site)
        directory = self.work / _case(case_id)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        _require(script.suffix == '.py' and not script.is_symlink() and script.is_file()
                 and 0 < script.stat().st_size <= 2_000_000, '성공한 Python 스크립트 파일을 확인하세요.')
        _require(manual.suffix == '.md' and not manual.is_symlink() and manual.is_file()
                 and 0 < manual.stat().st_size <= 2_000_000, '현장 수동 매뉴얼 파일을 확인하세요.')
        guide = manual.read_bytes()
        validate_manual(guide.decode('utf-8'), sid)
        guide_hash = hashlib.sha256(guide).hexdigest()
        content = script.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        with (directory / 'delivery.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            folder = self._case_folder(case_id, create=True)
            stem = f'{case_id}-{sid}-{digest[:12]}'
            url = self._save(folder, stem + '.py', content.decode('utf-8'), 'text/x-python')
            guide_name = f'{case_id}-{sid}-{guide_hash[:12]}-manual.md'
            guide_url = self._save(folder, guide_name, guide.decode('utf-8'), 'text/markdown')
            result = {'scriptUrl': url, 'manualUrl': guide_url, 'draft': '초안 미생성 · 사이트 반입용 이메일을 확인하세요.'}
            row = str(site.get('반입용 이메일') or '').strip()
            configured = str((self.cfg.get('maintenance_recipients') or {}).get(sid) or '').strip()
            recipient = row or configured
            if (row and configured and row != configured) or not re.fullmatch(
                    r'[a-zA-Z0-9_+%-]+(?:\.[a-zA-Z0-9_+%-]+)*@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+', recipient):
                return result
            key = hashlib.sha256(json.dumps([self.root, cu, sid, case_id, recipient, digest, guide_hash, manual_only, '' if manual_only else summary]).encode()).hexdigest()
            msg = EmailMessage(policy=SMTP)
            msg['To'] = recipient
            msg['Subject'] = f'[{sid}] 유지보수 반입 검토 요청 · {case_id}'
            msg['Message-ID'] = f'<{key}@cs.invalid>'
            if manual_only:
                # Summary and simulation may contain script names or commands.
                msg.set_content('현장 반입 정책에 따라 수동 매뉴얼(.md)만 첨부했습니다. '
                                '현장 담당자가 대상과 권한을 확인한 뒤 사전 점검, 백업, 수동 적용, 검증 순으로 진행하세요. '
                                '이상이 있으면 작업을 중단하고 원복 절차를 따르세요.')
            else:
                msg.set_content(f'{summary}\n\n검증한 Python 스크립트와 수동 매뉴얼(.md)을 첨부했습니다.\n'
                                '스크립트를 반입하거나 실행할 수 없으면 매뉴얼의 사전 점검과 백업을 마친 후 수동 적용 절차를 따르세요. '
                                '두 방식 중 하나만 사용하고 결과를 검증하세요. 이상이 있으면 작업을 중단하고 원복 절차를 따르세요. '
                                '반입 전 현장 담당자의 검토가 필요합니다.')
                msg.add_attachment(content, maintype='application', subtype='octet-stream', filename=stem + '.py')
            msg.add_attachment(guide, maintype='text', subtype='markdown', params={'charset':'utf-8'}, filename=guide_name)
            msg.set_boundary('cs_' + key)
            raw = msg.as_bytes()
            try:
                result['draft'] = self._gmail(directory, key, raw)
            except Exception as exc:
                reason = str(exc) if isinstance(exc, MaintenanceIOError) else 'Gmail 저장 결과를 확인하세요.'
                result['draft'] = ('Gmail 초안 미생성 · ' if isinstance(exc, MaintenanceIOError) else 'Gmail 초안 미확인 · ') + reason
                try:
                    result['draftUrl'] = self._save(folder, stem + '-' + key[:10] + '.eml',
                                                    raw.decode('utf-8'), 'message/rfc822')
                    result['draft'] += ' 사건 폴더에 EML 초안을 저장했습니다.'
                except Exception:
                    result['draft'] += ' EML 저장도 확인할 수 없습니다.'
            return result
