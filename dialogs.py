"""근무표 가져오기·설정 창."""
import os
from datetime import date, timedelta

from PySide6.QtCore import QDate, QEvent, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QIcon, QPainter, QPen, QPixmap, QTextCharFormat
from PySide6.QtWidgets import (
    QButtonGroup, QCalendarWidget, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox,
    QPushButton, QRadioButton, QSizePolicy, QSpinBox, QStackedWidget, QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget,
)

import excel_import
import release
import winpin
from board import ICONS, SHIFT, WEEK, draw_icon, shift_name, sheet as theme
from model import shift_for, CYCLES, REPEATS, remind_text, search

COLORS = [("", "기본"), ("#e5534b", "빨강"), ("#e0823d", "주황"), ("#d4a72c", "노랑"),
          ("#46954a", "초록"), ("#4184e4", "파랑"), ("#986ee2", "보라")]


def day_label(d):
    return f"{d.year}년 {d.month}월 {d.day}일 ({WEEK[d.weekday()]})"


def _buttons(dlg, ok="저장"):
    box = QDialogButtonBox()
    box.addButton(ok, QDialogButtonBox.AcceptRole).setProperty("role", "primary")
    box.addButton("취소", QDialogButtonBox.RejectRole)
    for b in box.buttons():
        b.setMinimumWidth(84)
    box.accepted.connect(dlg.accept)
    box.rejected.connect(dlg.reject)
    return box


def _row():
    row = QHBoxLayout()
    row.setSpacing(10)
    return row


def _label(text, role):
    lb = QLabel(text)
    lb.setIndent(0)
    lb.setProperty("role", role)
    return lb


def _form(dlg):
    form = QFormLayout(dlg)
    form.setContentsMargins(24, 20, 24, 20)
    form.setVerticalSpacing(12)
    form.setHorizontalSpacing(16)
    form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    return form


def _combo(pairs, value):
    c = QComboBox()
    for data, label in pairs:
        c.addItem(label, data)
    c.setCurrentIndex(max(0, c.findData(value)))
    return c


def line_icon(name, color):
    pm = QPixmap(32, 32)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    draw_icon(p, QRectF(0, 0, 32, 32), ICONS[name], color, 32)
    p.end()
    return QIcon(pm)


class PickCalendar(QCalendarWidget):
    """날짜 고르는 작은 달력. 기본 모양은 윈도 11에서 두 자리 숫자가 잘려 날짜 칸을 직접 그린다."""

    def __init__(self, colors, monday=False):
        super().__init__()
        self.c = colors
        self.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.setFirstDayOfWeek(Qt.Monday if monday else Qt.Sunday)
        self.setFixedSize(266, 250)
        for day, name in ((Qt.Sunday, "red"), (Qt.Saturday, "blue")):
            f = QTextCharFormat()
            f.setForeground(QColor(colors[name]))
            self.setWeekdayTextFormat(day, f)
        for name, key in (("prevmonth", "prev"), ("nextmonth", "next")):
            self.findChild(QToolButton, f"qt_calendar_{name}").setIcon(line_icon(key, colors["text"]))

    def paintCell(self, p, rect, day):
        c, chosen = self.c, day == self.selectedDate()
        off = day.month() != self.monthShown() or day < self.minimumDate()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(rect, QColor(c["bg"]))
        p.setPen(QColor(c["accent"]) if day == QDate.currentDate() else Qt.NoPen)
        p.setBrush(QColor(c["accent"]) if chosen else Qt.NoBrush)
        p.drawRoundedRect(QRectF(rect).adjusted(3, 3, -3, -3), 6, 6)
        name = "on_accent" if chosen else "dim" if off else {7: "red", 6: "blue"}.get(day.dayOfWeek(), "text")
        color = QColor(c[name])
        if off and not chosen:
            color.setAlphaF(0.55)
        p.setPen(color)
        p.drawText(rect, Qt.AlignCenter, str(day.day()))
        p.restore()


def _away(d, today):
    n = (d - today).days
    return {0: "오늘", 1: "내일", -1: "어제"}.get(n) or (f"{n}일 뒤" if n > 0 else f"{-n}일 전")


class FoundRow(QStyledItemDelegate):
    """찾은 일정 한 줄: 일정 색, 제목(찾은 말 강조), 시간과 메모, 오른쪽에 날짜. 글자뿐인 줄은 묶음 제목이다."""

    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg = dlg

    def sizeHint(self, option, index):
        return QSize(0, 54 if index.data(Qt.UserRole) is not None else 30)

    def paint(self, p, option, index):
        c, n = self.dlg.c, index.data(Qt.UserRole)
        r = QRectF(option.rect)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        small, bold = QFont(option.font), QFont(option.font)
        small.setPixelSize(12)
        bold.setPixelSize(14)
        bold.setBold(True)
        if n is None:
            small.setBold(True)
            p.setFont(small)
            p.setPen(QColor(c["dim"]))
            p.drawText(r.adjusted(10, 4, 0, 0), Qt.AlignVCenter, index.data())
            p.restore()
            return
        ev, d = self.dlg.found[n]
        r.adjust(0, 1, -2, -1)
        if option.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c["today" if option.state & QStyle.State_Selected else "hover"]))
            p.drawRoundedRect(r, 8, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ev.color or c["team" if ev.team else "mine"]))
        p.drawRoundedRect(QRectF(r.x() + 10, r.y() + 10, 4, r.height() - 20), 2, 2)

        # 오른쪽: 날짜와 며칠 남았는지
        today = self.dlg.today
        year = "" if d.year == today.year or abs((d - today).days) < 180 else f"{d.year}년 "
        top, low = r.adjusted(24, 7, -12, -27), r.adjusted(24, 27, -12, -7)
        p.setFont(small)
        small_w = QFontMetricsF(small).horizontalAdvance
        p.setPen(QColor(c["text"]))
        when = f"{year}{d.month}월 {d.day}일 ({WEEK[d.weekday()]})"
        p.drawText(top, Qt.AlignRight | Qt.AlignVCenter, when)
        p.setPen(QColor(c["dim"]))
        away = _away(d, today)
        p.drawText(low, Qt.AlignRight | Qt.AlignVCenter, away)

        about = [ev.clock or "종일", dict(REPEATS)[ev.repeat] if ev.repeat else "", "팀" if ev.team else "",
                 " ".join(ev.note.split())]
        self._words(p, low.adjusted(0, 0, -small_w(away) - 16, 0), " · ".join(filter(None, about)), small, c["dim"])
        self._words(p, top.adjusted(0, 0, -small_w(when) - 16, 0), ev.title, bold, c["text"])
        p.restore()

    def _words(self, p, r, text, font, color):
        """찾은 말 뒤에 색을 깔고 글자를 쓴다. 넘치면 …으로 줄인다."""
        m = QFontMetricsF(font)
        text = m.elidedText(text, Qt.ElideRight, r.width())
        mark = QColor(self.dlg.c["accent"])
        mark.setAlphaF(0.25)
        for word in set(self.dlg.box.text().lower().split()):
            at = text.lower().find(word)
            if at >= 0:
                x = r.x() + m.horizontalAdvance(text[:at])
                p.setPen(Qt.NoPen)
                p.setBrush(mark)
                p.drawRoundedRect(QRectF(x - 1, r.center().y() - m.height() / 2, m.horizontalAdvance(text[at:at + len(word)]) + 2,
                                         m.height()), 3, 3)
        p.setFont(font)
        p.setPen(QColor(color))
        p.drawText(r, Qt.AlignLeft | Qt.AlignVCenter, text)


class FindDialog(QDialog):
    """검색 버튼 아래에 뜨는 카드. 제목이나 메모로 일정을 찾는다. 고르면 picked에 (일정, 날짜)가 담긴다."""
    TALL = 400      # 결과 칸의 최대 높이

    def __init__(self, events, today, colors):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("일정 찾기")
        self.events, self.today, self.c, self.picked, self.found = events, today, colors, None, []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        frame = QFrame()
        frame.setObjectName("card")
        frame.setFixedWidth(450)
        outer.addWidget(frame)
        box = QVBoxLayout(frame)
        box.setContentsMargins(14, 14, 14, 14)
        box.setSpacing(8)
        self.box = QLineEdit()
        self.box.setObjectName("quick")
        self.box.setPlaceholderText("일정 찾기")
        self.box.addAction(line_icon("search", colors["dim"]), QLineEdit.LeadingPosition)
        shut = self.box.addAction(line_icon("close", colors["dim"]), QLineEdit.TrailingPosition)
        shut.setToolTip("닫기 (Esc)")
        shut.triggered.connect(self.reject)
        self.box.textChanged.connect(self._find)
        self.box.installEventFilter(self)
        self.hint = _label("", "dim")
        self.hint.setTextFormat(Qt.PlainText)
        self.hint.setContentsMargins(6, 2, 6, 2)
        self.view = QListWidget()
        self.view.setObjectName("found")
        self.view.setItemDelegate(FoundRow(self))
        self.view.setMouseTracking(True)
        self.view.setFocusPolicy(Qt.NoFocus)        # 글자 칸에서 바로 위아래로 고른다
        self.view.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.itemClicked.connect(self._pick)
        for w in (self.box, self.hint, self.view):
            box.addWidget(w)
        self._find("")

    def _find(self, text):
        self.found = search(self.events, text, self.today)
        self.view.clear()
        past = [d < self.today for _, d in self.found]
        for n, old in enumerate(past):
            if n == 0 or old != past[n - 1]:
                head = QListWidgetItem(f"{'지난' if old else '다가오는'} 일정 {past.count(old)}")
                head.setFlags(Qt.NoItemFlags)
                self.view.addItem(head)
            item = QListWidgetItem()
            item.setData(Qt.UserRole, n)
            self.view.addItem(item)
        self.view.setCurrentRow(1 if self.found else -1)
        self.hint.setText(f"'{text.strip()}' 일정이 없습니다" if text.strip() else "제목이나 메모에 있는 말을 적어 주세요")
        self.hint.setVisible(not self.found)
        self.view.setVisible(bool(self.found))
        self.view.setFixedHeight(min(self.TALL, sum(self.view.sizeHintForRow(i) for i in range(self.view.count()))))
        self.box.parentWidget().layout().activate()     # 안쪽부터 다시 재야 바뀐 크기가 나온다
        self.layout().activate()
        self.setFixedSize(self.layout().sizeHint())

    def _pick(self, item):
        n = item.data(Qt.UserRole) if item else None
        if not self.picked and n is not None:
            self.picked = self.found[n]
            self.accept()

    def _step(self, by):
        """묶음 제목은 건너뛰고 위아래로 옮긴다."""
        row = self.view.currentRow() + by
        while 0 <= row < self.view.count():
            if self.view.item(row).data(Qt.UserRole) is not None:
                return self.view.setCurrentRow(row)
            row += by

    def eventFilter(self, _, e):
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Return, Qt.Key_Enter):
            if e.key() in (Qt.Key_Up, Qt.Key_Down):
                self._step(-1 if e.key() == Qt.Key_Up else 1)
            else:
                self._pick(self.view.currentItem())
            return True
        return False

    def event(self, e):
        if e.type() == QEvent.WindowDeactivate:     # 다른 곳을 누르면 닫는다
            QTimer.singleShot(150, self, self._leave)
        return super().event(e)

    def _leave(self):
        if self.isVisible() and not self.isActiveWindow():
            self.reject()


def _date_edit(d, colors, monday=False):
    e = QDateEdit(QDate(d.year, d.month, d.day))
    e.setCalendarPopup(True)
    e.setCalendarWidget(PickCalendar(colors, monday))
    e.setDisplayFormat("yyyy-MM-dd")
    return e


def _iso(edit):
    return edit.date().toString("yyyy-MM-dd")


class ImportDialog(QDialog):
    """읽은 내용을 먼저 보여 주고, 확인을 눌러야 저장한다."""

    def __init__(self, res, team_ready, my_name):
        super().__init__()
        self.res = res
        self.setWindowTitle("근무표 가져오기")
        self.setMinimumWidth(500)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 20, 24, 20)
        box.setSpacing(12)
        box.addWidget(_label("근무표 가져오기", "title"))

        self.mine, self.team = QRadioButton("개인 일정으로"), QRadioButton("팀 공유 일정으로")
        self.mine.setChecked(True)
        self.team.setEnabled(team_ready)
        if res.events:
            box.addWidget(QLabel(f"<b>일정 {len(res.events)}건</b>"))
            view = QListWidget()
            view.addItems([f"{e.start}  {e.time}  {e.title}" for e in res.events])
            view.setMaximumHeight(160)
            box.addWidget(view)
            group = QButtonGroup(self)
            row = _row()
            for b in (self.mine, self.team):
                group.addButton(b)
                row.addWidget(b)
            row.addStretch()
            box.addLayout(row)
        if res.shifts:
            box.addWidget(QLabel(f"<b>내 근무 {len(res.shifts)}일</b>"))

        self.names = []
        for r in res.rosters:
            c = QComboBox()
            c.addItem("가져오지 않음", None)
            for name in r.people:
                c.addItem(name, name)
            c.setCurrentIndex(max(0, c.findData(my_name)))
            year, month = QSpinBox(), QSpinBox()
            year.setRange(2020, 2050)
            year.setValue(r.year)
            month.setRange(1, 12)
            month.setValue(r.month)
            row = _row()
            row.addWidget(QLabel(f"<b>근무표</b> [{r.sheet}]"))
            for w in (year, QLabel("년"), month, QLabel("월"), QLabel("이름"), c):
                row.addWidget(w)
            row.addStretch()
            box.addLayout(row)
            self.names.append((r, year, month, c))

        if res.skipped:
            more = " 외" if len(res.skipped) > 8 else ""
            warn = QLabel(f"날짜나 제목을 읽지 못해 건너뛴 줄 {len(res.skipped)}개: "
                          + ", ".join(res.skipped[:8]) + more)
            warn.setWordWrap(True)
            box.addWidget(warn)
        box.addWidget(_buttons(self, "가져오기"))

    def shifts(self):
        out = dict(self.res.shifts)
        for r, year, month, combo in self.names:
            for day, code in r.people.get(combo.currentData(), {}).items():
                try:
                    out[date(year.value(), month.value(), day).isoformat()] = code
                except ValueError:
                    pass  # 달을 바꿔 골라 없는 날(예: 2월 30일)이 된 칸
        return out


def import_file(parent=None):
    """파일을 골라 읽는다. 취소하거나 읽을 것이 없으면 None."""
    path, _ = QFileDialog.getOpenFileName(parent, "엑셀 파일 선택", "", "엑셀 (*.xlsx *.xlsm)")
    if not path:
        return None
    try:
        res = excel_import.read(path)
    except Exception as e:  # 암호가 걸렸거나 손상된 파일 등 원인이 다양하다
        QMessageBox.warning(parent, "읽기 실패", f"엑셀 파일을 열지 못했습니다.\n{e}")
        return None
    if not (res.events or res.shifts or res.rosters):
        QMessageBox.information(
            parent, "가져올 내용 없음",
            "머리글에 '날짜'와 '제목'이 있는 표, 또는 1~31일이 가로로 적힌 근무표가 필요합니다.\n"
            "메뉴의 '근무표 양식 저장'으로 예시를 받을 수 있습니다.")
        return None
    return res


class ExportDialog(QDialog):
    """iCal로 보낼 것과 기간을 고른다. count(보낼 것, 처음, 끝)은 (일정 수, 근무 날 수)를 준다."""

    def __init__(self, cfg, today, team_ok, count):
        super().__init__()
        self.counter = count
        self.setWindowTitle("iCal로 보내기")
        self.setMinimumWidth(420)
        form = _form(self)
        form.addRow(_label("iCal로 보내기", "title"))
        self.me, self.team, self.shift = QCheckBox("내 일정"), QCheckBox("팀 일정"), QCheckBox("내 근무")
        self.me.setChecked(True)
        self.shift.setChecked(True)
        self.team.setVisible(team_ok)
        row = _row()
        for b in (self.me, self.team, self.shift):
            b.toggled.connect(self._check)
            row.addWidget(b)
        row.addStretch()
        form.addRow("보낼 것", row)
        first = today.replace(day=1)
        last = (first + timedelta(days=125)).replace(day=1) - timedelta(days=1)     # 석 달 뒤 말일
        self.first, self.last = (_date_edit(d, theme(cfg), cfg["monday"]) for d in (first, last))
        form.addRow("시작 날짜", self.first)
        form.addRow("끝 날짜", self.last)
        self.count = _label("", "dim")
        form.addRow("", self.count)
        box = _buttons(self, "파일로 저장")
        self.ok = box.buttons()[0]
        form.addRow(box)
        for w in (self.first, self.last):
            w.dateChanged.connect(self._check)
        self._check()

    def values(self):
        """(보낼 것, 처음, 끝)"""
        kinds = {k for k, b in (("me", self.me), ("team", self.team), ("shift", self.shift)) if b.isChecked()}
        return kinds, date.fromisoformat(_iso(self.first)), date.fromisoformat(_iso(self.last))

    def _check(self, *_):
        kinds, first, last = self.values()
        if last < first:
            self.count.setText("끝 날짜가 시작 날짜보다 빠릅니다")
            return self.ok.setEnabled(False)
        events, shifts = self.counter(kinds, first, last)
        self.count.setText(f"일정 {events}건, 근무 {shifts}일")
        self.ok.setEnabled(bool(events or shifts))


class CycleStrip(QWidget):
    """근무 순서를 달력과 같은 색 칸으로 늘어놓는다. 한 칸이 하루다."""
    SIDE, GAP, MOST = 29, 5, 28

    def __init__(self, c):
        super().__init__()
        self.c, self.cycle = c, ""
        self.show_cycle("")

    def per_row(self):
        return max(1, (self.width() + self.GAP) // (self.SIDE + self.GAP))

    def show_cycle(self, cycle):
        self.cycle = cycle
        self._fit()
        self.update()

    def _fit(self):
        rows = max(1, -(-len(self.cycle) // self.per_row()))
        self.setFixedHeight(rows * (self.SIDE + self.GAP) - self.GAP)

    def resizeEvent(self, _):
        self._fit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.cycle:
            p.setPen(QPen(QColor(self.c["dim"]), 1, Qt.DashLine))       # 첫 칸이 들어갈 자리
            p.drawRoundedRect(QRectF(0.5, 0.5, self.SIDE - 1, self.SIDE - 1), 6, 6)
            return
        font = p.font()
        font.setBold(True)
        p.setFont(font)
        n = self.per_row()
        for i, ch in enumerate(self.cycle):
            fill, ink = SHIFT[ch][2 if self.c["dark"] else 0:][:2]
            box = QRectF(i % n * (self.SIDE + self.GAP), i // n * (self.SIDE + self.GAP), self.SIDE, self.SIDE)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(fill))
            p.drawRoundedRect(box, 6, 6)
            p.setPen(QColor(ink))
            p.drawText(box, Qt.AlignCenter, ch)


class ShiftDialog(QDialog):
    """근무 이름을 직접 적는 창."""

    def __init__(self, d):
        super().__init__()
        self.setWindowTitle("근무 직접 입력")
        form = _form(self)
        self.name = QLineEdit()
        self.name.setPlaceholderText("예: 당직")
        self.name.setMinimumWidth(220)
        self.keep = QCheckBox("오른쪽 버튼 메뉴에 저장")
        self.keep.setChecked(True)
        form.addRow(_label(day_label(d), "dim"))
        form.addRow("근무", self.name)
        form.addRow("", self.keep)
        box = _buttons(self, "넣기")
        self.ok = box.buttons()[0]
        self.ok.setEnabled(False)
        self.name.textChanged.connect(lambda s: self.ok.setEnabled(bool(s.strip())))
        form.addRow(box)


def glyph(char, color):
    """윈도에 들어 있는 아이콘 글꼴로 그린 그림."""
    pm = QPixmap(40, 40)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    f = QFont()
    f.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
    f.setPixelSize(36)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(pm.rect(), Qt.AlignCenter, char)
    p.end()
    return QIcon(pm)


class Ahead(QWidget):
    """오늘부터 두 주를 달력처럼 보여 준다. 첫날을 맞게 골랐는지 여기서 안다."""
    N = 14

    def __init__(self, c):
        super().__init__()
        self.c, self.turns = c, []
        self.setFixedHeight(76)

    def show_days(self, turns):
        self.turns = turns
        self.update()

    def paintEvent(self, _):
        p, c = QPainter(self), self.c
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width() / self.N
        small, big = QFont(self.font()), QFont(self.font())
        small.setPixelSize(11)
        big.setPixelSize(13)
        big.setWeight(QFont.DemiBold)
        for i, (d, ch) in enumerate(self.turns):
            x = i * w
            p.setFont(small)
            p.setPen(QColor(c["red"] if d.weekday() == 6 else c["blue"] if d.weekday() == 5 else c["dim"]))
            p.drawText(QRectF(x, 0, w, 16), Qt.AlignCenter, WEEK[d.weekday()])
            p.setFont(big)
            p.setPen(QColor(c["text"]))
            p.drawText(QRectF(x, 17, w, 20), Qt.AlignCenter, str(d.day))
            fill, ink = SHIFT[ch][2 if c["dark"] else 0:][:2]
            box = QRectF(x + (w - 28) / 2, 42, 28, 28)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(fill))
            p.drawRoundedRect(box, 7, 7)
            p.setPen(QColor(ink))
            p.drawText(box, Qt.AlignCenter, ch)


class Switch(QCheckBox):
    """켜고 끄는 단추. 켜면 동그라미가 오른쪽으로 간다."""

    def __init__(self, c, on):
        super().__init__()
        self.c = c
        self.setChecked(on)
        self.setFixedSize(44, 24)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        c, on = self.c, self.isChecked()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(c["text"] if self.hasFocus() else c["accent"] if on else c["dim"]), 2 if self.hasFocus() else 1))
        p.setBrush(QColor(c["accent"] if on else c["field"]))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 11, 11)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["on_accent"] if on else c["dim"]))
        p.drawEllipse(QRectF(25 if on else 5, 5, 14, 14))


NOTICES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notices.txt")


class SettingsDialog(QDialog):
    """왼쪽에서 고른 칸만 보여 준다. 이름은 왼쪽, 고르는 것은 오른쪽 끝에 둔다.
    preview(글자 크기)는 고르는 동안 달력에 비춰 볼 때 부른다.
    backups()는 [(파일, 이름)], go_back(파일)은 되살리고 성공하면 True."""

    def __init__(self, cfg, preview=None, backups=lambda: [], go_back=None):
        super().__init__()
        self.setWindowTitle("바탕화면 달력 설정")
        self.setFixedSize(760, 610)
        self.backups, self.go_back, self.menu = backups, go_back, None
        c = self.c = theme(cfg)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        nav = QWidget()
        nav.setObjectName("nav")
        nav.setAttribute(Qt.WA_StyledBackground)
        nav.setFixedWidth(184)
        side = QVBoxLayout(nav)
        side.setContentsMargins(12, 20, 12, 20)
        side.setSpacing(2)
        root.addWidget(nav)
        body = QVBoxLayout()
        body.setContentsMargins(28, 22, 28, 20)
        body.setSpacing(14)
        root.addLayout(body, 1)
        self.pages = QStackedWidget()
        body.addWidget(self.pages, 1)
        self.tabs, group, self.lay = {}, QButtonGroup(self), None

        def panel(gap=0):
            """흰 판 하나. 서로 관련된 줄끼리 묶는다."""
            f = QFrame()
            f.setObjectName("panel")
            self.lay = QVBoxLayout(f)
            self.lay.setContentsMargins(18, 4, 18, 4)
            self.lay.setSpacing(0)
            self.sheet.addSpacing(gap)
            self.sheet.addWidget(f)
            return f

        def page(name, icon):
            b = QPushButton(glyph(icon, c["accent"]), "  " + name)
            b.setIconSize(QSize(18, 18))
            b.setProperty("role", "row")
            b.setCheckable(True)
            group.addButton(b)
            side.addWidget(b)
            w = QWidget()
            self.sheet = QVBoxLayout(w)
            self.sheet.setContentsMargins(0, 0, 0, 0)
            self.sheet.setSpacing(0)
            self.sheet.addWidget(_label(name, "title"))
            self.sheet.addSpacing(14)
            self.pages.addWidget(w)
            panel()
            b.clicked.connect(lambda: (self.pages.setCurrentWidget(w), self._show_cycle()))
            self.tabs[name] = b
            return self.lay

        def line(name, *widgets, hint=""):
            """이름과 고르는 것 한 줄."""
            if self.lay.count():
                thin = QFrame()
                thin.setObjectName("thin")
                thin.setFixedHeight(1)
                self.lay.addWidget(thin)
            w = QWidget()
            w.setObjectName("row")
            w.setMinimumHeight(53)
            w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)       # 창이 길어져도 줄 사이가 안 벌어진다
            row = QHBoxLayout(w)
            row.setContentsMargins(0, 7, 0, 7)
            row.setSpacing(6)
            words = QVBoxLayout()
            words.setSpacing(1)
            words.addStretch()
            words.addWidget(QLabel(name))
            if hint:
                words.addWidget(_label(hint, "small"))
            words.addStretch()
            row.addLayout(words, 1)
            for x in widgets:
                x.setAccessibleName(x.accessibleName() or name)
                row.addWidget(x)
            self.lay.addWidget(w)

        page("화면", "\ue7f4")
        self.font_size = QSpinBox()
        self.font_size.setRange(8, 16)
        self.font_size.setValue(cfg["font"])
        self.font_size.setFixedWidth(120)
        if preview:
            self.font_size.valueChanged.connect(preview)
        line("글자 크기", self.font_size)
        self.sunday, self.monday = QPushButton("일요일"), QPushButton("월요일")
        first = QButtonGroup(self)
        for b, on in ((self.sunday, not cfg["monday"]), (self.monday, cfg["monday"])):
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setChecked(on)
            b.setAccessibleName("한 주의 시작 " + b.text())
            first.addButton(b)
        track = QFrame()
        track.setObjectName("track")
        row = QHBoxLayout(track)
        row.setContentsMargins(1, 1, 1, 1)
        row.setSpacing(0)
        row.addWidget(self.sunday)
        row.addWidget(self.monday)
        line("한 주의 시작", track)
        panel(12)
        self.lock = Switch(c, cfg["lock"])
        line("위치와 크기 잠금", self.lock)
        self.auto = Switch(c, winpin.autostart())
        line("윈도 시작할 때 자동 실행", self.auto)
        self.sheet.addStretch()

        lay = page("교대근무", "\ue895")
        self.repeat = Switch(c, bool(cfg["base"]))
        line("교대근무 반복", self.repeat)
        self.cycle = _combo([(s, f"{name}   {s}") for s, name in CYCLES] + [("", "직접 입력")], cfg["cycle"])
        if not self.cycle.currentData() or self.cycle.currentData() != cfg["cycle"]:
            self.cycle.setCurrentIndex(self.cycle.count() - 1)
        self.cycle.setFixedWidth(230)
        line("교대 형태", self.cycle)
        self.own = "" if self.cycle.currentData() else cfg["cycle"]     # 직접 누른 순서
        self.strip = CycleStrip(c)
        lay.addWidget(self.strip)
        self.said = _label("", "dim")
        self.keys = QWidget()
        keys = QVBoxLayout(self.keys)
        keys.setContentsMargins(0, 10, 0, 14)
        keys.setSpacing(6)
        row = _row()
        row.setSpacing(6)
        self.adds = []
        for ch in "주오야비휴당":
            fill, ink = SHIFT[ch][2 if c["dark"] else 0:][:2]
            b = QPushButton(shift_name(ch))
            b.setStyleSheet(f"QPushButton {{ background: {fill}; color: {ink}; border: 0; padding: 7px 0; font-weight: 700; }}"
                            f"QPushButton:hover, QPushButton:focus {{ border: 2px solid {c['text']}; padding: 5px 0; }}"
                            f"QPushButton:disabled {{ background: {c['faint']}; color: {c['dim']}; }}")
            b.clicked.connect(lambda _=False, ch=ch: self._own(self.own + ch))
            self.adds.append(b)
            row.addWidget(b, 1)
        keys.addLayout(row)
        row = _row()
        self.back, self.clear = QPushButton("하나 지우기"), QPushButton("모두 지우기")
        for b in (self.back, self.clear):
            b.setProperty("role", "flat")
        row.setSpacing(4)
        row.addWidget(self.said, 1)
        self.back.clicked.connect(lambda: self._own(self.own[:-1]))
        self.clear.clicked.connect(lambda: self._own(""))
        row.addWidget(self.back)
        row.addWidget(self.clear)
        keys.addLayout(row)
        lay.addWidget(self.keys)
        base = date.fromisoformat(cfg["base"]) if cfg["base"] else date.today()
        self.base = _date_edit(base, c, cfg["monday"])
        self.base.setFixedWidth(150)
        self.base.setToolTip("순서의 첫 근무를 하는 날. 이 날부터 순서대로 이어집니다.")
        self.base.setEnabled(self.repeat.isChecked())
        self.repeat.toggled.connect(self.base.setEnabled)
        line("순서의 첫날", self.base)
        self.soon = panel(12)
        self.lay.setContentsMargins(18, 14, 18, 12)
        self.lay.setSpacing(10)
        self.lay.addWidget(QLabel("이렇게 나옵니다"))
        self.ahead = Ahead(c)
        self.lay.addWidget(self.ahead)
        self.sheet.addStretch()

        page("알림", "\uea8f")
        self.sound = Switch(c, cfg["sound"])
        line("알림 소리", self.sound)
        self.remind = _combo(self._minutes((-1, 0, 5, 10, 30, 60), cfg["remind"], remind_text), cfg["remind"])
        line("새 일정의 알림", self.remind, hint="시간을 정한 일정에만 붙습니다")
        self.again = _combo(self._minutes((5, 10, 30, 60), cfg["again"], lambda n: f"{n}분 뒤"), cfg["again"])
        line("다시 알림", self.again, hint="알림 창에서 '다시'를 누르면 또 알립니다")
        for w in (self.remind, self.again):
            w.setFixedWidth(120)
        self.update_on = Switch(c, cfg["update"])
        if not winpin.packaged():       # 스토어 앱은 스토어가 바꿔 준다
            panel(12)
            line("새 버전 알림", self.update_on, hint=f"지금 {release.VERSION}. 하루 한 번 GitHub에서 확인합니다")
        self.sheet.addStretch()

        page("공유", "\ue716")
        self.name = QLineEdit(cfg["name"])
        self.name.setFixedWidth(190)
        line("내 이름", self.name, hint="작성자 이름, 근무표에서 내 줄 찾기")
        panel(12)
        self.my_folder, self.folder = QLineEdit(cfg["my_dir"]), QLineEdit(cfg["team_dir"])
        for name, edit, empty in (("개인 공유 폴더", self.my_folder, "비워 두면 이 PC에만 저장"),
                                  ("팀 공유 폴더", self.folder, "비워 두면 개인 일정만 사용")):
            edit.setPlaceholderText(empty)
            edit.setFixedWidth(250)
            browse = QPushButton("찾기")
            browse.setAutoDefault(False)
            browse.setAccessibleName(name + " 찾기")
            browse.clicked.connect(lambda _=False, name=name, edit=edit: self._browse(name, edit))
            line(name, edit, browse)
        self.sheet.addStretch()

        page("자료", "\ue81c")
        self.backup = Switch(c, cfg["backup"])
        line("자동 백업", self.backup, hint="하루 한 번, 최근 7개를 남깁니다")
        self.pick = QPushButton("고르기")
        self.pick.setAutoDefault(False)
        self.pick.clicked.connect(self.pick_backup)
        self.pick.setEnabled(bool(backups()))
        line("백업에서 되살리기", self.pick, hint="내 일정과 근무만. 고르면 바로 바뀝니다")
        self.notices = QPushButton("보기")
        self.notices.setAutoDefault(False)
        self.notices.clicked.connect(lambda: os.startfile(NOTICES))
        line("오픈소스 라이선스", self.notices, hint="이 달력에 쓰인 Qt, Python 등")
        if winpin.packaged():
            self.sheet.addSpacing(10)
            self.sheet.addWidget(_label("앱을 지우면 이 PC에 저장된 일정과 백업도 함께 지워집니다.\n"
                                        "남기려면 공유 → 개인 공유 폴더를 먼저 정하세요.", "dim"))
        self.back_note = _label("", "dim")
        self.sheet.addSpacing(10)
        self.sheet.addWidget(self.back_note)
        self.sheet.addStretch()

        side.addStretch()
        self.tabs["화면"].setChecked(True)
        box = _buttons(self)
        self.ok = box.buttons()[0]
        self.why = _label("", "red")        # 저장이 안 되는 까닭. 다른 칸에 있을 수 있어 칸 이름도 적는다
        row = _row()
        row.addWidget(self.why, 1)
        row.addWidget(box)
        body.addLayout(row)

        self.cycle.currentIndexChanged.connect(self._show_cycle)
        self.repeat.toggled.connect(self._show_cycle)
        self.base.dateChanged.connect(self._show_cycle)
        self._show_cycle()

    def _minutes(self, choices, now, text):
        """설정 파일에 목록에 없는 값이 있어도 그대로 보인다."""
        return [(n, text(n)) for n in sorted({*choices, now})]

    def pick_backup(self):
        self.menu = QMenu(self)
        for path, name in self.backups():
            self.menu.addAction(name).triggered.connect(lambda _=False, path=path, name=name: self._go_back(path, name))
        self.menu.popup(self.pick.mapToGlobal(self.pick.rect().bottomLeft()))

    def _go_back(self, path, name):
        if self.go_back(path):
            self.back_note.setText(f"되살렸습니다: {name}")

    def _own(self, cycle):
        self.own = cycle
        self._show_cycle()

    def _show_cycle(self, *_):
        """고른 순서를 색 칸과 글로 보여 준다."""
        cycle, d = self._cycle(), self.base.date()
        self.strip.show_cycle(cycle)
        self.keys.setVisible(not self.cycle.currentData())
        if not cycle:
            self.said.setText("아래 근무를 첫날부터 하루에 하나씩 누르세요")
        elif self.repeat.isChecked():
            self.said.setText(f"{d.month()}월 {d.day()}일 {shift_name(cycle[0])}부터 {len(cycle)}일마다 반복")
        else:
            self.said.setText("반복 꺼짐: 달력에 자동으로 채우지 않습니다")
        for b in self.adds:
            b.setEnabled(len(self.own) < CycleStrip.MOST)
        for b in (self.back, self.clear):
            b.setEnabled(bool(self.own))
        self.why.setText("" if cycle else "교대근무: 근무 순서를 눌러 주세요")
        self.ok.setEnabled(bool(cycle))
        self.strip.setVisible(not self.cycle.currentData())
        self.soon.setVisible(bool(cycle) and self.repeat.isChecked())
        if cycle:
            first, now = _iso(self.base), date.today()
            now = max(now, date.fromisoformat(first))      # 첫날이 아직 안 왔으면 그날부터
            days = [now + timedelta(n) for n in range(Ahead.N)]
            self.ahead.show_days([(x, shift_for(x, first, {}, cycle)) for x in days])

    def _cycle(self):
        return self.cycle.currentData() or self.own

    def _browse(self, name, edit):
        path = QFileDialog.getExistingDirectory(self, name + " 선택", edit.text())
        if path:
            edit.setText(os.path.normpath(path))

    def values(self):
        return {"name": self.name.text().strip(), "team_dir": self.folder.text().strip(),
                "my_dir": self.my_folder.text().strip(),
                "cycle": self._cycle(), "base": _iso(self.base) if self.repeat.isChecked() else "",
                "font": self.font_size.value(),
                "lock": self.lock.isChecked(), "monday": self.monday.isChecked(), "sound": self.sound.isChecked(),
                "remind": self.remind.currentData(), "again": self.again.currentData(),
                "backup": self.backup.isChecked(), "update": self.update_on.isChecked()}
