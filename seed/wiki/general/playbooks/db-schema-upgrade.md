---
id: playbook-db-schema-upgrade
type: playbook
title: 벼리 MES 판 올리기 — DB 스키마가 바뀌는 판
summary: 반입물 확인 · 백업 · 멈춤 · Flyway · 데이터 채우기와 인덱스 · 기동 · 확인의 일곱 단계와 되돌리기 기준
scope: general
sites: []
products: [벼리 MES]
versions: [4.2, 4.3]
related:
  - {to: flyway-checksum.md, rel: see-also}
  - {to: ../releases/4.3.md, rel: upgrade-of}
source: drive
status: verified
updated: 2026-12-20
---

예제용 절차다. 스키마가 바뀌는 판은 아래 일곱 단계를 차례대로 한다. 7단계 확인이 30분 안에 통과하지 않으면 2단계 백업으로 되돌린다.

**Why:** 앱만 바꾸는 판과 달리 스키마가 바뀐 판은 되돌릴 때 DB 복원이 필요하다. 폐쇄망 현장에서는 설치 묶음을 다시 받을 수 없고 작업 창도 정해져 있다.

**How to apply:** 현장 작업자가 스키마가 바뀌는 판으로 올린다고 하면 단계 번호(S1~S7)로 안내한다. 사이트 문서나 지난 사례가 걸린 단계에서는 그것을 함께 짚는다.

```mermaid
flowchart TD
  S1["1 반입물 확인"] --> S2["2 백업"]
  S2 --> S3["3 배치 · 앱 멈춤"]
  S3 --> S4["4 스키마 올리기 · Flyway"]
  S4 --> S5["5 데이터 채우기 · 인덱스"]
  S5 --> S6["6 새 판 기동"]
  S6 --> S7{"7 확인"}
  S7 -- 통과 --> DONE["끝 · 사례 남기기"]
  S7 -- 30분 안에 안 됨 --> RB["되돌리기 · 백업 복원"]
```

1. **S1 반입물 확인** — 설치 묶음의 체크섬을 `SHA256SUMS` 와 맞춘다.
2. **S2 백업** — `pg_dump -Fc` 와 설정 폴더 사본. 백업 크기와 남은 디스크를 확인한다.
3. **S3 배치 · 앱 멈춤** — 배치 스케줄러, 앱 서버 순. DB 연결이 0인지 `pg_stat_activity` 로 본다.
4. **S4 스키마 올리기 · Flyway** — `flyway validate` 후 `flyway migrate`. 실패하면 `repair` 하지 말고 본사 기술지원에 연락한다([체크섬 불일치](flyway-checksum.md)).
5. **S5 데이터 채우기 · 인덱스** — 큰 테이블은 `CREATE INDEX CONCURRENTLY`.
6. **S6 새 판 기동** — `/health` 확인. 배치 스케줄러는 마지막에 켠다.
7. **S7 확인** — 작업지시 1건 등록, 실적 1건 입력, 화면 조회. 30분 안에 안 되면 되돌린다.
