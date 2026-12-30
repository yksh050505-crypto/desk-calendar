"""한 줄로 적은 말을 일정으로 바꾼다. 예: '내일 14시 치과', '매주 월요일 9시 주간 회의'."""
import re
from datetime import date, timedelta

from model import Event

DAYS = "월화수목금토일"
_REPEAT = [(r"매일", "daily"), (r"평일마다|평일 매일", "weekday"), (r"격주|2주마다", "weekly2"),
           (r"매주", "weekly"), (r"매월|매달", "monthly"), (r"매년", "yearly")]
_REMIND = r"(?:(정시)|(하루) ?전|(?:(\d{1,2}|한) ?시간)?(?: ?(\d{1,4})분)? ?전)? ?알림"
_B, _E = r"(?<![^\s~])", r"(?:에는|에)?(?![^\s~])"      # 낱말의 앞뒤. '토요일에'의 '에'는 버린다
_CLOCK = (r"(?:(오전|오후|아침|낮|저녁|밤|새벽) ?)?(?:(\d{1,2}):(\d{2})"
          r"|(\d{1,2})시(?: ?(\d{1,2})분| ?(반))?)")


def _clock(m, i=1):
    """시각 묶음을 'HH:MM'으로. 틀린 시각이면 None."""
    half, h1, m1, h2, m2, ban = m.groups()[i - 1:i + 5]
    raw = h1 or h2
    h, mi = int(raw), int(m1 or m2 or (30 if ban else 0))
    if half in ("오후", "낮", "저녁", "밤"):
        h = 0 if half == "밤" and h == 12 else h + 12 if h < 12 else h
        if half == "낮" and h == 23:
            h = 11
    elif half in ("오전", "새벽", "아침"):
        h = 0 if h == 12 else h
    elif h2 and 1 <= h <= 6 and len(raw) == 1:
        h += 12         # '3시 회의'는 오후로 본다. 새벽은 '03시'나 '새벽 3시'
    return f"{h:02}:{mi:02}" if h < 24 and mi < 60 else None


def _finish(m, i, start):
    """끝나는 시각. '10시~2시'의 2시처럼 시작보다 이르면 오후로, 그래도 이르면('22시~6시') 다음 날 오전으로 본다."""
    got, h = _clock(m, i), int(m.group(i + 1) or m.group(i + 3))
    if got and got < start and h < 12 and not m.group(i):
        pm = f"{h + 12:02}{got[2:]}"
        return pm if pm > start else f"{h:02}{got[2:]}"
    return got


def _ymd(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _next_md(today, m, d):
    """올해 지났으면 내년."""
    got = _ymd(today.year, m, d)
    return got if got and got >= today else _ymd(today.year + 1, m, d) or got


def _next_day(today, d):
    """이번 달에 지났으면 그 날짜가 있는 다음 달."""
    y, m = today.year, today.month
    for _ in range(3):
        got = _ymd(y, m, d)
        if got and got >= today:
            return got
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return None


def _date(text, today):
    """첫 날짜 표현 -> (날짜, 앞, 뒤)."""
    monday = today - timedelta(days=today.weekday())
    rules = [
        (r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", lambda m: _ymd(*map(int, m.groups()))),
        (r"(\d{4})년 ?(\d{1,2})월 ?(\d{1,2})일", lambda m: _ymd(*map(int, m.groups()))),
        (r"(\d{1,2})월 ?(\d{1,2})일", lambda m: _next_md(today, int(m[1]), int(m[2]))),
        (r"(\d{1,2})/(\d{1,2})", lambda m: _next_md(today, int(m[1]), int(m[2]))),
        (r"(이번|다음|다다음) ?주 ?([월화수목금토일])(?:요일|욜)",
         lambda m: monday + timedelta(weeks=("이번", "다음", "다다음").index(m[1]), days=DAYS.index(m[2]))),
        (r"([월화수목금토일])(?:요일|욜)", lambda m: today + timedelta(days=(DAYS.index(m[1]) - today.weekday()) % 7)),
        (r"(\d{1,2})일 ?(?:뒤|후)", lambda m: today + timedelta(days=int(m[1]))),
        (r"(오늘|내일|모레|글피)", lambda m: today + timedelta(days=("오늘", "내일", "모레", "글피").index(m[1]))),
        (r"(\d{1,2})일", lambda m: _next_day(today, int(m[1]))),
    ]
    for pattern, make in rules:
        m = re.search(_B + pattern + _E, text)
        d = m and make(m)
        if d:
            return d, text[:m.start()], text[m.end():]
    return None, text, ""


def read_date(text, today, near, after=False):
    """날짜 칸에 친 말. '1/5', '15', '1231', '2027-01-05', '내일'. 못 알아들으면 None.

    해나 달을 빼면 near에서 가까운 날로, after면 near부터 뒤로 읽는다.
    """
    text = re.sub(r"\([월화수목금토일]\)", "", text).strip(" .")
    m = re.fullmatch(r"(\d{4})(\d\d)(\d\d)|(\d{4})(?: ?[-./년] ?)(\d{1,2})(?: ?[-./월] ?)(\d{1,2})일?", text)
    if m:
        return _ymd(*(int(g) for g in m.groups() if g))
    m = re.fullmatch(r"(\d{1,2})(?: ?[-./월] ?| )(\d{1,2})일?|(\d{1,2})(\d\d)", text)
    if m:
        mo, d = (int(g) for g in m.groups() if g)
        if after:
            return _next_md(near, mo, d)
        days = filter(None, (_ymd(near.year + n, mo, d) for n in (-1, 0, 1)))
        return min(days, key=lambda x: abs(x - near), default=None)
    m = re.fullmatch(r"(\d{1,2})일?", text)
    if m:
        return _next_day(near, int(m[1])) if after else _ymd(near.year, near.month, int(m[1]))
    got, before, rest = _date(text, today)
    return None if before.strip() or rest.strip() else got


def read_time(text, start=""):
    """시간 칸에 친 말. '9', '0930', '9:30', '오후 3시'. 못 알아들으면 None. start를 주면 끝나는 시간으로 읽는다."""
    text = text.strip().rstrip(":")
    m = re.fullmatch(r"(\d\d)(\d\d)", text)
    exact = m or re.fullmatch(r"\d{1,2}:\d\d", text)     # 분까지 다 적었으면 적은 그대로다
    if m:
        text = f"{m[1]}:{m[2]}"
    text = re.sub(r"^(\d{1,2}?)(\d\d)?$", lambda m: f"{m[1]}시" + (f"{m[2]}분" if m[2] else ""), text)
    m = re.fullmatch(_CLOCK, text)
    return m and (_finish(m, 1, start) if start and not exact else _clock(m))


def parse(text, today, default=None, timed=False, ahead=-1):
    """timed는 시각을 이미 따로 골랐다는 뜻, ahead는 알림을 안 적었을 때 쓸 값. Event를 돌려준다. 제목이 없으면 title이 빈 문자열이다. 못 알아들은 말은 제목에 남는다."""
    repeat, remind, time, finish, end = "", -1, "", "", ""
    text = " ".join(text.split())
    m = re.search(_B + _REMIND + _E, text)
    if m:
        at, day, h, mi = m.groups()
        n = 0 if at else 1440 if day else int(h.replace("한", "1") if h else 0) * 60 + int(mi or 0)
        n = n if at or n else 10            # 그냥 '알림'은 10분 전
        if n <= 1440:
            remind = n
            text = text[:m.start()] + " " + text[m.end():]
    for pattern, value in _REPEAT:
        text, n = re.subn(_B + f"(?:{pattern})" + _E, " ", text, count=1)
        if n:
            repeat = value
            break

    m = re.search(_B + _CLOCK + r"(?: ?(?:~|-|부터) ?" + _CLOCK + r"(?:까지)?)?" + _E, text)
    if m and _clock(m):
        time = _clock(m)
        if m.group(8) or m.group(10):
            finish = _finish(m, 7, time) or ""
            finish = "" if finish == time else finish
        text = text[:m.start()] + " " + text[m.end():]

    text = re.sub(r"(?<=[일\d])부터 ?", " ~ ", text)
    text = re.sub(r"(?<=[일\d])까지(?!\S)", "", text)
    text = re.sub(r" ?~ ?", " ~ ", text)
    text = " ".join(text.split())
    start, before, after = _date(text, today)
    if start:
        tail = after.lstrip()
        if tail.startswith("~"):
            last, front, rest = _date(tail[1:].strip(), start)
            if last and not front.strip():
                end, after = last.isoformat() if last > start else "", rest
        text = before + " " + after
    title = " ".join(text.split()).strip(" ~,")
    if not (time or timed):
        remind = -1     # 시각이 없으면 알릴 때를 정할 수 없다
    elif remind < 0:
        remind = ahead
    return Event(title, (start or default or today).isoformat(), end=end, time=time, finish=finish,
                 repeat=repeat, remind=remind)
