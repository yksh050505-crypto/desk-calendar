"""py -3.14 -m unittest test_logic"""
import hashlib
import io
import json
import os
import sqlite3
import tempfile
import threading
import unittest
from unittest import mock
from datetime import date, datetime, timedelta

from openpyxl import Workbook

import excel_import
import ical
import release
import winpin
from holidays_kr import holidays
from model import Event, due_reminders, expand, month_grid, remind_text, search, shift_for, starts_on, until_text
from quick import parse, read_date, read_time
from store import Conflict, Store, StoreError, backup_daily, copy_db

D = date.fromisoformat


class Quick(unittest.TestCase):
    """한 줄 입력. 2026-12-30은 수요일."""

    def check(self, text, title, start, time="", **kw):
        ev = parse(text, D("2026-12-30"))
        self.assertEqual((ev.title, ev.start, ev.time), (title, start, time), text)
        for k, v in {"end": "", "finish": "", "repeat": "", "remind": -1, **kw}.items():
            self.assertEqual(getattr(ev, k), v, (text, k))

    def test_dates(self):
        self.check("보고서 쓰기", "보고서 쓰기", "2026-12-30")
        self.check("내일 치과", "치과", "2026-12-31")
        self.check("1/2 정산", "정산", "2027-01-02")
        self.check("1월 2일에 정산", "정산", "2027-01-02")
        self.check("15일 월급 확인", "월급 확인", "2027-01-15")
        self.check("31일 마감", "마감", "2026-12-31")
        self.check("금요일 회식", "회식", "2027-01-01")
        self.check("다음 주 월요일 교육", "교육", "2027-01-04")
        self.check("3일 뒤 택배", "택배", "2027-01-02")
        self.check("2027-03-05 점검", "점검", "2027-03-05")
        self.check("1/2~1/5 출장", "출장", "2027-01-02", end="2027-01-05")
        self.check("1월 2일부터 5일까지 출장", "출장", "2027-01-02", end="2027-01-05")

    def test_usual_reminder(self):
        """미리 정한 알림은 시각이 있을 때만 붙고, 따로 적은 알림이 우선한다."""
        got = lambda text, timed=False: parse(text, D("2026-12-30"), None, timed, 30).remind
        self.assertEqual([got("14시 치과"), got("치과"), got("14시 치과 5분 전 알림"), got("치과", True)], [30, -1, 5, 30])

    def test_date_box(self):
        """날짜 칸에 친 말. 시작일은 보던 날짜에서 가까운 쪽, 끝나는 날은 시작일 뒤로 읽는다."""
        today = D("2026-12-30")
        for text, near, after, want in (
                ("1/5", "2026-12-30", False, "2027-01-05"), ("12/10", "2026-12-09", False, "2026-12-10"),
                ("12.10", "2027-01-03", False, "2026-12-10"), ("15", "2026-12-09", False, "2026-12-15"),
                ("1231", "2026-12-30", False, "2026-12-31"), ("105", "2026-12-30", False, "2027-01-05"),
                ("20270305", "2026-12-30", False, "2027-03-05"), ("2027. 3. 5.", "2026-12-30", False, "2027-03-05"),
                ("1월 5일(화)", "2026-12-30", False, "2027-01-05"), ("내일", "2026-12-09", False, "2026-12-31"),
                ("2", "2026-12-30", True, "2027-01-02"), ("12/10", "2026-12-30", True, "2027-12-10"),
                ("13/45", "2026-12-30", False, None), ("2/30", "2026-12-30", False, None),
                ("아무말", "2026-12-30", False, None), ("내일 회의", "2026-12-30", False, None),
                ("", "2026-12-30", False, None)):
            self.assertEqual(read_date(text, today, D(near), after), want and D(want), (text, near, after))

    def test_time_box(self):
        """시간 칸에 친 말. 끝나는 시간은 시작과 견줘 읽는다."""
        for text, start, want in (
                ("09:00", "", "09:00"), ("9", "", "09:00"), ("14", "", "14:00"), ("0930", "", "09:30"),
                ("930", "", "09:30"), ("1637", "", "16:37"), ("9:30", "", "09:30"), ("09:", "", "09:00"),
                ("3", "", "15:00"), ("03", "", "03:00"), ("오후 3시 반", "", "15:30"), ("9시", "", "09:00"),
                ("11", "10:00", "11:00"), ("2", "10:00", "14:00"), ("6", "22:00", "06:00"),
                ("0200", "16:00", "02:00"), ("11:00", "20:00", "11:00"),
                ("25", "", None), ("1290", "", None), ("아무말", "", None), (":30", "", None)):
            self.assertEqual(read_time(text, start), want, (text, start))

    def test_times(self):
        self.check("내일 14시 팀 회의", "팀 회의", "2026-12-31", "14:00")
        self.check("내일 오후 2시 반에 면담", "면담", "2026-12-31", "14:30")
        self.check("3시 회의", "회의", "2026-12-30", "15:00")
        self.check("03시 순찰", "순찰", "2026-12-30", "03:00")
        self.check("새벽 3시 순찰", "순찰", "2026-12-30", "03:00")
        self.check("오전 12시 교대", "교대", "2026-12-30", "00:00")
        self.check("밤 12시 교대", "교대", "2026-12-30", "00:00")
        self.check("9:30 브리핑", "브리핑", "2026-12-30", "09:30")
        self.check("14시~16시 교육", "교육", "2026-12-30", "14:00", finish="16:00")
        self.check("10시부터 2시까지 훈련", "훈련", "2026-12-30", "10:00", finish="14:00")
        self.check("22시~6시 야간 점검", "야간 점검", "2026-12-30", "22:00", finish="06:00")
        self.check("저녁 8시~새벽 2시 당직", "당직", "2026-12-30", "20:00", finish="02:00")
        self.check("오후 2시~4시 면담", "면담", "2026-12-30", "14:00", finish="16:00")
        self.check("14:00~15:30 면담", "면담", "2026-12-30", "14:00", finish="15:30")

    def test_repeat_and_reminder(self):
        self.check("매주 월요일 9시 주간 회의", "주간 회의", "2027-01-04", "09:00", repeat="weekly")
        self.check("매월 10일 정산", "정산", "2027-01-10", repeat="monthly")
        self.check("내일 9시 브리핑 30분 전 알림", "브리핑", "2026-12-31", "09:00", remind=30)
        for text, n in (("5분 전 알림", 5), ("25분전 알림", 25), ("1시간 전 알림", 60), ("한 시간 전 알림", 60),
                        ("1시간 30분 전 알림", 90), ("하루 전 알림", 1440), ("정시 알림", 0), ("알림", 10)):
            self.check(f"내일 9시 브리핑 {text}", "브리핑", "2026-12-31", "09:00", remind=n)
        self.assertEqual([remind_text(n) for n in (-1, 0, 5, 60, 90, 1440)],
                         ["없음", "정시", "5분 전", "1시간 전", "1시간 30분 전", "하루 전"])

    def test_until_text(self):
        now = datetime(2026, 12, 30, 9, 0, 40)
        self.assertEqual([until_text(now.replace(second=0) + timedelta(minutes=n), now) for n in (1440, 90, 1, 0, -3)],
                         ["하루 뒤", "1시간 30분 뒤", "1분 뒤", "지금", "3분 지남"])

    def test_ordinary_words_stay_in_title(self):
        for text in ("14시간 교육 신청", "월간 보고", "금 시세 확인", "매일경제 구독", "일요일이다",
                     "25시 편의점", "2/30 확인", "알림판 교체", "오늘의 집 주문"):
            self.check(text, text, "2026-12-30")
        self.check("내일", "", "2026-12-31")


class Holidays(unittest.TestCase):
    def test_2027_matches_official_calendar(self):
        # 우주항공청 「2027년 월력요항」
        official = """01-01 02-06 02-07 02-08 02-09 03-01 05-01 05-03 05-05 05-13 06-06
            07-17 07-19 08-15 08-16 09-14 09-15 09-16 10-03 10-04 10-09 10-11 12-25 12-27"""
        self.assertEqual(sorted(holidays(2027)), [D(f"2027-{x}") for x in official.split()])

    def test_2026_substitutes(self):
        subs = [d.isoformat() for d, n in sorted(holidays(2026).items()) if n == "대체공휴일"]
        self.assertEqual(subs, ["2026-03-02", "2026-05-25", "2026-08-17", "2026-10-05"])

    def test_overlap_gives_one_substitute(self):
        # 2028년 추석(10/3)과 개천절이 같은 날
        self.assertEqual(holidays(2028)[D("2028-10-05")], "대체공휴일")
        self.assertNotIn(D("2028-10-06"), holidays(2028))


class Recurrence(unittest.TestCase):
    def test_monthly_31_uses_last_day(self):
        ev = Event("월말 보고", "2027-01-31", repeat="monthly")
        self.assertTrue(starts_on(ev, D("2027-02-28")))
        self.assertTrue(starts_on(ev, D("2027-03-31")))
        self.assertFalse(starts_on(ev, D("2027-03-28")))

    def test_leap_day_yearly(self):
        ev = Event("x", "2028-02-29", repeat="yearly")
        self.assertTrue(starts_on(ev, D("2029-02-28")))
        self.assertFalse(starts_on(ev, D("2032-02-28")))

    def test_until_and_skip(self):
        ev = Event("x", "2027-01-04", repeat="weekly", until="2027-01-25", skips="2027-01-11")
        got = sorted(expand([ev], D("2027-01-01"), D("2027-02-28")))
        self.assertEqual([d.day for d in got], [4, 18, 25])

    def test_weekday_and_biweekly(self):
        self.assertFalse(starts_on(Event("x", "2027-01-01", repeat="weekday"), D("2027-01-02")))
        ev = Event("x", "2027-01-04", repeat="weekly2")
        self.assertFalse(starts_on(ev, D("2027-01-11")))
        self.assertTrue(starts_on(ev, D("2027-01-18")))

    def test_multiday_started_before_range(self):
        ev = Event("출장", "2026-12-30", end="2027-01-02")
        self.assertEqual(sorted(expand([ev], D("2027-01-01"), D("2027-01-31"))),
                         [D("2027-01-01"), D("2027-01-02")])

    def test_grid_starts_sunday(self):
        g = month_grid(2027, 1)
        self.assertEqual((g[0], len(g)), (D("2026-12-27"), 42))
        g = month_grid(2027, 1, monday=True)
        self.assertEqual((g[0], len(g)), (D("2026-12-28"), 42))


class Search(unittest.TestCase):
    def test_search(self):
        """다가오는 것부터, 그다음 지난 것은 가까운 순서. 반복은 회차 하나만 나온다."""
        evs = [Event("치과", "2027-01-05"), Event("치과 검진", "2027-03-02"), Event("보고", "2027-02-20", note="치과 비용"),
               Event("매주 치과", "2026-12-02", repeat="weekly"),
               Event("끝난 치과", "2026-12-02", repeat="weekly", until="2026-12-20")]
        find = lambda text: [(e.title, d.isoformat()) for e, d in search(evs, text, D("2027-02-17"))]
        self.assertEqual(find("치과"), [("매주 치과", "2027-02-17"), ("보고", "2027-02-20"), ("치과 검진", "2027-03-02"),
                                      ("치과", "2027-01-05"), ("끝난 치과", "2026-12-16")])
        self.assertEqual(find("검진 치과"), [("치과 검진", "2027-03-02")])
        self.assertEqual(find("  "), [])


class Reminders(unittest.TestCase):
    ev = Event("회의", "2027-01-05", time="00:05", remind=10)

    def test_crosses_midnight_once(self):
        now = datetime(2027, 1, 4, 23, 56)
        [(key, _, when)] = due_reminders([self.ev], now, set())
        self.assertEqual(when, datetime(2027, 1, 5, 0, 5))
        self.assertEqual(due_reminders([self.ev], now, {key}), [])

    def test_not_early_not_too_late(self):
        self.assertEqual(due_reminders([self.ev], datetime(2027, 1, 4, 23, 54), set()), [])
        self.assertEqual(due_reminders([self.ev], datetime(2027, 1, 5, 0, 16), set()), [])


class Shifts(unittest.TestCase):
    def test_starts_on_day_and_override(self):
        f = lambda s, o={}: shift_for(D(s), "2027-01-01", o)
        self.assertEqual([f("2027-01-01"), f("2027-01-02"), f("2027-01-05"), f("2026-12-31")],
                         ["주", "야", "주", ""])            # 시작 날짜 앞은 비어 있다
        self.assertEqual(f("2027-01-01", {"2027-01-01": "연차"}), "연차")
        self.assertEqual(shift_for(D("2027-01-01"), "", {}), "")
        g = lambda s: shift_for(D(s), "2027-01-01", {}, "주주오오야야휴휴")       # 다른 교대 형태
        self.assertEqual("".join(g(f"2027-01-{n:02}") for n in range(1, 10)), "주주오오야야휴휴주")


class Storage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "팀", "cal.db")
        self.a, self.b = Store(self.path, team=True), Store(self.path, team=True)
        self.a.create()

    def tearDown(self):
        self.tmp.cleanup()

    def test_shared_roundtrip_without_wal(self):
        ev = Event("점검", "2027-01-04", time="09:00", note="메모")
        self.a.save(ev)
        [got] = self.b.load()
        self.assertEqual(got, ev)
        self.assertTrue(got.team)
        con = sqlite3.connect(self.path)
        self.assertEqual(con.execute("PRAGMA journal_mode").fetchone()[0], "delete")
        con.close()

    def test_daily_backup(self):
        """하루 한 번만 복사하고 최근 7개만 남긴다. 다른 파일은 건드리지 않는다."""
        folder = os.path.join(self.tmp.name, "백업")
        self.a.save(Event("첫 일정", "2027-01-04"))
        self.assertTrue(backup_daily(self.path, folder, D("2027-01-01")))
        self.a.save(Event("둘째", "2027-01-05"))
        self.assertFalse(backup_daily(self.path, folder, D("2027-01-01")))
        first = os.path.join(folder, "personal-2027-01-01.db")
        self.assertEqual([e.title for e in Store(first).load()], ["첫 일정"])
        copy_db(self.path, os.path.join(folder, "personal.db"))
        for n in range(2, 10):
            backup_daily(self.path, folder, D(f"2027-01-{n:02}"))
        self.assertEqual(sorted(os.listdir(folder)), [f"personal-2027-01-{n:02}.db" for n in range(3, 10)] + ["personal.db"])
        with self.assertRaises(StoreError):                 # 없는 파일을 빈 백업으로 만들지 않는다
            backup_daily(self.path + "x", folder, D("2027-01-20"))
        self.assertEqual(len(os.listdir(folder)), 8)

    def test_old_file_gets_finish_time(self):
        """끝나는 시간이 없던 때의 파일도 그대로 열리고, 예전 프로그램도 같은 파일에 계속 넣을 수 있다."""
        self.a.save(Event("옛 일정", "2027-01-04", time="09:00", note="메모"))
        con = sqlite3.connect(self.path)
        con.execute("ALTER TABLE events DROP COLUMN finish")
        con.commit()
        con.close()
        ts = [threading.Thread(target=Store(self.path).load) for _ in range(4)]     # 여러 PC가 한꺼번에 열어도
        [t.start() for t in ts]
        [t.join() for t in ts]
        [old] = Store(self.path).load()
        self.assertEqual((old.title, old.time, old.finish, old.note), ("옛 일정", "09:00", "", "메모"))
        old.finish = "10:30"
        Store(self.path).save(old)
        self.assertEqual(Store(self.path).load()[0].finish, "10:30")
        con = sqlite3.connect(self.path)
        cols = "id,title,start,end,time,note,color,repeat,until,skips,remind,holiday,author,rev"
        con.execute(f"INSERT INTO events({cols}) VALUES('x','옛 PC','2027-01-05','','','','','','','',-1,0,'',1)")
        con.commit()
        con.close()
        self.assertEqual(len(Store(self.path).load()), 2)

    def test_second_editor_gets_conflict(self):
        self.a.save(Event("점검", "2027-01-04"))
        [x], [y] = self.a.load(), self.b.load()
        x.title = "먼저"
        self.a.save(x)
        y.title = "나중"
        with self.assertRaises(Conflict):
            self.b.save(y)
        with self.assertRaises(Conflict):
            self.b.delete(y)
        self.assertEqual(self.a.load()[0].title, "먼저")

    def test_failed_batch_saves_nothing(self):
        self.a.save(Event("원본", "2027-01-04"))
        [stale] = self.a.load()
        stale.rev = 99
        new = Event("새 일정", "2027-01-05")
        with self.assertRaises(Conflict):
            self.a.save_many([new, stale])
        self.assertEqual(new.rev, 0)
        self.assertEqual([e.title for e in self.a.load()], ["원본"])

    def test_concurrent_writers_lose_nothing(self):
        errors = []

        def work(n):
            try:
                for i in range(10):
                    Store(self.path).save(Event(f"{n}-{i}", "2027-01-04"))
            except Exception as e:
                errors.append(e)
        ts = [threading.Thread(target=work, args=(n,)) for n in range(5)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errors, [])
        self.assertEqual(len(self.a.load()), 50)

    def test_missing_file_is_not_recreated(self):
        s = Store(os.path.join(self.tmp.name, "없음.db"))
        with self.assertRaises(StoreError):
            s.load()
        self.assertFalse(os.path.exists(s.path))

    def test_shifts(self):
        self.a.set_shifts({"2027-01-01": "야", "2027-01-02": "비"})
        self.a.set_shifts({"2027-01-01": None})
        self.assertEqual(self.a.load_shifts(), {"2027-01-02": "비"})


class Ical(unittest.TestCase):
    """다른 달력에서 읽는 .ics 파일."""

    def dump(self, events, first="2027-01-01", last="2027-03-31", shifts={}):
        text = ical.dump(events, {D(k): v for k, v in shifts.items()}, D(first), D(last),
                         datetime(2027, 1, 1, 9, 0))
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        self.assertNotIn("\n", text.replace("\r\n", ""))                  # 줄 끝은 모두 CRLF
        self.assertTrue(all(len(x.encode()) <= 75 for x in text.split("\r\n")))
        out = []
        for line in text.replace("\r\n ", "").split("\r\n"):             # 접힌 줄을 펴서 읽는다
            if line == "BEGIN:VEVENT":
                out.append({})
            elif out and ":" in line:
                k, v = line.split(":", 1)
                out[-1].setdefault(k, v)
        return out

    def test_days_and_times(self):
        a, b, c, d, e = self.dump([
            Event("종일", "2027-01-04"), Event("출장", "2027-01-05", end="2027-01-07"),
            Event("회의", "2027-01-08", time="09:00", finish="10:30", remind=10, rev=3),
            Event("야간", "2027-01-31", time="22:00", finish="06:00"),
            Event("행사", "2027-02-01", end="2027-02-02", time="13:00")])
        self.assertEqual((a["DTSTART;VALUE=DATE"], a["DTEND;VALUE=DATE"]), ("20270104", "20270105"))
        self.assertEqual((b["DTSTART;VALUE=DATE"], b["DTEND;VALUE=DATE"]), ("20270105", "20270108"))
        self.assertEqual((c["DTSTART"], c["DTEND"]), ("20270108T000000Z", "20270108T013000Z"))      # 한국 시각은 9시간 빠르다
        self.assertEqual((c["TRIGGER"], c["SEQUENCE"], c["DTSTAMP"]), ("-PT10M", "3", "20270101T000000Z"))
        self.assertEqual((d["DTSTART"], d["DTEND"]), ("20270131T130000Z", "20270131T210000Z"))      # 다음 날 06:00
        self.assertEqual((e["DTSTART"], e["DTEND"]), ("20270201T040000Z", "20270202T150000Z"))      # 끝 시각이 없으면 마지막 날 자정까지
        self.assertNotIn("TRIGGER", a)

    def test_text_is_safe(self):
        got, = self.dump([Event("점심, 저녁; 가\\나 " + "긴제목" * 30, "2027-01-04", note="첫 줄\n둘째 줄")])
        self.assertEqual(got["SUMMARY"], "점심\\, 저녁\\; 가\\\\나 " + "긴제목" * 30)
        self.assertEqual(got["DESCRIPTION"], "첫 줄\\n둘째 줄")

    def test_repeats_in_range(self):
        ev = Event("월말", "2027-01-31", repeat="monthly", skips="2027-03-31")
        got = self.dump([ev], last="2027-04-30")
        self.assertEqual([x["DTSTART;VALUE=DATE"] for x in got], ["20270131", "20270228", "20270430"])
        self.assertEqual(len({x["UID"] for x in got}), 3)
        self.assertEqual([x["UID"] for x in got], [x["UID"] for x in self.dump([ev], last="2027-04-30")])   # 다시 보내도 같은 일정
        trip = Event("연말 출장", "2026-12-30", end="2027-01-02")               # 기간 앞에서 시작해 걸친 것도 넣는다
        self.assertEqual(len(self.dump([trip, Event("지난 일", "2026-12-31")])), 1)

    def test_shifts(self):
        a, b = self.dump([], shifts={"2027-01-04": "주간", "2027-01-05": "야간"})
        self.assertEqual((a["SUMMARY"], a["DTSTART;VALUE=DATE"], a["TRANSP"]), ("주간", "20270104", "TRANSPARENT"))
        self.assertNotEqual(a["UID"], b["UID"])


class Excel(unittest.TestCase):
    def read(self, rows, title="Sheet"):
        wb = Workbook()
        wb.active.title = title
        for r in rows:
            wb.active.append(r)
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "a.xlsx")
            wb.save(p)
            return excel_import.read(p, today=D("2027-03-10"))

    def test_list(self):
        r = self.read([
            ["2027년 주요 일정"],
            ["날짜", "종료일", "시간", "제 목", "비고", "근무"],
            [datetime(2027, 1, 4), None, "9:30", "회의", "3층", "주"],
            ["2027.1.5", "2027.1.7", None, "교육", None, None],
            ["미정", None, None, "날짜 없음", None, None]])
        self.assertEqual([(e.start, e.end, e.time, e.title, e.note) for e in r.events],
                         [("2027-01-04", "", "09:30", "회의", "3층"),
                          ("2027-01-05", "2027-01-07", "", "교육", "")])
        self.assertEqual(r.shifts, {"2027-01-04": "주"})
        self.assertEqual(r.skipped, ["Sheet 5행"])

    def test_roster(self):
        r = self.read([
            ["2027년 2월 근무표"],
            ["번호", "성명"] + list(range(1, 29)),
            [None, None] + list("월화수목금토일") * 4,
            [1, "김가나"] + ["주", "야", "비", "휴"] * 7,
            [2, "이다라"] + [None] + ["야"] * 27])
        [g] = r.rosters
        self.assertEqual((g.year, g.month, list(g.people)), (2027, 2, ["김가나", "이다라"]))
        self.assertEqual(g.people["김가나"][2], "야")
        self.assertNotIn(1, g.people["이다라"])

    def test_template_is_readable(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "t.xlsx")
            excel_import.write_template(p)
            r = excel_import.read(p)
        self.assertEqual((len(r.events), len(r.shifts), r.skipped), (1, 1, []))


class Autostart(unittest.TestCase):
    def test_packaged_uses_startup_task(self):
        """스토어 앱은 레지스트리를 건드리지 않고, 윈도가 막으면 False를 돌려준다."""
        self.assertFalse(winpin.packaged())
        with mock.patch.object(winpin, "packaged", return_value=True), mock.patch.object(winpin, "winreg") as reg:
            for state, on, ok in ((True, True, True), (False, True, False), (False, False, True)):
                with mock.patch.object(winpin, "_startup_task", return_value=state):
                    self.assertEqual((winpin.set_autostart(on, "x"), winpin.autostart()), (ok, state))
            reg.CreateKey.assert_not_called()



class Release(unittest.TestCase):
    def latest(self, url):
        with mock.patch.object(release, "urlopen") as get:
            get.return_value.__enter__.return_value.url = url
            return release.latest()

    def test_reads_version_from_address(self):
        self.assertEqual(self.latest("https://github.com/a/b/releases/tag/v1.10.0"), "1.10.0")
        for url in ("https://github.com/a/b/releases", "https://login.example/?to=x", "https://github.com/a/b/releases/tag/v2-beta"):
            with self.assertRaises(ValueError):     # 릴리스가 없거나 로그인 화면으로 넘어갔다
                self.latest(url)

    def test_compares_as_numbers(self):
        with mock.patch.object(release, "VERSION", "1.9.0"):
            self.assertEqual([release.is_newer(v) for v in ("1.10.0", "2.0", "1.9.0", "1.8.9", "")],
                             [True, True, False, False, False])

    def install(self, body, digest, **patches):
        """임시 폴더의 exe를 바꿔 보고 남은 파일을 돌려준다."""
        info = json.dumps({"assets": [{"name": release.ASSET, "digest": digest}]}).encode()
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "내 달력.exe")
            with open(exe, "wb") as f:
                f.write(b"old")
            try:
                with mock.patch.object(release, "_open", side_effect=[io.BytesIO(info), io.BytesIO(body)]):
                    release.install("9.9", exe)
                error = None
            except (OSError, ValueError) as e:
                error = e
            left = {}
            for name in os.listdir(tmp):
                with open(os.path.join(tmp, name), "rb") as f:
                    left[name] = f.read()
            return error, left

    def test_install_swaps_file(self):
        good = "sha256:" + hashlib.sha256(b"new").hexdigest()
        self.assertEqual(self.install(b"new", good), (None, {"내 달력.exe": b"new", "내 달력.exe.old": b"old"}))

    def test_failed_install_keeps_old_file(self):
        good, same = "sha256:" + hashlib.sha256(b"new").hexdigest(), {"내 달력.exe": b"old"}
        for body, digest in ((b"ne", good), (b"new", None)):        # 덜 받았다, 검증값이 없다
            error, left = self.install(body, digest)
            self.assertIsInstance(error, ValueError)
            self.assertEqual(left, same)
        swap = os.replace

        def blocked(a, b):
            if a.endswith(".new"):
                raise PermissionError("백신이 막음")
            swap(a, b)
        with mock.patch.object(release.os, "replace", blocked), mock.patch.object(release.time, "sleep") as rest:
            error, left = self.install(b"new", good)
        self.assertEqual(rest.call_count, 4)
        self.assertIsInstance(error, PermissionError)
        self.assertEqual(left, same)
        release.quitting.set()
        self.addCleanup(release.quitting.clear)
        self.assertEqual(self.install(b"new", good)[1], same)       # 받는 중에 껐다

    def test_store_package_has_same_version(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "build_msix.ps1"), encoding="utf-8-sig") as f:
            self.assertIn(f"$Version = '{release.VERSION}.0'", f.read())


if __name__ == "__main__":
    unittest.main()
