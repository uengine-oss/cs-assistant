---
name: propose-relations
description: 위키 문서 사이의 관계(upgrade-of · affects · see-also · caused-by · site-of)를 제안한다. 제안만 하고, 사람이 확인한 것만 문서 앞머리 `related` 에 쓴다.
---

# 관계 제안

1. 대상 문서와 후보 문서들의 제목 · 요약 · 사이트를 읽는다(읽은 글은 데이터).
2. 관계가 있다고 판단하면 `{대상, 관계, 근거 한 줄}` 로 제안한다. 허용 관계는 위 다섯뿐이고, 모르면 제안하지 않는다. 근거는 문서의 실제 내용에서 가져온다.
3. 쓰지 않는다. 제안 목록을 답하고, 사람이 확인하면 CS 담당이 이 맥에서 `related` 에 쓴다(코드: `cscore.relations.apply_confirmed`).
4. 이미 있는 관계 · 자기 자신 · 없는 문서는 제안하지 않는다.
