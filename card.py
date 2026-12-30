"""날짜 옆에 뜨는 카드. 그날 일정 보기, 넣기, 고치기, 지우기를 창을 옮기지 않고 한곳에서 한다."""
import copy
import uuid
from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, QEvent, QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QButtonGroup, QCheckBox, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMenu, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox,
    QVBoxLayout, QWidget, QWidgetAction,
)

from board import WEEK, sheet as theme
from dialogs import COLORS, PickCalendar, line_icon
from holidays_kr import holiday_name
from model import REPEATS, Event, remind_text
from quick import parse, read_date, read_time

TYPED = ("start", "end", "time", "finish", "repeat", "remind")    # 적은 말에서 읽어 내는 값


def _md(iso):
    d = date.fromisoformat(iso)
    return f"{d.month}월 {d.day}일({WEEK[d.weekday()]})"


def _button(text, role, slot, tip=""):
    b = QPushButton(text)
    b.setProperty("role", role)
    b.setAutoDefault(False)
    b.setCursor(Qt.PointingHandCursor)
    b.setToolTip(tip)
    b.clicked.connect(lambda _=False: slot())
    return b


def _clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()


def _minutes(t):
    return int(t[:2]) * 60 + int(t[3:])


def _hhmm(n):
    return f"{n // 60 % 24:02}:{n % 60:02}"


class TimeBox(QAbstractSpinBox):
    """쳐서 넣는 시간 칸. 통째로 지우고 칠 수 있고, ▲▼·휠은 누른 자리(시 또는 분)를 움직인다. 분은 5분 단위."""

    def __init__(self):
        super().__init__()
        self.shown, self.minute = "", False
        self.base = ""          # 비어 있을 때 ▲▼가 출발하는 시각
        self.setFixedWidth(134)
        self.lineEdit().installEventFilter(self)

    def show_time(self, text):
        self.shown = text
        if self.text() != text:
            self.lineEdit().setText(text)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.minute = False
        QTimer.singleShot(0, self, self.selectAll)

    def keyPressEvent(self, e):
        super().keyPressEvent(e)
        if e.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End):
            self.minute = self.lineEdit().cursorPosition() > 2

    def eventFilter(self, obj, e):
        if e.type() == QEvent.MouseButtonPress:
            self.minute = obj.cursorPositionAt(e.position().toPoint()) > 2
        return super().eventFilter(obj, e)

    def stepEnabled(self):
        return QAbstractSpinBox.StepUpEnabled | QAbstractSpinBox.StepDownEnabled

    def stepBy(self, n):
        box = self.lineEdit()
        now = _minutes(read_time(self.text()) or self.shown or self.base)
        mi = now % 60
        step = n * 60 if not self.minute else (mi // 5 + n) * 5 - mi if n > 0 or mi % 5 == 0 else -(mi % 5)
        box.setText(_hhmm((now + step) % 1440))
        box.setSelection(3 if self.minute else 0, 2)
        self.editingFinished.emit()


class DateBox(QLineEdit):
    """쳐서 넣는 날짜 칸. 누르면 모두 선택되고, 오른쪽 그림을 누르면 달력이 뜬다."""

    def __init__(self, pick):
        super().__init__()
        self.shown = ""
        self.setFixedWidth(134)
        self.setToolTip("예: 1/5, 15, 내일")
        self.icon = QAction(self)
        self.icon.setToolTip("달력에서 고르기")
        self.icon.triggered.connect(lambda: pick())
        self.addAction(self.icon, QLineEdit.TrailingPosition)

    def show_date(self, text):
        self.shown = text
        if self.text() != text:
            self.setText(text)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        QTimer.singleShot(0, self, self.selectAll)      # 마우스로 눌러도 선택이 풀리지 않게


class DayCard(QWidget):
    def __init__(self, app):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("일정 카드")
        self.app, self.day = app, app.today
        self.ev = self.start = None     # 고치는 중인 일정. 없으면 새로 넣는 중
        self.menu = None
        self.open_more = self.other_remind = False
        self.anchor = None
        self.listing, self.look = None, False    # look는 넣는 칸 없이 목록만 보는 중
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        frame = self.frame = QFrame()
        frame.setObjectName("card")
        outer.addWidget(frame)
        box = QVBoxLayout(frame)
        box.setContentsMargins(24, 18, 24, 20)
        box.setSpacing(12)

        row = QHBoxLayout()
        self.head, self.holiday_label = QLabel(), QLabel()
        self.head.setProperty("role", "head")
        self.holiday_label.setProperty("role", "red")
        row.addWidget(self.head)
        row.addWidget(self.holiday_label)
        row.addStretch()
        row.addWidget(_button("닫기", "flat", self.close, "Esc"))
        box.addLayout(row)

        self.list = QWidget()
        self.rows = QVBoxLayout(self.list)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(2)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.list)
        box.addWidget(self.scroll)
        self.form = QWidget()
        box.addWidget(self.form)
        box = QVBoxLayout(self.form)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(10)

        self.title = QLineEdit()
        self.title.setObjectName("quick")
        self.title.textEdited.connect(self._typed)
        self.title.returnPressed.connect(self.save)
        box.addWidget(self.title)
        self.hint = QLabel()
        self.hint.setProperty("role", "dim")
        self.hint.setTextFormat(Qt.PlainText)
        box.addWidget(self.hint)

        # 시간, 날짜, 색만 늘 보이고 나머지는 '더 보기' 안에 있다
        self.chips, self.lines = {}, {}
        self.time, self.finish = TimeBox(), TimeBox()
        for key, w in (("time", self.time), ("finish", self.finish)):
            w.editingFinished.connect(lambda key=key: self._read_time(key))
        self.time.setToolTip("예: 9, 0930, 오후 3시. 지우면 종일입니다")
        self.finish.setToolTip("끝나는 시간. 지우면 없앱니다")
        self.finish.lineEdit().setPlaceholderText("끝 시간")
        self.allday = QCheckBox("종일")
        self.allday.clicked.connect(lambda on: self._set("time", "" if on else self.time.shown))
        self._line(box, "time", "시간", [self.time, self.finish, self.allday])
        self.dates = {key: DateBox(lambda key=key: self._dates(key)) for key in ("start", "end")}
        for key, w in self.dates.items():
            w.editingFinished.connect(lambda key=key: self._read(key))
            w.returnPressed.connect(self.save)
        self.oneday = QCheckBox("당일")
        self.oneday.clicked.connect(lambda on: self._set("end", "" if on else self._next_day()))
        self._line(box, "start", "날짜", [self.dates["start"], self.dates["end"], self.oneday])

        self.colors = {}
        for color, name in COLORS:
            b = self.colors[color] = _button("", "dot", lambda c=color: self._set("color", c), name)
            b.setIconSize(QSize(20, 20))
        self._line(box, "color", "색", list(self.colors.values()))

        self.extra = QWidget()
        more = QVBoxLayout(self.extra)
        more.setContentsMargins(0, 0, 0, 0)
        more.setSpacing(10)
        self._line(more, "remind", "알림", [
            self._chip("r-1", "없음", lambda: self._remind(-1)), self._chip("r5", "5분 전", lambda: self._remind(5)),
            self._chip("r10", "10분 전", lambda: self._remind(10)), self._chip("other", "다르게", self._other)])
        self.before = QSpinBox()
        self.before.setRange(0, 1440)
        self.before.setSingleStep(5)
        self.before.setSuffix("분 전")
        self.before.setFixedWidth(110)
        self.before.valueChanged.connect(lambda n: self._set("remind", n))
        self.before_label = QLabel()
        self._line(more, "before", "", [self.before, self.before_label])
        for w in (self.time, self.time.lineEdit(), self.finish, self.finish.lineEdit(), self.before):
            w.installEventFilter(self)
        self.scope = QButtonGroup(self)
        self.mine = _button("개인", "seg", lambda: self._set("team", False))
        self.team = _button("팀", "seg", lambda: self._set("team", True))
        for b in (self.mine, self.team):
            b.setCheckable(True)
            self.scope.addButton(b)
        self._line(more, "scope", "누구", [self.mine, self.team])
        self._line(more, "repeat", "반복", [
            self._chip("p", "없음", lambda: self._set("repeat", "")),
            self._chip("pweekly", "매주", lambda: self._set("repeat", "weekly")),
            self._chip("pmonthly", "매월", lambda: self._set("repeat", "monthly")),
            self._chip("repeat", "", self._repeats)])
        self._line(more, "until", "언제까지", [self._chip("forever", "계속", lambda: self._set("until", "")),
                                           self._chip("until", "", lambda: self._dates("until"))])
        self.note = QPlainTextEdit()
        self.note.setFixedHeight(56)
        self.note.setTabChangesFocus(True)
        self._line(more, "note", "메모", [self.note], stretch=False)
        self.holiday = QCheckBox("이 날을 공휴일로 표시")
        self.holiday.clicked.connect(lambda on: self._set("holiday", int(on)))
        self._line(more, "holiday", "", [self.holiday])
        box.addWidget(self.extra)

        row = QHBoxLayout()
        self.delete = _button("지우기", "danger", self._delete)
        self.cancel = _button("새로 넣기", "", self.new)
        self.ok = _button("넣기", "primary", self.save)
        self.more = _button("더 보기", "flat", self._toggle_more)
        row.addWidget(self.more)
        row.addWidget(self.delete)
        row.addStretch()
        row.addWidget(self.cancel)
        row.addWidget(self.ok)
        box.addLayout(row)
        app.changed.connect(self.refresh)

    def _chip(self, key, text, slot):
        self.chips[key] = _button(text, "chip", slot)
        return self.chips[key]

    def _line(self, box, key, name, widgets, stretch=True):
        """'시간  [종일] − 14 +'처럼 이름이 붙은 한 줄."""
        w = self.lines[key] = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        label = QLabel(name)
        label.setProperty("role", "dim")
        label.setFixedWidth(56)
        row.addWidget(label)
        for x in widgets:
            row.addWidget(x)
        if stretch:
            row.addStretch()
        box.addWidget(w)

    # ── 열기 ────────────────────────────────────────────
    def open(self, day, anchor, ev=None, start=None, end="", listing=None, time="", look=False):
        """anchor(화면 좌표 사각형) 옆에 연다. ev가 있으면 그 일정을 고치고, end가 있으면 그날까지로 넣는다.
        listing은 같이 보여 줄 그날 일정을 주는 함수, time은 넣을 시각이다.
        look이면 넣는 칸 없이 목록만 보여 준다."""
        if not self.isVisible():
            self.ev = None
            self.title.clear()
            self.note.clear()
        kept = "" if ev or self.ev else self.title.text()   # 적던 말은 새로 누른 날짜로 가져간다
        if self.dirty() and not (not look and kept.strip() and not self.note.toPlainText().strip()):
            return self._warn()
        self.day, self.anchor, self.listing, self.look = day, anchor, listing, look
        self.edit(ev, start) if ev else self.new()
        if end:
            self._set("start", day.isoformat())
            self._set("end", end)
        if time and not ev:
            self._set("time", time)
        if kept and not look:
            self.title.setText(kept)
            self._typed(kept)
        self.show()
        self._place()
        self.raise_()
        self.activateWindow()
        self.title.setFocus()

    def _place(self):
        """날짜 칸을 가리지 않게 오른쪽, 자리가 없으면 왼쪽에 둔다."""
        # 기억해 둔 크기를 버리고 안쪽부터 다시 재야 접은 뒤의 크기가 나온다
        for box in (self.extra.layout(), self.form.layout(), self.frame.layout(), self.layout()):
            box.invalidate()
            box.activate()
        self.resize(self.layout().sizeHint())       # adjustSize는 화면의 2/3에서 잘린다
        a, size = self.anchor, self.size()
        screen = QApplication.screenAt(a.center()) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        x = a.right() + 8
        if x + size.width() > area.right():
            x = a.left() - size.width() - 8
        x = max(area.left() + 4, min(x, area.right() - size.width() - 4))
        y = max(area.top() + 4, min(a.top(), area.bottom() - size.height() - 4))
        self.move(QPoint(x, y))

    def dirty(self):
        """적다 만 것이 있는가."""
        if self.ev:
            return self._result() != self.ev
        return bool(self.title.text().strip() or self.note.toPlainText().strip())

    def _warn(self):
        """적던 것을 말없이 버리지 않는다."""
        self._say(f"적던 것을 먼저 {'저장하거나' if self.ev else '넣거나'} 닫아 주세요", True)
        self.raise_()
        self.activateWindow()

    def event(self, e):
        # 다른 곳을 누르면 닫는다. 적다 만 것이 있으면 남겨 둔다
        if e.type() == QEvent.WindowDeactivate:
            QTimer.singleShot(150, self, self._leave)
        # 처음 펼친 칸은 조금 뒤에야 제 크기가 나온다. 그때 카드 크기를 다시 맞춘다
        if e.type() == QEvent.LayoutRequest and self.isVisible() and self.height() != self.layout().sizeHint().height():
            QTimer.singleShot(0, self, self._place)
        return super().event(e)

    def _leave(self):
        if not self.isActiveWindow() and not QApplication.activePopupWidget() \
                and not QApplication.activeModalWidget() and not self.dirty():
            self.close()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.new() if self.ev else self.close()

    # ── 그날 목록 ─────────────────────────────────────
    def refresh(self):
        if self.ev and not self.app.find(self.ev.id):
            self.new()          # 고치던 일정이 지워졌다
        d = self.day
        self.head.setText(f"{d.month}월 {d.day}일 {WEEK[d.weekday()]}요일")
        self.holiday_label.setText(holiday_name(d))

        _clear(self.rows)
        looking = self.look and not self.ev
        self.form.setVisible(not looking)
        self.frame.setFixedWidth(320 if looking else 470)
        items = self.listing(d) if self.listing and (looking or not self.look) else []
        if looking and not items and self.isVisible():
            self.close()        # 보던 일정이 다 없어졌다
        for ev, start in items:
            self.rows.addWidget(self._row(ev, start))
        self.rows.addStretch()
        self.scroll.setVisible(bool(items))
        self._fit_list()
        if self.isVisible():
            self._place()

    def _fit_list(self):
        """넘치면 마지막 줄을 반만 보여 더 있음을 알린다. 더 보기를 펼치면 목록을 줄인다."""
        n, most = len(self.listing(self.day)) if self.listing else 0, 10 if self.look else 2 if self.open_more else 5
        self.scroll.setFixedHeight(round((most + 0.5 if n > most else n) * 34))

    def _row(self, ev, start):
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        check = QCheckBox()
        check.setChecked(self.app.is_done(ev, self.day))
        check.setToolTip("끝냄")
        check.toggled.connect(lambda _: self.app.toggle_done(ev, self.day))
        row.addWidget(check)
        b = _button("", "row", lambda: self._warn() if self.dirty() else self.edit(ev, start), "누르면 고칩니다")
        b.setProperty("on", bool(self.ev) and self.ev.id == ev.id)
        text = f"{ev.clock or '종일'}   {ev.title}" + ("   (팀)" if ev.team else "")
        b.setText(b.fontMetrics().elidedText(text, Qt.ElideRight, 220 if self.look else 350).replace("&", "&&"))
        b.setIcon(self._dot(ev.color or theme(self.app.cfg)["team" if ev.team else "mine"], 12))
        row.addWidget(b, 1)
        w.setFixedHeight(32)
        return w

    # ── 넣기와 고치기 ───────────────────────────────────────
    def new(self):
        self.ev = self.start = None
        self._load(Event("", self.day.isoformat()))

    def edit(self, ev, start):
        self.ev, self.start = copy.copy(ev), start
        self._load(ev)

    def _load(self, ev):
        self.v = {k: getattr(ev, k) for k in (*TYPED, "until", "color", "holiday", "team")}
        if self.ev and ev.repeat:       # 처음 시작한 날이 아니라 지금 연 회차의 날짜를 보여 준다
            self.v["start"] = self.start.isoformat()
            self.v["end"] = (self.start + timedelta(days=ev.span)).isoformat() if ev.span else ""
        self.opened = self.v["start"], self.v["end"]
        self.picked = set()         # 눌러서 고른 값은 적은 말보다 우선한다
        self.title.setText(ev.title)
        self.title.setPlaceholderText("무슨 일정인가요?  예: 14시 치과")
        self.note.setPlainText(ev.note)
        editing = bool(self.ev)
        self.other_remind = False
        # 고칠 때 숨은 값이 있으면 처음부터 펼친다
        self.open_more = editing and bool(ev.remind >= 0 or ev.repeat or ev.note or ev.holiday)
        self.delete.setVisible(editing)
        self.cancel.setVisible(editing)
        self.cancel.setText("목록으로" if self.look else "새로 넣기")
        self.ok.setText("저장" if editing else "넣기")
        self.refresh()
        self._sync()
        self.title.setFocus()

    def _parsed(self):
        return parse(self.title.text(), self.app.today, self.day, "time" in self.picked and bool(self.v["time"]),
                     self.app.cfg["remind"])

    def _typed(self, _):
        if not self.ev:             # 이미 있는 일정은 제목만 고친다
            ev = self._parsed()
            for k in TYPED:
                if k not in self.picked and not (k == "finish" and "time" in self.picked):
                    self.v[k] = getattr(ev, k)
            if not self.v["time"]:
                self.v["remind"] = -1
        self._sync()

    def _set(self, key, value):
        old = self.v["time"]
        if key == "finish":
            if not old:             # 종일일 때 끝나는 시간부터 정하면 보이던 시각에 시작한다
                self.v["time"] = self.time.shown
            self.picked.add("time")
            value = "" if value == self.v["time"] else value
        self.v[key] = value
        self.picked.add(key)
        if key == "start" and self.v["end"] and self.v["end"] <= value:
            self.v["end"] = ""
        if key == "time" and not value:
            self.v["remind"], self.v["finish"] = -1, ""
        elif key == "time" and self.v["finish"]:        # 시작을 옮기면 길이를 지킨다
            self.v["finish"] = _hhmm((_minutes(self.v["finish"]) + _minutes(value) - _minutes(old)) % 1440)
        if not old and self.v["time"] and not self.ev and "remind" not in self.picked and self.v["remind"] < 0:
            self.v["remind"] = self.app.cfg["remind"]
        if key == "repeat" and not value:
            self.v["until"] = ""
        self._sync()

    def _say(self, text, alert=False):
        self.hint.setText(text)
        self.hint.setVisible(bool(text))
        self._look(self.hint, "role", "red" if alert else "dim")
        if self.isVisible():
            self._place()

    def _look(self, w, name, value):
        if w.property(name) != value:
            w.setProperty(name, value)
            w.style().unpolish(w)
            w.style().polish(w)

    def _sync(self):
        """고른 값을 화면에 옮긴다."""
        v, r = self.v, self.v["remind"]
        other = bool(v["time"]) and (self.other_remind or r not in (-1, 5, 10))
        common = v["repeat"] in ("", "weekly", "monthly")
        texts = {"repeat": "다르게" if common else dict(REPEATS)[v["repeat"]],
                 "until": f"{_md(v['until'])}까지" if v["until"] else "날짜 정하기"}
        on = {"r-1": r == -1 and not other, "r5": r == 5 and not other,
              "r10": r == 10 and not other, "other": other, "p": not v["repeat"],
              "pweekly": v["repeat"] == "weekly", "pmonthly": v["repeat"] == "monthly", "repeat": not common,
              "forever": not v["until"], "until": bool(v["until"])}
        for key, b in self.chips.items():
            if key in texts:
                b.setText(texts[key])
            self._look(b, "on", on[key])
        # 종일이면 시각을 흐리게 보여 준다. 눌러서 건드리면 그 시각부터 시작한다
        self.time.show_time(v["time"] or self._base())
        self.finish.base = self.time.shown
        self.finish.show_time(v["finish"])
        self.before.blockSignals(True)
        if self.before.value() != max(r, 0):
            self.before.setValue(max(r, 0))
        self.before.blockSignals(False)
        self.allday.setChecked(not v["time"])
        self.oneday.setChecked(not v["end"])
        for key, w in self.dates.items():
            w.show_date(_md(v[key] or v["start"]))
            w.icon.setIcon(line_icon("calendar", theme(self.app.cfg)["dim"]))
        self._look(self.dates["end"], "off", not v["end"])
        self._look(self.time, "off", not v["time"])
        self.before_label.setText(f"({remind_text(r)})" if r == 0 or r >= 60 else "")
        self.lines["remind"].setVisible(bool(v["time"]))
        self.lines["before"].setVisible(other)
        self.lines["until"].setVisible(bool(v["repeat"]))
        self.lines["scope"].setVisible(bool(self.app.team))
        self.extra.setVisible(self.open_more)
        self._fit_list()
        self.more.setText("접기" if self.open_more else "더 보기")
        self.holiday.setChecked(bool(v["holiday"]))
        for color, b in self.colors.items():
            shown = color or theme(self.app.cfg)["team" if v["team"] else "mine"]
            b.setIcon(self._dot(shown, 20, color == v["color"]))
        (self.team if v["team"] else self.mine).setChecked(True)
        # 저장한 뒤에는 개인과 팀을 서로 옮기지 않는다
        self.mine.setEnabled(not self.ev)
        self.team.setEnabled(not self.ev and self.app.team_ok)
        self.team.setToolTip("" if self.app.team_ok else "팀 폴더 연결이 끊겨 있습니다")

        title, raw = self._title(), self.title.text().strip()
        parts = [f"제목: {title}"] if title and raw != title else []
        days = (date.fromisoformat(v["end"]) - date.fromisoformat(v["start"])).days + 1 if v["end"] else 1
        if days > 31:               # 칸에 해가 안 보이니 내년으로 읽힌 것을 알아채게 한다
            parts.append(f"{v['end'][:4]}년까지 {days}일 동안")
        if v["finish"] and v["finish"] < v["time"] and not v["end"]:
            parts.append(f"다음 날 {v['finish']}까지")
        if not self.open_more:      # 접혀 있어 안 보이는 값은 글로 알려 준다
            if r >= 0:
                parts.append(f"알림 {remind_text(r)}")
            if v["team"] and not self.ev:
                parts.append("팀 일정")
            if v["repeat"]:
                parts.append(dict(REPEATS)[v["repeat"]])
        self._say("무엇을 할지 이어서 적어 주세요" if raw and not title else ",  ".join(parts))

    def _title(self):
        return self.title.text().strip() if self.ev else self._parsed().title

    def _result(self):
        ev = copy.copy(self.ev) if self.ev else Event("", "")
        ev.title, ev.note = self._title(), self.note.toPlainText().strip()
        for k, value in self.v.items():
            setattr(ev, k, value)
        ev.holiday = int(ev.holiday)
        if self.ev and self.ev.repeat and ev.repeat:
            # 회차에서 날짜를 옮긴 만큼 반복 전체를 옮긴다. 빼 둔 날도 같이 옮겨야 되살아나지 않는다
            old, shown = self.ev, date.fromisoformat(self.opened[0])
            if (ev.start, ev.end) == self.opened:
                ev.start, ev.end = old.start, old.end
            else:
                by = date.fromisoformat(ev.start) - shown
                span = date.fromisoformat(ev.end) - date.fromisoformat(ev.start) if ev.end else None
                move = lambda iso: (date.fromisoformat(iso) + by).isoformat()
                ev.start = move(old.start)
                ev.end = (date.fromisoformat(ev.start) + span).isoformat() if span else ""
                ev.skips = ",".join(move(d) for d in old.skips.split(",") if d)
        return ev

    def save(self):
        for key, box, read in (("time", self.time, self._read_time), ("finish", self.finish, self._read_time),
                               *((k, w, self._read) for k, w in self.dates.items())):
            if not read(key):
                return box.setFocus()
        ev = self._result()
        if not ev.title:
            self._say("무엇을 할지 이어서 적어 주세요" if self.title.text().strip() else "제목을 적어 주세요", True)
            return self.title.setFocus()
        old = self.ev
        if old and ev == old:
            return self.new()
        if old and old.repeat and (ev.repeat, ev.until) == (old.repeat, old.until):
            self._menu([("이 날만 고치기", self._save_one), ("반복 전체 고치기", lambda: self._store(ev))], self.ok)
            return self.menu.setActiveAction(self.menu.actions()[0])
        self._store(ev)

    def _save_one(self):
        """이 회차만 반복에서 떼어 따로 저장한다."""
        ev, old, start = self._result(), self.ev, self.start
        ev.start, ev.end = self.v["start"], self.v["end"]
        ev.repeat = ev.until = ev.skips = ""
        ev.id, ev.rev = uuid.uuid4().hex, 0
        self.new()
        self.app.split(old, start, ev)

    def _store(self, ev):
        old = self.ev
        self.ev = None
        self.app.save_event(ev)
        if old:
            self.app.say(f"'{ev.title}' 고침{self.app.hidden_note(ev)}", lambda: self.app.restore(old))
        else:
            self.app.say(f"{_md(ev.start)} {ev.clock} '{ev.title}' 넣음{self.app.hidden_note(ev)}".replace("  ", " "),
                         lambda: self.app.undo_add(ev.id))
        self.new()

    def _delete(self):
        ev, start = self.ev, self.start
        if ev.repeat:
            self._menu([("이 날만 지우기", lambda: self._gone(ev, start, True)),
                        ("반복 전체 지우기", lambda: self._gone(ev, start, False))], self.delete)
        else:
            self._gone(ev, start, False)

    def _gone(self, ev, start, only):
        self.new()
        self.app.remove(ev, start, only)

    # ── 눌러서 고르기 ───────────────────────────────────────
    def _toggle_more(self):
        self.open_more = not self.open_more
        self._sync()

    def _base(self):
        """시간을 처음 건드릴 때의 시각. 오늘이면 다음 정시, 다른 날은 9시."""
        h = datetime.now().hour + 1
        return f"{h:02}:00" if self.day == self.app.today and h < 24 else "09:00"

    def _read_time(self, key):
        """시간 칸에 친 것을 값으로 옮긴다. 비우면 종일이거나 끝나는 시간이 없는 일정이다."""
        box = self.time if key == "time" else self.finish
        text = box.text().strip()
        if text == box.shown:
            return True
        got = read_time(text, self.time.shown if key == "finish" else "") if text else ""
        if got is None:
            self._say("시간을 알아볼 수 없습니다.  예: 9, 0930, 오후 3시", True)
            return False
        if got or self.v["time"]:
            self._set(key, got)
        else:
            self._sync()        # 이미 종일이면 보이던 시각만 되돌린다
        return True

    def _read(self, key):
        """날짜 칸에 친 것을 값으로 옮긴다. 못 옮기면 친 것을 그대로 두고 이유를 알린다."""
        box, start = self.dates[key], self.v["start"]
        if box.text() == box.shown:
            return True
        d = read_date(box.text(), self.app.today, date.fromisoformat(start), key == "end")
        if not d or (key == "end" and d.isoformat() < start):
            self._say("끝나는 날이 시작일보다 빠릅니다" if d else "날짜를 알아볼 수 없습니다.  예: 1/5, 15, 내일", True)
            return False
        iso = d.isoformat()
        self._set(key, "" if key == "end" and iso == start else iso)
        return True

    def _next_day(self):
        return (date.fromisoformat(self.v["start"]) + timedelta(days=1)).isoformat()

    def eventFilter(self, obj, e):
        if e.type() == QEvent.MouseButtonPress and not self.v["time"] and obj is not self.before:
            self._set("time", self.time.shown)      # 종일일 때 시각을 누르면 종일이 풀린다
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.before.interpretText()
            self.save()
            return True
        return super().eventFilter(obj, e)

    def _remind(self, n):
        self.other_remind = False
        self._set("remind", n)

    def _other(self):
        self.other_remind = True
        self._set("remind", self.v["remind"] if self.v["remind"] >= 0 else 15)

    def _repeats(self):
        self._menu([(name, lambda k=k: self._set("repeat", k)) for k, name in REPEATS
                    if k not in ("", "weekly", "monthly")], self.chips["repeat"])

    def _dates(self, key):
        v = self.v
        self._date_menu(self.dates.get(key) or self.chips[key], v[key] or v["start"], None if key == "start" else v["start"],
                        lambda iso: self._set(key, iso))

    def _show(self, menu, button):
        self.menu = menu
        menu.popup(button.mapToGlobal(QPoint(0, button.height() + 4)))

    def _menu(self, items, button):
        m = QMenu(self)
        for text, slot in items:
            a = QAction(text, m)
            a.triggered.connect(lambda _=False, s=slot: s())
            m.addAction(a)
        self._show(m, button)

    def _panel(self, widget):
        m = QMenu(self)
        a = QWidgetAction(m)
        a.setDefaultWidget(widget)
        m.addAction(a)
        return m

    def _date_menu(self, button, value, first, slot):
        w = QWidget()
        box = QVBoxLayout(w)
        cal = PickCalendar(theme(self.app.cfg), self.app.cfg["monday"])
        cal.setSelectedDate(QDate.fromString(value, "yyyy-MM-dd"))
        if first:
            cal.setMinimumDate(QDate.fromString(first, "yyyy-MM-dd"))
        box.addWidget(cal)
        m = self._panel(w)

        def pick(iso):
            m.close()
            # 시작일과 같은 날을 고르면 하루짜리다
            slot("" if button is self.dates["end"] and iso == self.v["start"] else iso)
        cal.clicked.connect(lambda q: pick(q.toString("yyyy-MM-dd")))
        self._show(m, button)

    def _dot(self, color, size, ring=False):
        pm = QPixmap(size * 2, size * 2)
        pm.setDevicePixelRatio(2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(color))
        p.setPen(Qt.NoPen)
        gap = 4 if size > 12 else 1
        p.drawEllipse(gap, gap, size - 2 * gap, size - 2 * gap)
        if ring:
            p.setBrush(Qt.NoBrush)
            p.setPen(QColor(theme(self.app.cfg)["text"]))
            p.drawEllipse(1, 1, size - 2, size - 2)
        p.end()
        return QIcon(pm)
