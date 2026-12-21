---
id: case-st0003-index-rebuild
type: case
title: 5단계 인덱스 재생성 4시간 — 작업 창 넘김
summary: 실적 테이블 인덱스를 CONCURRENTLY 없이 다시 만들어 작업 창을 넘김(SP-0001)
scope: customer
customer: CU-0102
sites: [ST-0003]
products: [벼리 MES]
versions: [4.1.2, 4.2]
related:
  - {to: ../../../general/playbooks/db-schema-upgrade.md, rel: affects}
  - {to: ../sites/ST-0003.md, rel: site-of}
source: drive
status: verified
updated: 2026-09-18
---

예제용 사례(`SP-0001`, 옛 번호 `FC-0001`).

**증상:** 5단계 인덱스 재생성이 4시간 걸려 23시 작업 창을 넘겼다. 그동안 실적 입력이 막혔다.

**원인:** 실적 테이블(`work_result`) 1억 2천만 건의 인덱스를 `CONCURRENTLY` 없이 다시 만들어 테이블 전체가 잠겼다.

**조치:** 인덱스 만들기를 멈추고 `CREATE INDEX CONCURRENTLY` 로 다시 돌렸다. 앱은 옛 인덱스로 먼저 기동해 실적 입력을 풀었다.

**남은 위험:** CONCURRENTLY 는 실패하면 INVALID 인덱스를 남긴다. 끝난 뒤 `\d work_result` 로 확인한다.
