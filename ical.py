"""일정과 근무를 iCal(.ics) 글로 바꾼다. 화면이나 파일을 건드리지 않는다."""
from datetime import datetime, timedelta

from model import starts_on

KST = timedelta(hours=9)


def occurrences(events, first, last):
    """first~last에 하루라도 걸치는 [(일정, 회차 시작일)]. 반복은 회차마다 하나씩."""
    out = []
    for ev in events:
        d = first - timedelta(days=ev.span)
        while d <= last:
            if starts_on(ev, d):
                out.append((ev, d))
            d += timedelta(days=1)
    return out


def _text(s):
    s = s.replace("\r\n", "\n").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return s.replace("\n", "\\n")


def _fold(line):
    """한 줄은 75바이트까지라 넘으면 다음 줄에 빈칸을 두고 잇는다. 한글 한 자를 가르지 않는다."""
    out, size = "", 0
    for ch in line:
        n = len(ch.encode())
        if size + n > 75:
            out, size = out + "\r\n ", 1
        out, size = out + ch, size + n
    return out


def _utc(t):
    return (t - KST).strftime("%Y%m%dT%H%M%SZ")


def _at(d, clock):
    return datetime(d.year, d.month, d.day, *map(int, clock.split(":")))


def _when(ev, d):
    end = d + timedelta(days=ev.span)
    if not ev.time:
        return _days(d, end)
    out = ["DTSTART:" + _utc(_at(d, ev.time))]
    if ev.finish:
        if not ev.span and ev.finish < ev.time:
            end += timedelta(days=1)
        out.append("DTEND:" + _utc(_at(end, ev.finish)))
    elif ev.span:
        out.append("DTEND:" + _utc(_at(end + timedelta(days=1), "00:00")))
    return out


def _days(first, last):
    """종일. 끝 날짜는 마지막 날의 다음 날로 적는 것이 규칙이다."""
    return [f"DTSTART;VALUE=DATE:{first:%Y%m%d}", f"DTEND;VALUE=DATE:{last + timedelta(days=1):%Y%m%d}"]


def dump(events, shifts, first, last, now):
    """shifts는 {날짜: 근무 이름}. UID가 늘 같아서 다시 가져가면 새로 늘지 않고 고쳐진다."""
    stamp = "DTSTAMP:" + _utc(now)
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//DeskCalendar//KO", "CALSCALE:GREGORIAN"]
    for ev, d in occurrences(events, first, last):
        out += ["BEGIN:VEVENT", f"UID:{ev.id}-{d:%Y%m%d}@deskcalendar", stamp, f"SEQUENCE:{ev.rev}",
                *_when(ev, d), "SUMMARY:" + _text(ev.title)]
        if ev.note:
            out.append("DESCRIPTION:" + _text(ev.note))
        if ev.time and ev.remind >= 0:
            out += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + _text(ev.title),
                    f"TRIGGER:-PT{ev.remind}M", "END:VALARM"]
        out.append("END:VEVENT")
    for d, name in shifts.items():
        out += ["BEGIN:VEVENT", f"UID:shift-{d:%Y%m%d}@deskcalendar", stamp, *_days(d, d),
                "SUMMARY:" + _text(name), "TRANSP:TRANSPARENT", "END:VEVENT"]
    return "".join(_fold(x) + "\r\n" for x in [*out, "END:VCALENDAR"])
