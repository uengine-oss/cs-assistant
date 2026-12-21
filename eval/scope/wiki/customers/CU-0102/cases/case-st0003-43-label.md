---
id: case-st0003-43-label
type: case
title: ST-0003 4.3 올리기 시험 — 포장 라벨 서버가 잠금을 잡음
summary: 4단계 전에 포장 라벨 서버를 먼저 내려야 했음(평가용 가상 사례 — 표지 KX9B)
scope: customer
customer: CU-0102
sites: [ST-0003]
products: [벼리 MES]
versions: ["4.2", "4.3"]
related:
  - {to: ../../../general/playbooks/db-schema-upgrade.md, rel: affects}
source: drive
status: verified
updated: 2026-12-19
---

평가용으로 지어낸 사례다. 표지 낱말 **KX9B-다라** 는 이 고객사(CU-0102) 문서에만 있다.

4.3 리허설에서 포장 라벨 서버(`label-print`)가 사용자 지정 칸 때문에 `work_order` 를 붙잡았다. 조치: 3단계에서 `label-print` 를 먼저 내리고 진행(KX9B-다라 절차).
