"""UI 디자인: 색상, 스타일시트, 카드·KPI·거치대·그래프 위젯."""

from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget,
)

BG = "#F1F6F4"
CARD = "#FFFFFF"
BORDER = "#E2ECE8"
TEXT = "#10261F"
MUTED = "#6E827C"
PRIMARY = "#10B981"
PRIMARY_DARK = "#059669"
MINT_SOFT = "#E6F7F0"
DANGER = "#EF4444"
DANGER_SOFT = "#FDECEC"
WARN = "#F59E0B"
WARN_SOFT = "#FEF4DE"
TYPE_COLOR = {"EDTA": "#8B5CF6", "SST": "#EAB308", "CIT": "#38BDF8", "REJECT": DANGER}
TYPE_LABEL = {"EDTA": "EDTA · 보라", "SST": "SST · 노랑", "CIT": "Citrate · 하늘", "REJECT": "반려"}

STYLE = f"""
* {{ font-family: 'Malgun Gothic'; color: {TEXT}; }}
QMainWindow, #page {{ background: {BG}; }}
#sidebar {{ background: {CARD}; border-right: 1px solid {BORDER}; }}
#logoMark {{ background: {PRIMARY}; color: white; border-radius: 12px; font-size: 22px; font-weight: 800; }}
#logoText {{ font-size: 17px; font-weight: 800; }}
#logoSub {{ font-size: 11px; color: {MUTED}; }}
QPushButton#nav {{
    text-align: left; padding: 12px 16px; border: none; border-radius: 12px;
    font-size: 14px; color: {MUTED}; background: transparent;
}}
QPushButton#nav:hover {{ background: {MINT_SOFT}; color: {PRIMARY_DARK}; }}
QPushButton#nav:checked {{ background: {PRIMARY}; color: white; font-weight: 700; }}
#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 18px; }}
#cardTitle {{ font-size: 15px; font-weight: 700; }}
#cardSub, #muted {{ color: {MUTED}; font-size: 12px; }}
#pageTitle {{ font-size: 24px; font-weight: 800; }}
#kpiValue {{ font-size: 28px; font-weight: 800; }}
#kpiLabel {{ color: {MUTED}; font-size: 12px; }}
#video {{ background: #0D1F1A; border-radius: 14px; color: #8FA9A1; font-size: 13px; }}
#bigIp {{ font-size: 34px; font-weight: 800; color: {PRIMARY_DARK}; }}
QPushButton {{
    background: {CARD}; border: 1px solid {BORDER}; border-radius: 10px;
    padding: 8px 14px; font-size: 13px;
}}
QPushButton:hover {{ border-color: {PRIMARY}; color: {PRIMARY_DARK}; }}
QPushButton:disabled {{ color: #A9B8B3; }}
QPushButton#primary {{ background: {PRIMARY}; color: white; border: none; font-weight: 700; }}
QPushButton#primary:hover {{ background: {PRIMARY_DARK}; color: white; }}
QPushButton#danger {{ background: {DANGER}; color: white; border: none; font-weight: 700; }}
QPushButton#danger:hover {{ background: #DC2626; color: white; }}
QPushButton#seg {{ border-radius: 10px; padding: 8px 18px; }}
QPushButton#seg:checked {{ background: {TEXT}; color: white; border: none; font-weight: 700; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    background: {BG}; border: 1px solid {BORDER}; border-radius: 9px; padding: 6px 10px; font-size: 13px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {PRIMARY}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {BORDER}; selection-background-color: {MINT_SOFT}; }}
QCheckBox {{ font-size: 13px; spacing: 8px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {BORDER}; background: {BG}; }}
QCheckBox::indicator:checked {{ background: {PRIMARY}; border-color: {PRIMARY}; }}
QTableWidget {{
    background: {CARD}; border: none; gridline-color: transparent; font-size: 13px;
    selection-background-color: {MINT_SOFT}; selection-color: {TEXT}; alternate-background-color: #F8FBFA;
}}
QHeaderView::section {{
    background: {CARD}; border: none; border-bottom: 1px solid {BORDER};
    color: {MUTED}; font-size: 12px; font-weight: 700; padding: 8px;
}}
QListWidget {{ background: transparent; border: none; font-size: 13px; }}
QScrollBar:horizontal {{ height: 0; }}
QListWidget::item {{ border-radius: 10px; padding: 8px; margin: 2px 0; }}
QListWidget::item:selected {{ background: {MINT_SOFT}; color: {TEXT}; border: 2px solid {PRIMARY}; }}
#statBox {{ background: {DANGER_SOFT}; border-radius: 10px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; }}
QScrollBar::handle:vertical {{ background: #CFDDD8; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QToolTip {{ background: {TEXT}; color: white; border: none; padding: 6px; }}
"""


def shadow(widget):
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(28)
    effect.setOffset(0, 6)
    effect.setColor(QColor(16, 70, 52, 22))
    widget.setGraphicsEffect(effect)


def label(text, name=None, wrap=False):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


class Card(QFrame):
    def __init__(self, title=None, subtitle=None, right=None):
        super().__init__()
        self.setObjectName("card")
        shadow(self)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(20, 18, 20, 18)
        self.body.setSpacing(12)
        if title:
            head = QHBoxLayout()
            titles = QVBoxLayout()
            titles.setSpacing(2)
            titles.addWidget(label(title, "cardTitle"))
            if subtitle:
                titles.addWidget(label(subtitle, "cardSub"))
            head.addLayout(titles)
            head.addStretch()
            if right is not None:
                head.addWidget(right)
            self.body.addLayout(head)

    def add(self, widget, stretch=0):
        self.body.addWidget(widget, stretch)
        return widget


class Pill(QLabel):
    """상태 표시 알약 (점 + 글자)"""

    def __init__(self, text=""):
        super().__init__()
        self.set(text, MUTED, BG)

    def set(self, text, color, background):
        self.setText(f"●  {text}")
        self.setStyleSheet(f"background:{background}; color:{color}; border-radius:13px;"
                           f"padding:5px 12px; font-size:12px; font-weight:700;")


class KpiCard(Card):
    def __init__(self, icon, title, color):
        super().__init__()
        self.body.setContentsMargins(18, 16, 18, 16)
        row = QHBoxLayout()
        badge = QLabel(icon)
        badge.setFixedSize(46, 46)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        c = QColor(color)
        badge.setStyleSheet(f"background:rgba({c.red()},{c.green()},{c.blue()},34); color:{color};"
                            "border-radius:14px; font-size:20px; font-weight:800;")
        row.addWidget(badge)
        texts = QVBoxLayout()
        texts.setSpacing(0)
        self.value = label("0", "kpiValue")
        texts.addWidget(label(title, "kpiLabel"))
        texts.addWidget(self.value)
        row.addLayout(texts)
        row.addStretch()
        self.body.addLayout(row)
        self.hint = label("", "muted")
        self.body.addWidget(self.hint)


class VideoView(QLabel):
    """비율을 유지하며 카메라 영상을 표시"""

    def __init__(self, placeholder):
        super().__init__(placeholder)
        self.setObjectName("video")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(320, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._pix = None

    def show_image(self, image):
        self._pix = QPixmap.fromImage(image)
        self._rescale()

    def resizeEvent(self, event):
        self._rescale()
        super().resizeEvent(event)

    def _rescale(self):
        if self._pix is not None:
            self.setPixmap(self._pix.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))


class StepBar(QWidget):
    """대기 → 캡 검사 → 집기 → 검수 → 분류"""

    def __init__(self, steps):
        super().__init__()
        self.steps, self.current = steps, 0
        self.setMinimumHeight(70)

    def set_step(self, index):
        self.current = index
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.steps)
        w = self.width()
        xs = [w * (i + 0.5) / n for i in range(n)]
        y = 22
        p.setPen(QPen(QColor(BORDER), 4))
        p.drawLine(int(xs[0]), y, int(xs[-1]), y)
        if self.current > 0:
            p.setPen(QPen(QColor(PRIMARY), 4))
            p.drawLine(int(xs[0]), y, int(xs[self.current]), y)
        for i, (x, name) in enumerate(zip(xs, self.steps)):
            active = i == self.current
            done = 0 < i < self.current or (self.current > 0 and i == 0)
            color = QColor(PRIMARY) if (active or done) else QColor("#D5E2DD")
            p.setPen(Qt.PenStyle.NoPen)
            if active:
                halo = QColor(PRIMARY)
                halo.setAlpha(50)
                p.setBrush(halo)
                p.drawEllipse(QRectF(x - 17, y - 17, 34, 34))
            p.setBrush(color)
            p.drawEllipse(QRectF(x - 10, y - 10, 20, 20))
            p.setPen(QColor(TEXT if active else MUTED))
            font = QFont("Malgun Gothic", 9)
            font.setBold(active)
            p.setFont(font)
            p.drawText(QRectF(x - 50, y + 20, 100, 24), Qt.AlignmentFlag.AlignCenter, name)


class RackView(QWidget):
    """분류 거치대: 줄마다 튜브 종류, 채워진 칸은 색 원"""

    def __init__(self, types):
        super().__init__()
        self.types, self.fill, self.cols = types, {t: 0 for t in types}, 4
        self.setMinimumHeight(150)

    def set_state(self, fill, cols):
        self.fill, self.cols = fill, cols
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rows = len(self.types)
        row_h = self.height() / rows
        name_w = 120
        for r, t in enumerate(self.types):
            y = r * row_h + row_h / 2
            p.setPen(QColor(TEXT))
            p.setFont(QFont("Malgun Gothic", 10, QFont.Weight.Bold))
            p.drawText(QRectF(0, y - 12, name_w, 24), Qt.AlignmentFlag.AlignVCenter, TYPE_LABEL[t])
            avail = self.width() - name_w - 60
            step = min(44, avail / max(1, self.cols))
            for c in range(self.cols):
                cx = name_w + step * c + step / 2
                filled = c < self.fill.get(t, 0)
                p.setPen(QPen(QColor(TYPE_COLOR[t] if filled else "#D5E2DD"), 2))
                p.setBrush(QColor(TYPE_COLOR[t]) if filled else QColor(BG))
                p.drawEllipse(QRectF(cx - 14, y - 14, 28, 28))
            p.setPen(QColor(MUTED))
            p.setFont(QFont("Malgun Gothic", 9))
            p.drawText(QRectF(self.width() - 56, y - 12, 56, 24), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       f"{self.fill.get(t, 0)}/{self.cols}")


class BarChart(QWidget):
    """가로 막대: 반려 사유별 건수"""

    def __init__(self, categories):
        super().__init__()
        self.categories, self.values = categories, {}
        self.setMinimumHeight(170)

    def set_values(self, values):
        self.values = values
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.categories)
        row_h = self.height() / n
        top = max([1, *self.values.values()])
        name_w = 150
        for i, cat in enumerate(self.categories):
            y = i * row_h + row_h / 2
            value = self.values.get(cat, 0)
            p.setPen(QColor(MUTED))
            p.setFont(QFont("Malgun Gothic", 9))
            p.drawText(QRectF(0, y - 10, name_w, 20), Qt.AlignmentFlag.AlignVCenter, cat)
            full = self.width() - name_w - 40
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(BG))
            p.drawRoundedRect(QRectF(name_w, y - 7, full, 14), 7, 7)
            if value:
                p.setBrush(QColor(DANGER if i % 2 == 0 else "#F87171"))
                p.drawRoundedRect(QRectF(name_w, y - 7, max(14, full * value / top), 14), 7, 7)
            p.setPen(QColor(TEXT))
            p.setFont(QFont("Malgun Gothic", 9, QFont.Weight.Bold))
            p.drawText(QRectF(self.width() - 34, y - 10, 34, 20), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, str(value))


class Toast(QLabel):
    """화면 위쪽 알림 띠 (몇 초 뒤 자동으로 사라짐)"""

    def __init__(self):
        super().__init__()
        self.setWordWrap(True)
        self.hide()
        self.timer = QTimer(self, singleShot=True, timeout=self.hide)

    def show_message(self, text, kind="error", seconds=8):
        color, background = {"error": (DANGER, DANGER_SOFT), "warn": ("#B45309", WARN_SOFT),
                             "ok": (PRIMARY_DARK, MINT_SOFT)}[kind]
        self.setText(text)
        self.setStyleSheet(f"background:{background}; color:{color}; border-radius:12px;"
                           f"padding:12px 16px; font-size:14px; font-weight:700;")
        self.show()
        self.timer.start(seconds * 1000)
