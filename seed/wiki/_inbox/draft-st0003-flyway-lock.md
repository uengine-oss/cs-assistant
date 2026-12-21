---
id: draft-st0003-flyway-lock
type: case
title: 4.3 올리기 중 마이그레이션 잠금 대기(현장 초안)
summary: 연동 배치를 멈추고 끝냄 — 확정 전 현장 초안
sites: [ST-0003]
products: [벼리 MES]
versions: ["4.2", "4.3"]
related: []
source: drive
status: draft
updated: 2026-12-21
origin: 원격
reporter: 현장 김(가상)
---

예제용 초안. 현장에서 알려 온 내용이며 CS 담당이 확인하기 전이다.

4단계 `flyway migrate` 가 멈춰 있었다. ERP 연동이 `work_order` 를 잡고 있었고, 연동을 멈추자 진행됐다.
