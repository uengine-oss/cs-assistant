---
name: cs-start
description: “CS돌려” 요청을 받으면 CS 시스템 설치와 기동, CS 돌려, cs돌려, 씨에스 켜줘, 유지보수 시스템 시작, CS 폴러 상태를 요청할 때 사용한다. 개별 유지보수 사건 처리는 maintenance-case가 담당한다.
---

# CS돌려

띄어쓰기와 영문 대소문자 차이는 무시한다. 사용자가 실행을 요청하면 직접 설치와 기동까지 진행한다. 방법 문의나 상태 확인은 기동하지 않는다. 스킬의 실제 경로를 따라가서 저장소 루트를 찾는다. 아래 명령은 그 루트 기준이다. 다른 저장소에도 스킬이 설치된 경우 요청한 저장소에 속한 스킬을 우선한다. 상태만 확인할 때는 start.py에 `--status`를 붙인다. 인증 정보나 고객 자료를 출력하지 않는다.

1. `python3 .claude/skills/cs-start/start.py --status`로 회사 폴러의 실제 잠금을 확인한다. 기존 폴러가 있으면 중복 실행하지 않는다. `python3 tools/install_maintenance_skill.py`로 스킬 연결을 점검하고 미설치일 때만 `--apply`로 연결한다. 기존 다른 경로는 보존한다.
2. 처음이면 [CS 설치 안내](../../../docs/maintenance.md)를 따라 Google 연결, 회사 작업 공간, 시트 구조와 사이트 조직 설정을 확인한다. `python3 tools/create_workspace.py`로 생성 계획을 확인한다. 실제 외부 공간 생성이나 권한 변경이 필요하면 승인된 범위에서만 진행한다. 예제 환경으로 대체하지 않는다.
3. 공장 연동 환경에서는 factory-start의 수집기와 Codex 수신 상태도 확인한다. 중지된 경우 구성된 CS용 공장을 먼저 복구한다. CS 공장은 이웃 software-factory의 `.claude/skills/factory-start/SKILL.md`와 `change-board-cs/docs/CS.md`를 따른다. 일반 공장을 추가 설치하지 않는다.
4. `python3 .claude/skills/cs-start/start.py`로 CS만 시작한다. 폴러 잠금과 최근 수집 로그를 별도로 확인한다. 잠금만 잡히고 첫 회차가 확인되지 않으면 그 상태를 표시한다. 현장·CS 메뉴와 사이트 목록 위치를 알려 준다. 새 고객, 저장소, 유지보수 사건을 시험 삼아 만들지 않는다.
