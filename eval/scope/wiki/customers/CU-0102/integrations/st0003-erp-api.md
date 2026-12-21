---
id: integration-st0003-erp
type: integration
title: ST-0003 ERP 작업지시 연동
summary: 상시 API — work_order 에 쓰므로 4.3 마이그레이션 전에 멈춰야 함
scope: customer
customer: CU-0102
sites: [ST-0003]
products: [벼리 MES]
versions: [4.3]
related:
  - {to: ../sites/ST-0003.md, rel: site-of}
  - {to: ../../../general/releases/4.3.md, rel: affects}
source: drive
status: verified
updated: 2026-12-20
---

시트 `IN-0002`. ERP(가상)와 작업지시를 상시 API 로 주고받는다. 4.3 마이그레이션은 `work_order` 를 UPDATE · ALTER 하므로 이 연동이 살아 있으면 잠금을 기다리며 멈춘다. 4단계 전에 연동을 끊는다.
