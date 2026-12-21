"""마크다운 링크 읽기 — 문법 구조만 본다(뜻 판단 · 관계 종류 판단은 모델 몫).

`[글](대상)` · `![글](대상)` · 참조형 `[글][이름]` + `[이름]: 대상` 을 찾는다. 코드 블록(``` · ~~~)과 인라인 코드는 건너뛴다.
시트 행 ID(`SP-0012`)는 식별자 문법(접두 두 글자 + 하이픈 + 숫자 넷)이 맞는 낱말만 가려낸다.
"""
from __future__ import annotations

import posixpath
from dataclasses import dataclass

from . import schema as S

EXTERNAL = ('http://', 'https://', 'mailto:', 'tel:', 'ftp://', '//')


@dataclass
class Link:
    text: str
    target: str
    line: int
    image: bool = False


def _strip_inline_code(line: str) -> str:
    """`...` 사이를 공백으로 지운다(길이 유지)."""
    out, i = [], 0
    while i < len(line):
        if line[i] == '`':
            n = 1
            while i + n < len(line) and line[i + n] == '`':
                n += 1
            close = line.find('`' * n, i + n)
            if close < 0:
                out.append(line[i:])
                break
            out.append(' ' * (close + n - i))
            i = close + n
        else:
            out.append(line[i])
            i += 1
    return ''.join(out)


def _clean_target(t: str) -> str:
    t = t.strip()
    if t.startswith('<'):
        end = t.find('>')
        return t[1:end] if end > 0 else t[1:]
    # `대상 "제목"` — 공백 앞까지가 대상
    sp = t.find(' ')
    return t if sp < 0 else t[:sp]


def iter_lines(text: str, strip_inline=True):
    """(줄 번호, 코드 밖의 줄) — 코드 블록 안은 건너뛴다. 인라인 코드는 기본으로 지운다."""
    fence = ''
    for n, raw in enumerate(text.split('\n'), start=1):
        s = raw.lstrip()
        if fence:
            if s.startswith(fence):
                fence = ''
            continue
        if s.startswith('```') or s.startswith('~~~'):
            fence = s[:3]
            continue
        yield n, _strip_inline_code(raw) if strip_inline else raw


def extract_links(text: str):
    links, refs, uses = [], {}, []
    for n, line in iter_lines(text):
        s = line.strip()
        # 참조 정의 `[이름]: 대상`
        if s.startswith('[') and ']:' in s and not s.startswith('[]'):
            name, _, rest = s[1:].partition(']:')
            if name and ']' not in name and rest.strip():
                refs[name.strip().lower()] = _clean_target(rest)
                continue
        i = 0
        while i < len(line):
            if line[i] != '[':
                i += 1
                continue
            image = i > 0 and line[i - 1] == '!'
            depth, j = 1, i + 1
            while j < len(line) and depth:
                depth += (line[j] == '[') - (line[j] == ']')
                j += 1
            if depth:
                break
            text_ = line[i + 1:j - 1]
            if j < len(line) and line[j] == '(':
                d, k = 1, j + 1
                while k < len(line) and d:
                    d += (line[k] == '(') - (line[k] == ')')
                    k += 1
                if not d:
                    links.append(Link(text_, _clean_target(line[j + 1:k - 1]), n, image))
                    i = k
                    continue
            elif j < len(line) and line[j] == '[':
                end = line.find(']', j)
                if end > 0:
                    uses.append((text_, (line[j + 1:end] or text_).strip().lower(), n, image))
                    i = end + 1
                    continue
            i = j
    for text_, name, n, image in uses:
        if name in refs:
            links.append(Link(text_, refs[name], n, image))
    return links


def is_external(target: str) -> bool:
    return target.startswith(EXTERNAL)


def split_target(target: str):
    """('경로', '#앵커') — 앵커 · 질의 문자열 떼기."""
    for sep in ('#', '?'):
        if sep in target:
            target = target.split(sep, 1)[0]
    return target


def resolve(from_path: str, target: str):
    """문서 `from_path` 가 건 상대 링크 → 위키 루트 기준 경로. 같은 문서 앵커 · 외부 · 루트 밖은 None."""
    if not target or is_external(target) or target.startswith('#'):
        return None
    t = split_target(target)
    if not t:
        return None
    base = posixpath.dirname(from_path)
    p = posixpath.normpath(posixpath.join(base, t)) if not t.startswith('/') else posixpath.normpath(t.lstrip('/'))
    if p.startswith('..') or p == '.':
        return None
    return p


def find_ids(text: str, prefixes=None):
    """본문(코드 밖)에서 식별자 꼴 낱말을 순서대로(중복 제거)."""
    prefixes = tuple(prefixes or S.ID_PREFIXES)
    seen, out = set(), []
    for _, line in iter_lines(text, strip_inline=False):      # 식별자는 `SP-0001` 처럼 코드 꼴로 써도 읽는다
        word = ''
        for ch in line + ' ':
            if ch.isalnum() or ch == '-':
                word += ch
                continue
            if word:
                p = S.parse_id(word)
                if p and p[0] in prefixes and word not in seen:
                    seen.add(word)
                    out.append(word)
            word = ''
    return out
