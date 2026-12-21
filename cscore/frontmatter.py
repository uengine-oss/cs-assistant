"""위키 문서 앞머리(YAML 부분집합) 읽기 · 쓰기 — 표준 라이브러리만. 문법만 본다(뜻 판단 없음).

지원: `키: 값` · `키: [a, b]` · `키: {a: 1}` · 줄 바꿔 `  - 값` / `  - {to: x, rel: y}` 목록 · 따옴표 문자열.
모든 값은 글(문자열)로 읽는다 — 판 번호 `4.2` 가 숫자로 바뀌어 `4.20` 이 되는 사고를 막는다.
"""
from __future__ import annotations

FIELD_ORDER = ['id', 'type', 'title', 'summary', 'scope', 'customer', 'sites', 'products', 'versions', 'related', 'source', 'source_url',
               'status', 'updated', 'reporter', 'origin']


class FrontmatterError(ValueError):
    pass


def split(text: str):
    """(앞머리 글 | None, 본문). 앞머리는 맨 첫 줄이 `---` 이고 다음 `---` 줄까지."""
    lines = text.split('\n')
    if not lines or lines[0].strip() != '---':
        return None, text
    for i in range(1, len(lines)):
        if lines[i].strip() == '---':
            return '\n'.join(lines[1:i]), '\n'.join(lines[i + 1:])
    raise FrontmatterError('앞머리가 닫히지 않았습니다(--- 줄이 하나뿐)')


def _split_top(s: str):
    """쉼표로 나누되 따옴표 · 괄호 안은 건드리지 않는다."""
    out, cur, depth, q = [], '', 0, ''
    for ch in s:
        if q:
            cur += ch
            if ch == q:
                q = ''
        elif ch in '"\'':
            q = ch
            cur += ch
        elif ch in '[{':
            depth += 1
            cur += ch
        elif ch in ']}':
            depth -= 1
            cur += ch
        elif ch == ',' and depth == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    if cur.strip():
        out.append(cur)
    return out


def _find_colon(s: str):
    q = ''
    for i, ch in enumerate(s):
        if q:
            if ch == q:
                q = ''
        elif ch in '"\'':
            q = ch
        elif ch == ':' and (i + 1 == len(s) or s[i + 1] == ' '):
            return i
    return -1


def _scalar(s: str):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in '"\'':
        inner = s[1:-1]
        return inner.replace('\\"', '"').replace('\\\\', '\\') if s[0] == '"' else inner.replace("''", "'")
    if s.startswith('['):
        if not s.endswith(']'):
            raise FrontmatterError(f'목록이 닫히지 않았습니다: {s}')
        return [_value(x) for x in _split_top(s[1:-1])]
    if s.startswith('{'):
        if not s.endswith('}'):
            raise FrontmatterError(f'묶음이 닫히지 않았습니다: {s}')
        d = {}
        for part in _split_top(s[1:-1]):
            c = _find_colon(part)
            if c < 0:
                raise FrontmatterError(f'키: 값 꼴이 아닙니다: {part}')
            d[part[:c].strip()] = _value(part[c + 1:])
        return d
    return s


def _value(s: str):
    return _scalar(s)


def parse(text: str):
    """(메타 dict, 본문)."""
    raw, body = split(text)
    if raw is None:
        return None, body
    meta, key, lines = {}, None, raw.split('\n')
    for ln in lines:
        if not ln.strip() or ln.lstrip().startswith('#'):
            continue
        if ln.startswith((' ', '\t')) or ln.lstrip().startswith('- '):
            item = ln.strip()
            if not item.startswith('-') or key is None:
                raise FrontmatterError(f'들여쓴 줄이 목록 항목이 아닙니다: {ln!r}')
            if meta.get(key) in ('', None):
                meta[key] = []
            if not isinstance(meta[key], list):
                raise FrontmatterError(f'「{key}」 는 목록이 아닌데 항목이 이어집니다')
            meta[key].append(_value(item[1:].strip()))
            continue
        c = _find_colon(ln)
        if c < 0:
            raise FrontmatterError(f'키: 값 꼴이 아닙니다: {ln!r}')
        key = ln[:c].strip()
        val = ln[c + 1:].strip()
        meta[key] = '' if val == '' else _value(val)
    return meta, body


def _needs_quote(s: str) -> bool:
    if s == '' or s != s.strip():
        return True
    if s[0] in '[{"\'&*!|>%@`#-?,' or ': ' in s or s.endswith(':') or ' #' in s or ',' in s or s[0] == '-':
        return True
    return False


def _dump_scalar(v) -> str:
    s = str(v)
    if _needs_quote(s):
        return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'
    return s


def _dump_item(v) -> str:
    if isinstance(v, dict):
        return '{' + ', '.join(f'{k}: {_dump_scalar(x)}' for k, x in v.items()) + '}'
    return _dump_scalar(v)


def dump(meta: dict, body: str = '') -> str:
    keys = [k for k in FIELD_ORDER if k in meta] + [k for k in meta if k not in FIELD_ORDER]
    out = ['---']
    for k in keys:
        v = meta[k]
        if isinstance(v, list):
            if not v:
                out.append(f'{k}: []')
            elif any(isinstance(x, dict) for x in v):
                out.append(f'{k}:')
                out.extend(f'  - {_dump_item(x)}' for x in v)
            else:
                out.append(f'{k}: [' + ', '.join(_dump_item(x) for x in v) + ']')
        elif isinstance(v, dict):
            out.append(f'{k}: {_dump_item(v)}')
        else:
            out.append(f'{k}: {_dump_scalar(v)}')
    out.append('---')
    return '\n'.join(out) + '\n' + body
