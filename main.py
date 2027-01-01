"""바탕화면 달력: 실행 진입점과 달력 창."""
import copy
import getpass
import html
import json
import os
import sys
import uuid
import winsound
from datetime import date, datetime, timedelta

from PySide6.QtCore import (
    QEvent, QLibraryInfo, QLockFile, QObject, QPoint, QPointF, QRect, QRectF, QRunnable, QSize, Qt, QThreadPool,
    QTimer, QTranslator, Signal,
)
from PySide6.QtGui import QAction, QColor, QCursor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu,
    QMessageBox, QPushButton, QSlider, QSystemTrayIcon, QToolTip, QVBoxLayout, QWidget, QWidgetAction,
)

import excel_import
import ical
import release
import winpin
from board import BACKDROPS, MAX_CLEAR, PAST_ROWS, PICTURES, VIEWS, WEEK, BoardView, picture, scene, sheet, shift_name, style_sheet, theme
from card import DayCard
from dialogs import ExportDialog, FindDialog, ImportDialog, SettingsDialog, ShiftDialog, day_label, import_file
from model import REPEATS, due_reminders, expand, month_grid, remind_text, shift_for, starts_on, until_text, week_start
from quick import parse
from store import Conflict, Store, StoreError, backup_daily, copy_db, daily_backups

HOME = os.environ.get("DESKCAL_HOME") or os.path.join(os.environ["APPDATA"], "DeskCalendar")
CONFIG = os.path.join(HOME, "settings.json")
BACKUPS = os.path.join(HOME, "backup")
BEFORE = os.path.join(BACKUPS, "before-restore.db")      # 되살리기 직전 것
TEAM_FILE, MY_FILE = "team_calendar.db", "personal.db"
DEFAULTS = {"name": getpass.getuser(), "team_dir": "", "my_dir": "", "base": "", "cycle": "주야비휴",
            "clear": 7, "font": 10, "theme": "fog", "side": True, "view": "month", "hide": [], "lock": False,
            "shifts": [], "geometry": None, "fired": [], "done": [], "snooze": [],
            "monday": False, "sound": True, "remind": -1, "again": 10, "backup": True,
            "update": True, "checked": "", "newest": "", "told": ""}     # 새 버전: 확인한 날, 찾은 버전, 알린 버전
GRIP = 18
PAST_DAYS = 7       # 못 끝낸 일을 오늘 할 일에 남겨 두는 날 수


def load_config():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    os.makedirs(HOME, exist_ok=True)
    tmp = CONFIG + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, CONFIG)


class _Signals(QObject):
    done = Signal(object, object)


class _Job(QRunnable):
    """공유 드라이브가 느리거나 끊겨도 화면이 멈추지 않게 뒤에서 처리한다."""

    def __init__(self, fn):
        super().__init__()
        self.fn, self.signals = fn, _Signals()

    def run(self):
        try:
            result, error = self.fn(), None
        except Exception as e:
            result, error = None, e
        self.signals.done.emit(result, error)


def ring():
    try:
        winsound.PlaySound("Notification.Reminder", winsound.SND_ALIAS | winsound.SND_ASYNC)
    except RuntimeError:        # 소리 장치가 없다
        pass


class ReminderPopup(QWidget):
    """오른쪽 아래에 뜨는 알림. 일력 한 장처럼 왼쪽에 날짜가 있고, 종이 색은 달력 바탕색을 따른다.
    bottom은 알림 아래쪽이 놓일 자리."""

    def __init__(self, ev, when, bottom, snooze, again):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName("alarm")
        self.setAttribute(Qt.WA_StyledBackground)
        self.when = when

        def label(part, text, box, align=Qt.AlignLeft):
            lb = QLabel(text)
            lb.setTextFormat(Qt.PlainText)
            lb.setProperty("part", part)
            lb.setAlignment(align | Qt.AlignVCenter)
            box.addWidget(lb)
            return lb
        page = QFrame()
        page.setObjectName("page")
        page.setFixedWidth(92)
        leaf = QVBoxLayout(page)
        leaf.setContentsMargins(0, 11, 0, 11)
        leaf.setSpacing(0)
        for part, text in (("month", f"{when.month}월"), ("day", str(when.day)), ("month", f"{'월화수목금토일'[when.weekday()]}요일")):
            label(part, text, leaf, Qt.AlignHCenter)
        box = QVBoxLayout()
        box.setContentsMargins(11, 16, 9, 8)        # 단추는 둘레 여백만큼 더 넓어 글끼리 줄이 맞는다
        box.setSpacing(0)
        head, info, mid = QHBoxLayout(), QHBoxLayout(), QHBoxLayout()
        for line, top in ((head, 0), (info, 4), (mid, 0)):
            line.setContentsMargins(9, top, 9, 0)
        self.title = label("title", "", head)
        box.addLayout(head)
        info.setSpacing(8)
        label("time", f"팀  {when:%H:%M}" if ev.team else f"{when:%H:%M}", info)
        self.gap = label("gap", "", info)
        info.addStretch()
        box.addLayout(info)
        box.addStretch()
        rule = QFrame()
        rule.setObjectName("line")
        rule.setFixedHeight(1)
        mid.addWidget(rule)
        box.addLayout(mid)
        self.again, ok = QPushButton(f"{again}분 뒤 다시"), QPushButton("확인")
        self.again.clicked.connect(lambda: (snooze(), self.close()))
        ok.setObjectName("ok")
        ok.clicked.connect(self.close)
        keys = QHBoxLayout()
        keys.setContentsMargins(0, 6, 0, 0)
        keys.addWidget(self.again)
        keys.addStretch()
        keys.addWidget(ok)
        box.addLayout(keys)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(page)
        row.addLayout(box, 1)
        self.title.ensurePolished()                 # 글자 크기가 정해져야 폭을 잴 수 있다
        self.title.setText(self.title.fontMetrics().elidedText(ev.title, Qt.ElideRight, 232))
        if self.title.text() != ev.title:
            self.title.setToolTip(f"<span>{html.escape(ev.title)}</span>")
        self.count(datetime.now())
        self.clock = QTimer(self, interval=5000)
        self.clock.timeout.connect(lambda: self.count(datetime.now()))
        self.clock.start()
        self.setFixedSize(364, 132)
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.right() - 380, (bottom or area.bottom()) - 144)

    def count(self, now):
        self.gap.setText(until_text(self.when, now))
        self.layout().activate()                    # 글이 길어진 만큼 자리를 바로 다시 잡는다


class ReleasePopup(QWidget):
    """오른쪽 아래에 뜨는 새 버전 안내. go(이 창)는 '업데이트'를 누르면 부른다."""

    def __init__(self, version, bottom, go):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName("alarm")
        self.setAttribute(Qt.WA_StyledBackground)
        self.version = version
        box = QVBoxLayout(self)
        box.setContentsMargins(11, 16, 9, 8)
        box.setSpacing(4)
        title, self.text = QLabel("새 버전이 있습니다"), QLabel()
        for w, part in ((title, "title"), (self.text, "time")):
            w.setProperty("part", part)
            w.setContentsMargins(9, 0, 9, 0)
            box.addWidget(w)
        box.addStretch()
        self.later, self.ok = QPushButton("나중에"), QPushButton("업데이트")
        self.ok.setObjectName("ok")
        self.later.clicked.connect(self.close)
        self.ok.clicked.connect(lambda: go(self))
        keys = QHBoxLayout()
        keys.addWidget(self.later)
        keys.addStretch()
        keys.addWidget(self.ok)
        box.addLayout(keys)
        self.text.setText(f"{release.VERSION} → {version}   일정은 그대로 남습니다")
        self.setFixedSize(364, 116)
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.right() - 380, (bottom or area.bottom()) - 128)

    def say(self, text, busy=False):
        """누른 뒤에는 글만 바뀌고 닫기만 남는다."""
        self.text.setText(text)
        self.ok.hide()
        self.later.setText("닫기")
        self.later.setVisible(not busy)


class Panel(QWidget):
    """메뉴 안에 넣는 칸. 빈 곳을 눌러도 메뉴가 닫히지 않는다."""

    def mousePressEvent(self, e):
        e.accept()

    mouseReleaseEvent = mousePressEvent


class ClearBar(Panel):
    """투명도 줄. 손잡이를 정확히 잡지 않아도 줄 어디서나 끌린다."""

    def __init__(self, value):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 14, 10)
        self.bar, self.num, self.held = QSlider(Qt.Horizontal), QLabel(), False
        self.bar.setRange(0, MAX_CLEAR)
        self.bar.setFixedWidth(160)
        self.bar.setAttribute(Qt.WA_TransparentForMouseEvents)      # 누르는 것은 줄이 받는다
        self.num.setFixedWidth(34)
        self.bar.valueChanged.connect(lambda n: self.num.setText(f"{n}%"))
        self.bar.setValue(value)
        self.num.setText(f"{self.bar.value()}%")
        for x in (QLabel("투명도"), self.bar, self.num):
            row.addWidget(x)

    def _follow(self, e):
        half = 8        # 손잡이 반지름
        g = self.bar.geometry().adjusted(half, 0, -half, 0)
        self.bar.setValue(round((e.position().x() - g.left()) / g.width() * MAX_CLEAR))

    def mousePressEvent(self, e):
        self.held = self.bar.x() - 4 <= e.position().x() <= self.bar.geometry().right() + 4
        if self.held:
            self._follow(e)

    def mouseMoveEvent(self, e):
        if self.held and e.buttons() & Qt.LeftButton:
            self._follow(e)

    def mouseReleaseEvent(self, e):
        self.held = False

    def wheelEvent(self, e):
        self.bar.setValue(self.bar.value() + (5 if e.angleDelta().y() > 0 else -5))


class CalendarWindow(BoardView, QWidget):
    changed = Signal()

    def __init__(self, cfg):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setWindowTitle("바탕화면 달력")
        self.cfg = cfg
        self.setMinimumSize(*self.min_size())
        self.today = date.today()
        self.year, self.month = self.today.year, self.today.month
        self.at = self.today    # 주·일 보기에서 보고 있는 날
        self.twice = False      # 두 번 누르는 중
        self.picked = None      # 눌러서 오른쪽 칸에 띄운 날. None이면 오늘
        self.mine = Store(os.path.join(cfg["my_dir"] or HOME, MY_FILE))
        if not cfg["my_dir"]:       # 정한 폴더가 잠깐 끊긴 것일 수 있으니 거기에는 빈 파일을 만들지 않는다
            self.mine.create()
        self.mine_msg, self.mine_turn, self.mine_busy = "", 0, False
        self.my_events, self.team_events, self.overrides = [], [], {}
        self.team, self.team_ok, self.team_msg = None, False, ""
        self.team_busy = False
        self.jobs, self.popups = set(), []
        self.unfolded = False   # 오른쪽 칸의 'N건 더 있음'을 펼쳤나
        self.kept = set()       # 오늘 끝낸 지난 일. 체크하자마자 사라지지 않게 날이 바뀔 때까지 둔다
        self.drag = self.menu = self.hot = self.press = None
        self.dragging = self.drop = self.drag_pos = None     # 다른 날로 끌고 있는 일정
        self.sweep = None       # 빈 날짜를 끌어 고르는 기간 (누른 날, 지금 날)
        self.hits, self.months = [], {}
        self.wheel = 0
        self.look_at = datetime.min             # 새 버전을 다음에 확인할 시각
        self.toast = None                       # (글, 되돌리기 함수)
        self.toast_timer = QTimer(self, interval=10_000, singleShot=True)
        self.toast_timer.timeout.connect(self._clear_toast)
        self.input = QLineEdit(self)            # 오늘 할 일 칸 아래
        self.input.setPlaceholderText("할 일을 적고 Enter")
        self.input.returnPressed.connect(self.add_typed)
        self.input.textEdited.connect(lambda _: self.update())
        self.input.installEventFilter(self)
        self.card = DayCard(self)
        self._place()
        self._reload_mine()
        self.backup()
        self._connect_team()

        self.tick_timer = QTimer(self, interval=15_000)
        self.tick_timer.timeout.connect(self.tick)
        self.tick_timer.start()
        self.team_timer = QTimer(self, interval=60_000)
        self.team_timer.timeout.connect(self.refresh_team)
        self.team_timer.timeout.connect(self.refresh_mine)
        self.team_timer.start()

    # ── 창 위치와 바탕화면 고정 ─────────────────────────────
    installed = False       # 새 버전으로 바꿨고 다시 켜기만 남았다
    up = False      # 작업 표시줄 아이콘을 눌러 앞으로 꺼내 놓았는지

    def _place(self):
        g = self.cfg["geometry"]
        rect = QRect(*g) if g else None
        # 모니터 구성이 바뀌어 화면 밖이 되면 기본 위치로 되돌린다
        if not rect or not any(s.availableGeometry().contains(rect.topLeft() + QPoint(40, 20))
                               for s in QApplication.screens()):
            a = QApplication.primaryScreen().availableGeometry()
            w, h = min(1240, a.width() * 7 // 10), min(800, a.height() * 8 // 10)
            rect = QRect(a.right() - w - 24, a.top() + 24, w, h)
        self.setGeometry(rect)

    def showEvent(self, e):
        super().showEvent(e)
        # 창이 다 뜬 뒤에 해야 한다. 바로 하면 Qt가 소유 창 지정을 지운다
        QTimer.singleShot(0, self, lambda: winpin.pin(int(self.winId())))

    def nativeEvent(self, kind, message):
        if kind == b"windows_generic_MSG":
            if not self.up:
                winpin.keep_bottom(message)
        return False, 0

    def front(self, up):
        """잠깐 다른 창 앞으로 꺼내거나 바탕화면으로 돌려보낸다."""
        self.up = up
        if up:
            winpin.lift(int(self.winId()))
            self.activateWindow()
        else:
            winpin.settle(int(self.winId()))

    def settle(self):
        """쓰는 창이 바뀌면 바탕화면 바로 앞으로 돌아간다. 꺼내 놓은 달력을 쓰는 동안은 그대로 둔다."""
        if not self.up or winpin.elsewhere():
            self.front(False)

    # ── 데이터 ──────────────────────────────────────────
    def _reload_mine(self):
        self.mine_turn += 1
        try:
            self.my_events, self.overrides = self.mine.load(), self.mine.load_shifts()
            self.mine_msg = ""
        except StoreError:
            if not self.cfg["my_dir"]:
                raise
            self.mine_msg = "개인 폴더 연결 끊김"       # 마지막으로 읽은 일정은 계속 보여 준다
        self._rebuild()

    def refresh_mine(self):
        """개인 공유 폴더를 쓰면 다른 PC에서 고친 것을 읽어 온다."""
        if not self.cfg["my_dir"] or self.mine_busy:
            return
        self.mine_busy, turn, store = True, self.mine_turn, self.mine

        def done(got, error):
            self.mine_busy = False
            if turn != self.mine_turn:      # 읽는 사이 여기서 고쳤다. 그때 다시 읽었으니 버린다
                return
            self.mine_msg = "개인 폴더 연결 끊김" if error else ""
            if not error and got != (self.my_events, self.overrides):
                self.my_events, self.overrides = got
                self._rebuild()
            self.backup()
            self.update()
        self._job(lambda: (store.load(), store.load_shifts()), done)

    def _move_mine(self, folder):
        """내 일정을 둘 폴더를 바꾼다. 원래 파일은 지우지 않는다. 바꿨으면 True."""
        path = os.path.join(folder or HOME, MY_FILE)
        try:
            if folder and not (os.path.isabs(folder) and os.path.isdir(folder)):
                raise StoreError(f"폴더를 찾을 수 없습니다.\n{folder}")
            which = "here"
            if os.path.exists(path):
                which = self._which(len(Store(path).load()), len(self.my_events))
                if not which:
                    return False
                if which == "here":
                    copy_db(path, os.path.join(folder or HOME, "personal.before.db"))
            if which == "here":
                copy_db(self.mine.path, path)
        except StoreError as e:
            self._warn("개인 공유 폴더", f"{e}\n폴더는 바꾸지 않았습니다.")
            return False
        self.card.close()
        self._clear_toast()
        self.cfg["my_dir"], self.mine = folder, Store(path)
        self._reload_mine()
        return True

    def _which(self, there, here):
        """고른 폴더에 이미 내 일정이 있을 때 어느 것을 쓸지 묻는다."""
        box = QMessageBox(QMessageBox.Question, "개인 공유 폴더", "이 폴더에는 내 일정이 이미 있습니다. 어느 것을 쓸까요?")
        a = box.addButton(f"폴더에 있는 일정 ({there}건)", QMessageBox.AcceptRole)
        b = box.addButton(f"지금 보는 일정 ({here}건)", QMessageBox.AcceptRole)
        box.setEscapeButton(box.addButton("취소", QMessageBox.RejectRole))
        box.exec()
        return {a: "there", b: "here"}.get(box.clickedButton(), "")

    def _rebuild(self):
        if self.cfg["view"] == "month":
            grid = month_grid(self.year, self.month, self.cfg["monday"])
            self.grid = grid if grid[35].month == self.month else grid[:35]   # 빈 여섯째 주는 뺀다
        else:
            self.year, self.month = self.at.year, self.at.month
            first = week_start(self.at, self.cfg["monday"])
            self.grid = [self.at] if self.cfg["view"] == "day" else [first + timedelta(days=i) for i in range(7)]
        if self.cfg["view"] == "day":
            self.pick(self.at)      # 일 보기에서는 오른쪽 칸도 보고 있는 날을 따라간다
        self.months = {}
        self.changed.emit()
        self.update()

    def side_day(self):
        return self.picked or self.today

    def side_title(self):
        d = self.side_day()
        return "오늘 할 일" if d == self.today else f"{d.month}월 {d.day}일 할 일"

    def pick(self, d):
        """오른쪽 칸에 d의 할 일을 보여 준다."""
        self.unfolded = self.unfolded and d == self.side_day()
        self.picked = None if d == self.today else d
        self.input.setPlaceholderText("할 일을 적고 Enter" if not self.picked else f"{d.month}월 {d.day}일에 넣을 일")
        self.update()

    def events_on(self, d):
        """그날 일정 [(일정, 회차 시작일)]. 달 단위로 계산해 두고 쓴다."""
        key = (d.year, d.month)
        if key not in self.months:
            first = d.replace(day=1)
            last = (first + timedelta(days=31)).replace(day=1) - timedelta(days=1)
            self.months[key] = expand(self.my_events + self.team_events, first, last)
        return self.months[key].get(d, [])

    # ── 필터 (왼쪽 달력에만 쓴다. 오늘 할 일은 늘 다 보인다) ─────────────
    def hidden_kinds(self):
        return [k for k in ("mine", "team", "shift") if k in self.cfg["hide"]]

    def is_hidden(self, ev):
        return ("team" if ev.team else "mine") in self.hidden_kinds()

    def shown_on(self, d):
        return [x for x in self.events_on(d) if not self.is_hidden(x[0])]

    def hidden_note(self, ev):
        return " (필터로 숨겨져 있음)" if self.is_hidden(ev) else ""

    def filter_label(self):
        n = len(self.hidden_kinds())
        return f"필터 {n}" if n else "필터"

    def build_filter(self):
        """체크한 것만 달력에 보인다. 여러 개를 이어 고르도록 눌러도 닫히지 않는다."""
        m, w = QMenu(), Panel()
        rows = QVBoxLayout(w)
        rows.setContentsMargins(16, 12, 16, 12)
        rows.setSpacing(10)
        boxes = []

        def flip(key, on):
            self.cfg["hide"] = [k for k in self.cfg["hide"] if k != key] + ([] if on else [key])
            self.update()
        for key, name in (("mine", "개인 일정"), ("team", "팀 일정"), ("shift", "근무")):
            b = QCheckBox(name)
            b.setChecked(key not in self.cfg["hide"])
            b.toggled.connect(lambda on, key=key: flip(key, on))
            rows.addWidget(b)
            boxes.append(b)
        every = QPushButton("모두 보이기")
        every.clicked.connect(lambda: [b.setChecked(True) for b in boxes])
        rows.addWidget(every)
        a = QWidgetAction(m)
        a.setDefaultWidget(w)
        m.addAction(a)
        m.aboutToHide.connect(lambda: save_config(self.cfg))
        return m

    # ── 끝낸 일 (팀 일정도 내 화면에만 표시한다) ─────────────────────
    def is_done(self, ev, d):
        return f"{ev.id}|{d}" in self.cfg["done"]

    def toggle_done(self, ev, d):
        key = f"{ev.id}|{d}"
        old = (date.today() - timedelta(days=90)).isoformat()
        done = [k for k in self.cfg["done"] if k != key and k.split("|")[1] > old]
        self.cfg["done"] = done if key in self.cfg["done"] else done + [key]
        self.kept.add(key)
        past = self.overdue()
        if len(past) > PAST_ROWS and all(self.is_done(e, day) for e, _, day in past[:PAST_ROWS]):
            self.kept.clear()       # 보이는 것을 다 끝냈으면 가려 있던 나머지를 보여 준다
        save_config(self.cfg)
        self.update()

    def overdue(self):
        """며칠 안에 못 끝낸 내 하루짜리 일 [(일정, 시작일, 날짜)], 가까운 날부터."""
        out = []
        for n in range(1, PAST_DAYS + 1):
            d = self.today - timedelta(days=n)
            out += [(ev, start, d) for ev, start in self.events_on(d)
                    if not (ev.team or ev.repeat or ev.holiday or ev.span)
                    and (not self.is_done(ev, d) or f"{ev.id}|{d}" in self.kept)]
        return out

    def find(self, id):
        return next((e for e in self.my_events + self.team_events if e.id == id), None)

    def shift(self, d):
        return shift_for(d, self.cfg["base"], self.overrides, self.cfg["cycle"])

    def set_shift(self, d, name):
        key = d.isoformat()
        old = self.overrides.get(key)
        write = lambda value: self._mine_write(lambda: self.mine.set_shifts({key: value}))
        write(name)
        if name != old:
            what = f"근무를 {shift_name(name)}(으)로 바꿈" if name else "근무 삭제함"
            self.say(f"{d.month}월 {d.day}일 {what}", lambda: write(old))

    def set_repeat(self, d, base):
        """base(순서의 첫날)부터 정한 순서를 되풀이한다. 비우면 끈다. d는 메뉴를 연 날."""
        key = d.isoformat()
        old, own = self.cfg["base"], self.overrides.get(key)

        def write(base, day):
            self.cfg["base"] = base
            save_config(self.cfg)
            self._mine_write(lambda: self.mine.set_shifts({key: day}))
        # 그날 따로 넣은 근무가 남아 있으면 첫 근무가 안 보인다. 연차 같은 것은 둔다
        clash = base and shift_name(own or "") in map(shift_name, self.cfg["cycle"])
        write(base, None if clash else own)
        self.say(f"{d.month}월 {d.day}일부터 교대근무 반복" if base else "교대근무 반복 끔", lambda: write(old, own))

    def shift_choices(self, d):
        """고를 수 있는 근무 (휴가·교육, 교대근무)."""
        off = ["연차", "교육", "출장"]
        # 설정에서 정한 순서에 있는 근무가 모두 나오고, 지금 근무는 맨 뒤에 붙는다. '주'와 '주간'은 같은 것으로 본다
        shifts = {shift_name(n): n for n in [*self.cfg["cycle"], self.shift(d)] if n}
        return off, [n for name, n in shifts.items() if name not in off and name not in self.cfg["shifts"]]

    def set_saved_shifts(self, names):
        self.cfg["shifts"] = names
        save_config(self.cfg)

    def forget_shift(self, name):
        """오른쪽 버튼 메뉴에서만 뺀다. 이미 넣어 둔 날은 그대로다."""
        old = self.cfg["shifts"]
        self.set_saved_shifts([n for n in old if n != name])
        self.say(f"'{name}' 메뉴에서 뺌", lambda: self.set_saved_shifts(old))

    def _mine_write(self, fn):
        try:
            fn()
        except StoreError as e:
            self._warn("저장 실패", str(e))
        self._reload_mine()

    # ── 백업 (내 일정과 근무만) ────────────────────────────────
    def backup(self):
        if self.cfg["backup"] and not self.mine_msg:
            try:
                backup_daily(self.mine.path, BACKUPS, self.today)
            except StoreError:
                self.say("자동 백업을 하지 못했습니다")

    def backups(self):
        """되살릴 수 있는 것 [(파일, 이름)]. 최근 것부터, 못 읽는 파일은 뺀다."""
        found = [(os.path.join(BACKUPS, f), day_label(date.fromisoformat(f[9:19]))[6:])
                 for f in reversed(daily_backups(BACKUPS))]
        if os.path.exists(BEFORE):
            found.append((BEFORE, "되살리기 직전"))
        out = []
        for path, name in found:
            try:
                out.append((path, f"{name}   일정 {len(Store(path).load())}건"))
            except StoreError:
                pass
        return out

    def go_back(self, path):
        """내 일정과 근무를 path의 것으로 바꾼다. 지금 것은 따로 남긴다. 바꿨으면 True."""
        name = dict(self.backups()).get(path, "")
        ask = QMessageBox.question(None, "백업에서 되살리기",
                                   f"내 일정과 근무를 이 백업으로 바꿀까요?\n{name}\n\n"
                                   "지금 것은 '되살리기 직전'으로 남아 다시 돌아올 수 있습니다.")
        if ask != QMessageBox.Yes:
            return False
        self.card.close()
        picked = self.mine.path + ".back"
        try:
            copy_db(path, picked)               # '되살리기 직전'을 골랐을 때 덮어쓰기 전에 떠 둔다
            copy_db(self.mine.path, BEFORE)
            os.replace(picked, self.mine.path)
        except (StoreError, OSError) as e:
            self._warn("되살리지 못함", str(e))
            return False
        self._clear_toast()                     # 바꾸기 전 일정을 가리키는 '되돌리기'는 없앤다
        self._reload_mine()
        return True

    def _connect_team(self):
        folder = self.cfg["team_dir"]
        self.team = Store(os.path.join(folder, TEAM_FILE), team=True) if folder else None
        self.team_ok, self.team_events = False, []
        self.team_msg = "팀 일정 연결 중" if folder else ""
        self._rebuild()
        self.refresh_team()

    def _job(self, fn, done):
        job = _Job(fn)
        job.setAutoDelete(False)
        self.jobs.add(job)

        def finish(result, error):
            self.jobs.discard(job)
            done(result, error)
        job.signals.done.connect(finish)
        QThreadPool.globalInstance().start(job)

    def refresh_team(self):
        team = self.team
        if not team or self.team_busy:
            return
        self.team_busy = True

        def done(events, error):
            self.team_busy = False
            if team is not self.team:      # 기다리는 사이 폴더를 바꿨다
                self.refresh_team()
                return
            self.team_ok = error is None
            if error:
                # 마지막으로 받은 일정은 계속 보여 준다
                self.team_msg = "팀 폴더 연결 끊김"
                self.update()
            else:
                self.team_msg = f"팀 일정 {datetime.now():%H:%M} 기준"
                if events != self.team_events:
                    self.team_events = events
                    self._rebuild()
                self.update()
        self._job(team.load, done)

    def _team_write(self, fn):
        def done(_, error):
            if isinstance(error, Conflict):
                self._warn("먼저 수정된 일정", f"{error}\n최신 내용을 다시 불러옵니다. 확인 후 다시 수정해 주세요.")
            elif error:
                self._warn("팀 일정 저장 실패", f"{error}\n입력한 내용은 저장되지 않았습니다.")
            self.refresh_team()
        self._job(fn, done)

    def _write(self, team, action):
        """action(저장소)을 개인이면 바로, 팀이면 뒤에서 실행한다."""
        if team:
            store = self.team
            self._team_write(lambda: action(store))
        else:
            self._mine_write(lambda: action(self.mine))

    def save_event(self, ev):
        if ev.team and not ev.author:
            ev.author = self.cfg["name"]
        self._write(ev.team, lambda s: s.save(ev))

    def delete_event(self, ev):
        self._write(ev.team, lambda s: s.delete(ev))

    def skip_occurrence(self, ev, start):
        new = copy.copy(ev)
        new.skips = ",".join(filter(None, [ev.skips, start.isoformat()]))
        self.save_event(new)

    def split(self, ev, start, one):
        """반복에서 start 회차를 빼고 그 자리에 one을 따로 넣는다."""
        rest = copy.copy(ev)
        rest.skips = ",".join(filter(None, [ev.skips, start.isoformat()]))
        if self.is_done(ev, start):
            self.cfg["done"] = self.cfg["done"] + [f"{one.id}|{one.start}"]
            save_config(self.cfg)
        self._write(ev.team, lambda s: s.save_many([rest, one]))

        def undo():
            self.restore(ev)
            self.undo_add(one.id)
        self.say(f"'{one.title}' 이 날만 고침", undo)

    def _warn(self, title, text):
        QMessageBox.warning(None, title, text)

    # ── 시간 지나며 할 일 ───────────────────────────────────
    def tick(self):
        now = datetime.now()
        self.update()           # 다음 일정까지 남은 시간
        if now.date() != self.today:
            if (self.year, self.month) == (self.today.year, self.today.month):
                self.year, self.month = now.year, now.month
            if self.at == self.today:
                self.at = now.date()
            self.today = now.date()
            self.kept.clear()
            self._rebuild()
            self.backup()
        self.check_release(now)
        due = due_reminders(self.my_events + self.team_events, now, set(self.cfg["fired"]))
        due += self._snoozed(now)
        if not due:
            return
        if self.cfg["sound"]:
            ring()
        self.popups = [p for p in self.popups if p.isVisible()]
        for key, ev, when in due:
            if key:
                self.cfg["fired"].append(key)
            pop = ReminderPopup(ev, when, min((p.y() for p in self.popups), default=0),
                                lambda ev=ev, when=when: self.snooze(ev, when), self.cfg["again"])
            pop.setAttribute(Qt.WA_DeleteOnClose, False)
            self.popups.append(pop)
            pop.show()
        old = (now - timedelta(days=3)).isoformat()
        self.cfg["fired"] = [k for k in self.cfg["fired"] if k.split("|")[1] > old]
        save_config(self.cfg)

    def check_release(self, now):
        """하루 한 번 새 버전이 나왔는지 본다. 인터넷이 안 되면 조용히 넘어가고 한 시간 뒤에 다시 본다."""
        today = now.date().isoformat()
        if not self.cfg["update"] or winpin.packaged() or self.cfg["checked"] == today or now < self.look_at:
            return
        self.look_at = now + timedelta(hours=1)

        def done(version, error):
            if error:
                return
            self.cfg.update(checked=today, newest=version)
            if self.new_release() and self.cfg["told"] != version:
                self.cfg["told"] = version
                self.show_release()
            save_config(self.cfg)
        self._job(release.latest, done)

    def new_release(self):
        """받을 수 있는 새 버전. 없으면 빈 글. 스토어 앱은 스토어가 바꿔 준다."""
        v = self.cfg["newest"]
        on = self.cfg["update"] and not self.installed and not winpin.packaged()
        return v if on and release.is_newer(v) else ""

    def show_release(self):
        self.popups = [p for p in self.popups if p.isVisible()]
        pop = ReleasePopup(self.new_release(), min((p.y() for p in self.popups), default=0), self.install_release)
        self.popups.append(pop)
        pop.show()

    def install_release(self, pop):
        """받아서 바꾸고 다시 켠다. 스스로 바꿀 수 없으면 받는 곳을 연다."""
        if not release.can_install():
            pop.close()
            return os.startfile(release.PAGE)
        pop.say("받는 중입니다. 끝나면 달력이 다시 켜집니다", busy=True)

        def done(_, error):
            if error:
                pop.say("바꾸지 못했습니다. 열린 곳에서 직접 받아 주세요")
                return os.startfile(release.PAGE)
            self.installed = True
            if self.card.dirty() or self.input.text().strip():
                return pop.say("바꿨습니다. 적던 것을 넣고 달력을 다시 켜 주세요")
            release.restart()
            QApplication.quit()
        self._job(lambda: release.install(pop.version), done)

    def snooze(self, ev, when):
        at = datetime.now() + timedelta(minutes=self.cfg["again"])
        self.cfg["snooze"] = self.cfg["snooze"] + [[ev.id, when.isoformat(), at.isoformat()]]
        save_config(self.cfg)

    def _snoozed(self, now):
        """'다시' 단추를 누른 것 중 때가 된 것. 그 사이 지우거나 시각을 바꾼 일정은 뺀다."""
        out, left = [], []
        for id, when, at in self.cfg["snooze"]:
            ev, t = self.find(id), datetime.fromisoformat(when)
            if at > now.isoformat():
                left.append([id, when, at])
            elif not ev and self.team and not self.team_ok:
                left.append([id, when, at])         # 팀 일정을 아직 못 읽었다
            elif ev and ev.time == f"{t:%H:%M}" and starts_on(ev, t.date()):
                out.append((None, ev, t))
        if left != self.cfg["snooze"]:
            self.cfg["snooze"] = left
            save_config(self.cfg)
        return out

    # ── 메뉴 동작 ────────────────────────────────────────
    def go(self, step):
        """보는 방식에 따라 한 달, 한 주, 하루씩 넘긴다."""
        n = self.year * 12 + self.month - 1 + step
        self.year, self.month = n // 12, n % 12 + 1
        self.at += timedelta(days=step * (7 if self.cfg["view"] == "week" else 1))
        self._rebuild()

    def go_today(self):
        self.show_date(self.today)

    def show_date(self, d):
        self.at, self.year, self.month = d, d.year, d.month
        self.pick(d)
        self._rebuild()

    def set_view(self, view):
        """보던 곳을 지키며 모양을 바꾼다. 좁힐 때 고른 날(안 골랐으면 오늘)이 보이는 곳에 있으면 그날을 본다."""
        old, self.cfg["view"] = self.cfg["view"], view
        if old == "month" and view != "month":
            d = self.side_day()
            here = (self.year, self.month) == (d.year, d.month)
            self.at = d if here else date(self.year, self.month, 1)
        elif old == "week" and view == "day" and self.side_day() in self.grid:
            self.at = self.side_day()
        save_config(self.cfg)
        self._rebuild()

    def title_text(self):
        a, b, view = self.grid[0], self.grid[-1], self.cfg["view"]
        if view == "month":
            return f"{self.year}년 {self.month}월"
        year = "" if a.year == self.today.year else f"{a.year}년 "
        if view == "day":
            return f"{year}{a.month}월 {a.day}일 {WEEK[a.weekday()]}요일"
        return f"{year}{a.month}월 {a.day}일~" + (f"{b.month}월 " if b.month != a.month else "") + f"{b.day}일"

    def find_event(self):
        dlg = self.finder = FindDialog(self.my_events + self.team_events, self.today, sheet(self.cfg))
        r, area = self.layout_rects()["search"], self.screen().availableGeometry()
        at = self.mapToGlobal(r.bottomRight()) + QPoint(-dlg.width(), 8)
        dlg.move(max(area.left(), min(at.x(), area.right() - dlg.width())),
                 max(area.top(), min(at.y(), area.bottom() - dlg.height() - dlg.TALL)))

        def go():
            ev, d = dlg.picked
            self.show_date(d)
            self.open_day(d, ev, d)
        dlg.accepted.connect(go)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        dlg.box.setFocus()

    # ── 넣기와 고치기 ───────────────────────────────────────
    def open_days(self, a, b):
        """끌어서 고른 기간으로 넣는 카드를 연다. 고른 칸을 가리지 않게 마지막 줄 전체의 옆에 뜬다."""
        a, b = min(a, b), max(a, b)
        box = QRectF()
        for i, d in enumerate(self.grid):
            if b in self.grid and a <= d <= b and i // 7 == self.grid.index(b) // 7:
                box = box.united(self.cell(i))
        self.pick(a)
        self.open_day(a, anchor=None if box.isNull() else box, end=b.isoformat() if b > a else "")

    def open_day(self, d, ev=None, start=None, anchor=None, end="", listing=None, time="", look=False):
        """d의 카드를 연다. anchor가 없으면 달력에서 그 날짜 칸 옆에 뜬다."""
        if anchor is None and d in self.grid:
            anchor = self.cell(self.grid.index(d))
        r = (anchor or QRectF(self.rect())).toRect()
        self.card.open(d, QRect(self.mapToGlobal(r.topLeft()), r.size()), ev, start, end, listing, time, look)

    def preview(self):
        """오늘 할 일에 적는 중인 말을 어떻게 알아들었는지."""
        if not self.input.text().strip():
            return ""
        ev = parse(self.input.text(), self.today, self.side_day(), ahead=self.cfg["remind"])
        if not ev.title:
            return "무엇을 할지 이어서 적어 주세요"
        out = [day_label(ev.start_date)[6:] if ev.start != self.today.isoformat() else "오늘"]
        if ev.end:
            out[0] += f" ~ {day_label(date.fromisoformat(ev.end))[6:]}"
        out += filter(None, [ev.clock, ev.repeat and dict(REPEATS)[ev.repeat],
                             ev.remind >= 0 and f"{remind_text(ev.remind)} 알림"])
        return " ".join(out)

    def add_typed(self):
        ev = parse(self.input.text(), self.today, self.side_day(), ahead=self.cfg["remind"])
        if ev.title:
            when = " ".join(filter(None, [self.preview(), f"'{ev.title}' 넣음"]))
            self.input.clear()
            self.save_event(ev)
            self.say(when + self.hidden_note(ev), lambda: self.undo_add(ev.id))

    def undo_add(self, id):
        ev = self.find(id)
        if ev:
            self.delete_event(ev)

    def say(self, text, undo=None):
        self.toast = (text, undo)
        self.toast_timer.start()
        self.update()

    def _clear_toast(self):
        self.toast = None
        self.update()

    def eventFilter(self, obj, e):
        if e.type() == QEvent.KeyPress and e.key() == Qt.Key_Escape:
            self.input.clear()
            self.input.clearFocus()
            self.update()
            return True
        return False

    def remove(self, ev, start, only=False):
        """바로 지우고 되돌리기를 남긴다. only면 반복에서 start 회차만 뺀다."""
        if only:
            self.skip_occurrence(ev, start)
            return self.say(f"'{ev.title}' 이 날만 지움", lambda: self.restore(ev))
        self.delete_event(ev)

        def undo():
            back = copy.copy(ev)
            back.id, back.rev = uuid.uuid4().hex, 0
            self.save_event(back)
        self.say(f"'{ev.title}' 지움", undo)

    def restore(self, old):
        """고치기 전 내용으로 되돌린다."""
        now = self.find(old.id)
        if now:
            back = copy.copy(old)
            back.rev = now.rev
            self.save_event(back)

    def move_to(self, ev, start, d):
        """start에 있던 일정을 d로 옮긴다. 여러 날 일정은 길이를 지킨다."""
        if d == start:
            return
        if ev.repeat:
            return self.say("반복 일정은 끌어서 옮길 수 없습니다. 눌러서 고쳐 주세요")
        new = copy.copy(ev)
        new.start = d.isoformat()
        new.end = (d + timedelta(days=ev.span)).isoformat() if ev.span else ""
        self.save_event(new)
        self.say(f"'{ev.title}' {d.month}월 {d.day}일({WEEK[d.weekday()]})로 옮김", lambda: self.restore(ev))

    def bring_past(self):
        """못 끝낸 지난 일을 모두 오늘로 옮긴다."""
        late = [ev for ev, _, d in self.overdue() if not self.is_done(ev, d)]
        for ev in late:
            new = copy.copy(ev)
            new.start = self.today.isoformat()
            self.save_event(new)
        self.say(f"지난 일 {len(late)}건을 오늘로 옮김", lambda: [self.restore(ev) for ev in late])

    def arrange(self):
        """입력칸을 제자리에 놓는다."""
        self.input.setVisible(self.cfg["side"])
        self.input.setGeometry(self.input_rect().toRect())
        self._style_input()

    def resizeEvent(self, _):
        self.arrange()

    def toggle_side(self):
        self.cfg["side"] = not self.cfg["side"]
        self.fit()
        save_config(self.cfg)
        self.update()

    def fit(self):
        """최소 크기를 다시 맞추고, 커지면서 화면 오른쪽을 벗어나면 왼쪽으로 당긴다."""
        self.setMinimumSize(*self.min_size())
        area = self.screen().availableGeometry()
        over = self.geometry().right() - area.right()
        if over > 0:
            self.move(max(area.left(), self.x() - over), self.y())
        self.cfg["geometry"] = list(self.geometry().getRect())
        self.arrange()

    def _style_input(self):
        c = scene(self.cfg)
        self.input.setStyleSheet(f"font-size:{round(self.u(13))}px;padding:0 {round(self.u(10))}px;"
                                 f"color:{c['text']};background:{c['field']};border-color:{c['line']};")

    def open_settings(self):
        font, place = self.cfg["font"], self.geometry()

        def preview(n):
            """고르는 동안 달력에 바로 비춰 본다. 글자가 커져 늘어난 창은 다시 줄이면 처음 크기로 돌아온다."""
            self.cfg["font"] = n
            self.setMinimumSize(*self.min_size())
            self.setGeometry(place)
            self.fit()
            self.update()
        dlg = SettingsDialog(self.cfg, preview, self.backups, self.go_back)
        if not dlg.exec():
            if self.cfg["font"] != font:
                preview(font)
                save_config(self.cfg)
            return
        new = dlg.values()
        folder = new["team_dir"]
        moved = folder != self.cfg["team_dir"]
        if moved and folder and not os.path.exists(os.path.join(folder, TEAM_FILE)):
            ask = QMessageBox.question(
                None, "팀 달력 만들기",
                f"이 폴더에는 팀 달력이 없습니다. 새로 만들까요?\n{folder}\n\n"
                "이미 팀에서 쓰고 있다면 '아니요'를 누르고 폴더를 다시 확인하세요.")
            try:
                if ask != QMessageBox.Yes:
                    raise StoreError("팀 폴더는 바꾸지 않았습니다.")
                Store(os.path.join(folder, TEAM_FILE)).create()
            except StoreError as e:
                self._warn("팀 폴더", str(e))
                new["team_dir"], moved = self.cfg["team_dir"], False
        if new["my_dir"] != self.cfg["my_dir"] and not self._move_mine(new["my_dir"]):
            new["my_dir"] = self.cfg["my_dir"]
        self.cfg.update(new)
        self.fit()
        save_config(self.cfg)
        if dlg.auto.isChecked() != winpin.autostart():
            if not winpin.set_autostart(dlg.auto.isChecked(), os.path.abspath(__file__)):
                self._warn("자동 실행", "윈도 설정에서 막혀 있어 바꾸지 못했습니다.\n"
                           "윈도 설정 → 앱 → 시작프로그램에서 이 달력을 바꿔 주세요.")
        if moved:
            self._connect_team()
        self.backup()
        self._rebuild()

    def set_backdrop(self, name):
        self.cfg["theme"] = name
        QApplication.instance().setStyleSheet(style_sheet(self.cfg, HOME))
        save_config(self.cfg)
        self._style_input()
        self.update()

    def pick_backdrop(self):
        """고르는 동안 달력에 바로 비춰 보고, 취소하면 되돌린다."""
        before = self.cfg["theme"]
        dlg = QColorDialog(QColor(theme(self.cfg)["bg"]))
        dlg.setWindowTitle("바탕색 직접 고르기")

        def preview(color):
            self.cfg["theme"] = color.name()
            self.update()
        dlg.currentColorChanged.connect(preview)
        self.set_backdrop(dlg.selectedColor().name() if dlg.exec() else before)

    def _backdrop_menu(self, parent):
        m = QMenu("바탕색", parent)
        for name, (label, color) in BACKDROPS.items():
            if name == PICTURES[0]:
                m.addSeparator()
            if name in PICTURES:
                pm = picture(name, QSize(16, 16))
            else:
                pm = QPixmap(16, 16)
                pm.fill(QColor(color))
            a = QAction(QIcon(pm), label + ("  (사용 중)" if name == self.cfg["theme"] else ""), m)
            a.triggered.connect(lambda _=False, n=name: self.set_backdrop(n))
            m.addAction(a)
        m.addSeparator()
        a = QAction("직접 고르기", m)
        a.triggered.connect(lambda: self.pick_backdrop())
        m.addAction(a)
        return m

    def _clear_slider(self, m):
        """메뉴 안의 투명도 막대. 움직이는 동안 달력에 바로 비춰 보고, 메뉴가 닫힐 때 저장한다."""
        w = ClearBar(self.cfg["clear"])

        def show(n):
            self.cfg["clear"] = n
            self._style_input()
            self.update()
        w.bar.valueChanged.connect(show)
        m.aboutToHide.connect(lambda: save_config(self.cfg))
        a = QWidgetAction(m)
        a.setDefaultWidget(w)
        return a

    def import_excel(self):
        res = import_file()
        if not res:
            return
        dlg = ImportDialog(res, self.team_ok, self.cfg["name"])
        if not dlg.exec():
            return
        shifts = dlg.shifts()
        if shifts:
            self._mine_write(lambda: self.mine.set_shifts(shifts))
        team = dlg.team.isChecked()
        # 같은 파일을 다시 가져와도 겹치지 않게 한다
        have = {(e.start, e.time, e.title) for e in (self.team_events if team else self.my_events)}
        new = [e for e in res.events if (e.start, e.time, e.title) not in have]
        for e in new:
            e.team, e.author = team, self.cfg["name"] if team else ""
        if new:
            self._write(team, lambda s: s.save_many(new))

    def save_template(self):
        path, _ = QFileDialog.getSaveFileName(None, "근무표 양식 저장", "달력_가져오기_양식.xlsx",
                                              "엑셀 (*.xlsx)")
        if path:
            try:
                excel_import.write_template(path)
            except OSError as e:
                self._warn("저장 실패", str(e))

    def _outgoing(self, kinds, first, last):
        """보낼 (일정, {날짜: 근무 이름})."""
        events = (self.my_events if "me" in kinds else []) + (self.team_events if "team" in kinds else [])
        days = [first + timedelta(days=n) for n in range((last - first).days + 1)] if "shift" in kinds else []
        return events, {d: shift_name(self.shift(d)) for d in days if self.shift(d)}

    def export_ical(self):
        def count(*picked):
            events, shifts = self._outgoing(*picked)
            return len(ical.occurrences(events, *picked[1:])), len(shifts)
        dlg = ExportDialog(self.cfg, self.today, self.team_ok, count)
        if not dlg.exec():
            return
        kinds, first, last = dlg.values()
        path, _ = QFileDialog.getSaveFileName(None, "iCal로 보내기", f"달력_{first}_{last}.ics", "iCal (*.ics)")
        if not path:
            return
        text = ical.dump(*self._outgoing(kinds, first, last), first, last, datetime.now())
        try:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        except OSError as e:
            return self._warn("저장 실패", str(e))
        self.say(f"{os.path.basename(path)} 저장함")

    def build_menu(self, tray=False):
        """톱니바퀴 메뉴. 달력이 가려져 있을 때도 쓰는 작업 표시줄 메뉴에는 화면 버튼과 같은 것도 넣는다."""
        m = QMenu()
        if self.new_release():
            m.addAction(f"새 버전 {self.new_release()} 업데이트").triggered.connect(lambda: self.show_release())
            m.addSeparator()
        for text, slot in (("오늘로 이동", self.go_today),
                           ("오늘 일정 열기", lambda: self.open_day(self.today, listing=self.events_on)),
                           ("오늘 할 일 숨기기" if self.cfg["side"] else "오늘 할 일 보이기",
                            self.toggle_side),
                           ("일정 찾기", self.find_event),
                           (None, None),
                           ("가져오기·보내기", (("근무표 가져오기", self.import_excel),
                                          ("근무표 양식 저장", self.save_template),
                                          ("iCal로 보내기", self.export_ical))),
                           ("팀 일정 새로고침", self.refresh_team),
                           ("설정", self.open_settings),
                           (None, None),
                           ("종료", QApplication.quit))[0 if tray else 5:]:
            if text == "팀 일정 새로고침" and not self.team:
                continue
            if text is None:
                m.addSeparator()
                continue
            if text == "가져오기·보내기":
                m.addMenu(self._backdrop_menu(m))
                m.addAction(self._clear_slider(m))
                m.addSeparator()
                sub = m.addMenu(text)
                for name, do in slot:
                    a = QAction(name, sub)
                    a.triggered.connect(lambda _=False, s=do: s())
                    sub.addAction(a)
                continue
            a = QAction(text, m)
            a.triggered.connect(lambda _=False, s=slot: s())
            m.addAction(a)
        return m

    def _event_menu(self, ev, start, d):
        m = QMenu()
        items = [("완료 취소" if self.is_done(ev, d) else "완료", lambda: self.toggle_done(ev, d))]
        if not ev.repeat and d < self.today and not ev.span:
            items.append(("오늘로 옮기기", lambda: self.move_to(ev, start, self.today)))
        elif not ev.repeat:
            items.append(("다음 날로 미루기", lambda: self.move_to(ev, start, start + timedelta(days=1))))
        items.append(("고치기", lambda: self.open_day(d, ev, start)))
        if ev.repeat:
            items.append(("이 날만 지우기", lambda: self.remove(ev, start, True)))
        items.append(("반복 전체 지우기" if ev.repeat else "지우기", lambda: self.remove(ev, start)))
        for text, slot in items:
            a = QAction(text, m)
            a.triggered.connect(lambda _=False, s=slot: s())
            m.addAction(a)
        return m

    def _shift_menu(self, d):
        """그날 일정을 넣거나 근무를 바꾼다."""
        m = QMenu()
        a = QAction("일정 넣기", m)
        a.triggered.connect(lambda: self.open_day(d))
        m.addAction(a)
        m.addSeparator()

        def head(text, role):
            """누르는 항목과 헷갈리지 않게 제목은 글자 모양을 달리한다."""
            label = QLabel(text)
            label.setProperty("role", role)
            a = QWidgetAction(m)
            a.setDefaultWidget(label)
            a.setEnabled(False)
            m.addAction(a)
        head(f"{d.month}월 {d.day}일 근태", "menuhead")
        m.addSeparator()
        now = shift_name(self.shift(d) or "")

        def add(name, menu=m):
            a = QAction(shift_name(name).replace("&", "&&") + ("  (지금)" if shift_name(name) == now else ""), menu)
            a.triggered.connect(lambda: self.set_shift(d, name))
            menu.addAction(a)
        off, shifts = self.shift_choices(d)
        for name in off:
            add(name)
        # 교대근무는 마우스를 대면 옆에 펼쳐진다. 접혀 있어도 지금 근무는 보이게 적는다
        turn = m.addMenu("교대근무" + (f"  (지금 {now})" if now in map(shift_name, shifts) else "").replace("&", "&&"))
        for name in shifts:
            add(name, turn)
        turn.addSeparator()
        a = QAction("교대근무 반복", turn)
        a.triggered.connect(lambda: self.set_repeat(d, d.isoformat()))
        turn.addAction(a)
        if self.cfg["base"]:
            a = QAction("반복 끄기", turn)
            a.triggered.connect(lambda: self.set_repeat(d, ""))
            turn.addAction(a)
        m.addSeparator()
        saved = self.cfg["shifts"]
        if saved:
            head("내 근무", "menugroup")
        for name in saved:
            add(name)
        a = QAction("직접 입력", m)
        a.triggered.connect(lambda: self._ask_shift(d))
        m.addAction(a)
        if saved:
            sub = m.addMenu("내 근무에서 빼기")
            for name in saved:
                a = QAction(name.replace("&", "&&"), sub)
                a.triggered.connect(lambda _=False, n=name: self.forget_shift(n))
                sub.addAction(a)
        if d.isoformat() in self.overrides:
            m.addSeparator()
            a = QAction("근무 삭제", m)
            a.triggered.connect(lambda: self.set_shift(d, None))
            m.addAction(a)
        return m

    def _ask_shift(self, d):
        dlg = ShiftDialog(d)
        if not dlg.exec():
            return
        name, saved = shift_name(dlg.name.text().strip()), self.cfg["shifts"]
        known = {"연차", "교육", "출장", *map(shift_name, "주오야비휴" + self.cfg["cycle"]), *saved}
        if dlg.keep.isChecked() and name not in known:
            self.set_saved_shifts([*saved, name])
        self.set_shift(d, name)

    # ── 마우스 ──────────────────────────────────────────
    def _on_grip(self, p):
        return p.x() > self.width() - GRIP and p.y() > self.height() - GRIP

    def hit_at(self, pos):
        """나중에 그린 것이 위에 있다."""
        for r, kind, v in reversed(self.hits):
            if r.contains(pos):
                return kind, v
        return None, None

    def cut_at(self, pos):
        """마우스가 있는 일정의 제목이 '…'으로 잘렸으면 전체 제목."""
        r, kind = next(((r, k) for r, k, _ in reversed(self.hits) if r.contains(pos)), (None, None))
        if kind not in ("event", "todo"):
            return ""
        return next((title for box, title in self.cut if box.intersects(r)), "")

    def cell_at(self, pos):
        return next((v for r, kind, v in self.hits if kind == "day" and r.contains(pos)), None)

    def day_at(self, pos):
        """일정을 놓을 날. 오른쪽 칸은 거기 보이는 날이다."""
        side = self.width() - self.side_width()
        return self.cell_at(pos) or (self.side_day() if side < pos.x() < self.width() else None)

    def click(self, kind, v, twice=False):
        r = self.layout_rects()
        simple = {"prev": lambda: self.go(-1), "next": lambda: self.go(1), "today": self.go_today,
                  "add": lambda: self.open_day(self.side_day(), anchor=QRectF(r["add"].translated(0, r["add"].height() + 6))),
                  "side": self.toggle_side, "hide": self.toggle_side, "search": self.find_event, "undo": self._undo,
                  "menu": lambda: self._popup(self.build_menu()), "filter": lambda: self._popup(self.build_filter()),
                  **{"v_" + name: lambda name=name: self.set_view(name) for name in VIEWS}}
        if kind in simple:
            simple[kind]()
        elif kind == "shift":
            self._popup(self._shift_menu(v))
        elif kind == "after":
            self.pick(v)
        elif kind == "bring":
            self.bring_past()
        elif kind == "rest" and self.unfolded:      # 펼쳐도 다 안 들어가면 목록으로 보여 준다
            self.open_day(self.side_day(), anchor=next(r for r, k, _ in self.hits if k == kind), listing=self.events_on,
                          look=True)
        elif kind in ("rest", "fold"):
            self.unfolded = kind == "rest"
            self.update()
        elif kind == "more":
            seen = {x[0] for _, k, x in self.hits if k == "event" and x[2] == v}
            rest = {ev.id for ev, _ in self.shown_on(v)} - seen         # 칸에 보이는 것은 빼고 나머지만
            self.open_day(v, listing=lambda d: [x for x in self.shown_on(d) if x[0].id in rest], look=True)
        elif kind == "day" and twice:       # 한 번은 아래에서 날짜만 고른다
            self.open_day(v)
        elif kind == "day" and not self.card.dirty():
            self.card.close()
        elif kind == "slot" and twice:
            box = next(r for r, k, x in self.hits if (k, x) == (kind, v))
            self.open_day(v[0], anchor=box, time=v[1])
        elif kind in ("event", "todo", "check"):
            ev = self.find(v[0])
            if ev and kind == "check":
                self.toggle_done(ev, v[2])
            elif ev:
                box = next(r for r, k, x in self.hits if (k, x) == (kind, v))
                self.open_day(v[2], ev, v[1], box if kind == "todo" or self.cfg["view"] == "day" else None)
        # 달력에서 누른 날짜로 오른쪽 칸을 바꾼다. 적던 것이 있어 카드가 안 열렸으면 그대로 둔다
        day = v if kind in ("day", "more") else v[2] if kind == "event" else None
        if day and (kind == "day" or self.card.day == day):
            self.pick(day)

    def _undo(self):
        undo = self.toast and self.toast[1]
        self._clear_toast()
        if undo:
            undo()

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        pos, where = e.position(), e.globalPosition().toPoint()
        kind, v = self.hit_at(pos)
        self.press = (kind, v, pos)
        if not self.cfg["lock"]:
            if self._on_grip(pos.toPoint()):
                self.press, self.drag = None, ("size", where, self.geometry())
            elif kind is None and pos.y() < self.u(72):
                self.drag = ("move", where, self.geometry())

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self.drag:
            kind, origin, g = self.drag
            delta = e.globalPosition().toPoint() - origin
            if kind == "move":
                self.move(g.topLeft() + delta)
            else:
                self.resize(max(self.minimumWidth(), g.width() + delta.x()),
                            max(self.minimumHeight(), g.height() + delta.y()))
            return
        if self.press and self.press[0] in ("event", "todo"):
            if self.dragging or (pos - self.press[2]).manhattanLength() > 8:
                self.dragging = self.find(self.press[1][0])
                self.drag_pos, self.drop = pos, self.day_at(pos)
                self.update()
                return
        if self.press and self.press[0] in ("day", "shift"):
            day = self.cell_at(pos)
            if day and (self.sweep or day != self.press[1]):
                self.sweep = (self.press[1], day)
                QToolTip.hideText()
                self.update()
            if self.sweep:
                return
        hot = kind, v = self.hit_at(pos)
        if hot != self.hot:
            self.hot = hot
            self.update()
        grip = self._on_grip(pos.toPoint()) and not self.cfg["lock"]
        self.setCursor(Qt.SizeFDiagCursor if grip else Qt.PointingHandCursor if kind else Qt.ArrowCursor)
        # 서식 글로 만들어야 긴 제목이 여러 줄로 나뉜다
        cut = html.escape(self.cut_at(pos))
        tip = f"<span>{cut}</span>" if cut else self._tip(kind, v)
        if tip:
            QToolTip.showText(e.globalPosition().toPoint(), tip, self)
        else:
            QToolTip.hideText()

    def _tip(self, kind, v):
        if kind == "slot":
            return f"두 번 눌러 {v[1]}에 넣기"
        return {"search": "일정 찾기", "filter": "보일 일정 고르기", "v_month": "한 달", "v_week": "한 주", "v_day": "하루",
                "menu": "설정", "side": "오늘 할 일 보이기", "add": "일정 추가",
                "shift": "근무 바꾸기", "check": "끝냄", "after": "이 날 할 일 보기"}.get(kind, "")

    def leaveEvent(self, _):
        self.hot = None
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        press, self.press = self.press, None
        twice, self.twice = self.twice, False
        dragging, drop = self.dragging, self.drop
        sweep, self.sweep = self.sweep, None
        self.dragging = self.drop = None
        if self.drag:
            self.drag = None
            self.cfg["geometry"] = list(self.geometry().getRect())
            save_config(self.cfg)
        elif dragging:
            self.update()
            if drop:
                # 여러 날 일정은 잡은 날이 놓은 날에 오도록 옮긴다
                _, start, day = press[1]
                self.move_to(dragging, start, drop - (day - start))
        elif sweep:
            self.update()
            self.open_days(*sweep)
        elif press and press[0] and self.hit_at(e.position()) == press[:2]:
            self.click(*press[:2], twice)

    def mouseDoubleClickEvent(self, e):
        self.mousePressEvent(e)     # 단추는 빠르게 눌러도 한 번씩 먹게
        self.twice = True

    def wheelEvent(self, e):
        self.wheel += e.angleDelta().y()
        while abs(self.wheel) >= 120:
            step = 1 if self.wheel > 0 else -1
            self.wheel -= step * 120
            self.go(-step)

    def contextMenuEvent(self, e):
        kind, v = self.hit_at(QPointF(e.pos()))
        ev = self.find(v[0]) if kind in ("event", "todo", "check") else None
        if ev:
            self._popup(self._event_menu(ev, v[1], v[2]))
        elif kind in ("day", "shift", "more"):
            self._popup(self._shift_menu(v))
        elif kind == "slot":
            self._popup(self._shift_menu(v[0]))
        else:
            self._popup(self.build_menu())

    def _popup(self, menu):
        self.menu = menu
        menu.popup(QCursor.pos())


def make_icon(size=64):
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 64, size / 64)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#fbfbf9"))
    p.drawRoundedRect(4, 6, 56, 54, 8, 8)
    p.setBrush(QColor("#1f4fd8"))
    p.drawRoundedRect(4, 6, 56, 18, 8, 8)
    p.drawRect(4, 16, 56, 8)
    p.setBrush(QColor("#1c2026"))
    for x in (14, 28, 42):
        for y in (32, 45):
            p.drawRect(x, y, 8, 8)
    p.end()
    return QIcon(pm)


def text_font():
    """맑은 고딕을 화면 점에 억지로 맞추지 않아 글자 사이가 벌어지지 않는다."""
    f = QFont("Malgun Gothic")
    f.setHintingPreference(QFont.PreferNoHinting)
    return f


class App:
    def __init__(self, qt):
        self.qt = qt
        self.cfg = load_config()
        qt.setFont(text_font())
        qt.setStyleSheet(style_sheet(self.cfg, HOME))
        self.tray = QSystemTrayIcon(make_icon())
        self.tray.setToolTip("바탕화면 달력")
        self.tray.activated.connect(self._tray)
        self._open()
        self.tray.show()
        # 탐색기가 다시 시작되면 새 바탕화면에 다시 붙이고, 창까지 없어졌으면 다시 만든다
        self.watch = QTimer(interval=3000)
        self.watch.timeout.connect(self._check)
        self.watch.start()
        # 바탕화면이 앞으로 나온 뒤에 자리를 잡아야 하므로 조금 있다가 한다
        self.settle = QTimer(interval=80, singleShot=True)
        self.settle.timeout.connect(lambda: self.win.settle())
        self.hook = winpin.on_foreground_change(self.settle.start)

    def _open(self):
        self.win = CalendarWindow(self.cfg)
        self.win.show()
        self.hwnd = int(self.win.winId())

    def _check(self):
        if not winpin.is_window(self.hwnd):
            self.win.tick_timer.stop()
            self.win.team_timer.stop()
            self._open()
        elif not winpin.is_pinned(self.hwnd):
            winpin.pin(self.hwnd)

    def _tray(self, reason):
        if reason == QSystemTrayIcon.Context:
            self.win.activateWindow()
            self.win._popup(self.win.build_menu(tray=True))
        elif reason == QSystemTrayIcon.Trigger:
            self.win.front(not self.win.up)
        elif reason == QSystemTrayIcon.DoubleClick:
            self.win.open_day(date.today(), listing=self.win.events_on)


def use_korean(qt):
    """글자 칸의 오른쪽 클릭 메뉴처럼 Qt가 만드는 글을 한글로 바꾼다."""
    t = QTranslator(qt)
    if t.load("qtbase_ko", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        qt.installTranslator(t)


def main():
    qt = QApplication(sys.argv)
    use_korean(qt)
    qt.setQuitOnLastWindowClosed(False)
    qt.setWindowIcon(make_icon())
    os.makedirs(HOME, exist_ok=True)
    lock = QLockFile(os.path.join(HOME, "running.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(20_000 if release.UPDATED in sys.argv else 100):       # 예전 달력이 다 꺼질 때까지 기다린다
        QMessageBox.information(None, "바탕화면 달력", "이미 실행 중입니다. 작업 표시줄 오른쪽 아이콘을 확인하세요.")
        return 0
    try:
        app = App(qt)
    except StoreError as e:
        QMessageBox.critical(None, "바탕화면 달력", str(e))
        return 1
    qt._app = app
    qt.aboutToQuit.connect(release.quitting.set)
    QTimer.singleShot(10_000, release.clean)
    return qt.exec()


if __name__ == "__main__":
    sys.exit(main())
