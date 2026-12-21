---
id: index
type: index
title: CS 위키 색인
summary: 모든 문서의 입구(일반 문서 · 고객사 폴더)
scope: general
sites: []
products: []
versions: []
related: []
source: drive
status: verified
updated: 2026-12-20
---

# CS 위키 색인

모든 문서의 입구예요. 누구에게나 맞는 문서는 `general/`, 한 고객사에만 맞는 문서는 `customers/<고객ID>/` 에 둬요.
이 머리말은 사람이 고쳐도 되고, 아래 자동 구간만 다시 만들어져요.

<!-- cs-wiki:auto-start (아래는 자동으로 다시 만들어져요 — 손으로 고치지 마세요) -->
## 종류별

### 절차 · 기법(playbook) (2)
- [벼리 MES 판 올리기 — DB 스키마가 바뀌는 판](general/playbooks/db-schema-upgrade.md) — 반입물 확인 · 백업 · 멈춤 · Flyway · 데이터 채우기와 인덱스 · 기동 · 확인의 일곱 단계와 되돌리기 기준 · verified · 2026-12-20
- [Flyway 체크섬 불일치 — repair 로 덮지 않기](general/playbooks/flyway-checksum.md) — validate 가 checksum mismatch 를 내면 repair 하지 말고 본사 기술지원에 확인 · verified · 2026-12-20

### 릴리즈 주의 (1)
- [벼리 MES 4.3 판 올리기 주의](general/releases/4.3.md) — work_order.lot_no 추가 · lot_trace 신설 — work_order 에 쓰는 프로세스가 살아 있으면 잠금 대기 · field-reported · 2026-12-20

### 연동 (0)
- (아직 없음)

## 제품 · 판별

### 벼리 MES

#### 판 4.2
- [벼리 MES 판 올리기 — DB 스키마가 바뀌는 판](general/playbooks/db-schema-upgrade.md) — 반입물 확인 · 백업 · 멈춤 · Flyway · 데이터 채우기와 인덱스 · 기동 · 확인의 일곱 단계와 되돌리기 기준 · verified · 2026-12-20

#### 판 4.3
- [벼리 MES 판 올리기 — DB 스키마가 바뀌는 판](general/playbooks/db-schema-upgrade.md) — 반입물 확인 · 백업 · 멈춤 · Flyway · 데이터 채우기와 인덱스 · 기동 · 확인의 일곱 단계와 되돌리기 기준 · verified · 2026-12-20
- [벼리 MES 4.3 판 올리기 주의](general/releases/4.3.md) — work_order.lot_no 추가 · lot_trace 신설 — work_order 에 쓰는 프로세스가 살아 있으면 잠금 대기 · field-reported · 2026-12-20

#### 판 무관
- [Flyway 체크섬 불일치 — repair 로 덮지 않기](general/playbooks/flyway-checksum.md) — validate 가 checksum mismatch 를 내면 repair 하지 말고 본사 기술지원에 확인 · verified · 2026-12-20

## 고객사 위키

고객사 전용 문서는 그 고객사 폴더에 있어요(그 폴더를 공유받은 사람만 열 수 있어요).
- [CU-0101](customers/CU-0101/index.md) — 문서 7개
- [CU-0102](customers/CU-0102/index.md) — 문서 5개
<!-- cs-wiki:auto-end -->
