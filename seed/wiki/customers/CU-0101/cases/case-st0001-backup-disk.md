---
id: case-st0001-backup-disk
type: case
title: 2단계 백업 실패 — 디스크 부족
summary: 남은 디스크가 백업 크기보다 작아 pg_dump 가 70% 에서 멈춤(SP-0002)
scope: customer
customer: CU-0101
sites: [ST-0001]
products: [벼리 MES]
versions: [4.1.0, 4.2]
related:
  - {to: ../../../general/playbooks/db-schema-upgrade.md, rel: affects}
  - {to: ../sites/ST-0001.md, rel: site-of}
source: drive
status: verified
updated: 2026-06-13
---

예제용 사례(`SP-0002`, 옛 번호 `FC-0002`).

**증상:** 2단계 `pg_dump` 가 70% 쯤에서 「No space left on device」로 멈췄다.

**원인:** 데이터 디스크 여유가 12GB 뿐인데 백업 파일은 18GB 였다.

**조치:** 지난달 로그를 반입 USB 로 옮겨 30GB 를 비우고 백업을 처음부터 다시 했다(40분 늦어짐).

**남은 위험:** 로그가 다시 쌓이면 다음 판 때 같은 일이 생긴다.

**How to apply:** 2단계 백업 전에 `df -h` 로 남은 디스크가 백업 크기의 두 배 이상인지 본다.
