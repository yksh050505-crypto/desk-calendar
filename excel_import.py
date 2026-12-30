"""엑셀에서 일정과 근무표를 읽는다.

1) 목록형: 머리글에 '날짜'와 '제목'(또는 '근무')이 있는 표
2) 근무표형: 머리글에 1, 2, 3 … 31일이 가로로 있고 왼쪽에 이름이 있는 표
"""
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time

from openpyxl import Workbook, load_workbook

from model import Event

_HEAD = {
    "date": {"날짜", "일자", "시작일", "일시"},
    "end": {"종료일", "끝나는날"},
    "time": {"시간", "시각", "시작시간"},
    "title": {"제목", "내용", "일정", "일정명", "행사", "행사명", "업무"},
    "note": {"메모", "비고", "상세"},
    "shift": {"근무", "근무조", "교대"},
}


@dataclass
class Roster:
    sheet: str
    year: int
    month: int
    people: dict               # 이름 -> {일: 근무}


@dataclass
class Result:
    events: list = field(default_factory=list)
    shifts: dict = field(default_factory=dict)
    rosters: list = field(default_factory=list)
    skipped: list = field(default_factory=list)   # 읽지 못한 줄 설명


def _text(v):
    return "" if v is None else str(v).strip()


def _date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    m = re.match(r"(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})", _text(v))
    if not m:
        return None
    try:
        return date(*map(int, m.groups()))
    except ValueError:
        return None


def _time(v):
    if isinstance(v, (datetime, time)):
        return v.strftime("%H:%M")
    m = re.match(r"(\d{1,2})\s*[:시]\s*(\d{1,2})?", _text(v))
    if m and int(m[1]) < 24 and int(m[2] or 0) < 60:
        return f"{int(m[1]):02d}:{int(m[2] or 0):02d}"
    return ""


def _day(v):
    """머리글 칸의 '일'. 날짜 서식이면 (일, 날짜)."""
    if isinstance(v, (datetime, date)):
        return v.day, _date(v)
    m = re.fullmatch(r"(\d{1,2})(?:\.0)?\s*일?", _text(v))
    return (int(m[1]), None) if m else (0, None)


def _read_list(name, rows, res):
    for i, row in enumerate(rows[:15]):
        cols = {}
        for c, v in enumerate(row):
            label = re.sub(r"\s", "", _text(v))
            for key, words in _HEAD.items():
                if label in words:
                    cols.setdefault(key, c)
        if "date" in cols and ("title" in cols or "shift" in cols):
            break
    else:
        return False

    for n, row in enumerate(rows[i + 1:], start=i + 2):
        if not any(_text(v) for v in row):
            continue
        get = lambda key: row[cols[key]] if key in cols else None
        d, title, shift = _date(get("date")), _text(get("title")), _text(get("shift"))
        if d is None or not (title or shift):
            res.skipped.append(f"{name} {n}행")
            continue
        if shift:
            res.shifts[d.isoformat()] = shift
        if title:
            end = _date(get("end"))
            # '일시' 한 칸에 날짜와 시간이 같이 있는 경우
            when = get("date")
            t = _time(get("time"))
            if not t and isinstance(when, datetime) and (when.hour or when.minute):
                t = _time(when)
            res.events.append(Event(
                title=title, start=d.isoformat(),
                end=end.isoformat() if end and end > d else "",
                time=t, note=_text(get("note"))))
    return True


def _read_roster(name, rows, res, today):
    for i, row in enumerate(rows[:20]):
        days = [_day(v) for v in row]
        first = next((c for c, x in enumerate(days) if x[0] == 1), None)
        if first is None:
            continue
        n = 0
        while first + n < len(days) and days[first + n][0] == n + 1:
            n += 1
        if n >= 28:
            break
    else:
        return False

    if days[first][1]:
        year, month = days[first][1].year, days[first][1].month
    else:
        head = " ".join([name] + [_text(v) for r in rows[:i] for v in r])
        ym = re.search(r"(\d{4})\s*[-./년]\s*(\d{1,2})", head)
        m = re.search(r"(\d{1,2})\s*월", head)
        year = int(ym[1]) if ym else today.year
        month = int(ym[2]) if ym else int(m[1]) if m else today.month
        if not 1 <= month <= 12:
            month = today.month

    people = {}
    for row in rows[i + 1:]:
        left = [_text(v) for v in row[:first] if _text(v)]
        codes = {d + 1: _text(row[first + d]) for d in range(n) if _text(row[first + d])}
        # 요일 줄은 이름이 없거나 값이 전부 요일이다
        if not left or not codes or set(codes.values()) <= set("월화수목금토일"):
            continue
        # 왼쪽 칸이 여러 개(번호·이름)면 숫자가 아닌 마지막 값을 이름으로 본다
        words = [w for w in left if not re.fullmatch(r"[\d.]+", w)]
        if words:
            people[words[-1]] = codes
    if people:
        res.rosters.append(Roster(name, year, month, people))
    return bool(people)


def read(path, today=None):
    today = today or date.today()
    wb = load_workbook(path, data_only=True)
    res = Result()
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        if not _read_roster(ws.title, rows, res, today):
            _read_list(ws.title, rows, res)
    return res


def write_template(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "일정"
    ws.append(["날짜", "종료일", "시간", "제목", "메모", "근무"])
    ws.append(["2027-01-04", "", "09:00", "주간 회의(예시)", "지우고 쓰세요", "주"])
    for col, width in zip("ABCDEF", (13, 13, 9, 30, 30, 8)):
        ws.column_dimensions[col].width = width
    wb.save(path)
