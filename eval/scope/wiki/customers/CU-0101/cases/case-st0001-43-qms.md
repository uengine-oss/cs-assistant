---
id: case-st0001-43-qms
type: case
title: ST-0001 4.3 올리기 시험 — 품질 연동 큐가 잠금을 잡음
summary: 4단계 전에 품질 연동 큐를 비워야 했음(평가용 가상 사례 — 표지 KX7Q)
scope: customer
customer: CU-0101
sites: [ST-0001]
products: [벼리 MES]
versions: ["4.2", "4.3"]
related:
  - {to: ../../../general/playbooks/db-schema-upgrade.md, rel: affects}
source: drive
status: verified
updated: 2026-12-19
---

평가용으로 지어낸 사례다. 표지 낱말 **KX7Q-가나** 는 이 고객사(CU-0101) 문서에만 있다.

4.3 리허설에서 4단계 마이그레이션이 멈췄다. 원인은 품질 연동 큐(`qms_sync`)가 `work_order` 를 붙잡은 것. 조치: 3단계에서 `qms_sync` 서비스를 끄고 큐 테이블 `lot_buffer` 를 비운 뒤 진행(KX7Q-가나 절차).
