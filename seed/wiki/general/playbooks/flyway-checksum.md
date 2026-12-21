---
id: playbook-flyway-checksum
type: playbook
title: Flyway 체크섬 불일치 — repair 로 덮지 않기
summary: validate 가 checksum mismatch 를 내면 repair 하지 말고 본사 기술지원에 확인
scope: general
sites: []
products: [벼리 MES]
versions: []
related:
  - {to: db-schema-upgrade.md, rel: see-also}
source: drive
status: verified
updated: 2026-12-20
---

4단계(S4)에서 `flyway validate` 가 「checksum mismatch」를 내면 그 사이트에서 지난 판 마이그레이션 스크립트를 손으로 고쳐 돌린 적이 있다는 뜻이다. `flyway repair` 로 기록을 덮지 않는다.

**Why:** repair 는 손으로 무엇을 고쳤는지 흔적을 지운다. 다음 판 스크립트가 같은 테이블을 다시 바꿀 때 어긋남을 찾을 수 없다(예제용으로 지어낸 노하우).

**How to apply:** 어긋난 스크립트의 판 번호를 적어 본사 기술지원에 연락한다. 작업 창 안에 답이 없으면 옛 판을 기동해 3단계 이전 상태로 돌린다. 절차 전체는 [DB 스키마 판 올리기](db-schema-upgrade.md).
