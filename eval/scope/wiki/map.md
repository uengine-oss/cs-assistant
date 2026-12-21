---
id: map
type: index
title: CS 위키 지도
summary: 일반 문서의 링크 지도(계산 결과)
scope: general
sites: []
products: []
versions: []
related: []
source: drive
status: verified
updated: 2026-12-20
---

# CS 위키 지도

문서 사이의 링크와 앞머리 관계로 계산한 지도예요. 실선은 확인된 관계, 점선은 끊긴 링크예요.

<!-- cs-wiki:auto-start (아래는 자동으로 다시 만들어져요 — 손으로 고치지 마세요) -->
```mermaid
flowchart LR
  n0["playbook-db-schema-upgrade<br/>벼리 MES 판 올리기 — DB 스키마가 바뀌는 판"]
  n1["playbook-flyway-checksum<br/>Flyway 체크섬 불일치 — repair 로 덮지 않기"]
  n2["release-4-3<br/>벼리 MES 4.3 판 올리기 주의"]
  n0 -->|see-also| n1
  n0 -->|upgrade-of| n2
  n1 -->|see-also| n0
  n2 -->|upgrade-of| n0
  classDef missing stroke-dasharray: 4 3,color:#b42318
```

| 문서 | 관계 | 대상 | 상태 |
|---|---|---|---|
| general/playbooks/db-schema-upgrade.md | see-also | general/playbooks/flyway-checksum.md | 확인 |
| general/playbooks/db-schema-upgrade.md | upgrade-of | general/releases/4.3.md | 확인 |
| general/playbooks/flyway-checksum.md | see-also | general/playbooks/db-schema-upgrade.md | 확인 |
| general/releases/4.3.md | upgrade-of | general/playbooks/db-schema-upgrade.md | 확인 |
<!-- cs-wiki:auto-end -->
