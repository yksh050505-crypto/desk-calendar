"""밝은 보드 디자인: 색, 창 스타일, 달력 화면 그리기."""
import os
from datetime import datetime, timedelta
from math import cos, radians, sin

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImageReader, QPainter, QPainterPath, QPen, QPixmap

from holidays_kr import holiday_name
from model import phase

WEEK = "월화수목금토일"
# 메뉴에서 고르는 바탕색. 나머지 색은 모두 바탕색에서 계산한다
BACKDROPS = {
    "fog": ("안개 회색", "#c8d1de"), "sky": ("하늘", "#bdd1e8"), "sage": ("연한 녹색", "#c2d3c7"),
    "lilac": ("연한 보라", "#cec8e2"), "slate": ("먹회색", "#38425a"), "dark": ("짙은 남색", "#1b2130"),
    "white": ("흰색", "#ffffff"),
    # 아래 다섯은 그림. 색은 그림과 어울리는 글자색·창 색을 만드는 데 쓴다
    "runway": ("새벽 활주로", "#101a2c"), "clouds": ("구름 위", "#dbe7f2"), "mountain": ("겨울 산", "#e6eaee"),
    "hanji": ("한지", "#f3ecdd"), "sea": ("밤바다", "#0c1626"),
}
PICTURES = ("runway", "clouds", "mountain", "hanji", "sea")
# 근무 이름의 첫 글자 -> (밝은 바탕, 밝은 글자, 어두운 바탕, 어두운 글자)
SHIFT = {
    "주": ("#ffb81c", "#2e1f00", "#ffc53d", "#2e1f00"), "야": ("#5527d6", "#ffffff", "#7a58ea", "#ffffff"),
    "비": ("#626c7c", "#ffffff", "#aab4c5", "#1d2330"), "휴": ("#0c7d4b", "#ffffff", "#34c27e", "#06281a"),
    "당": ("#c2410c", "#ffffff", "#f2764a", "#2b0d02"), "연": ("#c02672", "#ffffff", "#f07ab8", "#33061f"),
    "오": ("#0073a8", "#ffffff", "#4cc9f0", "#04222e"),
}


def _ring(corner):
    """(반지름, 각도) 묶음을 45도씩 여덟 번 돌려 이은 닫힌 선."""
    pts = [(12 + r * cos(radians(a + k * 45)), 12 + r * sin(radians(a + k * 45))) for k in range(8) for r, a in corner]
    return pts + pts[:1]


ICONS = {   # 24x24 좌표의 꺾은선
    "prev": [[(15, 5), (8, 12), (15, 19)]], "next": [[(9, 5), (16, 12), (9, 19)]],
    "add": [[(12, 5), (12, 19)], [(5, 12), (19, 12)]],
    "calendar": [[(4, 6), (20, 6), (20, 20), (4, 20), (4, 6)], [(4, 11), (20, 11)], [(8, 3), (8, 6)], [(16, 3), (16, 6)]],
    "menu": [_ring([(9.5, -8), (9.5, 8), (7, 14), (7, 31)]), _ring([(3, 0), (3, 22.5)])],     # 톱니바퀴
    "close": [[(7, 7), (17, 17)], [(17, 7), (7, 17)]],
    "search": [[(15, 10), (13.5, 13.5), (10, 15), (6.5, 13.5), (5, 10), (6.5, 6.5), (10, 5), (13.5, 6.5), (15, 10)],
               [(13.7, 13.7), (20, 20)]],
    "filter": [[(4, 5), (20, 5), (14, 12.5), (14, 19), (10, 17), (10, 12.5), (4, 5)]],
    "side": [[(4, 5), (20, 5), (20, 19), (4, 19), (4, 5)], [(14, 5), (14, 19)]],
    "hide": [[(6, 5), (13, 12), (6, 19)], [(12, 5), (19, 12), (12, 19)]],
}
MAX_CLEAR = 90      # 더 투명하면 윈도가 클릭을 뒤쪽 창으로 넘긴다
DONE_BOX, DONE_TEXT = 0.6, 0.9      # 끝낸 일의 칸과 글자를 흐리게 하는 정도
GLASS = 25          # 이보다 투명하면 어두운 유리에 흰 글자로 바꾼다
VIEWS = {"month": "월", "week": "주", "day": "일"}
PAST_ROWS = 3       # 지난 일을 한 번에 보여 주는 줄 수


def picture_file(name):
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "pictures", name + ".jpg")


def picture(name, size):
    """size를 꽉 채우게 줄이고 아래쪽 가운데를 맞춰 자른 배경 그림."""
    r = QImageReader(picture_file(name))
    full = r.size().scaled(size, Qt.KeepAspectRatioByExpanding)
    r.setScaledSize(full)
    return QPixmap.fromImage(r.read()).copy((full.width() - size.width()) // 2, full.height() - size.height(),
                                            size.width(), size.height())


def glassy(cfg):
    """바탕색이 많이 비쳐 어두운 유리로 그릴 때. 그림은 유리로 바꾸지 않는다."""
    return cfg["clear"] > GLASS and cfg["theme"] not in PICTURES


def theme(cfg):
    """설정의 바탕(이름 또는 #색)으로 화면 전체 색을 만든다."""
    name = cfg["theme"]
    bg = name if name.startswith("#") else BACKDROPS.get(name, BACKDROPS["fog"])[1]
    dark = on_color(bg) == QColor("#ffffff")
    text = "#f3f5fa" if dark else "#1a2130"
    accent = "#7ea2ff" if dark else "#1f4fd8"
    tone = lambda t: mix(bg, text, t).name()
    return dict(
        bg=bg, dark=dark, text=text, side=tone(0.07), weekend=tone(0.06), hover=tone(0.09),
        line=tone(0.26), faint=tone(0.15), dim=mix(text, bg, 0.14).name(),
        field=mix(bg, "#ffffff", 0.07 if dark else 0.6).name(), today=mix(bg, accent, 0.14).name(),
        accent=accent, accent_hi=mix(accent, text, 0.18).name(),
        on_accent="#0d1530" if dark else "#ffffff",
        red="#ffb3ad" if dark else "#8f1510", blue="#a9c4ff" if dark else "#143494",
        mine="#5fd6a3" if dark else "#127350", team="#7ea2ff" if dark else "#1f4fd8")


def stand_back(ink, back):
    """ink를 옅게 섞은 바탕. 그 위에 ink로 쓴 글자가 읽히는 데까지만 섞는다."""
    for step in range(12, -1, -1):
        out = mix(back, ink, step / 100)
        a, b = sorted((light(out), light(ink)))
        if (b + 0.05) / (a + 0.05) >= 4.5:
            break
    return out.name()


def sheet(cfg):
    """설정·입력 창의 색. 고른 바탕색을 아주 옅게 띤 종이 위에 흰 판을 얹는다."""
    c = theme(cfg)
    back, text, dark = c["bg"], c["text"], c["dark"]
    bg = mix(back, "#0d111a", 0.76) if dark else mix(mix(back, "#ffffff", 0.78), text, 0.025)
    panel = mix(bg, "#ffffff", 0.07).name() if dark else "#ffffff"
    side = mix(mix(bg, back, 0.35), text, 0.03).name()
    tone = lambda t: mix(panel, text, t).name()
    return {**c, "bg": bg.name(), "panel": panel, "field": panel, "side": side,
            "picked": mix(side, "#ffffff", 0.12).name() if dark else panel,
            "hover": tone(0.05), "faint": tone(0.09), "line": tone(0.2),
            "dim": stand_out(tone(0.64), panel if dark else bg, text, 4.6).name(),
            "today": stand_back(c["accent"], panel)}


def scene(cfg):
    """달력 자체에 쓰는 색. 많이 비치면 고른 바탕색을 살짝 띤 어두운 유리가 된다."""
    c = theme(cfg)
    if not glassy(cfg):
        return c
    return {**theme({**cfg, "theme": mix("#070a11", c["bg"], 0.06).name()}), "dim": "#dde3ee",
            "red": "#ff9f97", "blue": "#a9c8ff", "line": "#8a93a6", "faint": "#5d6678"}


def mix(a, b, t):
    """a에 b를 t만큼 섞은 불투명한 색."""
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * t) for x, y in
                    zip((a.red(), a.green(), a.blue()), (b.red(), b.green(), b.blue()))))


def on_color(color):
    """그 색 위에서 잘 읽히는 글자색."""
    q = QColor(color)
    light = 0.299 * q.red() + 0.587 * q.green() + 0.114 * q.blue()
    return QColor("#1d2330" if light > 150 else "#ffffff")


def shift_name(name):
    """한 글자로 적은 근무를 풀어 쓴다."""
    return {"주": "주간", "야": "야간", "비": "비번", "휴": "휴무", "오": "오후", "당": "당직", "연": "연차"}.get(name, name)


def event_colors(ev, c):
    """(바탕, 글자). 팀은 진하게, 개인은 연하게."""
    base = ev.color or (c["team"] if ev.team else c["mine"])
    if ev.team:
        return QColor(base), on_color(base)
    # 회색 바탕에 섞으면 탁해지므로 밝은 바탕에서는 흰색에 섞어 맑게 띄운다
    return mix(c["bg"] if c["dark"] else "#ffffff", base, 0.3 if c["dark"] else 0.13), \
        QColor(c["text"])


def light(color):
    """눈에 보이는 밝기 (0~1)."""
    q = QColor(color)
    return sum(k * (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
               for k, v in ((0.2126, q.redF()), (0.7152, q.greenF()), (0.0722, q.blueF())))


def stand_out(color, back, text, need):
    """back 위에서 밝기 차이가 need배가 될 때까지 글자색 쪽으로 옮긴 color."""
    for step in range(21):
        out = mix(color, text, step / 20)
        a, b = sorted((light(out), light(back)))
        if (b + 0.05) / (a + 0.05) >= need:
            break
    return out


def mark_edge(base, c):
    """체크 칸 테두리."""
    return stand_out(base, c["side"], c["text"], 3.1)


def pill_edge(ev, c):
    """일정 칸 테두리. 칸과 같은 색 계열로 옅게 두른다."""
    fill, _ = event_colors(ev, c)
    backs = c["bg"], c["weekend"], c["today"]
    back = (max if c["dark"] else min)(backs, key=light)       # 가장 묻히기 쉬운 바탕
    return stand_out(mix(fill, ev.color or c["mine"], 0.45), back, c["text"], 1.4)


def style_sheet(cfg, home):
    """입력 창·설정 창·메뉴에 쓰는 스타일."""
    c = sheet(cfg)
    # 스타일을 바꾸면 화살표와 체크 표시가 사라져 그림으로 넣어야 한다
    art = {}
    for name, lines, color in (("down", [[(6, 9), (12, 15), (18, 9)]], c["dim"]),
                               ("up", [[(6, 15), (12, 9), (18, 15)]], c["dim"]),
                               ("check", [[(5, 12), (10, 17), (19, 7)]], c["on_accent"])):
        pm = QPixmap(48, 48)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        draw_icon(p, QRectF(0, 0, 48, 48), lines, color, 48, 2.6)
        p.end()
        art[name] = os.path.join(home, f"{name}_{cfg['theme'].lstrip('#')}.png").replace("\\", "/")
        pm.save(art[name])
    return """
* { font-family: "Malgun Gothic"; font-size: 13px; color: %(text)s; }
QDialog, QMessageBox { background: %(bg)s; }
QLabel { background: transparent; }
QLabel[role="title"] { font-size: 20px; font-weight: 600; }
QFrame#panel { background: %(panel)s; border: 1px solid %(faint)s; border-radius: 10px; }
QFrame#track { background: %(faint)s; border-radius: 8px; }
QFrame#track QPushButton { background: transparent; border: 0; border-radius: 6px; padding: 5px 14px; min-height: 18px; margin: 2px; color: %(dim)s; }
QFrame#track QPushButton:checked { background: %(panel)s; color: %(text)s; font-weight: 600; }
QFrame#track QPushButton:focus { border: 1px solid %(accent)s; padding: 4px 13px; }
QLabel[role="section"] { font-size: 14px; font-weight: 700; margin-top: 10px; }
QLabel[role="dim"] { color: %(dim)s; }
QLabel[role="red"] { color: %(red)s; }
QLabel[role="small"] { color: %(dim)s; font-size: 12px; }
QLineEdit, QPlainTextEdit, QComboBox, QDateEdit, TimeBox, QSpinBox {
  background: %(field)s; border: 1px solid %(line)s; border-radius: 7px; padding: 6px 9px;
  min-height: 20px; selection-background-color: %(accent)s; selection-color: %(on_accent)s; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateEdit:focus, TimeBox:focus,
QSpinBox:focus { border: 1px solid %(accent)s; }
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, TimeBox:disabled {
  color: %(dim)s; background: %(hover)s; }
QComboBox QLineEdit { border: 0; padding: 0; background: transparent; }
QComboBox::drop-down, QDateEdit::drop-down { border: 0; width: 26px; }
QComboBox::down-arrow, QDateEdit::down-arrow { image: url("%(down)s"); width: 14px; height: 14px; }
TimeBox::up-button, QSpinBox::up-button, TimeBox::down-button, QSpinBox::down-button {
  border: 0; width: 20px; background: transparent; }
TimeBox::up-arrow, QSpinBox::up-arrow { image: url("%(up)s"); width: 11px; height: 11px; }
TimeBox::down-arrow, QSpinBox::down-arrow { image: url("%(down)s"); width: 11px; height: 11px; }
QComboBox QAbstractItemView { background: %(field)s; border: 1px solid %(line)s; outline: 0;
  selection-background-color: %(today)s; selection-color: %(text)s; }
QCheckBox, QRadioButton { spacing: 8px; background: transparent; }
QCheckBox:disabled, QRadioButton:disabled { color: %(dim)s; }
QCheckBox::indicator, QRadioButton::indicator { width: 16px; height: 16px;
  border: 1px solid %(dim)s; background: %(field)s; }
QCheckBox::indicator { border-radius: 5px; }
QRadioButton::indicator { border-radius: 9px; }
QCheckBox::indicator:checked { background: %(accent)s; border-color: %(accent)s; image: url("%(check)s"); }
QRadioButton::indicator:checked { border: 5px solid %(accent)s; width: 8px; height: 8px; }
QCheckBox::indicator:focus, QRadioButton::indicator:focus { border-color: %(accent)s; }
QPushButton { background: %(field)s; border: 1px solid %(line)s; border-radius: 8px;
  padding: 7px 15px; min-height: 20px; }
QPushButton:hover { background: %(hover)s; }
QPushButton:focus { border-color: %(accent)s; }
QPushButton[role="primary"] { background: %(accent)s; border-color: %(accent)s; color: %(on_accent)s;
  font-weight: 700; }
QPushButton[role="primary"]:hover { background: %(accent_hi)s; }
QPushButton[role="danger"] { color: %(red)s; }
QFrame#card { background: %(panel)s; border: 1px solid %(line)s; border-radius: 14px; }
QFrame#line { background: %(line)s; }
QFrame#thin { background: %(faint)s; }
QWidget#alarm { background: %(alarm)s; border-radius: 0; }
#alarm QFrame#page { background: #c8362c; }
#alarm QLabel, #alarm QPushButton { color: %(alarm_text)s; }
#alarm QFrame#line { background: %(alarm_line)s; }
#alarm QLabel[part="month"] { color: #ffffff; font-size: 13px; }
#alarm QLabel[part="day"] { color: #ffffff; font-family: "Bahnschrift", "Malgun Gothic"; font-size: 50px; font-weight: 600; }
#alarm QLabel[part="title"] { font-size: 18px; font-weight: 700; }
#alarm QLabel[part="time"] { color: %(alarm_dim)s; font-size: 13px; }
#alarm QLabel[part="gap"] { color: %(alarm_red)s; font-size: 13px; font-weight: 700; }
#alarm QPushButton { background: transparent; border: 1px solid transparent; border-radius: 3px; padding: 2px 8px; font-size: 13px; }
#alarm QPushButton#ok { color: %(alarm_red)s; font-weight: 700; }
#alarm QPushButton:hover { background: %(alarm_hover)s; }
#alarm QPushButton:focus { border-color: %(alarm_accent)s; }
QWidget#nav { background: %(side)s; }
QWidget#nav QPushButton { padding: 7px 10px; border: 0; border-radius: 8px; }
QWidget#nav QPushButton:checked { background: %(picked)s; font-weight: 600; }
QLabel[role="head"] { font-size: 18px; font-weight: 700; }
QLineEdit#quick { font-size: 18px; font-weight: 600; padding: 4px 0 8px 0; border: 0; border-radius: 0; border-bottom: 1px solid %(line)s; }
QLineEdit#quick:focus { border: 0; border-bottom: 2px solid %(accent)s; padding-bottom: 7px; }
QPushButton[role="chip"], QPushButton[role="seg"] {
  padding: 5px 11px; min-height: 18px; border-radius: 7px; background: %(hover)s; border: 1px solid transparent; }
TimeBox[off="true"], QLineEdit[off="true"] { color: %(dim)s; }
QPushButton[on="true"], QPushButton[role="seg"]:checked { background: %(today)s;
  border-color: %(today)s; color: %(accent)s; font-weight: 600; }
QPushButton[role="chip"]:hover { border-color: %(accent)s; }
QPushButton[role="flat"] { background: transparent; border: 0; padding: 4px 6px; color: %(dim)s; }
QPushButton[role="flat"]:hover { color: %(text)s; }
QPushButton[role="dot"] { background: transparent; border: 0; padding: 2px; min-height: 0; }
QPushButton[role="row"] { background: transparent; border: 1px solid transparent; padding: 4px 8px;
  text-align: left; border-radius: 7px; font-weight: 400; }
QPushButton[role="row"]:hover { background: %(hover)s; }
QPushButton[role="row"][on="true"], QPushButton[role="row"]:checked { background: %(today)s; }
QPushButton[role="row"]:checked { font-weight: 700; }
QPushButton:disabled { color: %(dim)s; background: %(hover)s; border-color: %(line)s; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QSlider::groove:horizontal { height: 4px; border-radius: 2px; background: %(line)s; }
QSlider::sub-page:horizontal { border-radius: 2px; background: %(accent)s; }
QSlider::handle:horizontal { width: 12px; height: 12px; margin: -6px 0; border-radius: 8px;
  border: 2px solid %(accent)s; background: %(bg)s; }
QListWidget::item { padding: 7px 4px; }
QListWidget::item:hover { background: %(hover)s; }
QListWidget::item:selected { background: %(today)s; color: %(text)s; }
QListWidget { background: %(bg)s; border: 0; border-top: 1px solid %(line)s;
  border-bottom: 1px solid %(line)s; outline: 0; }
QListWidget#found { background: transparent; border: 0; }
QMenu { background: %(panel)s; border: 1px solid %(line)s; padding: 6px; }
QMenu::item { padding: 7px 26px 7px 14px; border-radius: 6px; }
QMenu::item:selected { background: %(today)s; }
QLabel[role="menuhead"] { font-size: 14px; font-weight: 700; padding: 5px 14px 3px 8px; }
QLabel[role="menugroup"] { font-size: 11px; font-weight: 700; color: %(dim)s; padding: 4px 14px 2px 8px; }
QMenu::separator { height: 1px; background: %(line)s; margin: 5px 8px; }
QToolTip { background: %(field)s; color: %(text)s; border: 1px solid %(line)s; padding: 8px 10px; }
QCalendarWidget QWidget { background: %(bg)s; alternate-background-color: %(hover)s; }
QCalendarWidget QAbstractItemView { selection-background-color: %(accent)s;
  selection-color: %(on_accent)s; }
QCalendarWidget QToolButton { border: 0; border-radius: 6px; padding: 4px 8px; font-weight: 700; }
QCalendarWidget QToolButton:hover { background: %(today)s; }
QCalendarWidget QToolButton::menu-indicator { image: none; }
QScrollBar:vertical { width: 10px; background: transparent; }
QScrollBar::handle:vertical { background: %(line)s; border-radius: 4px; min-height: 24px; margin: 1px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
""" % {**c, **art, "alarm": theme(cfg)["bg"], **{f"alarm_{k}": v for k, v in theme(cfg).items()}}


def draw_icon(p, rect, lines, color, size=18, width=1.7):
    k = size / 24
    ox, oy = rect.center().x() - size / 2, rect.center().y() - size / 2
    path = QPainterPath()
    for line in lines:
        path.moveTo(ox + line[0][0] * k, oy + line[0][1] * k)
        for x, y in line[1:]:
            path.lineTo(ox + x * k, oy + y * k)
    p.setPen(QPen(QColor(color), width * size / 24 * 1.25, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)


def week_segments(days, items):
    """한 주의 일정을 [(시작 칸, 끝 칸, 줄, 일정)]으로. 여러 날 일정은 한 막대로 잇는다."""
    seg = {}
    for col, d in enumerate(days):
        for ev, start in items.get(d, []):
            key = (ev.id, start)
            if key in seg:
                seg[key][1] = col
            else:
                seg[key] = [col, col, ev]
    order = sorted(seg.values(), key=lambda s: (s[0] - s[1], s[2].time, not s[2].team, s[2].title))
    lanes, out = [], []
    for a, b, ev in order:
        lane = next((i for i, used in enumerate(lanes) if not used & set(range(a, b + 1))), len(lanes))
        if lane == len(lanes):
            lanes.append(set())
        lanes[lane] |= set(range(a, b + 1))
        out.append((a, b, lane, ev))
    return out


class BoardView:
    """CalendarWindow에 섞어 쓰는 배치·그리기. 데이터는 창이 갖고 있다."""
    pic = None, None        # (이름, 크기), 그 크기로 줄여 둔 배경 그림

    def u(self, n):
        return n * self.cfg["font"] / 10

    def side_width(self):
        return round(self.u(272)) if self.cfg["side"] else 0

    def min_size(self):
        return round(self.u(700)) + self.side_width(), round(self.u(600))

    def layout_rects(self):
        """누를 수 있는 곳 {이름: 영역}. 폭이 좁으면 글자를 빼고 그림만 남긴다."""
        u, main = self.u, self.width() - self.side_width()
        wide = main >= u(900)
        h, y = u(36), u(18)
        r = {}
        x = u(22) + self.metrics(24, True).horizontalAdvance("2026년 12월") + u(16)
        for name, w in (("prev", 38), ("today", 54), ("next", 38)):
            r[name] = QRectF(x, y, u(w), h)
            x += u(w)
        self.nav_end = x
        x = main - u(20)
        # 글자 있는 버튼은 그림 자리(34) + 글자 + 오른쪽 여백(13)
        fit = lambda label, bold=False: 47 + self.metrics(13, bold).horizontalAdvance(label) / u(1)
        parts = [("add", fit("일정 추가", True) if wide else 38), ("menu", 38), ("search", 38), ("filter", 78 if wide else 38)]
        if not self.cfg["side"]:
            parts.append(("side", fit("오늘 할 일") if wide else 38))
        for name, w in parts:
            x -= u(w)
            r[name] = QRectF(x, y, u(w), h)
            x -= u(8)
        for name in reversed(VIEWS):
            w = u(40 if wide else 34)
            x -= w
            r["v_" + name] = QRectF(x, y, w, h)
        self.msg_end = x
        if self.cfg["side"]:
            r["hide"] = QRectF(self.width() - u(98), y, u(80), h)
        return {k: v.toRect() for k, v in r.items()}

    def metrics(self, px, bold=False, num=False):
        return QFontMetrics(self.font_of(px, bold, num))

    def font_of(self, px, bold=False, num=False, strike=False):
        f = QFont("Malgun Gothic")
        if num:     # 숫자는 공항 안내판에 쓰는 DIN 계열
            f.setFamilies(["Bahnschrift", "Malgun Gothic"])
        f.setPixelSize(max(9, round(self.u(px))))
        f.setBold(bold)
        f.setStrikeOut(strike)
        return f

    def grid_top(self):
        return self.u(72 if self.cfg["view"] == "day" else 72 + 34)

    def cell(self, i):
        cols = min(7, len(self.grid))       # 일 보기는 한 칸이 전체를 쓴다
        w = (self.width() - self.side_width()) / cols
        h = (self.height() - self.grid_top()) / (len(self.grid) // cols)
        return QRectF(i % cols * w, self.grid_top() + i // cols * h, w, h)

    def input_rect(self):
        """오늘 할 일 칸 맨 아래의 한 줄 입력칸."""
        u, side = self.u, self.side_width()
        return QRectF(self.width() - side + u(20), self.height() - u(54), side - u(40), u(36))

    def hit(self, rect, kind, value=None):
        """누를 수 있는 자리를 적어 두고, 지금 마우스가 그 위에 있는지 돌려준다."""
        self.hits.append((QRectF(rect), kind, value))
        return self.hot == (kind, value)

    # ── 그리기 ──────────────────────────────────────────
    def paintEvent(self, _):
        self.c = c = scene(self.cfg)
        self.p = p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        clear = self.cfg["clear"]               # 유리는 끝까지 투명하게 해도 조금 어둡게 남아 흰 글자를 받친다
        pic = self.cfg["theme"] in PICTURES
        self.alpha = round(255 * (1 - clear * (0.4 if pic else 0.78 if clear > GLASS else 1) / 100))
        self.away = 0.7 if pic or glassy(self.cfg) else 0.55        # 이번 달이 아닌 날의 진하기
        self.hits, self.cut = [], []
        whole = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shape = QPainterPath()
        shape.addRoundedRect(whole, 14, 14)
        p.setClipPath(shape)
        side = self.side_width()
        main = self.width() - side
        if pic:
            key = self.cfg["theme"], self.size() * self.devicePixelRatioF()
            if self.pic[0] != key:
                self.pic = key, picture(*key)
            p.setOpacity(self.alpha / 255)
            p.drawPixmap(self.rect(), self.pic[1])
            p.setOpacity(1)
            self.alpha = round(self.alpha * 0.45)       # 그림 위에는 칸 색을 옅게 얹는다
        else:
            p.fillRect(QRectF(0, 0, main, self.height()), self.see(c["bg"]))
        if side:
            p.fillRect(QRectF(main, 0, side, self.height()), self.see(c["side"]))
        self._header(main)
        p.setPen(QPen(QColor(c["line"]), 1))
        p.drawLine(QPointF(0, self.u(72)), QPointF(main, self.u(72)))
        if self.cfg["view"] == "day":
            self._timeline(self.grid[0])
        else:
            self._weekdays()
            for i in range(0, len(self.grid), 7):
                self._week(i)
        if side:
            self._side(main, side)
        for name, r in self.rects.items():
            self.hit(r, name)
        if self.toast:
            self._toast(main)
        if self.dragging:
            self._ghost()
        p.setClipping(False)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(c["line"]), 1))
        p.drawPath(shape)
        if not self.cfg["lock"]:
            p.setPen(QPen(QColor(c["dim"]), 1.3))
            w, h = self.width(), self.height()
            for k in (6, 10):
                p.drawLine(QPointF(w - k - 4, h - 5), QPointF(w - 5, h - k - 4))
        p.end()

    def see(self, color):
        """투명도를 적용한 바탕색."""
        q = QColor(color)
        q.setAlpha(self.alpha)
        return q

    def text(self, rect, s, color, px=13, bold=False, num=False, align=Qt.AlignLeft, halo=True,
             strike=False, title=False):
        """바탕이 많이 비칠 때는 흰 글자에 그림자를 넣어 배경화면에 묻히지 않게 한다. 일정 제목은 잘리면 적어 둔다."""
        p = self.p
        f = self.font_of(px, bold, num, strike)
        p.setFont(f)
        full, s = s, QFontMetrics(f).elidedText(s, Qt.ElideRight, int(rect.width()) + 1)
        if title and s != full:
            self.cut.append((QRectF(rect), full))
        flags = align | Qt.AlignVCenter
        if halo and glassy(self.cfg):
            for d, a in ((2, 60), (1, 130)):
                p.setPen(QColor(0, 0, 0, a))
                for dx, dy in ((0, d), (d, d), (d, 0), (-d, d)):
                    p.drawText(rect.translated(dx, dy), flags, s)
        p.setPen(QColor(color))
        p.drawText(rect, flags, s)
        return min(rect.width(), QFontMetrics(f).horizontalAdvance(s))

    def _box(self, rect, fill, border=None, radius=8):
        self.p.setPen(QPen(QColor(border), 1) if border else Qt.NoPen)
        self.p.setBrush(QColor(fill))
        self.p.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)

    def _header(self, main):
        c, u, p = self.c, self.u, self.p
        r = self.rects = self.layout_rects()
        title, room = self.title_text(), r["prev"].left() - u(30)
        px = next((n for n in range(24, 13, -1) if self.metrics(n, True).horizontalAdvance(title) <= room), 13)
        self.text(QRectF(u(22), u(18), room, u(36)), title, c["text"], px, True)

        nav = QRectF(r["prev"]).united(QRectF(r["next"]))
        self._box(nav, c["field"], c["line"])
        for name in ("prev", "today", "next"):
            if self.hot == (name, None):
                self._box(QRectF(r[name]).adjusted(1, 1, -1, -1), c["hover"], radius=7)
        p.setPen(QPen(QColor(c["line"]), 1))
        for x in (r["today"].left(), r["next"].left()):
            p.drawLine(QPointF(x + 0.5, nav.top() + 1), QPointF(x + 0.5, nav.bottom() - 1))
        for name in ("prev", "next"):
            draw_icon(p, QRectF(r[name]), ICONS[name], c["text"], u(18))
        self.text(QRectF(r["today"]), "오늘", c["text"], align=Qt.AlignHCenter, halo=False)

        seg = QRectF(r["v_month"]).united(QRectF(r["v_day"]))
        self._box(seg, c["field"], c["line"])
        for name, label in VIEWS.items():
            box, on = QRectF(r["v_" + name]), self.cfg["view"] == name
            if on or self.hot == ("v_" + name, None):
                self._box(box.adjusted(1, 1, -1, -1), c["accent"] if on else c["hover"], radius=7)
            self.text(box, label, c["on_accent" if on else "text"], 13, on, align=Qt.AlignHCenter, halo=False)

        for name in ("menu", "search", "filter", "side"):
            if name in r:
                self._box(r[name], c["hover"] if self.hot == (name, None) else c["field"], c["line"])
        for name in ("menu", "search"):
            draw_icon(p, QRectF(r[name]), ICONS[name], c["text"], u(18))
        on = self.filter_label() != "필터"       # 숨긴 것이 있으면 눈에 띄게
        if on:
            self._box(r["filter"], c["today"], c["accent"])
        self._icon_label(r["filter"], "filter", self.filter_label(), c["text"], on)
        if "side" in r:
            self._icon_label(r["side"], "side", "오늘 할 일", c["text"])
        self._box(r["add"], c["accent_hi"] if self.hot == ("add", None) else c["accent"])
        self._icon_label(r["add"], "add", "일정 추가", c["on_accent"], True)

        self.msg_rect = QRectF(self.nav_end + u(14), nav.top(), self.msg_end - self.nav_end - u(20), nav.height())
        lost = self.mine_msg or self.team and not self.team_ok
        if (self.mine_msg or self.team) and self.msg_rect.width() > u(100):
            self.text(self.msg_rect, self.mine_msg or self.team_msg, c["red"] if lost else c["dim"], 12)
        elif lost:    # 좁아서 글을 못 넣어도 끊긴 것은 보이게
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c["red"]))
            p.drawEllipse(QPointF(r["menu"].right() - 3, r["menu"].top() + 3), 4.5, 4.5)

    def _icon_label(self, rect, icon, label, color, bold=False):
        u, rect = self.u, QRectF(rect)
        if rect.width() < u(60):
            draw_icon(self.p, rect, ICONS[icon], color, u(18))
            return
        draw_icon(self.p, QRectF(rect.left() + u(10), rect.top(), u(18), rect.height()),
                  ICONS[icon], color, u(17))
        self.text(rect.adjusted(u(34), 0, -u(6), 0), label, color, 13, bold, halo=False)

    def _weekdays(self):
        c, u = self.c, self.u
        for i in range(7):
            cell, day = self.cell(i), self.grid[i].weekday()
            self.text(QRectF(cell.x() + u(11), u(72), u(40), u(34)), WEEK[day],
                      c["red"] if day == 6 else c["blue"] if day == 5 else c["dim"])

    def _week(self, first):
        c, u, p = self.c, self.u, self.p
        days = self.grid[first:first + 7]
        for i, d in enumerate(days):
            self._day(self.cell(first + i), d, i)

        # 날짜 줄 아래에 들어가는 만큼만 그리고 나머지는 '+n건'
        cell, week = self.cell(first), self.cfg["view"] == "week"
        # 주 보기는 칸이 길어서 시간을 일정 위에 따로 적고 제목에 폭을 다 준다
        head = u(18) if week else 0
        top, row = cell.y() + u(42), u(26) + head + (u(4) if week else 0)
        fits = max(1, int((cell.bottom() - u(3) - top) // row))
        segs = week_segments(days, {d: self.shown_on(d) for d in days})
        lanes = max((s[2] for s in segs), default=-1) + 1
        shown = lanes if lanes <= fits else fits - 1
        hidden = [0] * 7
        for a, b, lane, ev in segs:
            if lane >= shown:
                for i in range(a, b + 1):
                    hidden[i] += 1
                continue
            box = QRectF(a * cell.width() + u(6), top + lane * row + head, (b - a + 1) * cell.width() - u(12), u(23))
            p.setOpacity(1 if week or any(x.month == self.month for x in days[a:b + 1]) else self.away)
            start = next(s for e, s in self.events_on(days[a]) if e.id == ev.id)
            # 끝낸 일은 하루짜리면 그날, 여러 날이면 마지막 날까지 끝냈을 때 지운다
            if week:
                self.text(QRectF(box.x() + u(4), box.y() - head, box.width(), head), ev.clock or "종일", c["dim"], 11, num=True)
            self.pill(box, ev, self.is_done(ev, days[b]), clock="" if week else ev.time, hot=bool(self.hot and self.hot[0] == "event" and self.hot[1][:2] == (ev.id, start)))
            for i in range(a, b + 1):
                part = QRectF(i * cell.width(), box.y() - head, cell.width(), box.height() + head)
                self.hit(part & box.adjusted(0, -head, 0, 0), "event", (ev.id, start, days[i]))
            p.setOpacity(1)
        for i, n in enumerate(hidden):
            if n:
                more = QRectF(i * cell.width() + u(6), top + shown * row, u(56), u(23))
                if self.hit(more, "more", days[i]):
                    self._box(more, c["hover"], c["line"], u(6))
                self.text(more.adjusted(u(8), 0, 0, 0), f"+{n}건", c["dim"], 12)

    def _timeline(self, d):
        """일 보기. 위에는 종일 일정, 아래에는 시간표."""
        c, u, p, cell = self.c, self.u, self.p, self.cell(0)
        left, right = u(64), cell.right() - u(12)
        items = self.shown_on(d)
        whole = [x for x in items if not x[0].time or x[0].span]
        timed = [x for x in items if x not in whole]

        def put(box, ev, start, clock):
            key = (ev.id, start, d)
            self.pill(box, ev, self.is_done(ev, d), self.hit(box, "event", key), clock)
            p.setOpacity(1)

        # 종일 줄. 너무 많으면 시간표가 밀리지 않게 '+n건'으로 줄인다
        shown = len(whole) if len(whole) <= 5 else 4
        top = cell.y() + u(12) + u(26) * max(1, shown + (shown < len(whole)))
        band = QRectF(0, cell.y(), cell.width(), top - cell.y())
        if self.hit(band, "day", d):
            p.fillRect(band, self.see(c["hover"]))
        self.text(QRectF(u(14), cell.y() + u(6), u(46), u(23)), "종일", c["dim"], 12)
        edge, shift = right, "shift" not in self.hidden_kinds() and self.shift(d)
        if shift:
            edge = self.chip(right, cell.y() + u(7), shift, u(120)) - u(8)
            box = QRectF(edge + u(8), cell.y() + u(7), right - edge - u(8), u(22))
            if self.hit(box, "shift", d):
                p.setPen(QPen(QColor(c["text"]), 1.2))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(box, u(5), u(5))
        hol = holiday_name(d)
        if hol:
            w = self.metrics(12).horizontalAdvance(hol) + 2
            self.text(QRectF(edge - w, cell.y() + u(6), w, u(23)), hol, c["red"], 12)
            edge -= w + u(8)
        for i, (ev, start) in enumerate(whole[:shown]):
            put(QRectF(left, cell.y() + u(6) + i * u(26), edge - left, u(23)), ev, start, ev.time)
        if shown < len(whole):
            more = QRectF(left, cell.y() + u(6) + shown * u(26), u(56), u(23))
            if self.hit(more, "more", d):
                self._box(more, c["hover"], c["line"], u(6))
            self.text(more.adjusted(u(8), 0, 0, 0), f"+{len(whole) - shown}건", c["dim"], 12)

        # 시간표. 보통 8시~22시, 더 이르거나 늦은 일정이 있으면 그만큼 늘린다
        minute = lambda s: int(s[:2]) * 60 + int(s[3:])
        spans = []
        for ev, start in timed:
            a = minute(ev.time)
            b = minute(ev.finish) if ev.finish else a
            spans.append((a, b if b >= a else 1440, ev, start))     # 다음 날로 넘어가면 자정까지
        lo = min([8] + [a // 60 for a, *_ in spans])
        hi = max([22] + [min(24, max(a // 60 + 1, -(-b // 60))) for a, b, *_ in spans])
        hour = (cell.bottom() - top) / (hi - lo)
        for t in range(lo, hi):
            slot = QRectF(0, top + (t - lo) * hour, cell.width(), hour)
            if self.hit(slot, "slot", (d, f"{t:02}:00")):
                p.fillRect(slot, self.see(c["hover"]))
            p.setPen(QPen(QColor(c["line" if t == lo else "faint"]), 1))
            p.drawLine(slot.topLeft(), slot.topRight())
            self.text(QRectF(u(14), slot.y(), u(46), min(hour, u(24))), f"{t:02}:00", c["dim"], 12, num=True)

        # 겹치는 일정은 옆으로 나란히 놓는다
        tall, groups, end = u(23), [], -1
        for a, b, ev, start in spans:
            y = min(top + (a / 60 - lo) * hour + 1, cell.bottom() - tall - 2)
            bottom = max(y + tall, top + (b / 60 - lo) * hour - 1)
            if y >= end:
                groups.append([])
            lanes = groups[-1]
            lane = next((x for x in lanes if x[-1][1] <= y), None)
            if lane is None:
                lanes.append(lane := [])
            lane.append((y, bottom, ev, start))
            end = bottom if y >= end else max(end, bottom)
        for lanes in groups:
            w = (right - left) / len(lanes)
            for i, lane in enumerate(lanes):
                for y, bottom, ev, start in lane:
                    put(QRectF(left + i * w, y, w - u(4), bottom - y), ev, start, ev.clock)

    def pill(self, box, ev, done=False, hot=False, clock=""):
        u = self.u
        fill, ink = event_colors(ev, self.c)
        clear = self.p.opacity()
        if done:
            self.p.setOpacity(clear * DONE_BOX)
        self._box(box, fill, self.c["text"] if hot else None if ev.team else pill_edge(ev, self.c), radius=u(6))
        inner = box.adjusted(u(8), 0, -u(8), 0)
        inner.setHeight(min(inner.height(), u(23)))     # 긴 상자에서도 글은 맨 위에
        if not ev.team:     # 개인 일정은 왼쪽 띠로 색을 보여 준다
            self._box(QRectF(box.x() + u(4), box.y() + u(4), u(4), box.height() - u(8)),
                      ev.color or self.c["mine"], radius=u(2))
            inner.setLeft(box.x() + u(13))
        if done:
            self.p.setOpacity(clear * DONE_TEXT)
        w = self.metrics(12, num=True).horizontalAdvance(clock) + 2
        if clock and inner.width() > w + u(50):
            self.text(QRectF(inner.right() - w, inner.y(), w, inner.height()), clock, ink, 12,
                      num=True, align=Qt.AlignRight, halo=False)
            inner.setRight(inner.right() - w - u(5))
        self.text(inner, ev.title, ink, 13, bold=not done, halo=False, strike=done, title=True)

    def _day(self, cell, d, col):
        c, u, p = self.c, self.u, self.p
        inside = d.month == self.month or self.cfg["view"] == "week"
        hot = self.hit(cell, "day", d)
        tint = c["today"] if d == self.today or (self.dragging and self.drop == d) else c["hover"] if hot \
            else c["weekend"] if d.weekday() > 4 else None
        if self.sweep and min(self.sweep) <= d <= max(self.sweep):
            tint = mix(c["bg"], c["accent"], 0.3)       # 끌어서 고르는 중인 기간
        if tint:
            p.fillRect(cell, self.see(tint))
        p.setPen(QPen(QColor(c["line"]), 1))
        p.drawLine(cell.topLeft(), cell.topRight())
        if col:
            p.setPen(QPen(QColor(c["faint"]), 1))
            p.drawLine(cell.topLeft(), cell.bottomLeft())
        if d == self.picked:        # 오른쪽 칸에 띄운 날
            p.setPen(QPen(QColor(c["accent"]), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(cell.adjusted(2, 2, -2, -2), u(5), u(5))

        p.setOpacity(1 if inside else self.away)
        hol = holiday_name(d) or next((ev.title for ev, _ in self.events_on(d) if ev.holiday), "")
        color = c["red"] if hol or d.weekday() == 6 else c["blue"] if d.weekday() == 5 else c["text"]
        num = QRectF(cell.x() + u(11), cell.y() + u(8), u(24), u(26))
        w = self.metrics(18, d == self.today, True).horizontalAdvance(str(d.day))
        if d == self.today:
            self._box(QRectF(cell.x() + u(7), num.y(), w + u(14), num.height()), c["accent"], radius=u(7))
            self.text(num.translated(u(3), 0), str(d.day), c["on_accent"], 18, True, True, halo=False)
            w += u(9)
        else:
            self.text(num, str(d.day), color, 18, num=True)
        right = cell.right() - u(8)
        shift = "shift" not in self.hidden_kinds() and self.shift(d)
        if shift:
            edge = right
            right = self.chip(right, cell.y() + u(10), shift, cell.width() * 0.42) - u(6)
            box = QRectF(right + u(6), cell.y() + u(10), edge - right - u(6), u(22))
            if self.hit(box, "shift", d):
                self.p.setPen(QPen(QColor(c["text"]), 1.2))
                self.p.setBrush(Qt.NoBrush)
                self.p.drawRoundedRect(box, u(5), u(5))
        left = num.x() + w + u(7)
        if hol and right - left > u(20):
            self.text(QRectF(left, num.y(), right - left, num.height()), hol, c["red"], 12)
        p.setOpacity(1)

    def chip(self, right, y, name, room=999):
        """근무 표시. 왼쪽 끝 위치를 돌려준다."""
        u = self.u
        colors = SHIFT.get(name[0], SHIFT["비"])[2 if self.c["dark"] else 0:][:2]
        w = min(room, self.metrics(12, True).horizontalAdvance(name) + u(15))
        box = QRectF(right - w, y, w, u(22))
        self._box(box, colors[0], radius=u(5))
        self.text(box.adjusted(u(4), 0, -u(4), 0), name, colors[1], 12, True, align=Qt.AlignHCenter,
                  halo=False)
        return box.x()

    def _side(self, x, width):
        """오늘(또는 누른 날짜) 할 일과 그 다음 날. 네모를 누르면 끝낸 일이 되고, 맨 아래에 적으면 바로 들어간다."""
        c, u, p = self.c, self.u, self.p
        p.setPen(QPen(QColor(c["line"]), 1))
        p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        left, w = x + u(20), width - u(40)
        self.text(QRectF(left, u(18), u(140), u(36)), self.side_title(), c["text"], 14, True)
        hide = QRectF(self.rects["hide"])
        if self.hot == ("hide", None):
            self._box(hide, c["hover"])
        self.text(hide.adjusted(u(8), 0, -u(24), 0), "숨기기", c["dim"], align=Qt.AlignRight)
        draw_icon(p, QRectF(hide.right() - u(21), hide.y(), u(16), hide.height()), ICONS["hide"],
                  c["dim"], u(14))

        d = self.side_day()
        y = u(70)
        n = self.text(QRectF(left, y, u(80), u(44)), str(d.day), c["text"], 42, num=True)
        self.text(QRectF(left + n + u(12), y - u(1), u(100), u(22)),
                  f"{d.month}월 {WEEK[d.weekday()]}요일", c["text"], 13)
        if self.shift(d):
            name = self.shift(d)
            cw = self.metrics(12, True).horizontalAdvance(name) + u(15)
            self.chip(left + n + u(12) + cw, y + u(22), name)
        items = self.events_on(d)
        done = sum(self.is_done(ev, d) for ev, _ in items)
        if done:
            tx = left + n + u(12) + (cw + u(8) if self.shift(d) else 0)
            self.text(QRectF(tx, y + u(22), left + w - tx, u(22)), f"{len(items)}개 중 {done}개 끝냄", c["dim"], 12)
        y += u(54)
        if items:
            self._box(QRectF(left, y, w, u(4)), c["faint"], radius=u(2))
            if done:
                self._box(QRectF(left, y, max(u(6), w * done / len(items)), u(4)), c["mine"], radius=u(2))
        y += u(12)
        if d == self.today:
            y = self._soon(items, left, y, w)

        bottom = self.input_rect().y() - u(8)
        preview = self.preview()
        if preview:
            bottom -= u(24)
            self.text(QRectF(left, bottom + u(4), w, u(22)), preview, c["blue"], 12, True)
        tomorrow = d + timedelta(days=1)
        reserve = u(46)         # 내일 한 줄
        past = self.overdue() if d == self.today else []
        shown = min(PAST_ROWS, len(past))
        if past:
            reserve += u(46) + u(26) * shown
        if self.unfolded and y + sum(map(self._row, items)) > bottom - reserve:     # 펼치면 아래 칸 자리까지 쓴다
            y = self._agenda(items, d, left, y, w, bottom - u(24), "")
            self._link(QRectF(left, y, w, u(20)), "접기", "fold")
            return
        y = self._agenda(items, d, left, y, w, bottom - reserve,
                         "오늘은 일정이 없습니다." if d == self.today else "일정이 없습니다.")
        y += u(8)
        if past:
            p.setPen(QPen(QColor(c["line"]), 1))
            p.drawLine(QPointF(left, y), QPointF(left + w, y))
            y += u(8)
            self.text(QRectF(left, y, w, u(24)), f"지난 일 {len(past)}", c["text"], 13, True)
            if any(not self.is_done(ev, day) for ev, _, day in past):
                self._link(QRectF(left, y + u(2), w, u(20)), "모두 오늘로", "bring", right=True)
            y += u(25)
            for ev, start, day in past[:shown]:
                self._past(ev, start, day, left, y, w)
                y += u(26)
            y += u(6)
        p.setPen(QPen(QColor(c["line"]), 1))
        p.drawLine(QPointF(left, y), QPointF(left + w, y))
        y += u(6)
        self._next(tomorrow, left, y, w)

    def _link(self, rect, s, kind, right=False):
        """글자만 있는 작은 단추."""
        c, u = self.c, self.u
        wide = self.metrics(12, True).horizontalAdvance(s) + 2
        r = QRectF(rect.right() - wide if right else rect.x(), rect.y(), wide, rect.height())
        box = r.adjusted(-u(8), 0, u(8), 0)
        if self.hit(box, kind):
            self._box(box, c["hover"], radius=u(6))
        self.text(r, s, c["blue"], 12, True)

    def _soon(self, items, left, y, w):
        """다음 일정과 남은 시간 한 줄. 체크해도 아래 줄이 움직이지 않게, 시간을 정한 일정이 있으면 늘 자리를 둔다."""
        c, u, now = self.c, self.u, datetime.now()
        timed = [(phase(ev, now), ev) for ev, _ in items]
        if not any(k for k, _ in timed):
            return y
        left_over = [(k, ev) for k, ev in timed if k in ("next", "now") and not self.is_done(ev, self.today)]
        kind, ev = min(left_over, key=lambda x: (x[0] == "now", x[1].time), default=("", None))
        row = QRectF(left, y - u(2), w, u(22))
        if not ev:
            self.text(row, "오늘 남은 약속이 없습니다", c["dim"], 12)
            return y + u(26)
        until = ev.time if kind == "next" else ev.finish
        mins = 0
        if until:
            mins = int(until[:2]) * 60 + int(until[3:]) - now.hour * 60 - now.minute
            mins += 1440 if mins < 0 else 0
        gap = " ".join(filter(None, [f"{mins // 60}시간" if mins >= 60 else "", f"{mins % 60}분" if mins % 60 else ""]))
        gap = gap and gap + (" 뒤" if kind == "next" else " 남음")
        wide = self.metrics(12, True).horizontalAdvance(gap) + 2 if gap else 0
        self.text(QRectF(row.right() - wide, row.y(), wide, row.height()), gap, c["blue"], 12, True)
        x = left + self.text(row, "다음" if kind == "next" else "지금", c["blue"], 12, True) + u(8)
        what = f"{ev.time} {ev.title}" if kind == "next" else ev.title
        self.text(QRectF(x, row.y(), row.right() - wide - u(8) - x, row.height()), what, c["text"], 12)
        return y + u(26)

    def _row(self, item):
        """할 일 한 줄의 높이. 적을 시간이나 메모가 없으면 낮다."""
        return self.u(46) if item[0].clock or item[0].note else self.u(32)

    def _past(self, ev, start, d, left, y, w):
        """못 끝낸 지난 일 한 줄. 네모를 누르면 끝낸 일이 된다."""
        c, u, p, key = self.c, self.u, self.p, (ev.id, start, d)
        box = QRectF(left - u(8), y, w + u(16), u(25))
        hot = self.hit(box, "todo", key)
        tick = self.hit(QRectF(box.x(), y, u(34), box.height()), "check", key)
        if hot or tick:
            self._box(box, c["hover"])
        base, done = QColor(ev.color or c["mine"]), self.is_done(ev, d)
        mark = QRectF(left, y + u(4.5), u(16), u(16))
        p.setPen(QPen(mark_edge(base, c), 1.6))
        p.setBrush(base if done else mix(c["field"], base.name(), 0.35 if tick else 0.1))
        p.drawRoundedRect(mark, u(4), u(4))
        if done:
            draw_icon(p, mark, [[(5, 12), (10, 17), (19, 7)]], on_color(base), u(14), 2.4)
        self.text(QRectF(left + u(26), y, w - u(78), u(25)), ev.title, c["dim" if done else "text"], 13, strike=done, title=True)
        when = "어제" if (self.today - d).days == 1 else f"{d.month}/{d.day}"
        self.text(QRectF(left + w - u(48), y, u(48), u(25)), when, c["dim"], 12, align=Qt.AlignRight)

    def _tag(self, right, mid, ev):
        """팀인지 개인인지 알리는 작은 표시. 차지한 폭을 돌려준다."""
        c, u, name = self.c, self.u, "팀" if ev.team else "개인"
        w = self.metrics(11, True).horizontalAdvance("개인") + u(10)
        box = QRectF(right - w, mid - u(9), w, u(18))
        self._box(box, c["team"] if ev.team else c["faint"], radius=u(9))       # 흔한 개인은 조용하게, 팀만 눈에 띄게
        self.text(box, name, on_color(c["team"]) if ev.team else c["dim"], 11, ev.team, align=Qt.AlignHCenter, halo=False)
        return w + u(8)

    def _agenda(self, items, d, left, y, w, bottom, empty):
        """그날 할 일. 제목을 가장 크게, 그 아래에 시간과 메모를 적는다."""
        c, u, p = self.c, self.u, self.p
        if not items:
            self.text(QRectF(left, y, w, u(26)), empty, c["dim"], 13)
            return y + u(32)
        tall, now = [self._row(x) for x in items], datetime.now()
        for k, (ev, start) in enumerate(items):
            row, rest = tall[k], len(items) - k
            if y + row > bottom or (rest > 1 and y + row + tall[k + 1] > bottom and y + row + u(20) > bottom):
                self._link(QRectF(left, y, w, u(20)), f"{rest}건 더 있음", "rest")
                return y + u(24)
            box = QRectF(left - u(8), y, w + u(16), row - u(4))
            key = (ev.id, start, d)
            hot = self.hit(box, "todo", key)
            tick = self.hit(QRectF(box.x(), box.y(), u(36), box.height()), "check", key)
            if hot or tick:
                self._box(box, c["hover"])
            base, done = QColor(ev.color or (c["team"] if ev.team else c["mine"])), self.is_done(ev, d)
            two = row > u(40)
            line = QRectF(left + u(26), y + u(2) if two else y, w - u(26), u(22) if two else box.height())
            mark = QRectF(left, line.center().y() - u(8), u(16), u(16))
            p.setPen(QPen(mark_edge(base, c), 1.6))
            p.setBrush(base if done else mix(c["field"], base.name(), 0.35 if tick else 0.1))
            p.drawRoundedRect(mark, u(4), u(4))
            if done:
                draw_icon(p, mark, [[(5, 12), (10, 17), (19, 7)]], on_color(base), u(14), 2.4)
            tx, tw, ink = left + u(26), w - u(26), c["dim" if done else "text"]
            line.setWidth(tw - self._tag(left + w, line.center().y(), ev))
            self.text(line, ev.title, ink, 13, not done, strike=done, title=True)
            when = phase(ev, now) if d == self.today and not done else ""
            for s, px, bold, color in ((ev.clock, 12, not done and when != "past", c["dim"] if when == "past" else ink),
                                       ("진행 중" if when == "now" else "", 12, True, c["blue"]),
                                       (" ".join(ev.note.split()), 12, False, c["dim"])):
                if s and tw > u(20):
                    used = self.text(QRectF(tx, y + u(22), tw, u(18)), s, color, px, bold, num=s == ev.clock) + u(8)
                    tx, tw = tx + used, tw - used
            y += row
        return y

    def _next(self, d, left, y, w):
        """다음 날은 근무와 첫 일정만 한 줄로. 누르면 오른쪽 칸이 그날로 바뀐다."""
        c, u, items = self.c, self.u, self.events_on(d)
        row, x, right = QRectF(left - u(8), y, w + u(16), u(30)), left, left + w
        if self.hit(row, "after", d):
            self._box(row, c["hover"])
        x += self.text(QRectF(x, y, u(60), row.height()), "내일" if (d - self.today).days == 1 else "다음 날", c["text"], 13, True) + u(8)
        if self.shift(d):
            wide = self.metrics(12, True).horizontalAdvance(self.shift(d)) + u(15)
            self.chip(x + wide, y + u(4), self.shift(d), u(70))
            x += min(wide, u(70)) + u(8)
        if len(items) > 1:
            more = f"외 {len(items) - 1}건"
            wide = self.metrics(12).horizontalAdvance(more) + 2
            self.text(QRectF(right - wide, y, wide, row.height()), more, c["dim"], 12)
            right -= wide + u(6)
        # 종일보다 시간이 정해진 일정이 급하다
        ev = next((ev for ev, _ in items if ev.time), items[0][0] if items else None)
        what = f"{ev.time}  {ev.title}".strip() if ev else "일정 없음"
        self.text(QRectF(x, y, right - x, row.height()), what, c["text" if ev else "dim"], 13)

    def _toast(self, main):
        """방금 한 일과 되돌리기."""
        c, u = self.c, self.u
        text, undo = self.toast
        w1 = self.metrics(13).horizontalAdvance(text)
        w2 = self.metrics(13, True).horizontalAdvance("되돌리기") + u(20) if undo else 0
        w1 = min(w1, main - u(60) - w2)
        box = QRectF((main - w1 - w2 - u(32)) / 2, self.height() - u(58), w1 + w2 + u(32), u(40))
        self._box(box, c["text"], radius=u(10))
        self.hit(box, "toast")
        self.text(QRectF(box.x() + u(16), box.y(), w1 + 2, box.height()), text, c["bg"], halo=False)
        if undo:
            r = QRectF(box.right() - w2 - u(6), box.y() + u(5), w2, u(30))
            if self.hit(r, "undo"):
                self._box(r, mix(c["text"], c["bg"], 0.2), radius=u(7))
            self.text(r, "되돌리기", mix(c["accent"], "#1a2130" if c["dark"] else "#ffffff", 0.6), 13, True,
                      align=Qt.AlignHCenter, halo=False)

    def _ghost(self):
        """끌고 있는 일정."""
        c, u, d = self.c, self.u, self.drop
        s = self.dragging.title + (f"  {d.month}월 {d.day}일로" if d else "")
        w = min(self.metrics(13, True).horizontalAdvance(s) + u(24), self.width() * 0.6)
        r = QRectF(min(self.drag_pos.x() + 10, self.width() - w - 4), self.drag_pos.y() - u(14), w, u(28))
        self._box(r, c["accent"], radius=u(7))
        self.text(r.adjusted(u(12), 0, -u(8), 0), s, c["on_accent"], 13, True, halo=False)
