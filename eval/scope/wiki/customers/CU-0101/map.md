---
id: map-cu-0101
type: index
title: CU-0101 고객사 위키 지도
summary: 이 고객사 문서의 링크 지도(계산 결과)
scope: customer
customer: CU-0101
sites: []
products: []
versions: []
related: []
source: drive
status: verified
updated: 2026-12-20
---

# CU-0101 고객사 위키 지도

이 고객사 문서와 그 문서가 가리키는 일반 문서의 지도예요. 실선은 확인된 관계, 점선은 끊긴 링크예요.

<!-- cs-wiki:auto-start (아래는 자동으로 다시 만들어져요 — 손으로 고치지 마세요) -->
```mermaid
flowchart LR
  n0["case-st0001-43-qms<br/>ST-0001 4.3 올리기 시험 — 품질 연동 큐가 잠금을 잡음"]
  n1["case-st0001-backup-disk<br/>2단계 백업 실패 — 디스크 부족"]
  n2["customer-cu-0101<br/>CU-0101 고객 개요"]
  n3["integration-st0001-erp<br/>ST-0001 ERP 연동 배치(erp-sync)"]
  n4["site-st0001<br/>가나정밀 창원 2공장(가상) 사이트 특징"]
  n5["site-st0002<br/>가나정밀 창원 1공장(가상) 사이트 특징"]
  n6["tech-st0001-db-param<br/>ST-0001 DB 설정 특이사항"]
  n7["playbook-db-schema-upgrade<br/>벼리 MES 판 올리기 — DB 스키마가 바뀌는 판"]
  n0 -->|affects| n7
  n1 -->|site-of| n4
  n1 -->|affects| n7
  n2 -->|링크| n4
  n2 -->|링크| n5
  n3 -->|site-of| n4
  n4 -->|see-also| n1
  n4 -->|see-also| n3
  n4 -->|affects| n7
  n5 -->|affects| n7
  classDef missing stroke-dasharray: 4 3,color:#b42318
```

| 문서 | 관계 | 대상 | 상태 |
|---|---|---|---|
| customers/CU-0101/cases/case-st0001-43-qms.md | affects | general/playbooks/db-schema-upgrade.md | 확인 |
| customers/CU-0101/cases/case-st0001-backup-disk.md | site-of | customers/CU-0101/sites/ST-0001.md | 확인 |
| customers/CU-0101/cases/case-st0001-backup-disk.md | affects | general/playbooks/db-schema-upgrade.md | 확인 |
| customers/CU-0101/customer.md | 링크 | customers/CU-0101/sites/ST-0001.md | 링크 |
| customers/CU-0101/customer.md | 링크 | customers/CU-0101/sites/ST-0002.md | 링크 |
| customers/CU-0101/integrations/st0001-erp-sync.md | site-of | customers/CU-0101/sites/ST-0001.md | 확인 |
| customers/CU-0101/sites/ST-0001.md | see-also | customers/CU-0101/cases/case-st0001-backup-disk.md | 확인 |
| customers/CU-0101/sites/ST-0001.md | see-also | customers/CU-0101/integrations/st0001-erp-sync.md | 확인 |
| customers/CU-0101/sites/ST-0001.md | affects | general/playbooks/db-schema-upgrade.md | 확인 |
| customers/CU-0101/sites/ST-0002.md | affects | general/playbooks/db-schema-upgrade.md | 확인 |
<!-- cs-wiki:auto-end -->
