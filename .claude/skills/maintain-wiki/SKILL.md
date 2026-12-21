---
name: maintain-wiki
description: CS 위키(드라이브 `.md`)의 문서 · 색인 · 지도를 관리한다. 큐로 온 위키 제안은 `_inbox/` 초안으로만 남기고, 확정 쓰기는 CS 담당이 이 맥에서 한다.
---

# 위키 관리

- 문서 꼴: 앞머리(`id` `type` `title` `summary` `scope` `customer` `sites` `status` `source` `updated` …) + 마크다운 + 상대 링크. 규칙은 `wiki.py lint` 가 점검한다(앞머리 · 범위 · 끊긴 링크 · 고아 · stale · 사이트 · 시트 ID).
- 범위: 그 고객 · 사이트에만 맞는 글은 `customers/<CU>/<종류 폴더>/`(`scope: customer`, `customer: CU-…` — 고객 개요는 `customer.md`, 기술 기록은 `tech/`), 누구에게나 맞는 판 올리기 절차 · 판별 주의 · 공통 해결법은 `general/<종류 폴더>/`(`scope: general`, 사이트 · 고객 ID 와 이름을 쓰지 않음). 어느 쪽인지는 네가 글의 뜻으로 판단한다.
- 링크: 고객사 문서 → 일반 문서는 된다. 일반 문서 → 고객사 문서, 고객사 A → 고객사 B 는 안 된다(경로 · 제목이 다른 고객 담당에게 보임 — lint 오류). 두 고객사에 걸친 글은 고객사마다 나눠 쓰고, 공통 부분은 일반 문서로 뺀다.
- 고객 속성(계약 · 유지보수 기간 · 담당 · 환경 판)은 위키에 옮겨 적지 않는다 — 시트(고객상세 · 고객거울 · 계약거울 · 사이트 · 설치이력)가 원천이다.
- 점검 `python3 tools/wiki.py lint` 결과를 읽고 고칠 것 · 사람이 정할 것을 나눠 알린다.
- 새 지식 제안(질문 · 접수에서 나온 사례 · 절차)은 `_inbox/` 에 초안 한 파일로 남긴다(`status: draft`, `source: field`). 같은 내용의 기존 문서가 있으면 새 파일 대신 「이 문서에 이렇게 더하자」 제안으로 쓴다. 원문 · 색인 · 지도는 큐 질문으로 고치지 않는다.
- 연락처 · 비밀번호 · 키 · 내부 주소 · 개인정보는 쓰지 않는다(모델 판단 — 의심되면 쓰지 않고 이유를 답).
- 외부(GitHub) 문서는 `source: github` + `source_url` 로 링크만 둔다.
- 색인 · 지도는 문서에서 계산한 결과이므로 손으로 고치지 않는다(`wiki.py build`) 루트 `index.md` · `map.md` 에는 일반 문서와 고객 ID 만, 고객사 문서는 `customers/<CU>/index.md` · `map.md` 에 실린다.
- 옛 꼴(sites/ · cases/ …) 위키를 새 꼴로 옮기는 것은 CS 담당이 이 맥에서 `tools/migrate_customer_wiki.py`(기본 계획만)로 한다.
