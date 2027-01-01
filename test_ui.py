"""실제 창을 잠깐 띄워 확인한다. py -3.14 test_ui.py [그림 저장 폴더]

사용자 설정과 섞이지 않도록 임시 폴더를 쓴다.
"""
import ctypes
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

TMP = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["DESKCAL_HOME"] = os.path.join(TMP.name, "home")
SHOTS = sys.argv.pop(1) if len(sys.argv) > 1 else TMP.name

from PySide6.QtCore import QDate, QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QLinearGradient, QMouseEvent, QPainter, QPixmap, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCalendarWidget, QCheckBox, QLabel, QPushButton, QSlider, QTableView, QWidget, QWidgetAction

import board
import dialogs
import main
from model import Event
from store import Store

qt = QApplication.instance() or QApplication([])
qt.setQuitOnLastWindowClosed(False)
main.use_korean(qt)
os.makedirs(main.HOME, exist_ok=True)
qt.setFont(main.text_font())
qt.setStyleSheet(main.style_sheet(main.DEFAULTS, main.HOME))
u = ctypes.windll.user32
main.ring = lambda: None        # 시험 중에는 소리를 내지 않는다
main.release.latest = lambda: main.release.VERSION      # 인터넷에 접속하지도 않는다


def wait(cond, sec=8):
    end = time.time() + sec
    while time.time() < end:
        qt.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def config(team, **kw):
    return {**main.DEFAULTS, "name": "홍길동", "team_dir": team, "fired": [],
            "base": "2027-02-01", **kw}


class Ui(unittest.TestCase):
    def setUp(self):
        self.team = tempfile.mkdtemp(dir=TMP.name)
        self.other = Store(os.path.join(self.team, main.TEAM_FILE), team=True)
        self.other.create()
        self.win = main.CalendarWindow(config(self.team))
        self.win.show()
        self.warnings = []
        self.win._warn = lambda *a: self.warnings.append(a)
        self.assertTrue(wait(lambda: self.win.team_ok))

    def tearDown(self):
        wait(lambda: not self.win.jobs)
        self.win.tick_timer.stop()
        self.win.team_timer.stop()
        self.win.card.close()
        self.win.close()
        os.path.exists(main.CONFIG) and os.remove(main.CONFIG)
        personal = os.path.join(main.HOME, "personal.db")
        os.path.exists(personal) and os.remove(personal)

    def on_wallpaper(self, w):
        """투명한 창을 어두운 색과 밝은 색이 섞인 배경 위에 올린 그림."""
        pm = QPixmap(w.size())
        p = QPainter(pm)
        g = QLinearGradient(0, 0, pm.width(), pm.height())
        for at, color in ((0, "#14204a"), (0.45, "#6a5f92"), (0.7, "#f0a878"), (1, "#f7f2e6")):
            g.setColorAt(at, QColor(color))
        p.fillRect(pm.rect(), g)
        img = QImage(w.size(), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        w.render(img, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        p.drawImage(pm.rect(), img)
        p.end()
        return pm

    def test_render(self):
        w = self.win
        for ev in (Event("주간 회의", "2027-02-01", time="09:00", repeat="weekly", remind=10),
                   Event("치과", "2027-02-10", time="18:30", color="#e0823d"),
                   Event("건강검진 예약하고 결과지 받아 오기", "2027-02-17"),
                   Event("보고서", "2027-02-17", time="14:00"), Event("전화", "2027-02-17", time="15:00"),
                   Event("정산", "2027-02-17", time="16:00"), Event("우편", "2027-02-17", time="17:00")):
            w.mine.save(ev)
        self.other.save(Event("설 연휴 비상근무 편성", "2027-02-05", end="2027-02-09", author="김"))
        self.other.save(Event("합동 훈련", "2027-02-17", time="10:00", color="#e5534b", author="김"))
        w.mine.set_shifts({"2027-02-24": "연차"})
        w._reload_mine()
        w.refresh_team()
        self.assertTrue(wait(lambda: len(w.team_events) == 2))
        w.today = date(2027, 2, 17)
        w.toggle_done(next(e for e in w.my_events if e.title == "보고서"), w.today)
        w.year, w.month = 2027, 2
        w._rebuild()
        for name, (cfg, size) in {"main": ({}, (1240, 800)), "clear": ({"clear": 70}, (1240, 800)),
                                  "sky": ({"clear": 7, "theme": "sky"}, (1205, 801)),
                                  "small": ({}, (640, 600)), "slate": ({"theme": "slate"}, (1240, 800))}.items():
            w.cfg.update(cfg)
            w.fit()
            w.resize(*size)
            self.on_wallpaper(w).save(os.path.join(SHOTS, name + ".png"))
        w.set_backdrop("fog")
        w.resize(1240, 800)
        w.input.setText("내일 14시 치과 30분 전 알림")
        w.say("2월 19일(금) '택배' 넣음", lambda: None)
        self.on_wallpaper(w).save(os.path.join(SHOTS, "typing.png"))
        w.input.clear()
        c = w.card
        w.open_day(w.today, listing=w.events_on)
        c.grab().save(os.path.join(SHOTS, "card.png"))
        c.title.setText("다음 주 월요일 오후 2시 면담 10분 전 알림")
        c.title.textEdited.emit(c.title.text())
        c.grab().save(os.path.join(SHOTS, "card_typed.png"))
        c.edit(next(e for e in w.my_events if e.title == "주간 회의"), date(2027, 2, 15))
        wait(lambda: False, 0.3)
        c.grab().save(os.path.join(SHOTS, "card_edit.png"))
        c.new()
        self.type("부서 회의")
        c._set("time", "14:00")
        c._other()
        c._toggle_more()
        wait(lambda: False, 0.3)
        c._set("repeat", "weekly")
        wait(lambda: False, 0.1)
        self.assertLess(c.height(), 720)            # 1366x768 화면에서도 다 보인다
        self.assertEqual(c.note.height(), 56)
        c.grab().save(os.path.join(SHOTS, "card_more.png"))
        c.close()
        w.open_day(date(2027, 2, 25))
        wait(lambda: False, 0.3)
        c.grab().save(os.path.join(SHOTS, "card_empty.png"))
        w.set_backdrop("slate")
        c.new()
        wait(lambda: False, 0.3)
        c.grab().save(os.path.join(SHOTS, "card_dark.png"))
        c.close()
        w.set_backdrop("fog")
        dlg = dialogs.SettingsDialog(w.cfg)
        dlg.show()
        dlg.grab().save(os.path.join(SHOTS, "settings.png"))
        dlg.close()

    # ── 넣기와 고치기 ─────────────────────────────────────
    def where(self, kind, title=None, day=None):
        """화면에서 그 자리를 찾아 가운데 점을 준다."""
        self.win.grab()
        for r, k, v in self.win.hits:
            if k == kind and (title is None or self.win.find(v[0]).title == title) \
                    and (day is None or v == day) and not r.isEmpty():
                return r.center().toPoint()
        self.fail(f"화면에 없음: {kind} {title} {day}")

    def click(self, *a):
        QTest.mouseClick(self.win, Qt.LeftButton, pos=self.where(*a))

    def double(self, pos):
        """윈도가 보내는 순서대로: 누름, 뗌, 두 번째 누름, 뗌."""
        QTest.mouseClick(self.win, Qt.LeftButton, pos=pos)
        QTest.mouseDClick(self.win, Qt.LeftButton, pos=pos)
        QTest.mouseRelease(self.win, Qt.LeftButton, pos=pos)

    def drag(self, a, b, shot=None):
        w = self.win
        QTest.mousePress(w, Qt.LeftButton, pos=a)
        for i in range(1, 6):
            QTest.mouseMove(w, a + (b - a) * i / 5)
        if shot:
            self.on_wallpaper(w).save(os.path.join(SHOTS, shot))
        QTest.mouseRelease(w, Qt.LeftButton, pos=b)

    def day_point(self, d):
        """그 날짜 칸의 오른쪽 아래 빈 곳."""
        r = self.win.cell(self.win.grid.index(d))
        return (r.bottomRight() - QPoint(12, 12)).toPoint()

    def february(self):
        w = self.win
        w.resize(1240, 800)
        w.today, w.year, w.month = date(2027, 2, 17), 2027, 2
        w._rebuild()

    def type(self, text):
        self.win.card.title.setText(text)
        self.win.card.title.textEdited.emit(text)

    def test_click_day_type_enter_undo(self):
        w, c = self.win, self.win.card
        self.february()
        w.grab()
        self.double(self.day_point(date(2027, 2, 24)))
        self.assertTrue(c.isVisible())
        cell = w.cell(w.grid.index(date(2027, 2, 24))).toRect()
        self.assertFalse(c.geometry().intersects(cell.translated(w.pos())))     # 날짜 칸을 가리지 않는다
        self.type("14시 치과")
        self.assertEqual((c.time.text(), c.allday.isChecked(), c.hint.text()), ("14:00", False, "제목: 치과"))
        QTest.keyClick(c.title, Qt.Key_Return)
        [ev] = w.my_events
        self.assertEqual((ev.title, ev.start, ev.time), ("치과", "2027-02-24", "14:00"))
        self.assertEqual((c.isVisible(), c.title.text(), c.scroll.isVisible()), (True, "", False))   # 이어서 적을 수 있다
        self.click("undo")
        self.assertEqual(w.my_events, [])
        self.type("내일")
        QTest.keyClick(c.title, Qt.Key_Return)      # 제목이 없으면 넣지 않는다
        self.assertEqual(w.my_events, [])
        self.type("")
        c.ok.click()
        self.assertEqual((w.my_events, c.hint.text()), ([], "제목을 적어 주세요"))
        c.close()

    def test_time_and_remind_fields(self):
        w, c = self.win, self.win.card
        w.open_day(date(2027, 2, 24))
        now = lambda: (c.v["time"], c.time.text(), c.allday.isChecked())
        self.assertEqual(now(), ("", "09:00", True))
        self.assertFalse(c.lines["remind"].isVisible())
        QTest.mouseClick(c.time.lineEdit(), Qt.LeftButton)      # 시각을 누르면 종일이 풀린다
        self.assertEqual(now(), ("09:00", "09:00", False))
        c.allday.click()
        self.assertEqual(now()[0], "")
        c.allday.click()
        self.assertEqual(now(), ("09:00", "09:00", False))
        c.time.minute = False
        c.time.stepUp()
        self.assertEqual(now()[0], "10:00")
        c.time.minute = True
        c.time.stepDown()
        self.assertEqual(now()[0], "09:55")
        c.time.stepUp()
        c.time.stepUp()
        self.assertEqual(now()[0], "10:05")
        c._set("time", "14:07")
        c.time.stepDown()
        self.assertEqual(now()[0], "14:05")
        c._set("time", "14:07")
        c.time.stepUp()
        self.assertEqual(now()[0], "14:10")
        # 키보드로 친다. Backspace로 시까지 모두 지울 수 있다
        c.time.setFocus()
        c.time.lineEdit().end(False)
        for _ in range(5):
            QTest.keyClick(c.time, Qt.Key_Backspace)
        self.assertEqual(c.time.text(), "")
        QTest.keyClicks(c.time, "1637")
        c.time.editingFinished.emit()
        self.assertEqual(now(), ("16:37", "16:37", False))
        # 알림은 '더 보기' 안에 있고, 접혀 있으면 글로 알려 준다
        c._set("remind", 5)
        self.assertEqual((c.lines["remind"].isVisible(), c.hint.text()), (False, "알림 5분 전"))
        c.more.click()
        c.chips["r5"].click()
        self.assertEqual((c.v["remind"], c.lines["before"].isVisible()), (5, False))
        c.chips["other"].click()
        self.assertEqual((c.lines["before"].isVisible(), c.before.text()), (True, "5분 전"))
        c.before.stepUp()
        self.assertEqual(c.v["remind"], 10)
        self.assertTrue(c.lines["before"].isVisible())      # 10분을 지나가도 숫자칸이 남는다
        c.before.setFocus()
        c.before.selectAll()
        QTest.keyClicks(c.before, "23")
        self.assertEqual(c.v["remind"], 23)
        self.type("회의")
        QTest.keyClick(c.before, Qt.Key_Return)             # 어느 칸에서든 Enter로 넣는다
        self.assertEqual([(e.time, e.remind) for e in w.my_events], [("16:37", 23)])
        # 시간을 골라 둔 뒤 알림을 말로 적어도 된다
        c.allday.click()
        self.type("보고 7분 전 알림")
        self.assertEqual((c.v["time"], c.v["remind"], c.before.value()), ("09:00", 7, 7))
        c.allday.click()
        self.assertEqual((c.v["time"], c.v["remind"], c.lines["remind"].isVisible()), ("", -1, False))
        self.type("")
        c.close()

    def test_more_is_folded(self):
        w, c = self.win, self.win.card
        w.open_day(date(2027, 2, 24))
        self.assertFalse(c.extra.isVisible())
        self.type("내일 매주 회의")
        self.assertIn("매주", c.hint.text())                  # 접혀 있어도 알아들은 것을 알려 준다
        c.more.click()
        self.assertTrue(c.extra.isVisible() and c.lines["until"].isVisible())
        self.type("")
        c.close()
        w.save_event(Event("출장", "2027-02-10", end="2027-02-12"))
        w.open_day(date(2027, 2, 10), w.my_events[0], date(2027, 2, 10))
        self.assertEqual((c.extra.isVisible(), c.dates["end"].text()), (False, "2월 12일(금)"))
        c._dates("end")
        self.assertTrue(c.menu.isVisible())
        c.menu.close()
        c.oneday.click()
        c.save()
        self.assertEqual(w.my_events[0].end, "")
        c.close()

    def test_simple_view_has_time_date_color_only(self):
        w, c = self.win, self.win.card
        w.open_day(date(2027, 2, 24))
        c._set("time", "09:00")
        self.assertEqual([k for k, line in c.lines.items() if line.isVisible()], ["time", "start", "color"])
        c._set("time", "")
        # 당일이면 끝나는 날이 시작일과 같고, 풀면 다음 날이 되며, 옆에서 다시 고를 수 있다
        end = lambda: (c.oneday.isChecked(), c.v["end"], c.dates["end"].text())
        self.assertEqual(end(), (True, "", "2월 24일(수)"))
        c.oneday.click()
        self.assertEqual(end(), (False, "2027-02-25", "2월 25일(목)"))
        c._set("end", "2027-02-26")
        self.assertEqual(end(), (False, "2027-02-26", "2월 26일(금)"))
        c._set("start", "2027-02-27")       # 시작일이 끝나는 날을 지나가면 당일로 돌아온다
        self.assertEqual(end(), (True, "", "2월 27일(토)"))
        self.type("출장")
        c.oneday.click()
        c.save()
        [ev] = w.my_events
        self.assertEqual((ev.title, ev.start, ev.end), ("출장", "2027-02-27", "2027-02-28"))
        self.assertTrue(c.oneday.isChecked())
        c.close()

    def test_date_popup_is_readable(self):
        """작은 달력의 숫자가 '…'으로 잘리지 않고 고른 날짜가 강조색으로 보인다."""
        w, c = self.win, self.win.card
        w.open_day(date(2027, 2, 24))
        c._dates("start")
        QTest.qWait(50)
        cal = c.menu.findChild(QCalendarWidget)
        view = cal.findChild(QTableView)
        self.assertGreaterEqual(view.columnWidth(3), 30)
        img = view.grab().toImage()
        accent = QColor(board.theme(w.cfg)["accent"]).name()
        found = sum(img.pixelColor(x, y).name() == accent for x in range(img.width()) for y in range(img.height()))
        self.assertGreater(found, 200)
        c.menu.close()
        c.close()
        dlg = dialogs.SettingsDialog(w.cfg)         # 설정의 날짜 칸도 같은 달력을 쓴다
        self.assertIsInstance(dlg.base.calendarWidget(), dialogs.PickCalendar)

    def test_text_menus_are_korean(self):
        c = self.win.card
        for box in (c.title, c.note, c.dates["start"], self.win.input):
            menu = box.createStandardContextMenu()
            text = " ".join(a.text().split("\t")[0] for a in menu.actions())
            self.assertIn("붙여넣기", text)
            self.assertNotRegex(text, "Undo|Copy|Paste|Delete|Select")

    def test_time_arrows(self):
        """▲▼는 누른 자리를 움직인다. 처음에는 시, 분 자리를 누르거나 좌우 키로 옮기면 분이다."""
        w, c = self.win, self.win.card
        w.open_day(date(2027, 2, 24))
        box, line = c.time, c.time.lineEdit()
        up = QPoint(box.width() - 10, box.height() // 4)
        c._set("time", "14:00")
        QTest.mouseClick(box, Qt.LeftButton, pos=up)
        self.assertEqual(c.v["time"], "15:00")
        QTest.mouseClick(line, Qt.LeftButton, pos=QPoint(line.width() - 3, 8))
        QTest.mouseClick(box, Qt.LeftButton, pos=up)
        self.assertEqual(c.v["time"], "15:05")
        line.setCursorPosition(1)
        QTest.keyClick(box, Qt.Key_Left)
        QTest.keyClick(box, Qt.Key_Down)
        self.assertEqual(c.v["time"], "14:05")
        c.close()

    def test_finish_time(self):
        w, c = self.win, self.win.card
        w.open_day(date(2027, 2, 24))
        now = lambda: (c.v["time"], c.v["finish"], c.time.text(), c.finish.text(), c.allday.isChecked())

        def put(box, digits):
            box.setFocus()
            box.selectAll()
            QTest.keyClicks(box, digits) if digits else QTest.keyClick(box, Qt.Key_Backspace)
            box.editingFinished.emit()
        self.type("교육")
        self.assertEqual(now(), ("", "", "09:00", "", True))
        put(c.time, "1400")
        self.assertEqual(now(), ("14:00", "", "14:00", "", False))      # 안 정한 끝 시간은 비어 있다
        self.assertEqual(c.finish.lineEdit().placeholderText(), "끝 시간")
        c.finish.setFocus()
        c.finish.minute = False
        c.finish.stepUp()                           # 빈 칸에서 ▲를 누르면 시작 한 시간 뒤다
        self.assertEqual(now()[:2], ("14:00", "15:00"))
        put(c.finish, "1530")
        self.assertEqual(now(), ("14:00", "15:30", "14:00", "15:30", False))
        put(c.time, "1600")                         # 시작을 옮기면 길이를 지킨다
        self.assertEqual(now()[:2], ("16:00", "17:30"))
        put(c.finish, "0200")
        self.assertIn("다음 날 02:00까지", c.hint.text())
        put(c.finish, "1600")                       # 시작과 같으면 끝나는 시간이 없는 일정이다
        self.assertEqual(now()[:2], ("16:00", ""))
        put(c.finish, "1800")
        put(c.finish, "")                           # 지워도 없어진다
        self.assertEqual(now()[:2], ("16:00", ""))
        put(c.finish, "99")                         # 잘못 친 시간으로는 넣지 않는다
        c.ok.click()
        self.assertEqual(w.my_events, [])
        self.assertIn("시간을 알아볼 수 없습니다", c.hint.text())
        put(c.time, "")                             # 시작을 지우면 종일이다
        self.assertEqual((now()[:2], c.allday.isChecked()), (("", ""), True))
        put(c.time, "16")
        put(c.finish, "18")
        QTest.keyClick(c.finish, Qt.Key_Return)
        [ev] = w.my_events
        self.assertEqual((ev.title, ev.time, ev.finish), ("교육", "16:00", "18:00"))
        self.assertEqual(ev.clock, "16:00~18:00")
        w.edit_event(ev, ev.start_date) if hasattr(w, "edit_event") else c.edit(ev, ev.start_date)
        self.assertEqual(now()[:2], ("16:00", "18:00"))
        c.allday.click()
        self.assertEqual(now()[:2], ("", ""))
        c.new()
        self.type("10시~11시 면담")                 # 한 줄로 적어도 된다
        self.assertEqual((now()[:2], c._title()), (("10:00", "11:00"), "면담"))
        c.title.clear()
        c.new()
        c.close()

    def test_type_dates(self):
        w, c = self.win, self.win.card
        w.open_day(date(2027, 2, 24))

        def put(key, text):
            box = c.dates[key]
            box.setFocus()
            box.selectAll()
            QTest.keyClicks(box, text)

        def leave(key):     # 다른 창이 앞에 있으면 초점이 옮겨 가지 않으므로 칸을 벗어난 신호를 직접 준다
            c.dates[key].editingFinished.emit()
        put("start", "3/2")
        leave("start")
        self.assertEqual((c.v["start"], c.dates["start"].text(), c.oneday.isChecked()),
                         ("2027-03-02", "3월 2일(화)", True))
        put("end", "5")
        leave("end")                                # 끝나는 날을 치면 당일이 풀린다
        self.assertEqual((c.v["end"], c.oneday.isChecked()), ("2027-03-05", False))
        self.type("출장")
        for bad, why in (("13/45", "날짜를 알아볼 수 없습니다"), ("2027-03-01", "시작일보다 빠릅니다")):
            put("end", bad)
            c.ok.click()                            # 잘못 친 날짜로는 넣지 않는다
            self.assertEqual(w.my_events, [])
            self.assertIn(why, c.hint.text())
        put("end", "2/10")
        leave("end")
        self.assertIn("2028년까지 346일 동안", c.hint.text())
        put("end", "3/6")
        QTest.keyClick(c.dates["end"], Qt.Key_Return)
        [ev] = w.my_events
        self.assertEqual((ev.title, ev.start, ev.end), ("출장", "2027-03-02", "2027-03-06"))
        c._dates("start")                           # 달력에서 고르기도 된다
        self.assertTrue(c.menu.isVisible())
        c.menu.close()
        c.close()

    def test_fold_returns_to_same_size(self):
        """더 보기를 펼쳤다 접으면 원래 크기로 돌아온다. 일정이 많아 목록이 줄었다 늘어도 같다."""
        w, c = self.win, self.win.card
        for n in (1, 5):
            while len(w.my_events) < n:
                w.save_event(Event(f"일정{len(w.my_events)}", "2027-02-10"))
            w.open_day(date(2027, 2, 10), listing=w.events_on)
            QTest.qWait(50)
            before = c.geometry()
            for _ in range(2):
                c.more.click()
                QTest.qWait(50)
                self.assertEqual(c.height(), c.layout().sizeHint().height())
                c.more.click()
                QTest.qWait(50)
                self.assertEqual(c.geometry(), before)
            c.close()

    def test_picked_value_beats_typed(self):
        c = self.win.card
        self.win.open_day(date(2027, 2, 24))
        c._set("time", "09:20")
        c._set("repeat", "weekly")
        c._set("until", "2027-03-31")
        c._set("remind", 30)
        self.type("15시 회의")
        c.save()
        ev = self.win.my_events[0]
        self.assertEqual((ev.title, ev.time, ev.repeat, ev.until, ev.remind),
                         ("회의", "09:20", "weekly", "2027-03-31", 30))
        c.close()

    def test_edit_in_card(self):
        w, c = self.win, self.win.card
        self.february()
        w.save_event(Event("보고", "2027-02-17", time="10:00", note="메모"))
        QTest.mouseClick(w, Qt.LeftButton, pos=self.where("event", "보고"))
        self.assertEqual((c.title.text(), c.ok.text(), c.note.toPlainText()), ("보고", "저장", "메모"))
        self.type("3시 보고")                        # 고칠 때는 제목을 해석하지 않는다
        c.save()
        self.assertEqual((w.my_events[0].title, w.my_events[0].time), ("3시 보고", "10:00"))
        self.click("undo")
        self.assertEqual(w.my_events[0].title, "보고")
        w.save_event(Event("매주", "2027-02-03", repeat="weekly"))
        ev = next(e for e in w.my_events if e.repeat)
        w.open_day(date(2027, 2, 10), ev, date(2027, 2, 10))
        c._delete()
        c.menu.actions()[0].trigger()               # 이 날만
        c.menu.close()
        self.assertEqual(w.events_on(date(2027, 2, 10)), [])
        self.assertEqual(len(w.events_on(date(2027, 2, 24))), 1)
        self.click("undo")
        self.assertEqual(len(w.events_on(date(2027, 2, 10))), 1)
        c.close()

    def test_card_keeps_unfinished_text(self):
        c = self.win.card
        self.win.open_day(self.win.today)
        self.type("적다 만 것")
        with mock.patch.object(c, "isActiveWindow", return_value=False):
            c._leave()
            self.assertTrue(c.isVisible())
            self.type("")
            c._leave()
            self.assertFalse(c.isVisible())
        # 적다가 다른 날을 누르면 글을 그 날로 가져간다
        d = date(2027, 2, 24)
        self.win.save_event(Event("보고", d.isoformat()))
        self.win.open_day(self.win.today)
        self.type("적다 만 것")
        self.win.open_day(d)
        self.assertEqual((c.day, c.title.text(), c.v["start"]), (d, "적다 만 것", d.isoformat()))
        # 다른 일정을 누르면 바꾸지 않고 알린다
        self.win.open_day(d, self.win.my_events[0], d)
        self.assertEqual((c.ev, c.title.text()), (None, "적다 만 것"))
        self.assertIn("적던 것을 먼저 넣거나", c.hint.text())
        c.close()
        self.win.open_day(d, self.win.my_events[0], d)
        self.assertEqual(c.title.text(), "보고")
        self.type("보고서")
        self.win.open_day(self.win.today)
        self.assertEqual((c.day, c.title.text()), (d, "보고서"))
        self.assertIn("저장하거나", c.hint.text())
        c.close()

    def test_team_from_card(self):
        w, c = self.win, self.win.card
        w.open_day(date(2027, 2, 3))
        c.more.click()
        c.team.click()
        c.more.click()
        self.assertEqual(c.hint.text(), "팀 일정")
        self.type("합동 점검")
        c.save()
        self.assertTrue(wait(lambda: w.team_events))
        self.assertEqual((w.team_events[0].title, w.team_events[0].author), ("합동 점검", "홍길동"))
        self.assertFalse(c.v["team"])               # 다음 일정이 실수로 팀에 올라가지 않게
        c.close()

    def test_shift_only_in_menu(self):
        """근무는 오른쪽 클릭에서만 바꾼다. 일정 카드에는 근무 단추가 없고, 바꾼 근무는 되돌릴 수 있다."""
        w, c = self.win, self.win.card
        d = date(2027, 2, 2)
        w.set_shift(d, "당직")
        w.open_day(d)
        shown = {b.text() for b in c.findChildren(QPushButton) if b.isVisible()}
        self.assertFalse(shown & {"연차", "교육", "출장", "주간", "야간", "당직", "직접 입력", "근무 삭제"})
        c.close()

        def pick(text):
            menu = w._shift_menu(d)
            next(a for a in menu.actions() if a.text() == text).trigger()
        pick("연차")
        self.assertEqual(w.shift(d), "연차")
        self.click("undo")
        self.assertEqual(w.shift(d), "당직")
        pick("근무 삭제")
        self.assertEqual(w.shift(d), "야")
        self.click("undo")
        self.assertEqual(w.shift(d), "당직")

    def repeating(self):
        """매주 수요일 회의를 만들고 2월 17일 회차를 연다."""
        w = self.win
        self.february()
        w.save_event(Event("회의", "2027-02-03", time="09:00", repeat="weekly", skips="2027-03-03"))
        w.open_day(date(2027, 2, 17), w.my_events[0], date(2027, 2, 17))
        return w.card, lambda: {d.day: [(e.title, e.time) for e, _ in w.events_on(d)]
                                for d in w.grid if d.month == 2 and w.events_on(d)}

    def test_edit_one_of_repeat(self):
        c, days = self.repeating()
        w, all9 = self.win, {n: [("회의", "09:00")] for n in (3, 10, 17, 24)}
        self.assertEqual((c.dates["start"].text(), c.dirty()), ("2월 17일(수)", False))    # 연 날짜가 보인다
        c._set("time", "11:00")
        c.save()
        self.assertEqual([a.text() for a in c.menu.actions()], ["이 날만 고치기", "반복 전체 고치기"])
        self.assertEqual(days(), all9)              # 고르기 전에는 아무것도 바뀌지 않는다
        c.menu.actions()[0].trigger()
        c.menu.close()
        self.assertEqual(days(), {**all9, 17: [("회의", "11:00")]})
        self.click("undo")
        self.assertEqual((days(), len(w.my_events)), (all9, 1))
        c.close()

    def test_edit_all_of_repeat(self):
        c, days = self.repeating()
        w = self.win
        c._set("time", "11:00")
        c.save()
        c.menu.actions()[1].trigger()
        c.menu.close()
        self.assertEqual(days(), {n: [("회의", "11:00")] for n in (3, 10, 17, 24)})
        # 날짜를 하루 밀면 모든 회차와 지웠던 회차가 함께 밀린다
        w.open_day(date(2027, 2, 17), w.my_events[0], date(2027, 2, 17))
        c._set("start", "2027-02-18")
        c.save()
        c.menu.actions()[1].trigger()
        c.menu.close()
        self.assertEqual((list(days()), w.my_events[0].skips), ([4, 11, 18, 25], "2027-03-04"))
        # 반복을 바꾸면 전체에 대한 일이라 묻지 않는다
        w.open_day(date(2027, 2, 18), w.my_events[0], date(2027, 2, 18))
        c._set("until", "2027-02-20")
        c.save()
        self.assertEqual(list(days()), [4, 11, 18])
        c.close()

    def test_edit_one_of_team_repeat(self):
        """팀 반복, 이틀짜리 반복도 한 회차만 떼어 고치고 되돌린다."""
        w, c = self.win, self.win.card
        self.february()
        w.save_event(Event("합숙", "2027-02-01", end="2027-02-02", repeat="weekly", team=True))
        self.assertTrue(wait(lambda: w.team_events))
        w.open_day(date(2027, 2, 16), w.team_events[0], date(2027, 2, 15))
        self.assertEqual((c.v["start"], c.v["end"], c.dirty()), ("2027-02-15", "2027-02-16", False))
        c._set("end", "2027-02-17")
        c.save()
        c.menu.actions()[0].trigger()
        c.menu.close()
        got = lambda: sorted((e.start, e.end, e.repeat, e.skips) for e in w.team_events)
        self.assertTrue(wait(lambda: len(w.team_events) == 2))
        self.assertEqual(got(), [("2027-02-01", "2027-02-02", "weekly", "2027-02-15"), ("2027-02-15", "2027-02-17", "", "")])
        self.click("undo")
        self.assertTrue(wait(lambda: got() == [("2027-02-01", "2027-02-02", "weekly", "")]))
        self.assertEqual(self.warnings, [])
        c.close()

    def test_card_row_opens_full_size(self):
        """카드 목록에서 일정을 눌러 펼쳐질 때 칸이 눌리지 않는다."""
        w, c = self.win, self.win.card
        self.february()
        for n in range(4):
            w.save_event(Event(f"일{n}", "2027-02-17"))
        w.save_event(Event("회의", "2027-02-03", time="09:00", repeat="weekly", remind=10))
        w.open_day(date(2027, 2, 17), listing=w.events_on)
        QTest.qWait(50)
        c.edit(next(e for e in w.my_events if e.repeat), date(2027, 2, 17))
        QTest.qWait(300)
        self.assertEqual((c.note.height(), c.height()), (56, c.layout().sizeHint().height()))
        c.close()

    def test_card_shows_only_what_was_clicked(self):
        """빈 곳을 두 번 누르면 넣는 칸만, 일정은 그 일정만, '+n건'은 그날 목록을 보여 준다."""
        w, c, d = self.win, self.win.card, date(2027, 2, 17)
        self.february()
        for n in range(6):
            w.save_event(Event(f"일{n}", "2027-02-17", time=f"1{n}:00"))
        w.toast = None
        w.grab()
        blank = w.cell(w.grid.index(d)).topLeft().toPoint() + QPoint(60, 20)
        self.double(blank)
        QTest.qWait(50)
        self.assertEqual((c.isVisible(), c.ev, c.scroll.isVisible(), c.rows.count()), (True, None, False, 1))
        c.grab().save(os.path.join(SHOTS, "click_blank.png"))
        c.close()
        self.click("event", "일0")
        QTest.qWait(50)
        self.assertEqual((c.title.text(), c.scroll.isVisible()), ("일0", False))
        c.grab().save(os.path.join(SHOTS, "click_event.png"))
        c.close()
        for day in (date(2027, 2, 9), w.today):                    # 오른쪽 칸에 이미 나온 날이어도 눌리면 바로 보인다
            w.pick(day)
            self.click("more", None, d)
            QTest.qWait(50)
            listed = [c.rows.itemAt(n).widget().findChild(QPushButton).text().split()[-1] for n in range(c.rows.count() - 1)]
            self.assertEqual((c.isVisible(), c.ev, w.side_day()), (True, None, d))
            self.assertEqual(listed, ["일2", "일3", "일4", "일5"])      # 칸에 이미 보이는 일0, 일1은 빼고 +4건만
            self.assertFalse(c.title.isVisible() or c.ok.isVisible() or c.time.isVisible())     # 보는 창이라 넣는 칸이 없다
            if day != w.today:
                c.close()
        img = self.on_wallpaper(w)
        p = QPainter(img)
        p.drawPixmap(c.mapToGlobal(QPoint(0, 0)) - w.mapToGlobal(QPoint(0, 0)), c.grab())
        p.end()
        img.save(os.path.join(SHOTS, "click_more.png"))
        row = c.rows.itemAt(0).widget()
        QTest.mouseClick(row.findChild(QPushButton), Qt.LeftButton)     # 목록에서 누르면 그 일정만 고친다
        QTest.qWait(50)
        self.assertEqual((c.title.text(), c.title.isVisible(), c.scroll.isVisible()), ("일2", True, False))
        c.grab().save(os.path.join(SHOTS, "click_more_edit.png"))
        c.cancel.click()
        QTest.qWait(50)
        self.assertEqual((c.ev, c.title.isVisible(), c.scroll.isVisible()), (None, False, True))
        c.rows.itemAt(0).widget().findChild(QCheckBox).click()
        self.assertTrue(w.is_done(next(e for e in w.my_events if e.title == "일2"), d))
        self.assertEqual(c.rows.count(), 5)         # 체크해도 목록은 그대로다
        w.open_day(d)                               # 빈 곳을 두 번 누르면 다시 넣는 카드다
        self.assertEqual((c.title.isVisible(), c.scroll.isVisible()), (True, False))
        c.close()

    def test_week_and_day_views(self):
        """월·주·일로 바꾸고, 앞뒤로 넘기고, 다시 켜도 보던 모양으로 열린다."""
        w, c, d = self.win, self.win.card, date(2027, 2, 17)
        self.february()
        for ev in (Event("종일 일", "2027-02-17"), Event("회의", "2027-02-17", time="10:00", finish="12:00"),
                   Event("겹친 회의", "2027-02-17", time="11:00", color="#e5534b"), Event("새벽", "2027-02-17", time="05:30"),
                   Event("밤샘", "2027-02-17", time="22:00", finish="02:00"), Event("출장", "2027-02-15", end="2027-02-18"),
                   *[Event(f"주말{n}", "2027-02-20", time=f"1{n}:00") for n in range(8)]):
            w.save_event(ev)
        w.toast = None
        self.click("v_week")
        self.assertEqual((w.grid[0], w.grid[-1], w.title_text()), (date(2027, 2, 14), date(2027, 2, 20), "2월 14일~20일"))
        self.on_wallpaper(w).save(os.path.join(SHOTS, "week.png"))
        self.assertFalse([1 for _, k, _ in w.hits if k == "more"])      # 월에서 가려지던 것이 다 보인다
        self.double(self.day_point(date(2027, 2, 16)))
        self.assertEqual((c.day, c.ev, c.scroll.isVisible()), (date(2027, 2, 16), None, False))
        c.close()
        self.click("next")
        self.assertEqual((w.grid[0], w.title_text()), (date(2027, 2, 21), "2월 21일~27일"))
        self.click("next")
        self.assertEqual(w.title_text(), "2월 28일~3월 6일")
        self.click("today")
        self.assertIn(d, w.grid)

        self.click("v_day")
        self.assertEqual((w.grid, w.title_text()), ([d], "2월 17일 수요일"))
        self.on_wallpaper(w).save(os.path.join(SHOTS, "day.png"))
        boxes = {w.find(v[0]).title: r for r, k, v in w.hits if k == "event"}
        self.assertEqual(set(boxes), {"종일 일", "회의", "겹친 회의", "새벽", "밤샘", "출장"})
        rs = list(boxes.values())
        for i, a in enumerate(rs):
            self.assertLessEqual(a.bottom(), w.height())
            for b in rs[i + 1:]:
                self.assertTrue((a & b).isEmpty())
        self.click("event", "회의")
        self.assertEqual((c.title.text(), c.scroll.isVisible()), ("회의", False))
        c.close()
        self.double(self.where("slot", None, (d, "15:00")))     # 빈 시간을 두 번 누르면 그 시간으로 넣는다
        self.assertEqual((c.day, c.ev, c.v["time"], c.title.text(), c.scroll.isVisible()), (d, None, "15:00", "", False))
        c.close()
        self.click("next")
        self.assertEqual(w.grid, [date(2027, 2, 18)])
        self.assertEqual(main.load_config()["view"], "day")
        w.fit()
        w.resize(*w.min_size())
        self.on_wallpaper(w).save(os.path.join(SHOTS, "day_small.png"))
        self.click("v_week")
        self.on_wallpaper(w).save(os.path.join(SHOTS, "week_small.png"))
        self.click("v_month")
        self.assertEqual((w.year, w.month, len(w.grid)), (2027, 2, 35))

    def test_done_fades_only_itself(self):
        """일 보기에서 끝낸 일만 흐려지고, 그 뒤의 일정과 오늘 할 일은 그대로다."""
        w = self.win
        self.february()
        for title, time in (("앞", "10:00"), ("뒤", "20:00")):
            w.save_event(Event(title, "2027-02-17", time=time))
        w.toast = None
        w.set_view("day")
        side = w.rect().adjusted(w.width() - w.side_width(), 0, 0, -w.height() * 9 // 10)    # 제목과 큰 날짜
        w.grab()
        later = next(r.toRect() for r, k, v in w.hits if k == "event" and w.find(v[0]).title == "뒤")
        look = lambda: [w.grab().copy(r).toImage() for r in (later, side)]
        before = look()
        w.toggle_done(next(e for e in w.my_events if e.title == "앞"), w.today)
        self.assertEqual(look(), before)

    def test_one_click_picks_two_clicks_add(self):
        """날짜를 한 번 누르면 고르기만 하고, 두 번 누르면 그 날짜로 넣는 카드가 열린다."""
        w, c, d = self.win, self.win.card, date(2027, 2, 24)
        self.february()
        for view in ("month", "week"):
            w.show_date(d)
            w.set_view(view)
            w.pick(w.today)
            w.grab()
            QTest.mouseClick(w, Qt.LeftButton, pos=self.day_point(d))
            self.assertEqual((w.side_day(), c.isVisible()), (d, False))
            self.double(self.day_point(d))
            self.assertEqual((w.side_day(), c.isVisible(), c.day, c.ev), (d, True, d, None))
            c.close()
            QTest.mouseClick(w, Qt.LeftButton, pos=self.day_point(d))       # 다음 한 번은 다시 고르기만
            self.assertFalse(c.isVisible())
        other = date(2027, 2, 25)
        for text in ("", "적던 말"):                # 빈 카드는 닫히고, 적던 카드는 남는다
            self.double(self.day_point(d))
            self.type(text)
            QTest.mouseClick(w, Qt.LeftButton, pos=self.day_point(other))
            self.assertEqual((w.side_day(), c.isVisible(), c.title.text()), (other, bool(text), text))
        self.type("")
        c.close()
        w.pick(d)
        w.set_view("day")
        self.click("slot", None, (d, "15:00"))
        self.assertFalse(c.isVisible())
        self.double(self.where("slot", None, (d, "15:00")))
        self.assertEqual((c.isVisible(), c.day), (True, d))
        c.close()

    def test_side_follows_clicked_day(self):
        """날짜나 일정을 누르면 오른쪽 칸이 그 날짜로 바뀌고, 거기 적으면 그 날짜에 들어간다."""
        w, c, d = self.win, self.win.card, date(2027, 2, 24)
        self.february()
        for title, day in (("오늘 일", "2027-02-17"), ("어제 일", "2027-02-16"), ("그날 일", "2027-02-24"), ("이튿날", "2027-02-25")):
            w.save_event(Event(title, day))

        def side():
            w.grab()
            return [w.find(v[0]).title for _, k, v in w.hits if k == "todo"]
        self.assertEqual(w.input.placeholderText(), "할 일을 적고 Enter")
        self.assertEqual((w.side_title(), side()), ("오늘 할 일", ["오늘 일", "어제 일"]))
        QTest.mouseClick(w, Qt.LeftButton, pos=self.day_point(d))
        self.assertFalse(c.isVisible())
        self.assertEqual((w.side_title(), side()), ("2월 24일 할 일", ["그날 일"]))
        self.on_wallpaper(w).save(os.path.join(SHOTS, "picked.png"))
        w.input.setText("우유 사기")
        QTest.keyClick(w.input, Qt.Key_Return)
        self.assertEqual(next(e for e in w.my_events if e.title == "우유 사기").start, "2027-02-24")
        self.click("add")                           # 일정 추가도 고른 날짜로
        self.assertEqual(c.day, d)
        c.close()
        w.toggle_done(next(e for e in w.my_events if e.title == "그날 일"), d)
        self.assertEqual(side()[0], "그날 일")       # 체크해도 자리 그대로
        self.click("event", "어제 일")
        self.assertEqual((c.title.text(), w.side_title()), ("어제 일", "2월 16일 할 일"))
        c.close()
        self.click("today")
        self.assertEqual((w.side_title(), side()[0]), ("오늘 할 일", "오늘 일"))
        QTest.mouseClick(w, Qt.LeftButton, pos=self.day_point(d))
        self.click("v_day")                         # 고른 날짜로 일 보기를 열고, 넘기면 오른쪽도 따라간다
        self.assertEqual(w.grid, [d])
        self.click("next")
        self.assertEqual(w.side_title(), "2월 25일 할 일")

    def test_label_buttons_fit_text(self):
        """글자 있는 버튼은 글자 길이에 맞고 오른쪽에 빈 곳이 남지 않는다."""
        b = self.win
        b.cfg["side"] = False
        r = b.layout_rects()
        for name, label, bold in (("add", "일정 추가", True), ("side", "오늘 할 일", False)):
            gap = r[name].width() - b.u(34) - b.metrics(13, bold).horizontalAdvance(label)
            self.assertTrue(b.u(10) <= gap <= b.u(16), (name, gap))

    def test_search_opens_in_front(self):
        """검색 카드는 다른 창에 가리지 않고 검색 버튼 아래에 열리고, 열려 있어도 달력이 멈추지 않는다."""
        w = self.win
        self.click("search")
        dlg, r = w.finder, w.layout_rects()["search"]
        self.assertTrue(dlg.isVisible() and dlg.windowFlags() & Qt.WindowStaysOnTopHint and not dlg.isModal())
        self.assertLess((dlg.pos() - w.mapToGlobal(r.bottomLeft())).manhattanLength(), 480)
        self.assertTrue(w.screen().availableGeometry().contains(dlg.pos()))
        QTest.keyClick(dlg.box, Qt.Key_Escape)
        self.assertFalse(dlg.isVisible())

    def test_clear_bar_is_easy_to_grab(self):
        """막대를 조금 빗나가게 눌러도 끌리고, 글자를 눌러도 메뉴가 닫히지 않는다."""
        w = self.win
        w.cfg["clear"] = 8
        menu = w.build_menu()
        menu.popup(w.pos())
        s = menu.findChild(QSlider)
        row = s.parentWidget()
        self.assertGreaterEqual(row.height(), 32)
        at = lambda x, y: s.mapTo(menu, QPoint(x, y))
        hwnd = menu.windowHandle()
        for y in (s.height() // 2, -7, s.height() + 6):
            QTest.mousePress(hwnd, Qt.LeftButton, pos=at(20, y))
            low = w.cfg["clear"]
            QTest.mouseMove(hwnd, at(90, y))
            QTest.mouseRelease(hwnd, Qt.LeftButton, pos=at(90, y))
            self.assertTrue(menu.isVisible())
            self.assertLess(low, 20)
            self.assertAlmostEqual(w.cfg["clear"], (90 - 8) / (s.width() - 16) * main.MAX_CLEAR, delta=2)
        now = w.cfg["clear"]
        for x in (-30, s.width() + 20):             # '투명도' 글자와 숫자
            QTest.mouseClick(hwnd, Qt.LeftButton, pos=at(x, 5))
            self.assertEqual((menu.isVisible(), w.cfg["clear"]), (True, now))
        menu.close()
        self.assertEqual(main.load_config()["clear"], now)

    def test_tips_everywhere(self):
        """어느 보기에서든 누를 수 있는 모든 자리의 말풍선이 오류 없이 나온다."""
        w = self.win
        self.february()
        w.save_event(Event("회의", "2027-02-17", time="10:00"))
        for view in ("month", "week", "day"):
            w.set_view(view)
            w.grab()
            for _, kind, v in w.hits:
                self.assertIsInstance(w._tip(kind, v), str)
        self.assertEqual(w._tip("slot", (w.today, "15:00")), "두 번 눌러 15:00에 넣기")

    def test_filter(self):
        """필터는 달력에서만 숨기고, 오늘 할 일은 그대로 둔다. 숨긴 개수가 보이고 한 번에 푼다."""
        w = self.win
        self.february()
        for ev in (Event("빨강 일", "2027-02-17", color="#e5534b"), Event("끝낸 일", "2027-02-17"), Event("남은 일", "2027-02-17")):
            w.save_event(ev)
        w.toggle_done(next(e for e in w.my_events if e.title == "끝낸 일"), w.today)
        w.toast = None

        def seen(kind):
            w.grab()
            return {w.find(v[0]).title for _, k, v in w.hits if k == kind}
        self.assertEqual(w.filter_label(), "필터")
        menu = w.build_filter()
        boxes = {b.text(): b for b in menu.findChildren(QCheckBox)}
        self.assertEqual(list(boxes), ["개인 일정", "팀 일정", "근무"])
        w.cfg["hide"] = ["color#e5534b", "done"]    # 예전에 숨긴 색과 끝낸 일은 이제 없는 것으로 친다
        self.assertEqual((w.filter_label(), len(seen("event"))), ("필터", 3))
        boxes["개인 일정"].click()
        self.assertEqual((seen("event"), seen("todo")), (set(), {"빨강 일", "끝낸 일", "남은 일"}))
        self.assertEqual(w.filter_label(), "필터 1")
        self.assertTrue([1 for _, k, _ in w.hits if k == "shift"])
        boxes["근무"].click()
        w.grab()
        self.assertFalse([1 for _, k, _ in w.hits if k == "shift"])
        menu.popup(QPoint(100, 100))
        menu.grab().save(os.path.join(SHOTS, "filter.png"))
        self.on_wallpaper(w).save(os.path.join(SHOTS, "filtered.png"))
        menu.close()
        self.assertLessEqual({"mine", "shift"}, set(main.load_config()["hide"]))
        w.open_day(date(2027, 2, 20))               # 숨긴 것을 넣으면 안 보이는 까닭을 알려 준다
        self.type("새 일")
        w.card.save()
        self.assertIn("필터", w.toast[0])
        w.card.close()
        next(b for b in menu.findChildren(QPushButton) if b.text() == "모두 보이기").click()
        self.assertEqual((w.filter_label(), all(b.isChecked() for b in boxes.values())), ("필터", True))
        boxes["팀 일정"].click()
        self.assertEqual(len(seen("event")), 4)
        w.team = None                               # 팀 폴더가 없어도 같은 칸이 나온다
        menu = w.build_filter()
        self.assertEqual([b.text() for b in menu.findChildren(QCheckBox)], ["개인 일정", "팀 일정", "근무"])

    def test_past_undone(self):
        """며칠 안에 못 끝낸 일은 오늘 할 일 아래에 남고, 체크해도 오늘은 그 자리에 있다."""
        w = self.win
        self.february()
        for ev in (Event("어제 일", "2027-02-16"), Event("지난주 일", "2027-02-10"), Event("오래된 일", "2027-02-09"),
                   Event("출장", "2027-02-15", end="2027-02-16"), Event("매일", "2027-02-01", repeat="daily", until="2027-02-16")):
            w.save_event(ev)
        titles = lambda: [ev.title for ev, _, _ in w.overdue()]
        self.assertEqual(titles(), ["어제 일", "지난주 일"])
        w.toast = None
        self.on_wallpaper(w).save(os.path.join(SHOTS, "past.png"))
        self.click("check", "어제 일")
        self.assertEqual(titles(), ["어제 일", "지난주 일"])
        self.assertTrue(w.is_done(w.overdue()[0][0], date(2027, 2, 16)))
        w.kept.clear()                              # 날이 바뀌면 빠진다
        self.assertEqual(titles(), ["지난주 일"])
        ev, start, d = w.overdue()[0]
        menu = w._event_menu(ev, start, d)
        next(a for a in menu.actions() if a.text() == "오늘로 옮기기").trigger()
        self.assertEqual((titles(), w.find(ev.id).start), ([], "2027-02-17"))

    def test_past_fits_small_window(self):
        w = self.win
        self.february()
        for n in range(5):
            w.save_event(Event(f"할 일{n}", "2027-02-16"))
        for n in range(3):                          # 보이는 세 건을 다 끝내면 나머지가 나온다
            self.click("check", f"할 일{n}")
        self.assertEqual([ev.title for ev, _, _ in w.overdue()], ["할 일3", "할 일4"])
        for ev in list(w.my_events):
            w.delete_event(ev)
        for n in range(6):
            w.save_event(Event(f"지난{n}", "2027-02-16"))
            w.save_event(Event(f"오늘{n}", "2027-02-17"))
            w.save_event(Event(f"내일{n}", "2027-02-18"))
        w.toast = None
        w.resize(*w.min_size())
        self.on_wallpaper(w).save(os.path.join(SHOTS, "past_small.png"))
        boxes = sorted((r.y(), r.bottom()) for r, k, v in w.hits if k == "todo")
        self.assertGreaterEqual(len(boxes), 5)
        for (_, a), (b, _) in zip(boxes, boxes[1:]):
            self.assertLessEqual(a, b)
        self.assertLessEqual(boxes[-1][1], w.input_rect().y())

    def test_snooze(self):
        w = self.win
        t = datetime.now() + timedelta(minutes=5)
        w.save_event(Event("알림 시험", t.date().isoformat(), time=f"{t:%H:%M}", remind=10))
        w.tick()
        w.popups[0].again.click()
        self.assertFalse(w.popups[0].isVisible())
        [(id, when, at)] = main.load_config()["snooze"]     # 껐다 켜도 잊지 않는다
        w.tick()
        self.assertFalse([p for p in w.popups if p.isVisible()])
        w.cfg["snooze"] = [[id, when, (datetime.now() - timedelta(seconds=1)).isoformat()]]
        w.tick()
        self.assertEqual((len([p for p in w.popups if p.isVisible()]), w.cfg["snooze"]), (1, []))
        for p in w.popups:
            p.close()
        w.cfg["snooze"] = [[id, when, datetime.now().isoformat()]]
        w.delete_event(w.my_events[0])                      # 지운 일정은 다시 알리지 않는다
        w.tick()
        self.assertFalse([p for p in w.popups if p.isVisible()])

    def test_find(self):
        w = self.win
        self.february()
        w.save_event(Event("치과 검진", "2027-05-04", time="14:00", note="강남역 3번 출구"))
        w.save_event(Event("강남 회의", "2027-02-18", time="10:00", finish="11:00", color="#4184e4"))
        w.save_event(Event("강남에서 아주 긴 이름을 가진 저녁 모임이라 한 줄에 다 안 들어가는 일정", "2027-02-10", color="#e5534b"))
        w.save_event(Event("보고", "2027-02-10"))
        w.toast = None
        self.click("search")
        dlg = w.finder
        small = dlg.height()
        self.assertEqual((dlg.view.isVisible(), dlg.hint.text()), (False, "제목이나 메모에 있는 말을 적어 주세요"))
        dlg.grab().save(os.path.join(SHOTS, "find_empty.png"))
        dlg.box.setText("강남")
        titles = lambda: [dlg.found[n][0].title[:5] if (n := dlg.view.item(i).data(Qt.UserRole)) is not None
                          else dlg.view.item(i).text() for i in range(dlg.view.count())]
        self.assertEqual(titles(), ["다가오는 일정 2", "강남 회의", "치과 검진", "지난 일정 1", "강남에서 "])
        self.assertGreater(dlg.height(), small)         # 찾은 만큼만 커진다
        dlg.grab().save(os.path.join(SHOTS, "find.png"))
        for key, row in ((Qt.Key_Up, 1), (Qt.Key_Down, 2), (Qt.Key_Down, 4), (Qt.Key_Down, 4), (Qt.Key_Up, 2)):
            QTest.keyClick(dlg.box, key)                # 묶음 제목은 건너뛴다
            self.assertEqual(dlg.view.currentRow(), row)
        dlg.box.setText("없는말")
        self.assertEqual((dlg.view.count(), dlg.hint.text(), dlg.height()), (0, "'없는말' 일정이 없습니다", small))
        QTest.keyClick(dlg.box, Qt.Key_Return)
        self.assertTrue(dlg.isVisible())
        dlg.box.setText("검진 강남")
        QTest.keyClick(dlg.box, Qt.Key_Return)
        self.assertEqual((dlg.isVisible(), w.year, w.month, w.card.title.text()), (False, 2027, 5, "치과 검진"))
        w.card.close()
        self.click("search")
        w.finder.box.setText("보고")
        view = w.finder.view
        QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=view.visualItemRect(view.item(1)).center())
        self.assertEqual((w.month, w.card.title.text()), (2, "보고"))
        w.card.close()

    def test_today_list_check_and_type(self):
        w = self.win
        w.resize(1240, 800)
        w.input.setText("17시 보고")
        self.assertEqual(w.preview(), "오늘 17:00")
        QTest.keyClick(w.input, Qt.Key_Return)
        self.assertEqual((w.my_events[0].start, w.input.text()), (w.today.isoformat(), ""))
        self.click("check", "보고")
        self.assertTrue(w.is_done(w.my_events[0], w.today))
        self.assertTrue(main.load_config()["done"])
        self.click("check", "보고")
        self.assertFalse(w.is_done(w.my_events[0], w.today))
        self.click("todo", "보고")
        self.assertEqual(w.card.title.text(), "보고")
        w.card.close()

    def test_check_keeps_place(self):
        """체크해도 오늘 할 일의 순서가 바뀌지 않는다."""
        w = self.win
        w.resize(1240, 800)
        for title, at in (("가", "09:00"), ("나", "10:00"), ("다", "11:00")):
            w.save_event(Event(title, w.today.isoformat(), time=at))

        def order():
            w.grab()
            rows = [(r.y(), w.find(v[0]).title) for r, kind, v in w.hits if kind == "check"]
            return [title for _, title in sorted(rows)]
        self.assertEqual(order(), ["가", "나", "다"])
        self.click("check", "가")
        self.assertTrue(w.is_done(next(e for e in w.my_events if e.title == "가"), w.today))
        self.assertEqual(order(), ["가", "나", "다"])

    def test_drag_between_days(self):
        w = self.win
        self.february()
        w.save_event(Event("보고", "2027-02-10"))
        w.save_event(Event("출장", "2027-02-01", end="2027-02-03"))
        self.drag(self.where("event", "보고"), self.day_point(date(2027, 2, 12)), "drag.png")
        self.assertEqual(self.win.my_events and w.find(w.my_events[0].id) and
                         next(e.start for e in w.my_events if e.title == "보고"), "2027-02-12")
        self.click("undo")
        self.assertEqual(next(e.start for e in w.my_events if e.title == "보고"), "2027-02-10")
        # 오늘 할 일 칸에 놓으면 오늘로 온다
        side = QPoint(w.width() - 100, 500)
        self.drag(self.where("event", "보고"), side)
        self.assertEqual(next(e.start for e in w.my_events if e.title == "보고"), "2027-02-17")
        # 여러 날 일정은 둘째 날을 잡고 하루 밀면 하루만 밀린다
        self.win.grab()
        a = next(r for r, k, v in w.hits if k == "event" and v[2] == date(2027, 2, 2)).center().toPoint()
        self.drag(a, a + QPoint(round(w.cell(0).width()), 0))
        trip = next(e for e in w.my_events if e.title == "출장")
        self.assertEqual((trip.start, trip.end), ("2027-02-02", "2027-02-04"))

    def test_drag_over_days_opens_range(self):
        """빈 날짜를 끌면 그 기간으로 입력 카드가 열린다."""
        w, c = self.win, self.win.card
        self.february()
        w.save_event(Event("보고", "2027-02-10"))
        day = lambda n: self.day_point(date(2027, 2, n))
        w.grab()
        self.drag(day(9), day(11), "drag_days.png")
        self.assertEqual((c.isVisible(), c.v["start"], c.v["end"], c.oneday.isChecked()),
                         (True, "2027-02-09", "2027-02-11", False))
        self.assertEqual(w.my_events[0].start, "2027-02-10")     # 지나간 일정은 그대로다
        self.type("출장")
        c.save()
        self.assertEqual([(e.start, e.end) for e in w.my_events if e.title == "출장"], [("2027-02-09", "2027-02-11")])
        c.close()
        self.drag(day(24), day(19))                 # 거꾸로, 주를 넘겨 끌어도 된다
        self.assertEqual((c.v["start"], c.v["end"]), ("2027-02-19", "2027-02-24"))
        c.close()
        self.drag(day(18), QPoint(w.width() - 60, 500))     # 달력 밖에서 놓으면 마지막으로 지난 날까지
        self.assertEqual((c.v["start"], c.v["end"]), ("2027-02-18", "2027-02-20"))
        c.close()
        a = day(3)
        for p in (day(4), a):                       # 옆 날짜로 갔다가 돌아오면 하루다
            QTest.mousePress(w, Qt.LeftButton, pos=a) if p != a else None
            QTest.mouseMove(w, p)
        QTest.mouseRelease(w, Qt.LeftButton, pos=a)
        self.assertEqual((c.isVisible(), c.v["start"], c.v["end"]), (True, "2027-02-03", ""))
        self.type("적던 것")                         # 적던 제목은 새로 끈 기간으로 가져간다
        self.drag(day(15), day(16))
        self.assertEqual((c.title.text(), c.v["start"], c.v["end"]), ("적던 것", "2027-02-15", "2027-02-16"))
        self.type("")
        c.close()

    def test_hide_today_and_clear_slider(self):
        w = self.win
        w.resize(1240, 800)
        before = w.cell(0).width()
        self.click("hide")
        self.assertGreater(w.cell(0).width(), before)
        self.assertFalse(w.input.isVisible() or main.load_config()["side"])
        self.click("side")
        self.assertEqual((w.cell(0).width(), w.input.isVisible()), (before, True))
        menu = w.build_menu()                       # 투명도는 메뉴 안에 있다
        menu.popup(w.pos())
        menu.grab().save(os.path.join(SHOTS, "menu.png"))
        slider = menu.findChild(QSlider)
        slider.setValue(40)
        self.assertEqual((w.cfg["clear"], menu.isVisible()), (40, True))
        slider.setValue(999)
        menu.close()
        self.assertEqual(main.load_config()["clear"], main.MAX_CLEAR)
        self.click("next")
        self.assertNotEqual(w.month, w.today.month)
        self.click("add")
        self.assertEqual((w.card.isVisible(), w.card.day), (True, w.today))
        w.card.close()

    def test_gear_menu_is_short(self):
        """톱니바퀴 메뉴에는 화면에 버튼이 없는 것만 있고, 작업 표시줄 메뉴에는 모두 있다."""
        w = self.win
        names = lambda m: [a.text() for a in m.actions() if a.text()]
        short = ["바탕색", "가져오기·보내기", "팀 일정 새로고침", "설정", "종료"]
        menu = w.build_menu()
        self.assertEqual(names(menu), short)
        files = next(a.menu() for a in menu.actions() if a.text() == "가져오기·보내기")
        self.assertEqual(names(files), ["근무표 가져오기", "근무표 양식 저장", "iCal로 보내기"])
        with mock.patch.object(w, "export_ical") as sent:
            menu = w.build_menu()
            files = next(a.menu() for a in menu.actions() if a.text() == "가져오기·보내기")
            files.actions()[2].trigger()
        sent.assert_called_once()
        tray = w.build_menu(tray=True)
        self.assertEqual(names(tray), ["오늘로 이동", "오늘 일정 열기", "오늘 할 일 숨기기", "일정 찾기", *short])
        w.team = None                               # 팀 폴더가 없으면 새로고침도 없다
        menu = w.build_menu()
        self.assertNotIn("팀 일정 새로고침", names(menu))

    def test_right_click_menus(self):
        w = self.win
        w.save_event(Event("매주", "2027-02-03", repeat="weekly"))
        menu = w._event_menu(w.my_events[0], date(2027, 2, 3), date(2027, 2, 3))
        self.assertEqual([a.text() for a in menu.actions()], ["완료", "고치기", "이 날만 지우기", "반복 전체 지우기"])
        menu = w._shift_menu(date(2027, 2, 2))
        self.assertIn("교대근무  (지금 야간)", [a.text() for a in menu.actions()])      # 펼치지 않아도 지금 근무가 보인다

    def test_shift_menu_order(self):
        """연차, 교육, 출장, 교대근무, 직접 입력 순서이고 주간·야간은 교대근무 옆에 펼쳐진다."""
        w, d = self.win, date(2027, 2, 2)

        def names():
            menu = w._shift_menu(d)
            return [a.text() for a in menu.actions() if a.isEnabled() and a.text()]

        def turns():
            self.keep = w._shift_menu(d)
            sub = next(a.menu() for a in self.keep.actions() if a.text().startswith("교대근무"))
            return {a.text(): a for a in sub.actions() if a.text()}
        w.cfg["base"] = ""
        self.assertEqual(names(), ["일정 넣기", "연차", "교육", "출장", "교대근무", "직접 입력"])
        self.assertEqual(list(turns()), ["주간", "야간", "비번", "휴무", "교대근무 반복"])      # 반복을 안 켜도 정한 순서가 다 나온다
        menu = w._shift_menu(d)
        menu.actions()[0].trigger()
        self.assertEqual((w.card.isVisible(), w.card.day), (True, d))
        QTest.qWait(100)
        w.card.close()
        QTest.qWait(100)                            # 카드가 닫힌 신호가 늦게 와서 메뉴까지 닫지 않게
        menu = w._shift_menu(d)
        heads = [a for a in menu.actions() if isinstance(a, QWidgetAction)]
        self.assertEqual([a.defaultWidget().text() for a in heads], ["2월 2일 근태"])
        menu.popup(w.pos())
        QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(heads[0]).center())
        self.assertTrue(menu.isVisible())                       # 제목은 눌러도 아무 일도 없다
        self.assertFalse(w.shift(d))
        turn = next(a for a in menu.actions() if a.text() == "교대근무")
        spot = menu.actionGeometry(turn).center()
        for n in range(12):                                     # 누르지 않고 마우스를 대기만 해도 옆에 펼쳐진다
            QTest.mouseMove(menu, spot - QPoint(24 - n * 2, 0))
            QTest.qWait(15)
        self.assertTrue(wait(turn.menu().isVisible, 3))
        self.assertGreater(turn.menu().x(), menu.x())
        menu.close()
        turns()["야간"].trigger()
        self.assertEqual(w.shift(d), "야")
        self.assertEqual(names(), ["일정 넣기", "연차", "교육", "출장", "교대근무  (지금 야간)", "직접 입력", "근무 삭제"])
        self.assertEqual(list(turns()), ["주간", "야간  (지금)", "비번", "휴무", "교대근무 반복"])
        turns()["비번"].trigger()
        self.assertEqual(w.shift(d), "비")
        w.set_shift(d, None)
        w.cfg["base"] = "2027-02-01"
        self.assertEqual([n.split("  ")[0] for n in turns()], ["주간", "야간", "비번", "휴무", "교대근무 반복", "반복 끄기"])

    def test_saved_shifts(self):
        """직접 적은 근무를 저장해 두면 다른 날 오른쪽 메뉴에서 바로 고르고, 필요 없으면 메뉴에서만 뺀다."""
        w, d, other = self.win, date(2027, 2, 10), date(2027, 2, 20)
        w.cfg["base"], w.cfg["shifts"] = "", []

        def acts(day=other):
            self.keep = w._shift_menu(day)
            return {a.text(): a for a in self.keep.actions() if a.text()}

        def ask(name, keep=True, day=d):
            """직접 입력 창을 열어 적고 넣는다."""
            def fill():
                dlg = qt.activeModalWidget()
                self.assertFalse(dlg.ok.isEnabled())            # 적기 전에는 넣을 수 없다
                QTest.keyClicks(dlg.name, "x")
                dlg.name.setText(name)
                self.assertTrue(dlg.keep.isChecked())
                dlg.keep.setChecked(keep)
                dlg.grab().save(os.path.join(SHOTS, "shift_dialog.png"))
                dlg.ok.click()
            QTimer.singleShot(50, fill)
            acts(day)["직접 입력"].trigger()
        ask("조출 & 지원")
        self.assertEqual(w.shift(d), "조출 & 지원")
        ask("당직", day=date(2027, 2, 11))
        ask("대근", keep=False, day=date(2027, 2, 12))          # 한 번만 쓸 것은 메뉴에 안 남긴다
        ask("연차", day=date(2027, 2, 13))                      # 원래 있는 것과 이미 저장한 것은 겹쳐 넣지 않는다
        ask("당직", day=date(2027, 2, 14))
        with open(main.CONFIG, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["shifts"], ["조출 & 지원", "당직"])     # 다시 켜도 남는다
        names = [a for a in acts() if a not in ("일정 넣기",)]
        self.assertEqual(names[-5:], ["교대근무", "조출 && 지원", "당직", "직접 입력", "내 근무에서 빼기"])
        acts()["조출 && 지원"].trigger()
        self.assertEqual(w.shift(other), "조출 & 지원")
        self.assertEqual([a for a in acts() if "조출" in a], ["조출 && 지원  (지금)"])
        self.keep.popup(w.pos())
        self.keep.grab().save(os.path.join(SHOTS, "saved_shifts.png"))
        self.keep.close()
        acts()["내 근무에서 빼기"].menu().actions()[1].trigger()
        self.assertEqual((w.cfg["shifts"], w.shift(date(2027, 2, 11))), (["조출 & 지원"], "당직"))   # 넣어 둔 날은 그대로
        w._undo()
        self.assertEqual(w.cfg["shifts"], ["조출 & 지원", "당직"])
        w.cfg["shifts"] = []
        self.assertNotIn("내 근무에서 빼기", acts())

    def test_repeat_shifts_from_menu(self):
        """주간인 날에서 한 번 누르면 그날부터 주야비휴가 이어지고, 끄기와 되돌리기가 된다."""
        w, d = self.win, date(2027, 2, 10)
        w.cfg["base"] = ""
        w.set_shift(d, "야")                        # 그날 따로 넣은 근무는 주간으로 바뀐다
        w.set_shift(date(2027, 2, 12), "연차")

        def acts():
            self.keep = w._shift_menu(d)
            self.sub = next(a.menu() for a in self.keep.actions() if a.text().startswith("교대근무"))
            return {a.text(): a for a in self.sub.actions()}
        days = lambda: [w.shift(date(2027, 2, n)) for n in range(9, 16)]
        start, stop = "교대근무 반복", "반복 끄기"
        self.assertNotIn(stop, acts())
        acts()[start].trigger()
        on = ["", "주", "야", "연차", "휴", "주", "야"]
        self.assertEqual(days(), on)
        with open(main.CONFIG, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["base"], "2027-02-10")     # 다시 켜도 남는다
        self.assertIn(stop, acts())
        self.keep.popup(w.pos())
        turn = self.sub.menuAction()
        self.keep.setActiveAction(turn)
        self.sub.popup(self.keep.mapToGlobal(self.keep.actionGeometry(turn).topRight()))
        img = QPixmap(self.keep.width() + self.sub.width() + 4, self.keep.height() + self.sub.height())
        img.fill(QColor("#6a5f92"))
        p = QPainter(img)
        p.drawPixmap(0, 0, self.keep.grab())
        p.drawPixmap(self.sub.pos() - self.keep.pos(), self.sub.grab())
        p.end()
        img.save(os.path.join(SHOTS, "repeat_menu.png"))
        self.keep.close()
        w.show_date(d)
        w.grab().save(os.path.join(SHOTS, "repeat.png"))
        w._undo()
        self.assertEqual(days(), ["", "야", "", "연차", "", "", ""])
        acts()[start].trigger()
        acts()[stop].trigger()
        self.assertEqual(days(), ["", "", "", "연차", "", "", ""])
        w._undo()
        self.assertEqual(days(), on)

    def test_shift_colors_stand_apart(self):
        """주야비휴와 연차는 서로, 그리고 달력 바탕과도 색이 뚜렷이 다르고 글자가 읽힌다."""
        def lum(q):
            f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
            return 0.2126 * f(q.redF()) + 0.7152 * f(q.greenF()) + 0.0722 * f(q.blueF())

        def far(a, b):
            a, b = QColor(a), QColor(b)
            return sum((x - y) ** 2 for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])) ** 0.5
        for i, papers in ((0, ("fog", "sky", "sage", "lilac", "white")), (2, ("slate", "dark"))):
            colors = [board.SHIFT[n][i] for n in "주야비휴연오"]
            for n, a in enumerate(colors):
                for b in colors[n + 1:] + [board.BACKDROPS[p][1] for p in papers]:
                    self.assertGreater(far(a, b), 90, (a, b))
            for name, v in board.SHIFT.items():
                hi, lo = sorted((lum(QColor(v[i])), lum(QColor(v[i + 1]))), reverse=True)
                self.assertGreater((hi + 0.05) / (lo + 0.05), 4.5, name)

    def test_side_reads_in_order(self):
        """오른쪽 칸은 제목이 가장 굵고 크며, 시간은 또렷하고, 메모는 작게 한 줄로 나온다. 오른쪽 끝에 팀·개인을 표시한다."""
        w, d = self.win, self.win.today
        for ev in (Event("종일 일", d.isoformat()), Event("전화", d.isoformat(), time="10:00"),
                   Event("치과", d.isoformat(), time="09:00", finish="10:30", note="신분증 챙기기\n\n3층 접수"),
                   Event("보고", d.isoformat(), time="11:00", note="아주 긴 메모 " * 20),
                   Event("병원", (d + timedelta(days=1)).isoformat(), time="14:00"),
                   Event("청소", (d + timedelta(days=1)).isoformat()),
                   Event("은행", (d - timedelta(days=1)).isoformat())):
            w.save_event(ev)
        self.other.save(Event("합동 훈련", d.isoformat(), time="13:00", author="김"))
        w.refresh_team()
        self.assertTrue(wait(lambda: w.team_events))
        w.toggle_done(next(e for e in w.my_events if e.title == "전화"), d)
        w.resize(1240, 800)

        tags = []

        def look(name):
            seen, real, edge = {}, w.text, w.width() - w.side_width()
            tags.clear()

            def text(rect, s, color, px=13, bold=False, *a, **k):
                if rect.x() > edge:
                    seen[s] = (px, bold, color)
                    if s in ("팀", "개인"):
                        tags.append((s, round(rect.right())))
                return real(rect, s, color, px, bold, *a, **k)
            w.text = text
            with mock.patch.object(board, "datetime") as clock:      # 지나간 시간은 힘을 빼므로 아침으로 맞춘다
                clock.now.return_value = datetime(d.year, d.month, d.day, 8)
                w.grab()
                del w.text
                self.on_wallpaper(w).save(os.path.join(SHOTS, name + ".png"))
            return seen
        seen = look("side")
        size = lambda s: seen[s][:2]
        self.assertEqual((size("치과"), size("09:00~10:30")), ((13, True), (12, True)))      # 제목은 왼쪽 달력의 일정과 같은 크기
        self.assertEqual(size("신분증 챙기기 3층 접수"), (12, False))
        self.assertFalse(size("전화")[1])                         # 끝낸 일은 힘을 뺀다
        self.assertEqual([t for t, _ in tags], ["개인"] * 4 + ["팀"])
        self.assertEqual(len({x for _, x in tags}), 1)            # 오른쪽 끝이 나란하다
        self.assertIn("5개 중 1개 끝냄", seen)
        self.assertTrue({"지난 일 1", "내일", "14:00  병원", "외 1건"} <= set(seen))
        rows = {w.find(v[0]).title: r.height() for r, k, v in w.hits if k == "todo"}
        self.assertLess(rows["종일 일"], rows["치과"])               # 적을 것이 없으면 줄이 낮다
        # 끝낸 만큼(다섯 중 하나) 막대가 차고, 체크 칸은 제목 줄에 맞춰 선다
        img, u = w.grab().toImage(), w.u
        left, full = w.width() - w.side_width() + u(20), w.side_width() - u(40)
        bar = lambda part: img.pixelColor(round(left + full * part), round(u(70 + 54 + 2))).name()
        c = board.scene(w.cfg)
        self.assertEqual((bar(0.1), bar(0.3)), (c["mine"], c["faint"]))
        w.cfg["clear"] = 90
        look("side_clear")

    def test_tomorrow_is_one_line(self):
        """내일은 근무와 첫 일정만 한 줄로 나오고, 누르면 오른쪽 칸이 그날로 바뀐다."""
        w, d = self.win, self.win.today
        nxt = d + timedelta(days=1)
        line = lambda: next(r for r, k, v in w.hits if k == "after")
        w.grab()
        empty = line().height()
        for n in range(4):
            w.save_event(Event(f"일{n}", nxt.isoformat(), time=f"1{n}:00"))
        w.grab()
        self.assertEqual(line().height(), empty)
        self.assertFalse([1 for _, k, v in w.hits if k == "todo"])      # 목록은 펼치지 않는다
        self.click("after")
        self.assertEqual((w.side_day(), w.card.isVisible()), (nxt, False))
        w.grab()
        self.assertEqual(len([1 for _, k, v in w.hits if k == "todo"]), 4)

    def side_text(self):
        """오른쪽 칸에 적힌 글 {글: 색}."""
        w, seen, real = self.win, {}, self.win.text
        bold = self.bold = {}

        def text(rect, s, color, *a, **k):
            if rect.x() > w.width() - w.side_width():
                seen[s] = color
                bold[s] = len(a) > 1 and a[1]
            return real(rect, s, color, *a, **k)
        w.text = text
        w.grab()
        del w.text
        return seen

    def test_side_tells_what_is_next(self):
        """다음 일정과 남은 시간을 알려 주고, 지나간 시간은 흐리게, 하는 중인 일정은 표시한다. 줄 자리는 그대로다."""
        w, d = self.win, self.win.today
        w.resize(1240, 800)
        w.save_event(Event("종일 일", d.isoformat()))
        self.assertFalse([s for s in self.side_text() if s in ("다음", "지금")])
        for title, a, b in (("전화", "08:00", ""), ("회의", "09:00", "10:30"), ("보고", "11:00", ""), ("야간 점검", "22:00", "06:00")):
            w.save_event(Event(title, d.isoformat(), time=a, finish=b))
        rows = lambda: [r.y() for r, k, _ in w.hits if k == "todo"]

        def at(hh, mm):
            with mock.patch.object(board, "datetime") as clock:
                clock.now.return_value = datetime(d.year, d.month, d.day, hh, mm)
                seen = self.side_text()
                self.on_wallpaper(w).save(os.path.join(SHOTS, f"next_{hh:02}{mm:02}.png"))
            return seen
        seen = at(10, 16)
        first = rows()
        self.assertEqual((self.bold["08:00"], self.bold["11:00"]), (False, True))
        self.assertTrue({"다음", "11:00 보고", "44분 뒤", "진행 중"} <= set(seen))
        self.assertEqual((seen["08:00"], seen["11:00"]), (w.c["dim"], w.c["text"]))
        self.assertEqual(seen["전화"], w.c["text"])                 # 못 끝낸 일의 제목은 또렷하게 남긴다
        self.assertIn("10시간 45분 뒤", at(11, 15))
        self.assertTrue({"지금", "야간 점검", "7시간 남음"} <= set(at(23, 0)))
        w.toggle_done(next(e for e in w.my_events if e.title == "보고"), d)
        self.assertIn("22:00 야간 점검", at(10, 18))                # 끝낸 일은 건너뛴다
        w.toggle_done(next(e for e in w.my_events if e.title == "야간 점검"), d)
        at(23, 0)
        self.assertEqual(rows(), first)                             # 남은 것이 없어도 줄이 움직이지 않는다
        w.pick(d + timedelta(days=1))
        self.assertNotIn("다음", at(10, 17))

    def test_no_hover_card(self):
        """날짜나 일정에 마우스를 올려도 창이 뜨지 않는다. 그림뿐인 단추의 이름만 알려 준다."""
        w, d = self.win, self.win.today
        w.save_event(Event("회의", d.isoformat(), note="3층"))
        w.grab()
        kinds = {k for _, k, _ in w.hits}
        self.assertTrue({"day", "event", "todo"} <= kinds)
        for _, k, v in w.hits:
            if k in ("day", "more", "event", "todo"):
                self.assertEqual(w._tip(k, v), "")
        self.assertEqual(w._tip("search", None), "일정 찾기")

    def test_cut_title_on_hover(self):
        """'…'으로 잘린 일정에 마우스를 올리면 제목이 다 보인다. 안 잘린 일정에는 아무것도 안 뜬다."""
        w, d = self.win, self.win.today
        long = "서울본사 제2회의실 <분기> 업무계획 관련부서 합동 점검 회의와 현장 확인"
        w.save_event(Event(long, d.isoformat(), time="10:00"))
        w.save_event(Event("회의", d.isoformat()))
        for view in ("month", "week"):
            w.set_view(view)
            w.grab()
            seen = {(k, w.find(v[0]).title): w.cut_at(r.center()) for r, k, v in w.hits if k in ("event", "todo")}
            self.assertEqual(seen, {("event", long): long, ("event", "회의"): "", ("todo", long): long, ("todo", "회의"): ""})
        self.assertEqual({w.cut_at(r.center()) for r, k, _ in w.hits if k == "day" and w.hit_at(r.center())[0] == "day"}, {""})
        r = next(r for r, k, v in w.hits if k == "event" and w.find(v[0]).title == long)
        with mock.patch.object(main.QToolTip, "showText") as show:
            at = main.QPointF(r.center())
            w.mouseMoveEvent(QMouseEvent(QMouseEvent.MouseMove, at, w.mapToGlobal(at), Qt.NoButton, Qt.NoButton, Qt.NoModifier))
        tip = show.call_args[0][1]
        self.assertIn("&lt;분기&gt;", tip)          # 제목에 든 꺾쇠를 서식으로 읽지 않는다
        main.QToolTip.showText(w.mapToGlobal(r.center().toPoint()), tip, w)
        qt.processEvents()
        label = next(x for x in QApplication.topLevelWidgets() if x.inherits("QTipLabel"))
        label.grab().save(os.path.join(SHOTS, "cut_tip.png"))
        main.QToolTip.hideText()

    def test_side_time_moves_on(self):
        """가만히 두어도 남은 시간이 바뀐다."""
        with mock.patch.object(self.win, "update") as redraw:
            self.win.tick()
        redraw.assert_called()

    def test_bring_all_past_to_today(self):
        """'모두 오늘로'는 가려진 것까지 못 끝낸 지난 일만 옮기고, 한 번에 되돌린다."""
        w, d = self.win, self.win.today
        days = {f"일{n}": (d - timedelta(days=n)).isoformat() for n in range(1, 6)}
        for title, day in days.items():
            w.save_event(Event(title, day))
        one = next(e for e in w.my_events if e.title == "일1")
        w.toggle_done(one, d - timedelta(days=1))
        now = lambda: {e.title: e.start for e in w.my_events}
        w.grab()
        self.click("bring")
        self.assertEqual(now(), {t: day if t == "일1" else d.isoformat() for t, day in days.items()})
        self.assertIn("4건", w.toast[0])
        w.grab()
        self.assertFalse([1 for _, k, _ in w.hits if k == "bring"])     # 옮길 것이 없으면 버튼도 없다
        self.click("undo")
        self.assertEqual(now(), days)

    def test_side_unfolds(self):
        """'N건 더 있음'을 누르면 나머지가 펼쳐지고 접을 수 있다. 그래도 넘치면 목록이 뜬다."""
        w, d = self.win, self.win.today
        w.resize(1240, 800)
        todo = lambda: (w.grab(), len({v for _, k, v in w.hits if k == "todo" and v[2] == d}))[1]
        w.save_event(Event("밀린 일", (d - timedelta(days=1)).isoformat()))
        for n in range(11):
            w.save_event(Event(f"일{n:02}", d.isoformat(), time=f"{n + 8:02}:00"))
        few = todo()
        self.assertLess(few, 11)
        self.click("rest")
        self.assertEqual(todo(), 11)
        self.on_wallpaper(w).save(os.path.join(SHOTS, "unfold.png"))
        self.click("fold")
        self.assertEqual(todo(), few)
        self.click("rest")
        w.pick(d + timedelta(days=1))
        w.pick(d)
        self.assertEqual(todo(), few)                               # 다른 날을 보고 오면 접혀 있다
        for n in range(12):
            w.save_event(Event(f"더{n:02}", d.isoformat(), time="20:00"))
        todo()
        self.click("rest")
        self.assertGreater(todo(), few)
        self.click("rest")
        self.assertTrue(w.card.isVisible())

    def test_event_titles_bold(self):
        """달력의 일정 글자는 굵게, 끝낸 일정은 보통 굵기로 쓴다."""
        w, day, seen = self.win, self.win.today.isoformat(), {}
        w.save_event(Event("할 일", day))
        w.save_event(Event("끝낸 일", day))
        w.toggle_done(next(e for e in w.my_events if e.title == "끝낸 일"), w.today)
        real = w.text

        def text(rect, s, color, px=13, bold=False, *a, **k):
            if rect.x() < w.width() - w.side_width() and s in ("할 일", "끝낸 일"):
                seen[s] = bold
            return real(rect, s, color, px, bold, *a, **k)
        with mock.patch.object(w, "text", text):
            w.grab()
        self.assertEqual(seen, {"할 일": True, "끝낸 일": False})

    def test_colors_read_on_every_backdrop(self):
        """어느 바탕에서도 일정 글자가 읽히고, 끝낸 일도 읽히며, 일정 칸과 체크 칸의 테두리가 보인다."""
        def lum(color):
            q = QColor(color)
            return sum(k * (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
                       for k, v in ((0.2126, q.redF()), (0.7152, q.greenF()), (0.0722, q.blueF())))

        def contrast(a, b):
            a, b = sorted((lum(a), lum(b)), reverse=True)
            return (a + 0.05) / (b + 0.05)
        for name in board.BACKDROPS:
            for clear in (0, 60):
                c = board.scene({"theme": name, "clear": clear})
                for color, label in dialogs.COLORS:
                    with self.subTest(name=name, clear=clear, color=label):
                        ev = Event("x", "2027-01-01", color=color)
                        fill, ink = board.event_colors(ev, c)
                        self.assertEqual(QColor(ink).name(), c["text"])      # 색은 띠가 알려 주고 글자는 날짜처럼 진하다
                        self.assertGreaterEqual(contrast(ink, fill), 4.5 if c["dark"] else 12)
                        for back in (c["bg"], c["weekend"], c["today"]):
                            faded = board.mix(back, fill, board.DONE_BOX)
                            self.assertGreaterEqual(contrast(board.mix(faded, ink, board.DONE_TEXT), faded), 4 if c["dark"] else 7)
                            self.assertGreaterEqual(contrast(board.pill_edge(ev, c), back), 1.35)
                        self.assertGreaterEqual(contrast(board.mark_edge(color or c["mine"], c), c["side"]), 3)

    def test_glass_when_clear(self):
        """많이 비치면 고른 바탕색과 상관없이 어두운 유리에 밝은 글자가 되고, 글자 뒤에 조각을 붙이지 않는다."""
        w = self.win
        w.resize(1240, 800)

        def alpha(x, y):
            img = QImage(w.size(), QImage.Format_ARGB32_Premultiplied)
            img.fill(Qt.transparent)
            w.render(img, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
            return img.pixelColor(round(x), round(y)).alphaF()
        cell = w.cell(8)
        for name in ("fog", "white", "dark"):
            w.cfg.update(theme=name, clear=board.GLASS)
            self.assertEqual(board.scene(w.cfg), board.theme(w.cfg))
            for clear in (40, 90):
                w.cfg["clear"] = clear
                c = board.scene(w.cfg)
                self.assertGreater(QColor(c["text"]).lightness() - QColor(c["bg"]).lightness(), 200)
                empty = alpha(cell.center().x(), cell.bottom() - 6)
                self.assertAlmostEqual(alpha(cell.x() + w.u(7), cell.y() + w.u(21)), empty, delta=0.01)   # 숫자 바로 왼쪽
        self.assertLess(empty, 0.32)
        menu = w.build_menu()
        menu.findChild(QSlider).setValue(60)
        self.assertIn(board.scene(w.cfg)["field"], w.input.styleSheet())      # 입력 칸도 같이 어두워진다
        menu.close()

    def test_repeat_shifts_in_settings(self):
        """설정에서도 시작 날짜를 정할 수 있고, 형태를 안 건드리면 주야비휴다."""
        cfg = {**self.win.cfg, "base": ""}
        dlg = dialogs.SettingsDialog(cfg)
        self.assertEqual((dlg.values()["base"], dlg.base.isEnabled()), ("", False))
        dlg.repeat.click()
        dlg.base.setDate(date(2027, 2, 10))
        self.assertEqual((dlg.values()["base"], dlg.base.isEnabled()), ("2027-02-10", True))
        dlg = dialogs.SettingsDialog({**cfg, "base": "2027-02-10"})
        self.assertEqual((dlg.repeat.isChecked(), dlg.values()["base"]), (True, "2027-02-10"))
        self.assertEqual(dlg.values()["cycle"], "주야비휴")

    def test_other_shift_cycles(self):
        """교대 형태를 고르거나 순서를 직접 적으면 달력, 메뉴가 그 순서를 따른다."""
        w = self.win
        dlg = dialogs.SettingsDialog({**w.cfg, "base": "2027-02-01"})
        dlg.cycle.setCurrentIndex(dlg.cycle.findData("주주오오야야휴휴"))
        self.assertEqual((dlg.values()["cycle"], dlg.strip.cycle, dlg.keys.isHidden()), ("주주오오야야휴휴", "주주오오야야휴휴", True))
        self.assertEqual(dlg.said.text(), "2월 1일 주간부터 8일마다 반복")
        w.cfg.update(dlg.values())
        days = lambda n=9: "".join(w.shift(date(2027, 2, d)) for d in range(1, n + 1))
        self.assertEqual(days(), "주주오오야야휴휴주")

        def turns():
            self.keep = w._shift_menu(date(2027, 2, 3))
            sub = next(a.menu() for a in self.keep.actions() if a.text().startswith("교대근무"))
            return [a.text() for a in sub.actions() if a.text()]
        self.assertEqual(turns(), ["주간", "오후  (지금)", "야간", "휴무", "교대근무 반복", "반복 끄기"])
        w.show_date(date(2027, 2, 10))
        self.on_wallpaper(w).save(os.path.join(SHOTS, "cycle.png"))
        dlg.show()
        dlg.tabs["교대근무"].click()
        dlg.cycle.setCurrentIndex(dlg.cycle.count() - 1)            # 직접 입력
        self.assertEqual((dlg.keys.isVisible(), dlg.ok.isEnabled(), dlg.back.isEnabled()), (True, False, False))
        QTest.qWait(30)
        dlg.grab().save(os.path.join(SHOTS, "cycle_empty.png"))
        self.assertEqual((dlg.width(), dlg.said.text()), (760, "아래 근무를 첫날부터 하루에 하나씩 누르세요"))
        empty = dlg.height()
        key = {b.text(): b for b in dlg.keys.findChildren(QPushButton)}
        self.assertEqual(list(key)[:6], ["주간", "오후", "야간", "비번", "휴무", "당직"])
        for name in ("주간", "주간", "야간", "야간", "비번", "휴무", "당직"):       # 하루에 한 번씩 누른다
            QTest.mouseClick(key[name], Qt.LeftButton)
        self.assertEqual((dlg.strip.cycle, dlg.ok.isEnabled()), ("주주야야비휴당", True))
        dlg.back.click()                                            # 잘못 누른 것은 하나씩 지운다
        self.assertEqual((dlg.strip.cycle, dlg.said.text()), ("주주야야비휴", "2월 1일 주간부터 6일마다 반복"))
        dlg.repeat.click()
        self.assertEqual(dlg.said.text(), "반복 꺼짐: 달력에 자동으로 채우지 않습니다")
        dlg.repeat.click()
        dlg.cycle.setCurrentIndex(0)                                # 다른 형태를 보고 와도 누른 것은 남아 있다
        self.assertEqual(dlg.strip.cycle, "주야비휴")
        dlg.cycle.setCurrentIndex(dlg.cycle.count() - 1)
        QTest.qWait(30)
        self.assertEqual(dlg.strip.cycle, "주주야야비휴")
        dlg.grab().save(os.path.join(SHOTS, "cycle_settings.png"))
        short = dlg.height()
        self.assertEqual(short, empty)                              # 누르기 시작해도 아래 칸이 안 밀린다
        for _ in range(40):
            key["야간"].click()
        QTest.qWait(30)
        self.assertEqual((len(dlg.strip.cycle), key["야간"].isEnabled()), (28, False))      # 28일까지
        self.assertEqual(dlg.height(), short)                       # 28일도 같은 창에 다 들어간다
        self.assertGreaterEqual(dlg.pages.height(), dlg.pages.minimumSizeHint().height())
        dlg.grab().save(os.path.join(SHOTS, "cycle_long.png"))
        dlg.clear.click()
        self.assertEqual((dlg.strip.cycle, dlg.ok.isEnabled()), ("", False))
        dlg.tabs["화면"].click()                                     # 다른 칸에 있어도 왜 저장이 안 되는지 보인다
        self.assertEqual(dlg.why.text(), "교대근무: 근무 순서를 눌러 주세요")
        dlg.tabs["교대근무"].click()
        for ch in "주주야야비휴":
            key[board.shift_name(ch)].click()
        dlg.close()
        w.cfg.update(dlg.values())
        self.assertEqual((w.cfg["cycle"], days(7)), ("주주야야비휴", "주주야야비휴주"))
        dlg = dialogs.SettingsDialog(w.cfg)                         # 목록에 있는 순서면 다시 열 때 그 형태로 보인다
        self.assertEqual((dlg.cycle.currentData(), dlg.keys.isHidden()), ("주주야야비휴", True))
        dlg = dialogs.SettingsDialog({**w.cfg, "cycle": "주야야비"})
        self.assertEqual((dlg.values()["cycle"], dlg.strip.cycle, dlg.keys.isHidden()), ("주야야비", "주야야비", False))
        w.cfg.update({"base": "", "cycle": "주야야비"})
        w.set_shift(date(2027, 2, 5), "비")                         # 메뉴로 시작한 날은 순서의 첫 근무가 된다
        w.set_repeat(date(2027, 2, 5), "2027-02-05")
        self.assertEqual("".join(w.shift(date(2027, 2, d)) for d in range(5, 10)), "주야야비주")

    def test_send_ical(self):
        """보낼 것과 기간을 고르면 개수를 보여 주고, 고른 것만 파일에 담는다."""
        w = self.win
        w.save_event(Event("내 회의", "2027-02-05", time="09:00"))
        w.save_event(Event("팀 회의", "2027-02-08", team=True, author="홍길동"))
        wait(lambda: any(e.title == "팀 회의" for e in w.team_events))
        w.cfg.update({"base": "2027-02-01", "cycle": "주야비휴"})
        path = os.path.join(tempfile.mkdtemp(), "a.ics")

        def fill(dlg):
            dlg.show()
            self.assertEqual([b.isChecked() for b in (dlg.me, dlg.team, dlg.shift)], [True, False, True])   # 팀 일정은 골라야 나간다
            self.assertEqual(dlg.first.date().day(), 1)
            dlg.first.setDate(date(2027, 2, 1))
            dlg.last.setDate(date(2027, 2, 10))
            self.assertEqual((dlg.count.text(), dlg.ok.isEnabled()), ("일정 1건, 근무 10일", True))
            dlg.team.click()
            self.assertEqual(dlg.count.text(), "일정 2건, 근무 10일")
            dlg.grab().save(os.path.join(SHOTS, "send_ical.png"))
            dlg.last.setDate(date(2027, 1, 1))
            self.assertEqual((dlg.count.text(), dlg.ok.isEnabled()), ("끝 날짜가 시작 날짜보다 빠릅니다", False))
            dlg.last.setDate(date(2027, 2, 10))
            dlg.team.click()
            dlg.close()
            return 1
        with mock.patch.object(main.ExportDialog, "exec", fill), \
                mock.patch.object(main.QFileDialog, "getSaveFileName", return_value=(path, "")) as ask:
            w.export_ical()
        self.assertEqual(ask.call_args[0][2], "달력_2027-02-01_2027-02-10.ics")
        with open(path, encoding="utf-8", newline="") as f:
            text = f.read()
        self.assertEqual(text.count("BEGIN:VEVENT"), 11)
        self.assertIn("SUMMARY:내 회의\r\n", text)
        self.assertIn("SUMMARY:비번\r\n", text)
        self.assertNotIn("팀 회의", text)
        self.assertIn("a.ics", w.toast[0])

    def test_settings_pages(self):
        """설정은 다섯 칸으로 나뉘고, 칸을 옮겨도 창 크기가 그대로이며 작은 화면에도 들어간다."""
        dlg = dialogs.SettingsDialog({**self.win.cfg, "base": "2027-02-01", "cycle": "주야비휴" * 7})
        dlg.show()
        self.assertEqual(list(dlg.tabs), ["화면", "교대근무", "알림", "공유", "자료"])
        self.assertTrue(dlg.font_size.isVisible() and not dlg.cycle.isVisible())
        for name, seen in (("교대근무", dlg.repeat), ("알림", dlg.sound), ("공유", dlg.name), ("자료", dlg.backup), ("화면", dlg.lock)):
            QTest.mouseClick(dlg.tabs[name], Qt.LeftButton)
            QTest.qWait(30)
            self.assertTrue(seen.isVisible(), name)
            for lb in dlg.pages.currentWidget().findChildren(QLabel):
                self.assertGreaterEqual(lb.width(), min(lb.sizeHint().width(), 440), lb.text())     # 글이 안 잘린다
            heights = [p.height() for p in dlg.pages.currentWidget().findChildren(QWidget, "row") if p.isVisible()]
            self.assertLess(max(heights), 60)                       # 줄 사이가 안 벌어진다
            self.assertGreaterEqual(dlg.pages.height(), dlg.pages.currentWidget().minimumSizeHint().height(), name)
            self.assertLess(dlg.height(), 620)                      # 28일을 다 넣어도 768 높이 화면에 들어간다
            dlg.grab().save(os.path.join(SHOTS, f"set_{list(dlg.tabs).index(name)}.png"))
        dlg.close()
        dlg = dialogs.SettingsDialog({**self.win.cfg, "base": "", "cycle": "주야비휴"})
        dlg.show()
        sizes = set()
        for b in dlg.tabs.values():
            b.click()
            QTest.qWait(30)
            sizes.add((dlg.width(), dlg.height()))
        self.assertEqual(len(sizes), 1)
        right = {w.mapTo(dlg, QPoint(w.width(), 0)).x() for w in
                 (dlg.lock, dlg.auto, dlg.repeat, dlg.cycle, dlg.base, dlg.sound, dlg.remind, dlg.again, dlg.name, dlg.backup, dlg.font_size)}
        self.assertEqual(len(right), 1)                             # 고르는 것은 모두 오른쪽 끝에 맞춘다
        dlg.tabs["교대근무"].click()
        self.assertEqual(dlg.said.text(), "반복 꺼짐: 달력에 자동으로 채우지 않습니다")
        self.assertLess(dlg.repeat.mapTo(dlg, QPoint()).y(), dlg.cycle.mapTo(dlg, QPoint()).y())      # 켜는 칸이 맨 위
        dlg.close()

    def test_shifts_ahead(self):
        """교대근무 칸에서 앞으로 2주가 어떻게 나오는지 미리 본다. 반복을 끄면 감춘다."""
        today = date.today()
        dlg = dialogs.SettingsDialog({**self.win.cfg, "base": (today - timedelta(1)).isoformat(), "cycle": "주야비휴"})
        dlg.show()
        dlg.tabs["교대근무"].click()
        self.assertTrue(dlg.ahead.isVisible() and not dlg.strip.isVisible())
        self.assertEqual("".join(ch for _, ch in dlg.ahead.turns), "야비휴주야비휴주야비휴주야비")
        self.assertEqual(dlg.ahead.turns[0][0], today)
        later = today + timedelta(30)                               # 첫날이 아직 안 왔으면 첫날부터
        dlg.base.setDate(QDate(later.year, later.month, later.day))
        self.assertEqual(dlg.ahead.turns[0], (later, "주"))
        dlg.repeat.setChecked(False)
        self.assertFalse(dlg.ahead.isVisible())
        dlg.close()

    def test_sheet_colors(self):
        """어떤 바탕색에서도 설정 창의 글자와 흐린 글자가 잘 읽힌다."""
        for name in (*board.BACKDROPS, "#7a3b3b", "#ffd84d", "#808080"):
            c = board.sheet({"theme": name})
            for ink, back, need in (("text", "bg", 7), ("text", "side", 4.5), ("text", "panel", 7), ("dim", "panel", 4.5),
                                    ("dim", "bg", 4.5), ("accent", "today", 4.5), ("red", "panel", 4.5), ("on_accent", "accent", 4.5)):
                a, b = sorted((board.light(c[ink]), board.light(c[back])))
                self.assertGreaterEqual((b + 0.05) / (a + 0.05), need, (name, ink, back))
            a, b = sorted((board.light(c["picked"]), board.light(c["side"])))
            self.assertGreaterEqual((b + 0.05) / (a + 0.05), 1.09, name)     # 고른 메뉴가 보인다

    def test_new_release(self):
        """새 버전은 한 번만 알리고 메뉴에는 계속 남는다. 하루 한 번만 확인하고, 끄거나 스토어 앱이면 확인하지 않는다."""
        w, now = self.win, datetime(2027, 2, 17, 9)

        def items():
            self.keep = w.build_menu()
            return [a.text() for a in self.keep.actions()]

        def look(at, **kw):
            with mock.patch.object(main.release, "latest", **kw) as get:
                w.check_release(at)
                self.assertTrue(wait(lambda: not w.jobs))
            return get.call_count
        shown = lambda: [p for p in w.popups if p.isVisible()]
        self.assertEqual(look(now, side_effect=OSError("인터넷 없음")), 1)
        self.assertEqual((shown(), w.cfg["checked"], self.warnings), ([], "", []))
        self.assertEqual(look(now + timedelta(minutes=5), return_value="99.0"), 0)      # 안 되면 한 시간 쉰다
        now += timedelta(hours=1)
        self.assertEqual(look(now, return_value=main.release.VERSION), 1)
        self.assertEqual((shown(), w.new_release()), ([], ""))
        now += timedelta(hours=2)
        self.assertEqual(look(now, return_value="99.0"), 0)                             # 오늘은 이미 봤다
        now += timedelta(days=1)
        self.assertEqual(look(now, return_value="99.0"), 1)
        [pop] = shown()
        self.assertEqual((pop.version, main.load_config()["told"]), ("99.0", "99.0"))
        pop.grab().save(os.path.join(SHOTS, "release.png"))
        QTest.mouseClick(pop.later, Qt.LeftButton)
        self.assertEqual(shown(), [])
        now += timedelta(days=1)
        self.assertEqual(look(now, return_value="99.0"), 1)
        self.assertEqual(shown(), [])                                                   # 같은 버전은 다시 알리지 않는다
        self.assertEqual(items()[0], "새 버전 99.0 업데이트")
        self.keep.actions()[0].trigger()
        shown()[0].close()
        now += timedelta(days=1)
        with mock.patch.object(main.winpin, "packaged", return_value=True):
            self.assertEqual((look(now, return_value="99.2"), w.new_release()), (0, ""))
        dlg = dialogs.SettingsDialog(w.cfg)
        self.assertTrue(dlg.values()["update"])
        dlg.show()
        dlg.tabs["알림"].click()
        QTest.mouseClick(dlg.update_on, Qt.LeftButton)
        w.cfg.update(dlg.values())
        dlg.close()
        self.assertEqual((look(now, return_value="99.2"), w.new_release()), (0, ""))
        self.assertNotIn("새 버전", items()[0])

    def test_install_release(self):
        """'업데이트'를 누르면 바꾸고 다시 켠다. 적던 것이 있으면 끄지 않고, 안 되면 받는 곳을 연다."""
        w = self.win
        w.cfg["newest"] = "99.0"

        def press(frozen=True, **kw):
            w.show_release()
            pop = w.popups[-1]
            self.addCleanup(pop.close)
            with mock.patch.object(main.release, "can_install", return_value=frozen), \
                    mock.patch.object(main.release, "install", **kw) as put, \
                    mock.patch.object(main.release, "restart") as again, \
                    mock.patch.object(main.QApplication, "quit") as leave, \
                    mock.patch.object(main.os, "startfile") as opened:
                QTest.mouseClick(pop.ok, Qt.LeftButton)
                pop.grab().save(os.path.join(SHOTS, "release_busy.png"))
                self.assertTrue(wait(lambda: not w.jobs))
            return pop, (put.call_count, again.call_count, leave.call_count, opened.call_count)
        self.assertEqual(press(frozen=False)[1], (0, 0, 0, 1))
        pop, did = press(side_effect=PermissionError("백신이 막음"))
        self.assertEqual((did, w.new_release()), ((1, 0, 0, 1), "99.0"))
        self.assertTrue(pop.later.isVisible())
        pop.grab().save(os.path.join(SHOTS, "release_failed.png"))
        self.assertEqual(press()[1], (1, 1, 1, 0))
        w.installed = False
        w.input.setText("적던 일")
        self.assertEqual(press()[1], (1, 0, 0, 0))
        self.assertEqual((w.input.text(), w.new_release()), ("적던 일", ""))            # 다시 켜기만 하면 된다

    def test_new_settings(self):
        """한 주의 시작, 알림 소리와 시간, 자동 백업을 고르고 저장한다."""
        w = self.win
        dlg = dialogs.SettingsDialog(w.cfg)
        keys = ("monday", "sound", "remind", "again", "backup")
        self.assertEqual([dlg.values()[k] for k in keys], [False, True, -1, 10, True])      # 처음 값은 지금까지와 같다
        dlg.show()
        dlg.font_size.stepUp()
        self.assertEqual(dlg.values()["font"], w.cfg["font"] + 1)
        dlg.font_size.stepDown()
        dlg.monday.click()
        dlg.tabs["알림"].click()
        QTest.mouseClick(dlg.sound, Qt.LeftButton)
        dlg.remind.setCurrentIndex(dlg.remind.findData(30))
        dlg.again.setCurrentIndex(dlg.again.findData(5))
        dlg.tabs["자료"].click()
        QTest.mouseClick(dlg.backup, Qt.LeftButton)
        self.assertEqual([dlg.values()[k] for k in keys], [True, False, 30, 5, False])
        dlg.close()

    def test_week_from_monday(self):
        w = self.win
        w.cfg["monday"] = True
        w.show_date(date(2027, 2, 17))
        self.assertEqual((w.grid[0], len(w.grid)), (date(2027, 2, 1), 35))
        w.grab().save(os.path.join(SHOTS, "monday.png"))
        c, img = board.theme(w.cfg), w.grab().toImage()
        ratio = img.devicePixelRatio()
        for i, name in ((5, "weekend"), (6, "weekend"), (0, "bg")):         # 토·일 칸만 바탕이 다르다
            r = w.cell(7 + i)
            got = img.pixelColor(int((r.right() - 6) * ratio), int((r.bottom() - 6) * ratio))
            self.assertLess(abs(got.red() - QColor(c[name]).red()), 3, (i, name))
        w.set_view("week")
        self.assertEqual((w.grid[0], w.grid[-1]), (date(2027, 2, 15), date(2027, 2, 21)))
        w.open_day(date(2027, 2, 17))
        w.card._dates("start")
        self.assertEqual(w.card.menu.findChild(QCalendarWidget).firstDayOfWeek(), Qt.Monday)
        w.card.menu.close()

    def test_usual_reminder(self):
        """미리 정한 알림은 새 일정에 시간을 정할 때만 붙는다."""
        w, c = self.win, self.win.card
        w.cfg["remind"] = 30
        w.open_day(date(2027, 2, 24))
        self.type("회의")
        self.assertEqual(c.v["remind"], -1)
        c.allday.click()
        self.assertEqual((c.v["remind"], c.hint.text()), (30, "알림 30분 전"))
        self.type("회의실")
        self.assertEqual(c.v["remind"], 30)
        c.allday.click()
        self.type("14시 회의")                                # 종일로 골라 두면 시각이 적혀 있어도 알림이 없다
        self.assertEqual((c.v["time"], c.v["remind"]), ("", -1))
        c.allday.click()
        c.chips["r-1"].click()
        self.type("회의")
        self.assertEqual(c.v["remind"], -1)                 # 없음을 고르면 그대로 둔다
        c.new()
        self.type("14시 치과")
        c.save()
        w.input.setText("15시 전화")
        w.add_typed()
        self.assertEqual([(e.title, e.remind) for e in w.my_events], [("치과", 30), ("전화", 30)])
        w.save_event(Event("종일 일정", "2027-02-25"))
        ev = next(e for e in w.my_events if e.title == "종일 일정")
        c.edit(ev, ev.start_date)
        c.allday.click()
        self.assertEqual(c.v["remind"], -1)                 # 이미 있는 일정에는 붙이지 않는다
        c.close()

    def test_reminder_sound_and_again(self):
        w, t = self.win, datetime.now() + timedelta(minutes=5)
        w.cfg["again"] = 30
        for name in "가나":
            w.save_event(Event(name, t.date().isoformat(), time=f"{t:%H:%M}", remind=10))
        with mock.patch.object(main, "ring") as ring:
            w.tick()
            self.assertEqual((len(w.popups), ring.call_count), (2, 1))      # 여러 개가 한꺼번에 떠도 한 번만 울린다
            w.cfg.update(sound=False, fired=[])
            w.tick()
            self.assertEqual(ring.call_count, 1)
        self.assertEqual(w.popups[0].again.text(), "30분 뒤 다시")
        w.popups[0].again.click()
        gap = datetime.fromisoformat(w.cfg["snooze"][0][2]) - datetime.now()
        self.assertTrue(timedelta(minutes=29) < gap <= timedelta(minutes=30))
        for p in w.popups:
            p.close()

    def test_backup_and_go_back(self):
        """하루 한 번 복사해 두고, 골라서 되살린다. 되살리기 전 것도 남아 다시 돌아갈 수 있다."""
        w, folder = self.win, main.BACKUPS
        for f in os.listdir(folder):
            os.remove(os.path.join(folder, f))
        w.cfg["backup"] = False
        w.backup()
        self.assertEqual(os.listdir(folder), [])
        w.cfg["backup"] = True
        w.save_event(Event("옛 일정", "2027-02-10"))
        w.mine.set_shifts({"2027-02-10": "연차"})
        w.backup()
        w.delete_event(w.my_events[0])
        w.save_event(Event("새 일정", "2027-02-11"))
        w.save_event(Event("또 새 일정", "2027-02-12"))
        w.mine.set_shifts({"2027-02-10": None})
        titles = lambda: sorted(e.title for e in w.my_events)
        with open(os.path.join(folder, "personal-2027-01-01.db"), "w") as f:
            f.write("망가진 파일")                             # 못 읽는 것은 목록에 안 나온다
        [(path, label)] = w.backups()
        self.assertEqual(label, f"{main.day_label(date.today())[6:]}   일정 1건")
        with mock.patch.object(main.QMessageBox, "question", return_value=main.QMessageBox.No):
            self.assertFalse(w.go_back(path))
        self.assertEqual(titles(), ["또 새 일정", "새 일정"])
        dlg = dialogs.SettingsDialog(w.cfg, None, w.backups, w.go_back)
        dlg.show()
        dlg.tabs["자료"].click()
        with mock.patch.object(main.QMessageBox, "question", return_value=main.QMessageBox.Yes):
            dlg.pick_backup()
            self.assertEqual([a.text() for a in dlg.menu.actions()], [label])
            dlg.menu.actions()[0].trigger()
            dlg.menu.close()
            QTest.qWait(30)
            dlg.grab().save(os.path.join(SHOTS, "set_restored.png"))
            self.assertEqual((titles(), w.shift(date(2027, 2, 10))), (["옛 일정"], "연차"))
            self.assertEqual([x[1] for x in w.backups()], [label, "되살리기 직전   일정 2건"])
            w.go_back(w.backups()[-1][0])                   # 잘못 되살렸으면 다시 돌아간다
        self.assertEqual(titles(), ["또 새 일정", "새 일정"])
        dlg.close()

    def test_my_folder(self):
        """내 일정을 다른 폴더에 두면 복사해 옮기고, 이미 있으면 어느 것을 쓸지 묻는다."""
        w, there = self.win, tempfile.mkdtemp(dir=TMP.name)
        titles = lambda: sorted(e.title for e in w.my_events)
        w.save_event(Event("이 PC 일정", "2027-02-10"))
        w.mine.set_shifts({"2027-02-10": "연차"})

        def choose(folder, which=None):
            def fill(dlg):
                dlg.my_folder.setText(folder)
                return 1
            with mock.patch.object(main.SettingsDialog, "exec", fill), \
                    mock.patch.object(w, "_which", return_value=which) as ask:
                w.open_settings()
            return ask.call_args and ask.call_args[0]
        self.assertIsNone(choose(there))                    # 빈 폴더면 묻지 않고 복사한다
        self.assertEqual((w.mine.path, main.load_config()["my_dir"]), (os.path.join(there, "personal.db"), there))
        self.assertEqual((titles(), w.shift(date(2027, 2, 10))), (["이 PC 일정"], "연차"))
        self.assertTrue(os.path.exists(os.path.join(main.HOME, "personal.db")))     # 원래 것은 지우지 않는다
        # 다른 PC에서 넣은 것이 저절로 보인다
        Store(w.mine.path).save(Event("다른 PC 일정", "2027-02-11"))
        w.refresh_mine()
        self.assertTrue(wait(lambda: len(w.my_events) == 2))
        # 끊겨도 보던 일정은 남고, 빈 파일을 새로 만들지 않으며, 다시 이어지면 돌아온다
        os.rename(there, there + "x")
        w.refresh_mine()
        self.assertTrue(wait(lambda: w.mine_msg))
        self.assertEqual((w.mine_msg, len(w.my_events)), ("개인 폴더 연결 끊김", 2))
        w.grab().save(os.path.join(SHOTS, "my_folder_lost.png"))
        w.save_event(Event("못 넣음", "2027-02-12"))
        self.assertEqual((self.warnings[-1][0], len(w.my_events), os.path.exists(there)), ("저장 실패", 2, False))
        other = main.CalendarWindow({**w.cfg, "team_dir": ""})     # 끊긴 채 켜도 열린다
        self.assertEqual((other.mine_msg, other.my_events), ("개인 폴더 연결 끊김", []))
        other.tick_timer.stop()
        other.team_timer.stop()
        os.rename(there + "x", there)
        w.refresh_mine()
        self.assertTrue(wait(lambda: not w.mine_msg))
        cut = []
        for at, want in enumerate(("there", "here", "")):   # 묻는 창의 단추
            def press():
                box = qt.activeModalWidget()
                box.grab().save(os.path.join(SHOTS, "which.png"))
                for b in box.buttons():                     # 단추 글이 안 잘린다
                    cut.append(b.width() < b.fontMetrics().horizontalAdvance(b.text()) + 24)
                [b for b in box.buttons() if b.text().startswith(("폴더에", "지금", "취소")[at])][0].click()
            QTimer.singleShot(50, press)
            self.assertEqual(w._which(1, 2), want)
        self.assertEqual(cut, [False] * 9)
        # 이미 일정이 있는 폴더로 돌아갈 때
        self.assertEqual(choose("", ""), (1, 2))            # 취소하면 그대로
        self.assertEqual(w.cfg["my_dir"], there)
        choose("", "here")                                  # 지금 일정을 가져간다. 거기 있던 것은 따로 남긴다
        self.assertEqual((w.cfg["my_dir"], titles()), ("", ["다른 PC 일정", "이 PC 일정"]))
        self.assertEqual(len(Store(os.path.join(main.HOME, "personal.before.db")).load()), 1)
        w.save_event(Event("셋째", "2027-02-12"))
        choose(there, "there")                              # 그 폴더의 일정을 쓴다
        self.assertEqual(titles(), ["다른 PC 일정", "이 PC 일정"])
        choose(os.path.join(there, "없는 폴더"))
        self.assertEqual((self.warnings[-1][0], w.cfg["my_dir"]), ("개인 공유 폴더", there))

    def test_font_size_preview(self):
        """글자 크기는 고르는 동안 달력에 보이고, 취소하면 크기와 자리까지 되돌아간다."""
        w = self.win
        w.cfg["font"] = 10
        w.fit()
        w.resize(*w.min_size())
        was = w.geometry()
        look = lambda: w.grab().toImage()
        plain, seen = look(), []

        def cancel(dlg):
            dlg.font_size.setValue(16)
            seen.append((w.cfg["font"], look() != plain, w.width() > was.width()))
            dlg.font_size.setValue(9)
            seen.append((w.cfg["font"], w.geometry() == was))       # 다시 줄이면 창도 처음 크기로
            dlg.font_size.setValue(16)
            return 0

        def save(dlg):
            dlg.font_size.setValue(12)
            return 1
        with mock.patch.object(main.SettingsDialog, "exec", cancel):
            w.open_settings()
        self.assertEqual(seen, [(16, True, True), (9, True)])
        self.assertEqual((w.cfg["font"], w.geometry(), w.cfg["geometry"]), (10, was, list(was.getRect())))
        with mock.patch.object(main.SettingsDialog, "exec", save):
            w.open_settings()
        self.assertEqual(main.load_config()["font"], 12)

    def test_drag_keeps_length(self):
        w = self.win
        w.save_event(Event("출장", "2027-02-05", end="2027-02-07"))
        w.move_to(w.my_events[0], date(2027, 2, 5), date(2027, 2, 10))
        self.assertEqual((w.my_events[0].start, w.my_events[0].end), ("2027-02-10", "2027-02-12"))

    def test_remove_and_undo(self):
        w = self.win
        w.save_event(Event("지울 일", w.today.isoformat(), time="09:00", note="메모"))
        w.remove(w.my_events[0], w.today)
        self.assertEqual(w.my_events, [])
        self.click("undo")
        self.assertEqual((w.my_events[0].title, w.my_events[0].note), ("지울 일", "메모"))
        w.save_event(Event("매주", "2027-02-03", repeat="weekly"))
        ev = next(e for e in w.my_events if e.repeat)
        w.skip_occurrence(ev, date(2027, 2, 10))
        self.assertEqual(w.events_on(date(2027, 2, 10)), [])
        w.restore(ev)
        self.assertEqual(len(w.events_on(date(2027, 2, 10))), 1)

    def test_team_callback_runs_on_ui_thread(self):
        seen = []
        self.win._job(lambda: threading.get_ident(), lambda r, e: seen.append((r, threading.get_ident())))
        self.assertTrue(wait(lambda: seen))
        self.assertNotEqual(seen[0][0], threading.get_ident())
        self.assertEqual(seen[0][1], threading.get_ident())

    def test_conflict_keeps_first_edit(self):
        self.win.save_event(Event("점검", "2027-02-03", team=True))
        self.assertTrue(wait(lambda: len(self.win.team_events) == 1))
        self.assertEqual(self.win.team_events[0].author, "홍길동")
        [theirs] = self.other.load()
        theirs.title = "점검(변경)"
        self.other.save(theirs)
        [mine] = self.win.team_events
        mine.title = "내 수정"
        self.win.save_event(mine)
        self.assertTrue(wait(lambda: self.warnings and self.win.team_events[0].title == "점검(변경)"))

    def test_disconnect_and_recover(self):
        self.other.save(Event("팀", "2027-02-03"))
        self.win.refresh_team()
        self.assertTrue(wait(lambda: self.win.team_events))
        os.rename(self.other.path, self.other.path + ".off")
        self.win.refresh_team()
        self.assertTrue(wait(lambda: not self.win.team_ok))
        self.assertEqual(len(self.win.team_events), 1)      # 마지막 내용 유지
        self.win.save_event(Event("끊긴 중", "2027-02-04", team=True))
        self.assertTrue(wait(lambda: self.warnings))        # 저장 실패를 알린다
        wait(lambda: not self.win.jobs)
        os.rename(self.other.path + ".off", self.other.path)
        self.win.refresh_team()
        self.assertTrue(wait(lambda: self.win.team_ok))

    def test_text_is_readable_on_every_backdrop(self):
        def lum(q):
            f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
            return 0.2126 * f(q.redF()) + 0.7152 * f(q.greenF()) + 0.0722 * f(q.blueF())

        def contrast(a, b):
            hi, lo = sorted((lum(QColor(a)), lum(QColor(b))), reverse=True)
            return (hi + 0.05) / (lo + 0.05)
        for name in main.BACKDROPS:
            c = main.theme({"theme": name})
            for ink in ("text", "dim", "red", "blue"):
                for ground in ("bg", "side", "weekend", "today"):
                    self.assertGreaterEqual(contrast(c[ink], c[ground]), 4.5, (name, ink, ground))
            for team in (True, False):
                fill, ink = board.event_colors(Event("x", "2027-01-01", team=team), c)
                self.assertGreaterEqual(contrast(fill, ink), 4.5, (name, "team", team))

    def test_pictures_keep_text_readable(self):
        """배경 그림 어디에 글자가 놓여도 읽힌다."""
        for name in board.PICTURES:
            img = QImage(board.picture_file(name))
            self.assertGreaterEqual(img.width(), 1900, name)
            small = img.scaled(120, 68, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            c = board.scene({"theme": name, "clear": 0})
            spots = [board.light(small.pixelColor(x, y)) for x in range(120) for y in range(68)]
            for ink in ("text", "dim", "red", "blue"):
                for spot in (min(spots), max(spots)):
                    a, b = sorted((board.light(c[ink]), spot))
                    self.assertGreaterEqual((b + 0.05) / (a + 0.05), 4.5, (name, ink))

    def test_picture_backdrop(self):
        """바탕색 메뉴에서 그림을 고르면 달력 뒤에 깔리고, 투명도를 올려도 유리로 바뀌지 않는다."""
        w = self.win
        clear = w.cfg["clear"]
        menu = w._backdrop_menu(None)
        for name in board.PICTURES:
            with self.subTest(name=name):
                next(a for a in menu.actions() if a.text() == board.BACKDROPS[name][0]).trigger()
                self.assertEqual(main.load_config()["theme"], name)
                w.cfg["clear"] = 0
                img = w.grab().toImage()
                img.save(os.path.join(SHOTS, f"pic_{name}.png"))
                tones = {img.pixelColor(x, y).name() for x in range(40, 800, 40) for y in range(150, 780, 30)}
                self.assertGreater(len(tones), 60)          # 한 가지 색이 아니라 그림이다
                w.cfg["clear"] = board.MAX_CLEAR
                self.assertEqual(board.scene(w.cfg)["bg"], board.BACKDROPS[name][1])
        w.cfg["clear"] = clear
        w.set_backdrop("fog")

    def test_backdrop_applies_and_persists(self):
        self.win.set_backdrop("sage")
        self.assertEqual(main.load_config()["theme"], "sage")
        img = self.win.grab().toImage()
        self.win.set_backdrop("#884422")
        self.assertNotEqual(self.win.grab().toImage(), img)
        menu = self.win._backdrop_menu(None)
        labels = [a.text() for a in menu.actions()]
        self.assertIn("직접 고르기", labels)
        self.win.set_backdrop("fog")

    def test_buttons_never_overlap(self):
        w = self.win
        for font in (8, 10, 16):
            for side in (True, False):
                w.cfg.update(font=font, side=side)
                for extra in (0, 150, 400):
                    w.setMinimumSize(*w.min_size())
                    w.resize(w.min_size()[0] + extra, w.min_size()[1])
                    rs = sorted(w.layout_rects().values(), key=lambda r: r.x())
                    for a, b in zip(rs, rs[1:]):
                        self.assertLessEqual(a.right(), b.left() + 1, (font, side, extra))
                    self.assertLessEqual(rs[-1].right(), w.width())

    def test_multiday_is_one_bar(self):
        from board import week_segments
        days = main.month_grid(2027, 2)[7:14]
        evs = [Event("긴 일정", "2027-02-05", end="2027-02-09"), Event("회의", "2027-02-08", time="09:00")]
        segs = week_segments(days, main.expand(evs, days[0], days[-1]))
        self.assertEqual([(a, b, lane, e.title) for a, b, lane, e in segs],
                         [(0, 2, 0, "긴 일정"), (1, 1, 1, "회의")])

    def test_reminder_pops_once(self):
        t = datetime.now() + timedelta(minutes=5)
        self.win.save_event(Event("알림 시험", t.date().isoformat(), time=f"{t:%H:%M}", remind=10))
        self.win.tick()
        self.win.tick()
        self.assertEqual(len(self.win.popups), 1)
        shot = self.win.popups[0].grab()
        # 윈도가 어두운 모드여도 달력 바탕색을 써서 글자가 읽힌다
        self.assertEqual(shot.toImage().pixelColor(shot.width() - 20, 8).name(), board.theme(self.win.cfg)["bg"])
        self.assertIn(self.win.popups[0].windowFlags() & Qt.WindowStaysOnTopHint,
                      [Qt.WindowStaysOnTopHint])
        self.assertEqual(len(main.load_config()["fired"]), 1)   # 다시 켜도 또 뜨지 않게 저장
        self.win.popups[0].close()

    def test_reminder_page(self):
        """알림은 일력 한 장이다. 날짜, 제목, 시각과 남은 시간이 나오고 여러 개가 떠도 겹치지 않는다."""
        w = self.win
        now = datetime.now().replace(second=0, microsecond=0)
        t, day = now + timedelta(minutes=5), now + timedelta(days=1)
        long = "서울본사 제2회의실 분기업무계획 관련부서 합동 점검 회의와 현장 확인"
        w.save_event(Event("병원 예약", t.date().isoformat(), time=f"{t:%H:%M}", remind=10))
        w.save_event(Event(long, day.date().isoformat(), time=f"{day:%H:%M}", remind=1440))
        self.addCleanup(w.set_backdrop, "fog")

        def contrast(a, b):
            def lum(color):
                rgb = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in QColor(color).getRgbF()[:3]]
                return .2126 * rgb[0] + .7152 * rgb[1] + .0722 * rgb[2]
            hi, lo = sorted((lum(a), lum(b)), reverse=True)
            return (hi + .05) / (lo + .05)
        for theme in board.BACKDROPS:
            w.set_backdrop(theme)
            w.cfg["fired"] = []
            w.tick()
            pops = [p for p in w.popups if p.isVisible()]
            self.assertEqual(len(pops), 2)
            c = board.theme(w.cfg)                      # 달력 바탕과 같은 색이고 글자가 읽힌다
            shot = pops[0].grab().toImage()
            self.assertEqual(shot.pixelColor(shot.width() - 20, 8).name(), c["bg"])
            for ink in ("red", "text", "dim"):
                self.assertGreaterEqual(contrast(c[ink], c["bg"]), 4.5, (theme, ink))
            for p in pops:
                p.count(now)                            # 도는 사이 분이 바뀌어도 같은 글이 나오게
            texts = [[x.text() for x in p.findChildren(QLabel)] for p in pops]
            week = "월화수목금토일"
            self.assertEqual(texts[0], [f"{t.month}월", str(t.day), week[t.weekday()] + "요일", "병원 예약", f"{t:%H:%M}", "5분 뒤"])
            self.assertEqual(texts[1][1:3] + texts[1][4:], [str(day.day), week[day.weekday()] + "요일", f"{day:%H:%M}", "하루 뒤"])
            self.assertTrue(texts[1][3].endswith("…"))
            self.assertEqual([p.title.toolTip() for p in pops], ["", f"<span>{long}</span>"])        # 잘렸을 때만 다 보여 준다
            self.assertFalse(pops[0].geometry().intersects(pops[1].geometry()))
            self.assertEqual({(p.width(), p.height()) for p in pops}, {(364, 132)})
            for n, p in enumerate(pops):
                p.grab().save(os.path.join(SHOTS, f"popup_{theme}_{n}.png"))
            pops[0].count(t + timedelta(minutes=73))    # 띄워 둔 채 시간이 가면 글도 바뀐다
            self.assertEqual(pops[0].gap.text(), "1시간 13분 지남")
            pops[0].grab()
            for x in pops[0].findChildren(QLabel):
                self.assertGreaterEqual(x.width(), x.sizeHint().width(), x.text())
                self.assertGreaterEqual(x.height(), x.sizeHint().height(), x.text())
            for p in pops:
                p.close()
        w.tick()
        w.cfg["fired"] = []
        w.set_backdrop("sky")
        w.tick()
        pop = next(p for p in w.popups if p.isVisible())
        w.set_backdrop("dark")                          # 떠 있는 알림도 바로 따라 바뀐다
        self.assertEqual(pop.grab().toImage().pixelColor(pop.width() - 20, 8).name(), board.theme(w.cfg)["bg"])
        for p in w.popups:
            p.close()

    def test_excel_twice_no_duplicates(self):
        path = os.path.join(self.team, "a.xlsx")
        dialogs.excel_import.write_template(path)
        for _ in range(2):
            res = dialogs.excel_import.read(path)
            with mock.patch.object(main, "import_file", return_value=res), \
                    mock.patch.object(main.ImportDialog, "exec", return_value=1):
                self.win.import_excel()
        self.assertEqual(len(self.win.my_events), 1)
        self.assertEqual(self.win.shift(date(2027, 1, 4)), "주")

    def test_stays_behind_other_windows(self):
        """활성화하거나 맨 위로 올리려 해도 다른 창보다 뒤에 있어야 한다."""
        hwnd = int(self.win.winId())
        u.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 1 | 2 | 0x10)   # HWND_TOP 요청
        self.win.raise_()
        qt.processEvents()
        below, h = [], u.GetWindow(hwnd, 2)                 # 내 뒤에 있는 창들
        while h:
            if u.IsWindowVisible(h) and not main.winpin.is_pinned(h):   # 켜져 있는 다른 달력은 뺀다
                buf = ctypes.create_unicode_buffer(64)
                u.GetClassNameW(h, buf, 64)
                below.append(buf.value)
            h = u.GetWindow(h, 2)
        self.assertLessEqual(set(below), {"Progman", "WorkerW"})
        self.assertTrue(main.winpin.is_pinned(hwnd))
        # 뒤에 있어도 누르면 글자를 받을 수 있어야 한다 (WM_MOUSEACTIVATE -> MA_ACTIVATE)
        self.assertEqual(u.SendMessageW(hwnd, 0x21, hwnd, 0x02010001), 1)

    def test_comes_to_front_from_tray(self):
        """작업 표시줄 아이콘을 누르면 앞으로 나오고, 다시 누르거나 다른 프로그램을 쓰면 뒤로 간다."""
        w, hwnd = self.win, int(self.win.winId())
        other = QWidget(None, Qt.WindowDoesNotAcceptFocus)
        other.setAttribute(Qt.WA_ShowWithoutActivating)
        other.setGeometry(40, 40, 120, 80)
        other.show()
        self.addCleanup(other.close)
        qt.processEvents()

        def above(a, b):
            h = u.GetWindow(a, 2)
            while h and h != b:
                h = u.GetWindow(h, 2)
            return bool(h)
        app = main.App.__new__(main.App)
        app.win = w
        click = lambda: (app._tray(main.QSystemTrayIcon.Trigger), qt.processEvents())
        o, desk = int(other.winId()), main.winpin.desktop()
        self.assertTrue(above(o, hwnd))
        with mock.patch.object(main.winpin, "elsewhere", return_value=False):
            click()
            self.assertTrue(above(hwnd, o))
            self.assertTrue(above(o, desk))             # 바탕화면은 따라 올라오지 않는다
            w.settle()
            self.assertTrue(above(hwnd, o))             # 달력을 쓰는 동안은 그대로 있는다
            click()
            self.assertTrue(above(o, hwnd))
            click()
        with mock.patch.object(main.winpin, "elsewhere", return_value=True):
            w.settle()
        self.assertTrue(above(o, hwnd))
        self.assertTrue(above(hwnd, desk))
        self.assertTrue(main.winpin.is_pinned(hwnd))


if __name__ == "__main__":
    unittest.main(verbosity=2)
