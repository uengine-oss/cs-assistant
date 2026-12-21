---
id: tech-st0001-db-param
type: tech-note
title: ST-0001 DB 설정 특이사항
summary: work_mem 을 표준보다 크게 둠 — 판 올리기 후 되돌리지 말 것(평가용 표지 KX3T)
scope: customer
customer: CU-0101
sites: [ST-0001]
products: [벼리 MES]
versions: []
related: []
source: drive
status: verified
updated: 2026-12-19
---

평가용으로 지어낸 기술 기록이다. 표지 낱말 **KX3T-가나**.

이 사이트는 야간 집계 때문에 `work_mem` 을 표준보다 크게 둔다. 판을 올린 뒤 설정 파일을 표준으로 덮어쓰면 집계가 느려진다(KX3T-가나).
