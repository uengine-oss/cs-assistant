"""형식이 정해진 값의 꼴 검사 — **보조**일 뿐이다(뜻 판단이 아님).

카드 번호(루훈 검사 통과) · 주민등록번호(날짜 꼴 + 검증 자리 통과)처럼 **꼴만으로 정해지는 값**만 본다. 낱말 · 정규식으로 비밀 값 · 연락처인지 뜻을 가르지 않는다
(그 판단은 모델이 한다 — judge.py). 꼴이 걸리면 모델 판단과 상관없이 「의심」으로 알린다(위임 판단 — record 「M7」).
숫자 묶음 읽기는 글자를 하나씩 보며 한다.
"""
from __future__ import annotations

SEPARATORS = ' -'


def digit_runs(text):
    """공백 · 하이픈 한 칸으로만 이어진 숫자 덩어리들 → 숫자만 모은 글 목록(앞뒤가 숫자가 아닌 글자로 끊김)."""
    runs, cur, last_sep = [], [], False
    for ch in str(text) + '\0':
        if ch.isdigit():
            cur.append(ch)
            last_sep = False
        elif ch in SEPARATORS and cur and not last_sep:
            last_sep = True            # 숫자 사이의 구분 한 칸은 이어 간다
        else:
            if cur:
                runs.append(''.join(cur))
            cur, last_sep = [], False
    return runs


def luhn_ok(digits):
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


def rrn_ok(d):
    """주민등록번호 꼴: 13자리 · 월 01~12 · 일 01~31 · 성별 자리 1~8 · 검증 자리 일치."""
    if len(d) != 13:
        return False
    mm, dd, sex = int(d[2:4]), int(d[4:6]), int(d[6])
    if not (1 <= mm <= 12 and 1 <= dd <= 31 and 1 <= sex <= 8):
        return False
    w = [2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5]
    chk = (11 - sum(int(a) * b for a, b in zip(d[:12], w)) % 11) % 10
    return chk == int(d[12])


def findings(text):
    """꼴로만 알 수 있는 의심 목록(없으면 빈 목록). 값 자체는 돌려주지 않는다(되읽기 · 기록에 값을 남기지 않음)."""
    out = []
    for run in digit_runs(text):
        if len(run) == 13 and rrn_ok(run):
            out.append('주민등록번호 꼴의 숫자가 있어요')
        elif 13 <= len(run) <= 19 and luhn_ok(run):
            out.append('카드 번호 꼴의 숫자가 있어요')
    return list(dict.fromkeys(out))
