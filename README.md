# cs-assistant — CS(유지보수) 오케스트레이터

**“CS돌려”** 라고 이 저장소를 연 Codex 또는 Claude Code에서 요청하세요. [기동 스킬](.claude/skills/cs-start/SKILL.md)이 설치 상태를 확인하고 멈춘 서비스만 시작합니다. 최초 Google 로그인 등 계정 소유자가 직접 해야 하는 단계가 있으면 안내합니다. 새 스킬이 보이지 않으면 저장소에서 새 세션을 여세요.

[CS 설치 및 현장 사용법](docs/maintenance.md) · [유지보수 스킬](.claude/skills/maintenance-case/SKILL.md)

## 시작하기

`~/workspace/` 아래에 `software-factory`, `cs-assistant`, `ai-cto`를 나란히 둡니다. 먼저 `python3 -m pytest -q tests`로 확인하세요. 테스트에는 Google이나 GitHub 계정이 필요하지 않습니다.

운영 시 사이트 저장소의 대상 조직을 `CS_GITHUB_ORG`로 지정하고 대시보드 빌드와 CS 폴러에 같은 값을 사용하세요. 미설정 상태에서는 새 저장소를 만들지 않습니다. 새 회사 공간에는 영업 관리 시트에 고객과 변경기록 탭을 만듭니다. 기존 시트는 자동 변경하지 않습니다. 고객 탭에는 고객명과 고객 ID 열이 있어야 하고 변경기록 탭은 시각, 작업, 탭, 행, 내용 순서입니다. CS 계정에 두 탭의 편집 권한이 필요합니다. 인증 파일, 고객 기록, 현장 패치와 로그는 비공개로 관리하세요.

- `CLAUDE.md` · `.claude/skills/{answer,register-support,maintain-wiki,propose-relations,confirm-draft,maintenance-case}` — 오케스트레이터 지침과 스킬
- `cscore/` — 시트 모델(`schema` `sheet` `setup`) · 위키(`frontmatter` `links` `store` `index` `lint` `relations` `drive`) · 폴러(`poller`) · 실행기(`runner`) · 도메인 폴더(`layout`) · 구글 클라이언트(`google`)
- `tools/` — `sheet.py` · `wiki.py` · `create_example.py`(진짜 구글 예제 만들기, 기본은 계획만)
- `poller/poll.py` — 질문 큐 · 접수함 · 위키 `_inbox` 한 바퀴. 웹 페이지는 없다 — 사람 화면은 공장 대시보드 「현장 · CS」 메뉴(A-1220-30)
- 시험: `python3 -c "import pytest,sys; sys.exit(pytest.main(['tests','-q']))"` (표준 라이브러리 + pytest, 가짜 구글)

## 설정 — 회사판과 예제(change factory-sales-cs-live)

| 파일(git 밖 · 0600) | 무엇 | 만드는 도구 |
|---|---|---|
| `cs-agent.json` | **회사 작업 공간 「업무 공간」**(빈 데이터 — `workspace: company`) — 기본 | `tools/create_workspace.py --execute` |
| `cs-agent.example.json` | 예제(가상 데이터 — `CS 도메인 예제(예제)`) | `tools/create_example.py --execute` · `tools/create_sales_example.py --execute` |
| 그룹 파일(예: `~/.config/cs-assistant/groups.json`) | 그룹별 계정 메일 `{factory, sales, cs, cs_agent, po, sales_assistant, aicto, field: [메일…]}` | 사람이 씀 |

- 모든 도구 · 폴러는 `cscore/config.py` 로 설정을 찾는다. 기본은 `cs-agent.json`, 예제로 돌릴 때는 환경 변수 `CS_AGENT_CONFIG=cs-agent.example.json`
  (예: `CS_AGENT_CONFIG=cs-agent.example.json python3 poller/poll.py run`). 잠금 파일은 설정마다 따로(`logs/poll.lock` · `logs/poll.cs-agent.example.lock`)라 두 폴러가 서로 막지 않는다.
- 회사 작업 공간 만들기: `python3 tools/create_workspace.py`(계획만) → `--execute [--groups <그룹 파일>]`. 처음 실행 때 있던 예제 `cs-agent.json` 은
  `cs-agent.example.json` 으로 옮겨 남는다. 다시 돌려도 된다(빠진 것만 만듦).
  - `업무 공간/공장/` · `영업/`(「영업 관리」 빈 시트 + 영업 회의록 · 음성 · 문서 폴더) · `CS/`(「CS 관리」 빈 시트 · 「CS 위키」 — `index.md` · `general/` · `customers/` · `_inbox/`)
- 공유를 나중에 더하기: `python3 tools/sheet.py apply-accounts --groups <그룹 파일> --dry-run` → 빼고 다시(멱등). 처음엔 소유자만이어도 된다.
- 폴러 실행은 저장소 루트에서 `python3 poller/poll.py run`으로 시작합니다.

## 고객사 전용 / 일반 위키 · 고객 범위(board/cs-customer-wiki-model)

- 위키 꼴: 일반 `general/<종류>/`(판 올리기 절차 · 판별 주의 · 공통 해결법) · 고객사 전용 `customers/<CU>/`(`customer.md` · `sites/` · `cases/` ·
  `customizations/` · `integrations/` · `tech/`) · 초안 `_inbox/`. 앞머리 `scope`(general | customer) · `customer` 가 폴더와 같아야 범위가 정해진다(`cscore/scope.py`).
  루트 `index.md` · `map.md` 에는 일반 문서와 고객 ID 만, 고객사 문서는 `customers/<CU>/index.md` · `map.md`.
- 시트에 더한 것: 「설치이력」(IH- · 사이트 · 제품마다 판 이력) · 「고객상세」(CS 가 정하는 고객 속성) · 「계약거울」(영업 「계약」 탭을 비춤),
  사이트 환경 칸(OS · WAS · DB 판 · 설치 모듈 · 작업 창), 커스터마이징 「상태」.
- 질문마다 모델이 어느 고객 · 사이트 이야기인지 정하고(시트 값으로 검증 · 판단 못 하면 일반만), 답 모델이 부르는 `sheet.py` · `wiki.py` 를
  `CS_SCOPE` 로 그 고객사 + 일반에 묶는다. 근거 줄에 범위 밖 경로 · ID 가 있으면 답을 내보내지 않는다.
- 옛 꼴 옮기기: `CS_AGENT_CONFIG=cs-agent.example.json python3 tools/migrate_customer_wiki.py`(계획만) → `--execute`. 지우지 않는다(드라이브는 옮기기만), 다시 돌리면 할 일 0.
  회사 작업 공간에는 `--company` 없이는 실행하지 않는다.
- 공유: 영업은 CS 폴더 전체가 아니라 시트 파일 · `general/` · 루트 색인 · 지도 · 자기 고객 폴더(그룹 파일 `customer_owners: {CU: [메일]}`)만 본다.
  `python3 tools/sheet.py apply-accounts --groups <파일> --dry-run [--prune]`(옛 표의 「영업 → CS 폴더 보기」는 `--prune` 일 때만 지움).
- 실제 모델 평가(누출 0): `python3 tools/eval_scope.py --out /tmp/cb/scope-eval.json`(가상 자료 `eval/scope/` — 구글을 부르지 않음, claude -p 약 21번).

## 이력
M1 · M2 코드는 공장 저장소 가지 `feat/cs-domain-orchestrator-wiki` 의 `cs/`(7def013 · db89f33)에서 `git subtree split` 으로 옮겼다(이력 보존).
GitHub 저장소 · push 는 오케스트레이터가 따로 한다(원격 없음).

## 유지보수 접수

공장 대시보드의 새 요청에서 유지보수를 체크하고 사이트를 선택한다. 현장 · CS의 유지보수 보드에서 질문과 보완, 방문 결과를 같은 사건에 남긴다. 일반 공장 오케스트레이터가 propose 사건에서 유지보수 스킬을 실행한다. CS 폴러는 중복 처리하지 않는다. 처리 결과는 접수함의 CS 보호 열에만 기록한다.

- 최초 설치 시 `python3 tools/maintenance_setup.py`로 추가될 항목을 확인하고 `--apply`로 적용한다. 사이트의 고객ID, 설치 판, OS, DB 종류·확장과 DB 판 및 필요 시 반입용 이메일을 채운다.
- CS 위키 루트의 사이트ID 폴더 또는 고객 위키의 해당 사이트 문서에 환경과 커스터마이징을 적는다. 빈 DB 재현에 사용할 스키마는 아래와 같이 JSON 코드 블록으로 넣는다. 운영 데이터와 접속 정보는 제외한다. 기존 환경 값이 충돌하면 보완 후 재시험한다.

```json
{"os":"debian:13","db":"sqlite:3.46.1","version":"1.0.0","schema":{"orders":{"id":"INTEGER"}}}
```

- cs-agent.json의 maintenance_sites 아래 자동 등록한 Lite 사이트는 frontend-snapshot 매핑을 유지한다. 별도 포크를 수동 등록할 때는 사이트 ID마다 fork와 upstream(각각 https://github.com/조직/저장소.git), base(예: main), image(로컬 개발 이미지)를 지정한다. 비공개 fork와 원본 관계, 쓰기 권한을 확인한 뒤 사이트별 컨테이너에서 작업한다. ffmpeg, Whisper 캐시, macOS Vision 또는 Tesseract, Docker, gh와 git이 필요하다.
- .claude/skills/maintenance-case/SKILL.md의 context, work, reply 절차를 사용한다. 시험 후 검수한 결과는 maintenance/사이트ID/사건ID 브랜치에 남긴다.
- 반입 후 `python3 파일.py --help`로 인자를 확인하고 사이트, 판, DB와 필요 시 소켓을 지정한다. 기본 실행은 점검만 한다. 백업·복원 방안과 서비스 영향을 검토한 후 현장 담당자가 직접 --apply를 선택한다.
- 시트의 반입용 이메일만 사용하고 Gmail 초안 권한이 없으면 사건 폴더에 .eml을 남긴다. Drive 앱이 다르면 폴러 계정이 해당 첨부를 읽을 수 있는지 먼저 확인한다. 자동 발송은 없다.
- 현장 보고가 들어오면 지원이력의 결과 열에 차이를 적는다. 제품개선 초안은 일반 요청 입력창에서, 위키 후보는 _inbox에서 담당자가 고객 식별 정보와 기술 내용을 확인한 뒤 확정한다.
