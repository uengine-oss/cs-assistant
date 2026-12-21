# CS 유지보수 설치와 현장 사용법

공장 저장소 `software-factory`와 이 저장소를 같은 사용자 계정의 `~/workspace/` 아래에 둔다. 회사판 기준이다. 공장 설치와 수신기 설정은 `software-factory/change-board-cs/docs/CS.md`를 참조한다.

## 1. 스킬과 설정 확인

이 저장소 루트에서 실행한다. 첫 두 명령은 로컬 점검만 한다. 마지막 명령은 Codex에 유지보수 스킬 하나를 연결한다. 기존 경로가 다른 대상을 가리키면 덮어쓰지 않는다.

```sh
python3 -m pytest -q tests
python3 tools/install_maintenance_skill.py
python3 tools/install_maintenance_skill.py --apply
```

새 Codex 세션에서 `maintenance-case`가 보이는지 확인한다. 링크를 해제할 때는 설치 도구로 대상이 같은지 확인한 후 사용자 스킬 링크만 제거한다. 프로젝트의 여섯 스킬 원본은 유지한다.

| 스킬 | 담당 업무 |
|---|---|
| [maintenance-case](../.claude/skills/maintenance-case/SKILL.md) | 공장이 확인한 사건의 분석, 사이트별 구현과 시험, 현장 결과 처리 |
| [answer](../.claude/skills/answer/SKILL.md) | 고객과 사이트 범위를 확인한 뒤 자료에 근거해 답변 |
| [register-support](../.claude/skills/register-support/SKILL.md) | 증상, 원인, 조치와 남은 위험을 확인받아 등록 |
| [maintain-wiki](../.claude/skills/maintain-wiki/SKILL.md) | 문서와 색인 관리, 재사용 제안을 검토함에 보관 |
| [propose-relations](../.claude/skills/propose-relations/SKILL.md) | 관련 문서 연결 제안 |
| [confirm-draft](../.claude/skills/confirm-draft/SKILL.md) | 담당자가 로컬에서 초안을 확인하고 확정 또는 거절 |

나머지 다섯 스킬은 프로젝트 안에서 필요할 때 사용한다. CS 질문 시트의 기존 실행기는 Claude CLI를 사용한다. Codex 직접 수신과 구분한다.

## 2. 회사용 시트와 Drive

공장 수집기와 같은 Google 사용자로 로그인한다. 기본 OAuth 파일은 `~/.config/change-board/token.json`이다. 앱이 접근할 수 있는 시트와 Drive 폴더를 사용한다. 기존 회사판이 있으면 생성 단계를 건너뛴다. 예제 설정을 사용 중이면 먼저 `CS_AGENT_CONFIG`를 해제하고 대상 계정을 확인한다.

```sh
python3 tools/create_workspace.py
# 신규 회사 공간을 만들 때만 실행
python3 tools/create_workspace.py --execute
python3 tools/maintenance_setup.py
# 기존 시트에서 변경 계획을 검토하고 필요한 경우에만 실행
python3 tools/maintenance_setup.py --apply
```

`remaining []`를 확인한다. 로컬 `cs-agent.json`에서 workspace가 company이고 sheet_id, wiki_folder_id, sales_sheet_id가 같은 회사 환경인지 확인한다. 그룹을 지정하지 않은 신규 공간은 소유자만 접근한다. 권한과 공유 방법은 [README](../README.md)를 참조한다. 계정, 설정, 고객 자료와 out/은 커밋하지 않는다.

## 3. 사이트 등록과 업무 시작

1. 공장 대시보드의 현장·CS → 사이트 목록 → 사이트 추가에서 고객명, 사이트명, 설치 판, OS, DB 종류와 판을 입력한다. 필요하면 반입 이메일을 지정한다. 고객명은 영업 원장과 대조한다.
2. 회사 CS 폴러가 공장 수신함의 등록 지문을 확인한다. 등록은 GitHub의 `CS_GITHUB_ORG`로 지정한 조직에 실제 비공개 저장소를 만들 수 있다. 저장소 생성 권한과 원본 읽기 권한이 있는 gh, git이 필요하다. 공개 원본은 `https://github.com/uengine-oss/process-gpt-lite.git`이며 같은 상위 폴더의 `process-gpt-lite`에 origin으로 등록해야 한다. 대상 조직은 원본과 별도로 설정한다.
3. 사이트 목록에서 운영 상태, 사이트 ID, 문서 링크와 저장소를 확인한다. 새 Lite 사이트는 웹 프런트만 복사한 독립 저장소다. 자동 등록한 maintenance_sites 메타데이터를 그대로 유지한다. Drive의 사이트 폴더에 environment.md와 변경 이력을 관리한다.
4. 새 요청에서 유지보수를 선택하고 이름으로 사이트를 찾는다. 설명과 함께 영상 또는 UTF-8 회의록(.md, .txt)을 첨부한다. 문서는 개별 1 MiB 이하, 첨부는 합계 5개까지다. Drive에 파일만 올려서는 작업이 시작되지 않는다.
5. 폴러가 검증된 요청의 분석을 시작한다. 분석중 카드에서 단계별 기록을 확인하고 보완 의견이나 중지 요청을 남긴다. 실제 중지 상태를 확인한 뒤 같은 건에서 재개한다. 상세 고객 자료는 CS 영역에서만 확인한다.

## 4. 구현과 시험

사이트 등록 때는 연결 정보를 준비한다. 구현 시 Docker에서 사이트 환경에 맞는 로컬 개발 이미지를 사용한다. 이미지가 없거나 OS 판이 불명확하면 먼저 준비한다. 컨테이너에 운영 계정과 운영 DB를 연결하지 않는다. 영상 분석에는 ffmpeg, Whisper 모델과 OCR 환경이 필요하다.

공장 수신함의 검증된 propose 행에서 40자리 fp를 사용한다. 사건 번호나 첨부 파일의 SHA-256과 구분한다. 아래 명령은 실제 처리 상태를 변경할 수 있다. 현장 시험이 필요하면 가짜 데이터로 구성한 별도 시험 환경에서 실행한다.

```sh
python3 tools/maintenance.py context "$FP"
python3 tools/maintenance.py work "$FP" --plan "$PLAN"
```

완료된 사건은 다시 시작하지 않는다. PLAN은 오케스트레이터가 out/ 아래 작성한 로컬 JSON 파일 경로다. context의 digest, files와 tests를 사용한다. tests는 명령별 인자 배열이다. 리허설마다 필요한 전체 변경을 포함한다. 진행 기록은 progress, 질문·현장 결과는 reply를 사용한다. 정확한 필드와 게시 조건은 [유지보수 스킬](../.claude/skills/maintenance-case/SKILL.md)을 따른다.

연동 의뢰는 회의록에서 최종 합의한 프로토콜, 인증과 조회 범위를 검토한다. 사이트별 모의 서버와 계약, MCP 설정 예시, 회귀 시험은 해당 사이트 브랜치에 남긴다. 시연의 WMS 생성기는 해당 사이트 자산이다. 다른 API를 연결할 때는 그 규약에 맞는 생성기와 시험이 필요하다.

다음 사건에서 이전 변경을 사용할 때는 승인된 사이트의 maintenance_sites 항목에 baselineBranch와 baselineCommit을 함께 지정한다. 전자는 같은 사이트의 maintenance/사이트ID/이전사건ID, 후자는 검토한 40자리 커밋이다. 브랜치가 이동하면 멈추고 기준을 재확인한다. 기준판에 integrations/regression.py가 있으면 계획 시험 뒤 자동 실행한다. 실패하거나 기존 시험이 변조되면 전달을 중단한다. 등록된 시험이 없는 사이트는 계획 시험을 사용한다.

## 5. 전달과 확인

검수 후 게시 권한을 확인한 경우에만 동일한 계획으로 work 명령에 --publish를 추가한다. 이 작업은 사이트 브랜치에 쓰고 사건 폴더에 자료를 보관한다. 반입 주소가 있으면 Gmail 초안까지만 만든다. 사전 점검, 백업, 수동 적용, 검증, 원복을 담은 매뉴얼을 함께 검증한다. Python 반입 금지 시 manualOnly를 true로 지정한다.

현장대기 카드에서 적용 자료를 받아 검증한다. 담당자가 실제 결과와 차이를 등록하고 현장 성공이 확인된 뒤 해결로 전환한다. 제품 결함은 재현 조건을 남기고, 재사용할 절차는 비식별 검토 후 위키에 제안한다.
