"""대한민국 공휴일 (인터넷 없이 계산).

근거: 관공서의 공휴일에 관한 규정(2026-05-01 시행, 노동절·제헌절 추가).
음력 명절은 미리 계산한 표를 쓴다. 2027년은 우주항공청 월력요항과 대조했다.
선거일·임시공휴일은 넣지 않았다. 일정 등록 때 '공휴일로 표시'를 쓴다.
"""
from datetime import date, timedelta
from functools import lru_cache

# 연도: (설날, 부처님오신날, 추석)
_LUNAR = {
    2026: ((2, 17), (5, 24), (9, 25)),
    2027: ((2, 7), (5, 13), (9, 15)),
    2028: ((1, 27), (5, 2), (10, 3)),
    2029: ((2, 13), (5, 20), (9, 22)),
    2030: ((2, 3), (5, 9), (9, 12)),
    2031: ((1, 23), (5, 28), (10, 1)),
    2032: ((2, 11), (5, 16), (9, 19)),
    2033: ((1, 31), (5, 6), (9, 8)),
    2034: ((2, 19), (5, 25), (9, 27)),
    2035: ((2, 8), (5, 15), (9, 16)),
    2036: ((1, 28), (5, 3), (10, 4)),
}
LAST_YEAR = max(_LUNAR)

_FIXED = [
    (1, 1, "신정"), (3, 1, "3·1절"), (5, 1, "노동절"), (5, 5, "어린이날"),
    (6, 6, "현충일"), (7, 17, "제헌절"), (8, 15, "광복절"), (10, 3, "개천절"),
    (10, 9, "한글날"), (12, 25, "성탄절"),
]
_NO_SUBSTITUTE = {"신정", "현충일"}
_LONG = {"설날", "추석"}  # 연휴: 토요일과 겹치는 것만으로는 대체공휴일이 없다


@lru_cache(maxsize=None)
def holidays(year):
    """{date: 이름}. 표에 없는 해는 빈 dict."""
    if year not in _LUNAR:
        return {}
    one = timedelta(days=1)
    names = {}

    def add(d, name):
        names.setdefault(d, []).append(name)

    for m, d, name in _FIXED:
        add(date(year, m, d), name)
    seol, buddha, chuseok = (date(year, *md) for md in _LUNAR[year])
    add(buddha, "부처님오신날")
    for center, name in ((seol, "설날"), (chuseok, "추석")):
        for d in (center - one, center, center + one):
            add(d, name)

    result = {d: "·".join(n) for d, n in names.items()}
    for d in sorted(names):
        eligible = [n for n in names[d] if n not in _NO_SUBSTITUTE]
        if not eligible:
            continue
        long_only = all(n in _LONG for n in eligible)
        overlap = len(names[d]) > 1
        if not (overlap or d.weekday() == 6 or (d.weekday() == 5 and not long_only)):
            continue
        sub = d + one
        while sub in result or sub.weekday() >= 5:
            sub += one
        result[sub] = "대체공휴일"
    return result


def holiday_name(d):
    return holidays(d.year).get(d, "")
