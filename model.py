"""일정·반복·알림·근무 계산. 화면이나 파일을 건드리지 않는다."""
import calendar
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

REPEATS = [
    ("", "반복 안 함"), ("daily", "매일"), ("weekday", "평일마다"),
    ("weekly", "매주"), ("weekly2", "2주마다"), ("monthly", "매월"), ("yearly", "매년"),
]


@dataclass
class Event:
    title: str
    start: str                 # YYYY-MM-DD
    end: str = ""              # 비어 있으면 하루짜리
    time: str = ""             # HH:MM, 비어 있으면 종일
    finish: str = ""           # 끝나는 HH:MM. 하루짜리인데 time보다 이르면 다음 날이다
    note: str = ""
    color: str = ""
    repeat: str = ""
    until: str = ""            # 반복 종료일
    skips: str = ""            # 반복에서 뺀 시작일들 (쉼표 구분)
    remind: int = -1           # 몇 분 전, -1은 없음
    holiday: int = 0           # 1이면 달력에 공휴일로 표시
    author: str = ""
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    rev: int = 0               # 저장될 때마다 +1, 동시 수정 감지용
    team: bool = field(default=False, compare=False)

    @property
    def start_date(self):
        return date.fromisoformat(self.start)

    @property
    def clock(self):
        """'14:00' 또는 '14:00~16:00'. 종일이면 빈 문자열."""
        return f"{self.time}~{self.finish}" if self.finish else self.time

    @property
    def span(self):
        """시작일 뒤로 이어지는 날 수."""
        if not self.end:
            return 0
        return max(0, (date.fromisoformat(self.end) - self.start_date).days)


def phase(ev, now):
    """시간을 정한 오늘 하루짜리 일정이 지금 'next'(남음), 'now'(하는 중), 'past'(지남) 중 어디인가. 아니면 빈 문자열."""
    if not ev.time or ev.span:
        return ""
    t = now.strftime("%H:%M")
    if t < ev.time:
        return "next"
    end = "24:00" if ev.finish and ev.finish < ev.time else ev.finish
    return "now" if t == ev.time or t < end else "past"


def starts_on(ev, d):
    """d가 이 일정(또는 반복 회차)의 시작일인가."""
    s = ev.start_date
    if d < s:
        return False
    if not ev.repeat:
        return d == s
    if ev.until and d.isoformat() > ev.until:
        return False
    if d.isoformat() in ev.skips.split(","):
        return False
    last = calendar.monthrange(d.year, d.month)[1]
    # 31일처럼 없는 날은 그달 말일로 당긴다
    same_day = d.day == min(s.day, last)
    return {
        "daily": True,
        "weekday": d.weekday() < 5,
        "weekly": (d - s).days % 7 == 0,
        "weekly2": (d - s).days % 14 == 0,
        "monthly": same_day,
        "yearly": d.month == s.month and same_day,
    }[ev.repeat]


def expand(events, first, last):
    """{날짜: [(일정, 회차 시작일), ...]}, 종일 → 시간순."""
    out = {}
    for ev in events:
        d = first - timedelta(days=ev.span)
        while d <= last:
            if starts_on(ev, d):
                for i in range(ev.span + 1):
                    day = d + timedelta(days=i)
                    if first <= day <= last:
                        out.setdefault(day, []).append((ev, d))
            d += timedelta(days=1)
    for items in out.values():
        items.sort(key=lambda x: (x[0].time, not x[0].team, x[0].title))
    return out


def search(events, text, today):
    """제목이나 메모에 낱말이 모두 든 일정 [(일정, 날짜)]. 다가오는 것부터, 그다음 지난 것. 반복은 한 회차만."""
    words, out = text.lower().split(), []
    for ev in events:
        if not words or not all(w in f"{ev.title} {ev.note}".lower() for w in words):
            continue
        d = ev.start_date
        if ev.repeat:
            near = [today + timedelta(days=n) for n in (*range(366), *range(-1, -366, -1))]
            d = next((x for x in near if starts_on(ev, x)), d)
        out.append((ev, d))
    return sorted(out, key=lambda x: (x[1] < today, abs((x[1] - today).days), x[0].time))


def remind_text(n):
    """'10분 전', '1시간 30분 전'."""
    if n < 0:
        return "없음"
    if n in (0, 1440):
        return "정시" if n == 0 else "하루 전"
    h, m = divmod(n, 60)
    return " ".join(filter(None, [h and f"{h}시간", m and f"{m}분"])) + " 전"


def until_text(when, now):
    """'10분 뒤', '지금', '3분 지남'."""
    mins = int((when - now.replace(second=0, microsecond=0)).total_seconds() // 60)
    return "지금" if not mins else remind_text(abs(mins)).replace(" 전", " 뒤" if mins > 0 else " 지남")


def due_reminders(events, now, fired, late=timedelta(minutes=10)):
    """지금 띄울 알림 [(키, 일정, 일정 시각)]. 시작 후 late가 지나면 띄우지 않는다."""
    out = []
    for ev in events:
        if ev.remind < 0 or not ev.time:
            continue
        hh, mm = map(int, ev.time.split(":"))
        for offset in (-1, 0, 1):
            d = now.date() + timedelta(days=offset)
            when = datetime(d.year, d.month, d.day, hh, mm)
            # 시각을 바꾸면 다시 알리도록 키에 시각을 넣는다
            key = f"{ev.id}|{when.isoformat()}"
            if (key not in fired and when - timedelta(minutes=ev.remind) <= now <= when + late
                    and starts_on(ev, d)):
                out.append((key, ev, when))
    return out


# 고를 수 있는 교대 형태. 한 글자가 하루다
CYCLES = [("주야비휴", "4조2교대"), ("주주야야비휴휴휴", "4조2교대"), ("주야비", "3조2교대"),
          ("주주야야비휴", "3조2교대"), ("주주오오야야휴휴", "4조3교대")]


def shift_for(d, base, overrides, cycle="주야비휴"):
    """그날 근무 이름. 시작 날짜(base)부터 cycle을 되풀이하고, 직접 지정·엑셀(overrides)이 우선한다."""
    if d.isoformat() in overrides:
        return overrides[d.isoformat()]
    if not base or d < date.fromisoformat(base):
        return ""
    return cycle[(d - date.fromisoformat(base)).days % len(cycle)]


def week_start(d, monday=False):
    return d - timedelta(days=d.weekday() if monday else (d.weekday() + 1) % 7)


def month_grid(year, month, monday=False):
    """일요일(monday면 월요일)부터 시작하는 6주(42일)."""
    start = week_start(date(year, month, 1), monday)
    return [start + timedelta(days=i) for i in range(42)]
