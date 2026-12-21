import pytest

from cscore import frontmatter as FM
from cscore import links as L

DOC = '''---
id: case-x
type: case
title: "4.3 올리기: 잠금 대기"
summary: 한 줄 요약, 쉼표 포함
sites: [ST-0003]
versions: [4.2, 4.3]
related:
  - {to: ../playbooks/a.md, rel: affects}
  - {to: ../sites/ST-0003.md, rel: site-of}
source: drive
status: draft
updated: 2026-12-21
---
본문
'''


def test_frontmatter_parse_and_versions_stay_strings():
    m, body = FM.parse(DOC)
    assert m['title'] == '4.3 올리기: 잠금 대기' and m['versions'] == ['4.2', '4.3']
    assert m['related'][0] == {'to': '../playbooks/a.md', 'rel': 'affects'}
    assert body == '본문\n'


def test_frontmatter_roundtrip_is_stable():
    m, body = FM.parse(DOC)
    once = FM.dump(m, body)
    m2, b2 = FM.parse(once)
    assert m2 == m and b2 == body
    assert FM.dump(m2, b2) == once          # 두 번 돌려도 같다


def test_frontmatter_dump_quotes_special_values():
    t = FM.dump({'id': 'a', 'title': '쉼표, 콜론: 있음', 'versions': ['4.10', '4.2'], 'sites': [], 'related': []}, '\nx\n')
    m, _ = FM.parse(t)
    assert m['title'] == '쉼표, 콜론: 있음' and m['versions'] == ['4.10', '4.2'] and m['sites'] == []


def test_frontmatter_missing_and_broken():
    assert FM.parse('그냥 글')[0] is None
    with pytest.raises(FM.FrontmatterError):
        FM.parse('---\nid: a\n본문')
    with pytest.raises(FM.FrontmatterError):
        FM.parse('---\nid a\n---\n')
    with pytest.raises(FM.FrontmatterError):
        FM.parse('---\nsites: [ST-1\n---\n')


def test_links_inline_image_reference_and_skips_code():
    t = ('보세요 [사이트](../sites/ST-0003.md) 와 ![그림](a.png)\n'
         '`[코드](no.md)` 는 건너뛰고 [참조][r] 도 읽는다\n'
         '```\n[블록](no2.md)\n```\n'
         '[r]: ../playbooks/x.md "제목"\n'
         '[괄호](a_(1).md) [앵커](#top) [밖](https://example.com/x.md)\n')
    ls = L.extract_links(t)
    got = {(l.target, l.image) for l in ls}
    assert ('../sites/ST-0003.md', False) in got and ('a.png', True) in got
    assert ('../playbooks/x.md', False) in got and ('a_(1).md', False) in got
    assert not any('no' in l.target for l in ls if l.target in ('no.md', 'no2.md'))
    assert L.is_external('https://example.com/x.md') and not L.is_external('x.md')


def test_resolve_relative_paths():
    assert L.resolve('cases/c.md', '../playbooks/a.md#s2') == 'playbooks/a.md'
    assert L.resolve('index.md', 'sites/ST-0001.md') == 'sites/ST-0001.md'
    assert L.resolve('cases/c.md', '../../escape.md') is None
    assert L.resolve('cases/c.md', 'https://x.test') is None and L.resolve('cases/c.md', '#a') is None


def test_find_ids_by_identifier_syntax_only():
    t = 'SP-0001 와 ST-0003, 그리고 SP-0001 다시. ST-12 · XX-0001 · `SP-0002` 코드꼴도\n```\nSP-0003\n```'
    assert L.find_ids(t) == ['SP-0001', 'ST-0003', 'SP-0002']     # 코드 블록 밖의 인라인 코드는 읽는다, 블록 안(SP-0003)은 안 읽는다
    assert L.find_ids(t, ('SP',)) == ['SP-0001', 'SP-0002']
