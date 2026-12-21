---
id: integration-st0001-erp
type: integration
title: ST-0001 ERP 연동 배치(erp-sync)
summary: 매일 02시 배치 파일 교환 — 판 올릴 때 3단계에서 먼저 멈춘다
scope: customer
customer: CU-0101
sites: [ST-0001]
products: [벼리 MES]
versions: []
related:
  - {to: ../sites/ST-0001.md, rel: site-of}
source: drive
status: verified
updated: 2026-06-13
---

시트 `IN-0001`. 매일 02시에 ERP(가상)와 파일을 주고받는 배치(`erp-sync`)가 돈다. 이 배치가 `work_order` 에 쓰므로 스키마를 바꾸기 전에 멈춘다.
