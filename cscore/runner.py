"""모델 실행기 — 운영에서 `claude -p` 로 질문 하나를 처리한다(시험은 subprocess 를 주입). 영업 비서 poll.py 의 run_claude 와 같은 꼴.

허용 · 금지 목록(poller/permissions.json)을 그대로 넘긴다: 채팅 · 큐 질문으로는 시트 읽기 · 쓰기 도구와 위키 도구만, 설치 · 공유 · 로그인 · 지침 고치기는 막는다.
"""
from __future__ import annotations

import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLAUDE = os.environ.get('CLAUDE_BIN', '/opt/homebrew/bin/claude')


def build_command(prompt, model, perm, claude=CLAUDE):
    return [claude, '-p', prompt, '--model', model, '--output-format', 'json', '--setting-sources', 'project,local',
            '--strict-mcp-config', '--allowedTools', *perm['allow'], '--disallowedTools', *perm['deny']]


def load_permissions(root=ROOT):
    return json.load(open(os.path.join(root, 'poller', 'permissions.json'), encoding='utf-8'))


def make_model(root=ROOT, run=subprocess.run, timeout=600, env=None):
    extra_env = env
    perm = load_permissions(root)

    def model(prompt, model_name, env=None):
        """env: 이 호출에만 더하는 환경 변수 — 폴러가 질문마다 고객 범위(CS_SCOPE)를 걸어 모델이 부르는 도구가 그 범위만 보게 한다.
        이 맥의 환경에 남아 있는 CS_SCOPE 는 쓰지 않는다(범위는 호출마다 정함)."""
        base = {k: v for k, v in os.environ.items() if k != 'CS_SCOPE'}
        r = run(build_command(prompt, model_name, perm), cwd=root, capture_output=True, text=True, timeout=timeout,
                env={**base, 'PATH': '/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin', **(extra_env or {}), **(env or {})},
                stdin=subprocess.DEVNULL)
        try:
            j = json.loads(r.stdout)
        except json.JSONDecodeError:
            raise RuntimeError('Claude 응답을 읽지 못함: ' + (r.stderr or r.stdout)[-300:])
        if j.get('is_error') or not str(j.get('result', '')).strip():
            raise RuntimeError('Claude 오류: ' + str(j.get('result') or j.get('subtype'))[:300])
        return j['result'].strip()
    return model
