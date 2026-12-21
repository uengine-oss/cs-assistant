---
id: map-cu-0102
type: index
title: CU-0102 고객사 위키 지도
summary: 이 고객사 문서의 링크 지도(계산 결과)
scope: customer
customer: CU-0102
sites: []
products: []
versions: []
related: []
source: drive
status: verified
updated: 2026-12-20
---

# CU-0102 고객사 위키 지도

이 고객사 문서와 그 문서가 가리키는 일반 문서의 지도예요. 실선은 확인된 관계, 점선은 끊긴 링크예요.

<!-- cs-wiki:auto-start (아래는 자동으로 다시 만들어져요 — 손으로 고치지 마세요) -->
```mermaid
flowchart LR
  n0["case-st0003-43-label<br/>ST-0003 4.3 올리기 시험 — 포장 라벨 서버가 잠금을 잡음"]
  n1["case-st0003-index-rebuild<br/>5단계 인덱스 재생성 4시간 — 작업 창 넘김"]
  n2["customer-cu-0102<br/>CU-0102 고객 개요"]
  n3["integration-st0003-erp<br/>ST-0003 ERP 작업지시 연동"]
  n4["site-st0003<br/>다라물산 김해 1공장(가상) 사이트 특징"]
  n5["playbook-db-schema-upgrade<br/>벼리 MES 판 올리기 — DB 스키마가 바뀌는 판"]
  n6["release-4-3<br/>벼리 MES 4.3 판 올리기 주의"]
  n0 -->|affects| n5
  n1 -->|site-of| n4
  n1 -->|affects| n5
  n2 -->|링크| n4
  n3 -->|site-of| n4
  n3 -->|affects| n6
  n4 -->|see-also| n1
  n4 -->|see-also| n3
  n4 -->|affects| n6
  n5 -->|upgrade-of| n6
  n6 -->|upgrade-of| n5
  classDef missing stroke-dasharray: 4 3,color:#b42318
```

| 문서 | 관계 | 대상 | 상태 |
|---|---|---|---|
| customers/CU-0102/cases/case-st0003-43-label.md | affects | general/playbooks/db-schema-upgrade.md | 확인 |
| customers/CU-0102/cases/case-st0003-index-rebuild.md | site-of | customers/CU-0102/sites/ST-0003.md | 확인 |
| customers/CU-0102/cases/case-st0003-index-rebuild.md | affects | general/playbooks/db-schema-upgrade.md | 확인 |
| customers/CU-0102/customer.md | 링크 | customers/CU-0102/sites/ST-0003.md | 링크 |
| customers/CU-0102/integrations/st0003-erp-api.md | site-of | customers/CU-0102/sites/ST-0003.md | 확인 |
| customers/CU-0102/integrations/st0003-erp-api.md | affects | general/releases/4.3.md | 확인 |
| customers/CU-0102/sites/ST-0003.md | see-also | customers/CU-0102/cases/case-st0003-index-rebuild.md | 확인 |
| customers/CU-0102/sites/ST-0003.md | see-also | customers/CU-0102/integrations/st0003-erp-api.md | 확인 |
| customers/CU-0102/sites/ST-0003.md | affects | general/releases/4.3.md | 확인 |
| general/playbooks/db-schema-upgrade.md | upgrade-of | general/releases/4.3.md | 확인 |
| general/releases/4.3.md | upgrade-of | general/playbooks/db-schema-upgrade.md | 확인 |
<!-- cs-wiki:auto-end -->
