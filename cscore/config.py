"""설정 파일 자리 하나 — 모든 도구 · 폴러가 이 모듈로 cs-agent.json 을 찾는다(change factory-sales-cs-live).

기본은 저장소 폴더의 `cs-agent.json`(회사 작업 공간 「업무 공간」 — create_workspace.py 가 만든다).
예제(가상 데이터 — create_example.py)는 `cs-agent.example.json` 으로 옮겨 두고, 시연 때는
`CS_AGENT_CONFIG=cs-agent.example.json python3 poller/poll.py run` 처럼 환경 변수로 바꿔 쓴다.
두 파일 모두 git 밖(.gitignore) — 시트 · 폴더 ID 와 계정 메일이 들어 있다.
"""
from __future__ import annotations

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = 'cs-agent.json'
EXAMPLE = 'cs-agent.example.json'


def path(root: str = ROOT) -> str:
    """지금 쓸 설정 파일. 환경 변수 CS_AGENT_CONFIG(절대 경로 또는 저장소 기준 상대 경로)가 있으면 그것."""
    p = os.environ.get('CS_AGENT_CONFIG', '').strip()
    if not p:
        return os.path.join(root, DEFAULT)
    return p if os.path.isabs(p) else os.path.join(root, p)


def load(root: str = ROOT, required: bool = False) -> dict:
    p = path(root)
    if not os.path.exists(p):
        if required:
            raise FileNotFoundError(f'설정 파일이 없습니다: {p} (회사 작업 공간은 tools/create_workspace.py --execute, 예제는 CS_AGENT_CONFIG={EXAMPLE})')
        return {}
    return json.load(open(p, encoding='utf-8'))


def save(cfg: dict, p: str) -> str:
    """0600 으로 쓴다(메일 · ID 가 들어 있음). 임시 파일 → 바꿔치기라 도중에 깨지지 않는다."""
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)
    return p


def lock_name(root: str = ROOT) -> str:
    """폴러 잠금 파일 이름 — 기본 설정은 예전 그대로 poll.lock, 다른 설정(예제)은 poll.<이름>.lock(회사 폴러와 예제 폴러가 서로 막지 않게)."""
    p = path(root)
    if os.path.abspath(p) == os.path.abspath(os.path.join(root, DEFAULT)):
        return 'poll.lock'
    return 'poll.' + os.path.splitext(os.path.basename(p))[0] + '.lock'
