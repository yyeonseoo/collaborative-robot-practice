"""UI 디자인: 색상, 스타일시트, 카드·KPI·거치대·그래프 위젯.

키 컬러는 청록 하나. 빨강은 사람 확인이 필요한 상태에만, 튜브 색(초록·노랑·파랑)은 튜브를 표시할 때만 씁니다.
"""

from PyQt6.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

BG = "#F4F7F7"
CARD = "#FFFFFF"
BORDER = "#E3EAE9"
TEXT = "#18302C"
MUTED = "#72847F"
PRIMARY = "#14A096"          # 청록 (키 컬러)
PRIMARY_DARK = "#0D7A72"
MINT_SOFT = "#E4F3F1"
DANGER = "#D9484E"           # 사람 확인 필요 상태에만
DANGER_SOFT = "#FBEDEE"
WARN = DANGER                # 경고도 같은 빨강 하나로 (색 종류를 늘리지 않음)
WARN_SOFT = DANGER_SOFT
TYPE_COLOR = {"EDTA": "#2FAE5B", "SST": "#E0B21B", "CIT": "#3A78D8", "REJECT": DANGER}
TYPE_LABEL = {"EDTA": "초록 튜브", "SST": "노랑 튜브", "CIT": "파랑 튜브", "REJECT": "확인 요청"}

STYLE = f"""
* {{ font-family: 'Malgun Gothic'; color: {TEXT}; }}
QMainWindow, #page, QScrollArea, #scrollBody {{ background: {BG}; border: none; }}
#sidebar {{ background: {CARD}; border-right: 1px solid {BORDER}; }}
#logoMark {{ background: {PRIMARY}; color: white; border-radius: 10px; font-size: 20px; font-weight: 800; }}
#logoText {{ font-size: 16px; font-weight: 800; }}
QPushButton#nav {{
    text-align: left; padding: 10px 14px; border: none; border-radius: 10px;
    font-size: 14px; color: {MUTED}; background: transparent; min-height: 22px;
}}
QPushButton#nav:hover {{ color: {PRIMARY_DARK}; }}
QPushButton#nav:checked {{ background: {MINT_SOFT}; color: {PRIMARY_DARK}; font-weight: 700; }}
#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 14px; }}
#cardTitle {{ font-size: 14px; font-weight: 700; }}
#muted {{ color: {MUTED}; font-size: 12px; }}
#pageTitle {{ font-size: 22px; font-weight: 800; }}
#kpiValue {{ font-size: 26px; font-weight: 800; }}
#kpiLabel {{ color: {MUTED}; font-size: 12px; }}
#video {{ background: #142522; border-radius: 10px; color: #8DA39D; font-size: 13px; }}
#bigIp {{ font-size: 30px; font-weight: 800; color: {PRIMARY_DARK}; }}
QPushButton {{
    background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 6px 14px; font-size: 13px; min-height: 22px;
}}
QPushButton:hover {{ border-color: {PRIMARY}; color: {PRIMARY_DARK}; }}
QPushButton:disabled {{ color: #A9B8B3; }}
QPushButton#primary {{ background: {PRIMARY}; color: white; border: none; font-weight: 700; }}
QPushButton#primary:hover {{ background: {PRIMARY_DARK}; color: white; }}
QPushButton#danger {{ background: {CARD}; color: {DANGER}; border: 1px solid {DANGER}; font-weight: 700; }}
QPushButton#danger:hover {{ background: {DANGER_SOFT}; }}
QPushButton#seg {{ border-radius: 8px; padding: 6px 16px; }}
QPushButton#seg:checked {{ background: {PRIMARY}; color: white; border: none; font-weight: 700; }}
QLineEdit, QComboBox, QSpinBox {{
    background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px 10px;
    font-size: 13px; min-height: 24px;
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {PRIMARY}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {CARD}; border: 1px solid {BORDER}; selection-background-color: {MINT_SOFT}; }}
QCheckBox {{ font-size: 13px; spacing: 8px; min-height: 26px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid #C5D3CF; background: {CARD}; }}
QCheckBox::indicator:checked {{ background: {PRIMARY}; border-color: {PRIMARY}; }}
QTableWidget {{
    background: {CARD}; border: none; gridline-color: transparent; font-size: 13px;
    selection-background-color: {MINT_SOFT}; selection-color: {TEXT}; alternate-background-color: #F8FAFA;
}}
QHeaderView::section {{
    background: {CARD}; border: none; border-bottom: 1px solid {BORDER};
    color: {MUTED}; font-size: 12px; font-weight: 700; padding: 6px;
}}
QListWidget {{ background: transparent; border: none; font-size: 13px; }}
QListWidget::item {{ border-radius: 8px; padding: 6px; margin: 1px 0; }}
QListWidget::item:selected {{ background: {MINT_SOFT}; color: {TEXT}; border: 1px solid {PRIMARY}; }}
#statBox {{ background: {DANGER_SOFT}; border-radius: 8px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; }}
QScrollBar::handle:vertical {{ background: #CDD9D5; border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{ height: 0; }}
QToolTip {{ background: {TEXT}; color: white; border: none; padding: 6px; }}
"""


def label(text, name=None, wrap=False):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


class Card(QFrame):
    def __init__(self, title=None, right=None):
        super().__init__()
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(18, 14, 18, 16)
        self.body.setSpacing(10)
        if title:
            head = QHBoxLayout()
            head.addWidget(label(title, "cardTitle"))
            head.addStretch()
            if right is not None:
                head.addWidget(right)
            self.body.addLayout(head)

    def add(self, widget, stretch=0):
        self.body.addWidget(widget, stretch)
        return widget


class Pill(QLabel):
    """상태 표시 (점 + 글자). 정상 = 청록, 대기 = 회색, 문제 = 빨강"""

    def __init__(self):
        super().__init__()
        self.set("", "idle")

    def set(self, text, state):
        dot = {"ok": PRIMARY, "idle": "#A7B5B1", "bad": DANGER}[state]
        self.setText(f"<span style='color:{dot}'>●</span>&nbsp; {text}")
        self.setStyleSheet(f"background:{CARD}; border:1px solid {BORDER}; border-radius:12px;"
                           f"padding:4px 12px; font-size:12px; font-weight:700;")


class KpiCard(Card):
    def __init__(self, title):
        super().__init__()
        self.body.setSpacing(2)
        self.body.addWidget(label(title, "kpiLabel"))
        self.value = label("0", "kpiValue")
        self.body.addWidget(self.value)
        self.hint = label("", "muted")
        self.body.addWidget(self.hint)


class VideoView(QLabel):
    """비율을 유지하며 카메라 영상을 표시. 클릭하면 원본 영상 좌표로 clicked 신호."""
    clicked = pyqtSignal(int, int)

    def __init__(self, placeholder):
        super().__init__(placeholder)
        self.setObjectName("video")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(280, 180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._pix = None

    def show_image(self, image):
        self._pix = QPixmap.fromImage(image)
        self._rescale()

    def resizeEvent(self, event):
        self._rescale()
        super().resizeEvent(event)

    def mousePressEvent(self, event):
        pix = self.pixmap()
        if self._pix is None or pix is None or pix.isNull():
            return
        # 가운데 정렬로 비율 유지해 줄인 그림 → 원본 영상 픽셀 좌표로 환산
        ox, oy = (self.width() - pix.width()) / 2, (self.height() - pix.height()) / 2
        x, y = event.position().x() - ox, event.position().y() - oy
        if 0 <= x < pix.width() and 0 <= y < pix.height():
            self.clicked.emit(int(x * self._pix.width() / pix.width()), int(y * self._pix.height() / pix.height()))

    def _rescale(self):
        if self._pix is not None:
            self.setPixmap(self._pix.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                            Qt.TransformationMode.SmoothTransformation))


class StepBar(QWidget):
    """대기 → 캡 검사 → 집기 → 검수 → 분류"""

    def __init__(self, steps):
        super().__init__()
        self.steps, self.current = steps, 0
        self.setMinimumHeight(62)

    def set_step(self, index):
        self.current = index
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.steps)
        xs = [self.width() * (i + 0.5) / n for i in range(n)]
        y = 18
        p.setPen(QPen(QColor(BORDER), 3))
        p.drawLine(int(xs[0]), y, int(xs[-1]), y)
        if self.current > 0:
            p.setPen(QPen(QColor(PRIMARY), 3))
            p.drawLine(int(xs[0]), y, int(xs[self.current]), y)
        for i, (x, name) in enumerate(zip(xs, self.steps)):
            active = i == self.current
            reached = i <= self.current
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(PRIMARY) if reached else QColor("#D3DEDB"))
            r = 8 if active else 6
            p.drawEllipse(QRectF(x - r, y - r, 2 * r, 2 * r))
            p.setPen(QColor(TEXT if active else MUTED))
            font = QFont("Malgun Gothic", 9)
            font.setBold(active)
            p.setFont(font)
            p.drawText(QRectF(x - 50, y + 14, 100, 22), Qt.AlignmentFlag.AlignCenter, name)


class RackView(QWidget):
    """분류 랙: 줄마다 튜브 색, 채워진 칸은 그 색으로"""

    def __init__(self, types):
        super().__init__()
        self.types, self.fill, self.cols = types, {t: 0 for t in types}, 4
        self.setMinimumHeight(110)

    def set_state(self, fill, cols):
        self.fill, self.cols = fill, cols
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        row_h = self.height() / len(self.types)
        name_w = 80
        for r, t in enumerate(self.types):
            y = r * row_h + row_h / 2
            p.setPen(QColor(TEXT))
            p.setFont(QFont("Malgun Gothic", 9))
            p.drawText(QRectF(0, y - 11, name_w, 22), Qt.AlignmentFlag.AlignVCenter, TYPE_LABEL[t].split()[0])
            step = min(34, (self.width() - name_w - 44) / max(1, self.cols))
            for c in range(self.cols):
                cx = name_w + step * c + step / 2
                filled = c < self.fill.get(t, 0)
                p.setPen(QPen(QColor(TYPE_COLOR[t] if filled else "#D3DEDB"), 1.5))
                p.setBrush(QColor(TYPE_COLOR[t]) if filled else QColor(CARD))
                p.drawEllipse(QRectF(cx - 10, y - 10, 20, 20))
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(self.width() - 40, y - 11, 40, 22),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, f"{self.fill.get(t, 0)}/{self.cols}")


class BarChart(QWidget):
    """가로 막대: 반려 사유별 건수"""

    def __init__(self, categories):
        super().__init__()
        self.categories, self.values = categories, {}
        self.setMinimumHeight(150)

    def set_values(self, values):
        self.values = values
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        row_h = self.height() / len(self.categories)
        top = max([1, *self.values.values()])
        name_w = 140
        for i, cat in enumerate(self.categories):
            y = i * row_h + row_h / 2
            value = self.values.get(cat, 0)
            p.setPen(QColor(MUTED))
            p.setFont(QFont("Malgun Gothic", 9))
            p.drawText(QRectF(0, y - 10, name_w, 20), Qt.AlignmentFlag.AlignVCenter, cat)
            full = self.width() - name_w - 36
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#EDF2F1"))
            p.drawRoundedRect(QRectF(name_w, y - 5, full, 10), 5, 5)
            if value:
                p.setBrush(QColor(PRIMARY))
                p.drawRoundedRect(QRectF(name_w, y - 5, max(10, full * value / top), 10), 5, 5)
            p.setPen(QColor(TEXT))
            p.drawText(QRectF(self.width() - 30, y - 10, 30, 20),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, str(value))


class Toast(QLabel):
    """화면 위쪽 알림 띠 (몇 초 뒤 자동으로 사라짐)"""

    def __init__(self):
        super().__init__()
        self.setWordWrap(True)
        self.hide()
        self.timer = QTimer(self, singleShot=True, timeout=self.hide)

    def show_message(self, text, kind="error", seconds=8):
        color, background = {"error": (DANGER, DANGER_SOFT), "warn": (TEXT, "#EDF2F1"),
                             "ok": (PRIMARY_DARK, MINT_SOFT)}[kind]
        self.setText(text)
        self.setStyleSheet(f"background:{background}; color:{color}; border-radius:8px;"
                           f"padding:10px 14px; font-size:13px; font-weight:700;")
        self.show()
        self.timer.start(seconds * 1000)
