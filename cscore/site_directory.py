"""Private, read-only lookup of site identities. A match never authorizes an action."""
from collections import Counter, defaultdict
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import unicodedata

from . import scope
from .maintenance import digest
from .sales_customer import key, valid
from .site_registration import SITE, fields

CACHE = Path.home()/'.claude/change-board/voice/site-directory.json'
COLUMNS = ('siteId', 'customerId', 'customerName', 'siteName')


def clean(value):
    if not isinstance(value, str) or len(value) > 160 or re.search(r'[\x00-\x1f\x7f]', value):
        return ''
    return unicodedata.normalize('NFC', value.strip())


def registration(row, sites):
    """A protected completion must bind the unmodified request to the current site."""
    if (row.get('처리') != '처리됨' or not re.fullmatch('[a-f0-9]{16}', str(row.get('지문', '')))
            or not all(str(row.get(k, '')).startswith(SITE) for k in ('조치', '처리 메모'))):
        return None
    try:
        result = json.loads(row['처리 메모'][len(SITE):])
        data = fields(row)
        sid, cid = result['siteId'], result['customerId']
        site = sites[sid]
        if (result['status'] == '완료' and result['digest'] == digest(row)
                and cid == site['customerId'] and data['고객ID'] in ('', cid)
                and data['사이트명'] == site['siteName'] and data['고객명']):
            return cid, data['고객명']
    except (KeyError, TypeError, ValueError):
        pass
    return None


def build(tool):
    if tool.mode != 'local' or tool.scope is not None or scope.current() is not None:
        raise PermissionError('전체 사이트 목록은 로컬 CS 담당자만 갱신할 수 있습니다.')
    records = tool.read('사이트')
    counts = Counter(clean(s.get('사이트ID')) for _, s in records)
    sites = {}
    for _, row in records:
        sid, cid, name = (clean(row.get(k)) for k in ('사이트ID', '고객ID', '사이트명'))
        if (row.get('상태') == '운영' and counts[sid] == 1 and re.fullmatch('ST-[0-9]{4}', sid)
                and sid != 'ST-0000' and valid(cid) and name):
            sites[sid] = dict(siteId=sid, customerId=cid, customerName='', siteName=name)
    names = defaultdict(dict)
    for _, row in tool.read('고객거울'):
        cid, name = clean(row.get('고객ID')), clean(row.get('고객명'))
        if name and valid(cid):
            names[cid][key(name)] = name
    for _, row in tool.read('접수함'):
        match = registration(row, sites)
        if match:
            cid, name = match
            names[cid].setdefault(key(name), name)
    for entry in sites.values():
        choices = names[entry['customerId']]
        if len(choices) == 1:
            entry['customerName'] = next(iter(choices.values()))
    return sorted(sites.values(), key=lambda s: s['siteId'])


def refresh(tool, path=CACHE):
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Serialize refreshes from the CLI and registration worker, including the read.
    with os.fdopen(os.open(str(path)+'.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), 'r+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        entries = build(tool)
        fd, tmp = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                os.fchmod(f.fileno(), 0o600)
                json.dump(entries, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            Path(tmp).unlink(missing_ok=True)
    return entries


def load(path=CACHE):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), encoding='utf-8') as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise PermissionError('비공개 사이트 목록의 권한을 확인하세요.')
        entries = json.load(f)
    if not isinstance(entries, list) or any(not isinstance(row, dict) or set(row) != set(COLUMNS)
            or not all(isinstance(v, str) and clean(v) == v for v in row.values())
            or not re.fullmatch('ST-[0-9]{4}', row['siteId']) or not valid(row['customerId'])
            or not row['siteName'] for row in entries):
        raise ValueError('사이트 목록 형식 오류')
    customer = scope.current()
    return [row for row in entries if customer is None or row['customerId'] == customer]


def search(entries, question):
    """Literal labels only. Match Korean particles after names, never infer intent."""
    customer = scope.current()
    entries = [{k: row[k] for k in COLUMNS} for row in entries
               if customer is None or row['customerId'] == customer]
    text = key(question)
    ids = set(re.findall(r'(?:cu|st)-[0-9]{4}(?![0-9])', text))
    if ids:
        for prefix, column in [('cu-', 'customerId'), ('st-', 'siteId')]:
            wanted = {i for i in ids if i.startswith(prefix)}
            if wanted:
                entries = [row for row in entries if row[column].lower() in wanted]
    matches = defaultdict(set)
    for column in ('customerName', 'siteName'):
        for row in entries:
            label = key(row[column])
            if not label or (len(label) == 1 and label != text):
                continue
            start = text.find(label)
            while start >= 0:
                matches[start, start+len(label)].add(row['siteId'])
                start = text.find(label, start+1)
    if not matches:
        return entries if ids else []
    # A longer label contains its shorter alias. Independent mentions may
    # disambiguate a common site name or refer to more than one site.
    groups = [group for (a,b), group in matches.items()
              if not any(c <= a and b <= d and (a,b) != (c,d) for c,d in matches)]
    found = set.intersection(*groups) or set.union(*groups)
    return [row for row in entries if row['siteId'] in found]
