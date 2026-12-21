"""「개발로 보내기」 — CS 담당이 정한 현장 결함을 공장 시트 「영업 받은 사건」 에 propose 한 줄로 덧붙인다(영업 · 공장 연결 1단계가 정한 길).

- 공장에는 이 탭에 줄을 덧붙이기만 한다(공장 「받은 사건」 · 그 밖의 탭은 쓰지 않는다). 보내는 계정은 공장 「역할」 탭에 `sales` · `cs` 로 등록된 CS 오케스트레이터 계정.
- 요청 글에는 고객 · 사이트 이름을 쓰지 않는다(공장 문서는 git 에 남는다) — 이름이 글자 그대로 들어 있으면 보내지 않는다(글자 비교, 뜻을 읽지 않음).
- `연결:` 묶음에는 고객 ID · 사이트 ID(`사이트=ST-nnnn`) · (있으면) 영업 이슈 ID · 유형만 싣는다.
- 보낸 기록은 CS 시트 「변경기록」 에 한 줄 남긴다. 사람(CS 담당)이 정하는 일이고 오케스트레이터가 스스로 보내지 않는다(CLAUDE.md).
"""
from __future__ import annotations

from . import schema as S
from .sheet import norm

EVENTS_TAB = '영업 받은 사건'
KINDS = ('개발', '조사', '데모')


class DevSendError(Exception):
    pass


def build_body(text, customer, site, issue='', kind='개발'):
    bits = []
    if customer:
        bits.append(f'고객={customer}')
    bits.append(f'사이트={site}')
    if issue:
        bits.append(f'이슈={issue}')
    bits.append(f'유형={kind}')
    return 'review=none\n\n' + text.strip() + '\n\n연결:\n- ' + ' '.join(bits)


def plan(tool, site_id, text, kind='개발', issue='', agent_email='', repo='auto', now_iso=''):
    """보낼 줄과 근거를 만든다(쓰기 없음). 이름이 새거나 사이트가 없으면 DevSendError."""
    if kind not in KINDS:
        raise DevSendError('유형은 개발 · 조사 · 데모 가운데 하나입니다')
    if S.parse_id(site_id) is None or not site_id.startswith('ST-'):
        raise DevSendError('사이트 ID 꼴이 아닙니다(ST-0001)')
    if issue and not S.is_issue_id(issue):
        raise DevSendError('이슈 ID 꼴이 아닙니다(IS-0001)')
    if not text or not text.strip():
        raise DevSendError('요청 글이 비었습니다 — 이름 없이 무엇이 문제인지 · 무엇을 바라는지 적어 주세요')
    if not isinstance(agent_email, str) or not agent_email.strip() or '@' not in agent_email or agent_email.strip().startswith('{'):
        raise DevSendError('보내는 계정(CS 오케스트레이터)의 메일을 모릅니다 — 공장 「역할」 탭의 sales 역할은 메일로 확인합니다')
    _, sites = tool.rows('사이트')
    hit = [r for _, r in sites if str(r.get('사이트ID')) == site_id]
    if not hit:
        raise DevSendError(f'{site_id} 사이트가 없습니다')
    site = hit[0]
    _, cust = tool.rows('고객거울')
    cust_name = next((str(c.get('고객명', '')) for _, c in cust if c.get('고객ID') == site.get('고객ID')), '')
    leaks = [n for n in (str(site.get('사이트명', '')), cust_name) if n and norm(n) in norm(text)]
    if leaks:
        raise DevSendError('요청 글에 고객 · 사이트 이름이 들어 있습니다 — 공장 문서(git)에는 ID 만 씁니다. 이름을 빼고 다시 보내세요')
    body = build_body(text, str(site.get('고객ID', '')), site_id, issue, kind)
    return {'row': [now_iso, agent_email, repo, 'propose', body], 'body': body, 'site': site_id}


def send(factory_api, factory_sid, tool, p):
    """계획한 줄을 공장 「영업 받은 사건」 에 덧붙이고 CS 변경기록에 남긴다."""
    first = factory_api.values_append(factory_sid, EVENTS_TAB, [p['row']])
    tool.api.values_append(tool.sid, '변경기록', [[p['row'][0], p['row'][1], '개발로 보내기', p['site'], f'공장 {EVENTS_TAB} {first}행에 propose 를 덧붙임', '']])
    return first
