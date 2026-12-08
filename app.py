"""검체 접수 자동 검수 스테이션 메인 UI

실행: FINAL 폴더에서  ..\.vevn\Scripts\python.exe app.py
"""

import csv
import os
import socket
import sys
from datetime import datetime

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QGridLayout, QHBoxLayout,
    QHeaderView, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QScrollArea, QSpinBox,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

import labels
import lis
import vision
from config import POINTS, ROOT, TUBE_TYPES, n_slots, parse_pose, pickable, save_config, save_points, slot_name
from controller import DECISION_FILE, HISTORY_FILE, STEPS, CameraWorker, Controller, Station
from modbus_io import ModbusIO
from robot_link import RobotLink
from rules import REASON_CODE, next_slot
from ui_widgets import (
    DANGER, DANGER_SOFT, MINT_SOFT, MUTED, PRIMARY, PRIMARY_DARK, STYLE, TEXT, TYPE_COLOR, TYPE_LABEL,
    BarChart, Card, KpiCard, Pill, RackView, StepBar, Toast, VideoView, label,
)

REASONS = [r for r in REASON_CODE if r and r != "채혈량 부족"]
LOG_COLOR = {"info": TEXT, "ok": PRIMARY_DARK, "warn": DANGER, "error": DANGER}
COLOR_NAME = {t: TYPE_LABEL[t].split()[0] for t in TUBE_TYPES}   # 초록 / 노랑 / 파랑


class Bridge(QObject):
    """로봇 소켓 스레드에서 UI로 신호 전달"""
    robot = pyqtSignal(str, str)


def laptop_ips():
    ips = set()
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    try:  # 기본 경로의 IP (실제로 패킷을 보내지 않음)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith(("127.", "169.254.")))


def table(headers):
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.verticalHeader().setVisible(False)
    t.setAlternatingRowColors(True)
    t.setShowGrid(False)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    t.verticalHeader().setDefaultSectionSize(36)
    return t


def chip(text, color):
    item = QTableWidgetItem(text)
    item.setForeground(QColor(color))
    font = QFont("Malgun Gothic", 10)
    font.setBold(True)
    item.setFont(font)
    return item


def button(text, kind=None, slot=None):
    b = QPushButton(text)
    if kind:
        b.setObjectName(kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if slot:
        b.clicked.connect(slot)
    return b


def spin(lo, hi, value, width=90):
    s = QSpinBox()
    s.setRange(lo, hi)
    s.setValue(int(value))
    s.setFixedWidth(width)
    return s


def scroll(widget):
    """내용이 화면보다 길면 찌그러지지 않고 스크롤되게"""
    widget.setObjectName("scrollBody")
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(widget)
    return area


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PreLab QC")
        self.resize(1600, 960)

        self.station = Station()
        self.cfg = self.station.cfg
        self.bridge = Bridge()
        self.bridge.robot.connect(self.on_robot_event)
        self.link = RobotLink(self.cfg["socket_port"], on_event=self.bridge.robot.emit)
        self.modbus = ModbusIO(self.cfg["modbus_port"])
        self.controller = Controller(self.station, self.link, self.modbus)
        self.cameras = {}
        self.camera_errors = {}

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.build_sidebar())
        self.pages = QStackedWidget()
        self.pages.addWidget(self.page(self.build_dashboard()))
        self.pages.addWidget(self.page(self.build_orders()))
        self.pages.addWidget(self.page(self.build_history()))
        self.pages.addWidget(self.page(self.build_setup()))
        layout.addWidget(self.pages, 1)
        self.setCentralWidget(root)

        c = self.controller
        c.log.connect(self.add_log)
        c.step.connect(self.step_bar.set_step)
        c.result.connect(self.on_result)
        c.stats.connect(self.on_stats)
        c.state.connect(self.on_state)
        c.alert.connect(lambda text: self.toast.show_message(text, "error"))
        c.review.connect(self.refresh_review)
        c.start()
        for role in ("reception", "booth"):
            self.start_camera(role)

        self.timer = QTimer(self, interval=400, timeout=self.refresh)
        self.timer.start()
        QTimer.singleShot(1500, self.check_modbus)
        self.refresh_orders()
        self.refresh_history()
        self.refresh_review()
        self.add_log("프로그램 시작", "info")

    # 레이아웃 공통
    @staticmethod
    def page(content):
        w = QWidget()
        w.setObjectName("page")
        v = QVBoxLayout(w)
        v.setContentsMargins(24, 20, 24, 20)
        v.addWidget(content)
        return w

    @staticmethod
    def header(title, right=None):
        row = QHBoxLayout()
        row.addWidget(label(title, "pageTitle"))
        row.addStretch()
        for w in right or []:
            row.addWidget(w)
        return row

    def build_sidebar(self):
        bar = QWidget()
        bar.setObjectName("sidebar")
        bar.setFixedWidth(200)
        v = QVBoxLayout(bar)
        v.setContentsMargins(16, 22, 16, 18)
        v.setSpacing(4)
        logo = QHBoxLayout()
        mark = label("+", "logoMark")
        mark.setFixedSize(36, 36)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.addWidget(mark)
        logo.addWidget(label("PreLab QC", "logoText"))
        logo.addStretch()
        v.addLayout(logo)
        v.addSpacing(24)
        group = QButtonGroup(self)
        self.nav = []
        for i, text in enumerate(["대시보드", "오더와 라벨", "처리 이력", "현장 셋업"]):
            b = button(text, "nav")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _, i=i: self.pages.setCurrentIndex(i))
            group.addButton(b)
            v.addWidget(b)
            self.nav.append(b)
        v.addStretch()
        v.addWidget(label("노트북 IP", "muted"))
        ip = label("\n".join(laptop_ips()) or "없음")
        ip.setStyleSheet(f"font-weight:700; color:{PRIMARY_DARK};")
        v.addWidget(ip)
        return bar

    # 대시보드
    def build_dashboard(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)

        self.pill_robot, self.pill_modbus, self.pill_hand = Pill(), Pill(), Pill()
        self.btn_start = button("자동 운전 시작", "primary", self.toggle_auto)
        self.btn_start.setMinimumWidth(130)
        v.addLayout(self.header("대시보드", [self.pill_robot, self.pill_modbus, self.pill_hand, self.btn_start]))
        self.toast = Toast()
        v.addWidget(self.toast)

        kpis = QHBoxLayout()
        kpis.setSpacing(14)
        self.kpi_total = KpiCard("오늘 처리")
        self.kpi_pass = KpiCard("검수 통과")
        self.kpi_reject = KpiCard("사람 확인 요청")
        self.kpi_stat = KpiCard("응급 처리")
        self.kpi_tat = KpiCard("평균 처리 시간")
        for k in (self.kpi_total, self.kpi_pass, self.kpi_reject, self.kpi_stat, self.kpi_tat):
            kpis.addWidget(k)
        v.addLayout(kpis)

        mid = QHBoxLayout()
        mid.setSpacing(14)
        self.view = {"reception": VideoView("카메라 연결 중"), "booth": VideoView("카메라 연결 중")}
        cam1 = Card("접수대")
        cam1.add(self.view["reception"], 1)
        cam2 = Card("검수 부스")
        cam2.add(self.view["booth"], 1)
        mid.addWidget(cam1, 3)
        mid.addWidget(cam2, 3)

        side = QVBoxLayout()
        side.setSpacing(14)
        self.state_label = label("대기", "muted")
        work = Card("현재 작업", self.state_label)
        self.step_bar = StepBar(STEPS)
        work.add(self.step_bar)
        self.stat_box = QWidget()
        self.stat_box.setObjectName("statBox")
        self.stat_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        stat_row = QHBoxLayout(self.stat_box)
        stat_row.setContentsMargins(12, 6, 6, 6)
        stat_label = label("응급 전달 칸에 튜브 있음")
        stat_label.setStyleSheet(f"color:{DANGER}; font-weight:700;")
        stat_row.addWidget(stat_label, 1)
        stat_row.addWidget(button("가져감", "danger", self.controller.stat_taken))
        self.stat_box.hide()
        work.add(self.stat_box)
        side.addWidget(work)

        verdict = Card("최근 판정")
        self.verdict_title = verdict.add(label("처리한 튜브 없음"))
        self.verdict_title.setStyleSheet(f"font-size:18px; font-weight:800; color:{MUTED};")
        self.verdict_detail = verdict.add(label("", "muted", wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        self.verdict_values = {}
        for i, key in enumerate(["오더", "환자", "검사", "캡 색", "캡 높이", "처리 시간"]):
            grid.addWidget(label(key, "muted"), i // 2, (i % 2) * 2)
            self.verdict_values[key] = label("-")
            self.verdict_values[key].setStyleSheet("font-weight:700;")
            grid.addWidget(self.verdict_values[key], i // 2, (i % 2) * 2 + 1)
        verdict.body.addLayout(grid)
        verdict.body.addStretch()
        side.addWidget(verdict, 1)
        mid.addLayout(side, 2)
        v.addLayout(mid, 5)

        bottom = QHBoxLayout()
        bottom.setSpacing(14)
        queue = Card("대기열")
        self.queue_list = queue.add(QListWidget(), 1)
        review = Card("사람 확인 대기")
        self.review_list = review.add(QListWidget(), 1)
        actions = QHBoxLayout()
        for text, decision, kind in (("재채혈 요청", "recollect", "danger"), ("재투입", "resubmit", None),
                                     ("정상 처리", "approve", "primary")):
            actions.addWidget(button(text, kind, lambda _, d=decision: self.decide(d)))
        review.body.addLayout(actions)
        rack = Card("분류 랙", button("비움", None, self.clear_rack))
        self.rack_view = rack.add(RackView(TUBE_TYPES), 1)
        logs = Card("로그")
        self.log_list = logs.add(QListWidget(), 1)
        bottom.addWidget(queue, 2)
        bottom.addWidget(review, 3)
        bottom.addWidget(rack, 2)
        bottom.addWidget(logs, 3)
        v.addLayout(bottom, 3)
        return w

    # 오더와 라벨
    def build_orders(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        v.addLayout(self.header("오더와 라벨"))
        row = QHBoxLayout()
        row.setSpacing(14)
        orders = Card("검사 오더", button("새로고침", None, self.refresh_orders))
        self.order_table = orders.add(table(["오더", "환자", "병동", "검사", "튜브", "응급", "상태", "시각"]), 1)
        row.addWidget(orders, 3)

        right = QVBoxLayout()
        right.setSpacing(14)
        form = Card("새 오더")
        self.f_patient = QLineEdit(placeholderText="환자 이름")
        self.f_ward = QComboBox()
        self.f_ward.addItems(["외래", "내과 병동", "외과 병동", "응급실", "중환자실"])
        self.f_test = QComboBox()
        for test, tube in lis.TESTS.items():
            self.f_test.addItem(f"{test}  ({TYPE_LABEL[tube]})", test)
        self.f_stat = QCheckBox("응급")
        for widget in (self.f_patient, self.f_ward, self.f_test, self.f_stat):
            form.add(widget)
        form.add(button("등록", "primary", self.add_order))
        right.addWidget(form)

        lab = Card("라벨 인쇄")
        self.f_style = QComboBox()
        self.f_style.addItem("세로 바코드", "barcode")
        self.f_style.addItem("QR 코드", "qr")
        lab.add(self.f_style)
        lab.add(button("선택한 오더", None, lambda: self.make_labels(selected=True)))
        lab.add(button("전체 오더", None, lambda: self.make_labels(selected=False)))
        lab.add(button("시연용 한 장", None, self.make_demo_labels))
        lab.add(button("인식 테스트 용지", None, self.make_test_labels))
        right.addWidget(lab)
        right.addStretch()
        row.addLayout(right, 1)
        v.addLayout(row, 1)
        return w

    # 처리 이력
    def build_history(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        v.addLayout(self.header("처리 이력", [
            button("CSV 열기", None, lambda: os.startfile(HISTORY_FILE) if HISTORY_FILE.exists() else None),
            button("이력 초기화", None, self.clear_history)]))
        row = QHBoxLayout()
        row.setSpacing(14)
        hist = Card("판정 기록")
        self.history_table = hist.add(table(["시각", "오더", "환자", "검사", "캡 색", "결과", "사유", "처리(초)"]), 1)
        header = self.history_table.horizontalHeader()
        for col in (0, 1, 2, 4, 5, 7):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        row.addWidget(hist, 3)
        right = QVBoxLayout()
        right.setSpacing(14)
        reasons = Card("반려 사유")
        self.reason_chart = reasons.add(BarChart(REASONS), 1)
        right.addWidget(reasons, 2)
        req = Card("사람 판단")
        self.request_list = req.add(QListWidget(), 1)
        right.addWidget(req, 3)
        row.addLayout(right, 2)
        v.addLayout(row, 1)
        return w

    # 현장 셋업
    def build_setup(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        seg = QHBoxLayout()
        seg.setContentsMargins(0, 0, 0, 0)
        self.setup_pages = QStackedWidget()
        group = QButtonGroup(self)
        self.setup_tabs = []
        for i, text in enumerate(["연결", "티칭", "비전 보정"]):
            b = button(text, "seg")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _, i=i: self.setup_pages.setCurrentIndex(i))
            group.addButton(b)
            seg.addWidget(b)
            self.setup_tabs.append(b)
        seg_box = QWidget()
        seg_box.setLayout(seg)
        v.addLayout(self.header("현장 셋업", [seg_box]))
        for page in (self.build_connection(), self.build_teaching(), self.build_vision()):
            self.setup_pages.addWidget(scroll(page))
        v.addWidget(self.setup_pages, 1)
        return w

    def build_connection(self):
        w = QWidget()
        grid = QGridLayout(w)
        grid.setContentsMargins(0, 0, 4, 0)
        grid.setSpacing(14)

        ip = Card("로봇 연결")
        ip.add(label("robot.drl의 PC_IP", "muted"))
        ip.add(label("\n".join(laptop_ips()) or "네트워크 없음", "bigIp"))
        ip.add(label(f"포트 {self.cfg['socket_port']}", "muted"))
        self.conn_robot = ip.add(label("접속 대기"))
        self.conn_robot.setStyleSheet("font-size:15px; font-weight:700;")
        ip.body.addStretch()
        grid.addWidget(ip, 0, 0, 2, 1)

        cams = Card("카메라")
        form = QGridLayout()
        self.cam_spin = {}
        for r, (role, text) in enumerate((("reception", "접수대"), ("booth", "검수 부스"))):
            value = self.cfg[f"camera_{role}"]
            self.cam_spin[role] = spin(0, 9, value if str(value).isdigit() else 0)
            form.addWidget(label(text), r, 0)
            form.addWidget(self.cam_spin[role], r, 1)
        cams.body.addLayout(form)
        r = QHBoxLayout()
        r.addWidget(button("적용", "primary", self.apply_cameras))
        r.addWidget(button("서로 바꾸기", None, self.swap_cameras))
        cams.body.addLayout(r)
        grid.addWidget(cams, 0, 1)

        opts = Card("설정")
        for key, text in (("hand_check", "손 감지"), ("cap_check", "캡 검사"), ("scan_rotate", "라벨 찾아 회전"),
                          ("speech", "음성 안내")):
            box = QCheckBox(text)
            box.setChecked(bool(self.cfg[key]))
            box.toggled.connect(lambda on, key=key: self.set_cfg(key, on))
            opts.add(box)
        form = QGridLayout()
        form.setVerticalSpacing(8)
        layout_box = QComboBox()
        layout_box.addItem("줄마다 한 색", "rows")
        layout_box.addItem("한 줄을 나눠 씀", "line")
        layout_box.setCurrentIndex(1 if self.cfg.get("out_layout") == "line" else 0)
        layout_box.currentIndexChanged.connect(lambda _: self.set_cfg("out_layout", layout_box.currentData()))
        form.addWidget(label("랙 배치"), 0, 0)
        form.addWidget(layout_box, 0, 1)
        rows = (("in_rows", "접수 홀판 줄 수 (재시작)", 2, 8), ("in_cols", "접수 홀판 한 줄 칸 수 (재시작)", 2, 12),
                ("in_col_step", "집는 칸 간격 (2=1·3·5번)", 1, 3), ("out_cols", "랙 한 색 칸 수", 1, 12),
                ("lift_mm", "들어 올리는 높이 mm", 20, 200), ("vel", "이동 속도", 5, 100),
                ("scan_vel", "라벨 찾기 회전 속도 °/s", 5, 60),
                ("scan_step_deg", "라벨 찾기 회전 단위 ° (작을수록 덜 지나침)", 1, 30),
                ("scan_max_deg", "라벨 찾기 최대 회전각 ° (좌우 각각)", 10, 180),
                ("rack_min_pct", "접수대 색 인정 기준 %", 10, 100))
        for r, (key, text, lo, hi) in enumerate(rows, start=1):
            s = spin(lo, hi, self.cfg[key])
            s.valueChanged.connect(lambda val, key=key: self.set_cfg(key, val))
            form.addWidget(label(text), r, 0)
            form.addWidget(s, r, 1)
        opts.body.addLayout(form)
        grid.addWidget(opts, 1, 1)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        grid.setRowStretch(2, 1)
        return w

    def build_teaching(self):
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 4, 0)
        row.setSpacing(14)
        c = self.controller

        pts = Card("티칭 위치")
        grid = QGridLayout()
        grid.setVerticalSpacing(8)
        grid.setHorizontalSpacing(10)
        self.point_labels = {}
        for r, (name, desc) in enumerate(POINTS):
            grid.addWidget(label(f"{r + 1}  {desc}"), r, 0)
            self.point_labels[name] = label("", "muted")
            grid.addWidget(self.point_labels[name], r, 1)
            grid.addWidget(button("저장", "primary", lambda _, n=name: c.submit(f"{n} 저장", lambda: c.save_point(n))), r, 2)
            grid.addWidget(button("입력", None, lambda _, n=name, d=desc: self.enter_point(n, d)), r, 3)
            grid.addWidget(button("이동", None, lambda _, n=name: self.move_to_point(n)), r, 4)
        grid.setColumnStretch(0, 1)
        pts.body.addLayout(grid)
        pts.body.addStretch()
        self.refresh_points()
        row.addWidget(pts, 3)

        mid = QVBoxLayout()
        mid.setSpacing(14)
        jog = Card("미세 이동")
        self.jog_step = QComboBox()
        for s in (1, 5, 10, 30):
            self.jog_step.addItem(f"{s} mm", s)
        self.jog_step.setCurrentIndex(1)
        jog.add(self.jog_step)
        pad = QGridLayout()
        for text, d, r_, col in (("Y+", (0, 1, 0), 0, 1), ("X-", (-1, 0, 0), 1, 0), ("X+", (1, 0, 0), 1, 2),
                                 ("Y-", (0, -1, 0), 2, 1), ("Z+", (0, 0, 1), 0, 3), ("Z-", (0, 0, -1), 2, 3)):
            pad.addWidget(button(text, None, lambda _, d=d: self.jog(*d)), r_, col)
        jog.body.addLayout(pad)
        grip = QHBoxLayout()
        grip.addWidget(button("잡기", None, lambda: c.submit("잡기", c.link.grip)))
        grip.addWidget(button("놓기", None, lambda: c.submit("놓기", c.link.release)))
        jog.body.addLayout(grip)
        mid.addWidget(jog)

        test = Card("테스트")
        form = QGridLayout()
        form.setVerticalSpacing(8)
        self.t_slot = QComboBox()
        for i in range(n_slots(self.cfg)):
            self.t_slot.addItem(slot_name(self.cfg, i) + ("" if pickable(self.cfg, i) else "  (집기 불가)"), i)
        form.addWidget(label("접수 칸"), 0, 0)
        form.addWidget(self.t_slot, 0, 1)
        form.addWidget(button("위치로", None, lambda: c.submit("접수 칸 확인", lambda: c.test_slot(self.t_slot.currentData()))), 0, 2)
        form.addWidget(button("집기 테스트", None, lambda: c.submit("집기 테스트", lambda: c.test_pick_show(self.t_slot.currentData()))), 0, 3)
        self.t_type = QComboBox()
        for t in TUBE_TYPES:
            self.t_type.addItem(COLOR_NAME[t], t)
        self.t_col = spin(1, 12, 1, 70)
        form.addWidget(label("랙"), 1, 0)
        form.addWidget(self.t_type, 1, 1)
        form.addWidget(self.t_col, 1, 2)
        form.addWidget(button("위치로", None, lambda: c.submit(
            "랙 칸 확인", lambda: c.test_out(self.t_type.currentData(), self.t_col.value() - 1))), 1, 3)
        test.body.addLayout(form)
        r = QHBoxLayout()
        r.addWidget(button("위로 50mm", None, lambda: c.submit("위로", c.lift_up)))
        r.addWidget(button("캡 기준 측정", "primary", lambda: c.submit("캡 기준 측정", c.calibrate_cap)))
        test.body.addLayout(r)
        self.cap_ref_label = test.add(label("", "muted"))
        mid.addWidget(test)
        mid.addStretch()
        row.addLayout(mid, 2)

        logs = Card("로그")
        self.teach_log = logs.add(QListWidget(), 1)
        logs.setMinimumHeight(420)
        row.addWidget(logs, 2)
        return w

    def build_vision(self):
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 4, 0)
        row.setSpacing(14)
        self.vision_role = "booth"
        live = Card("화면")
        seg = QHBoxLayout()
        group = QButtonGroup(self)
        self.vision_seg = []
        for role, text in (("booth", "검수 부스"), ("reception", "접수대")):
            b = button(text, "seg")
            b.setProperty("role", role)
            self.vision_seg.append(b)
            b.setCheckable(True)
            b.setChecked(role == "booth")
            b.clicked.connect(lambda _, role=role: setattr(self, "vision_role", role))
            group.addButton(b)
            seg.addWidget(b)
        seg.addStretch()
        live.body.addLayout(seg)
        self.vision_view = live.add(VideoView("카메라 연결 중"), 1)
        self.vision_view.clicked.connect(self.on_vision_click)
        self.vision_view.setMinimumHeight(360)
        self.vision_readout = live.add(label("", "muted", wrap=True))
        row.addWidget(live, 3)

        side = QVBoxLayout()
        side.setSpacing(14)
        roi = Card("영역  x  y  너비  높이")
        form = QGridLayout()
        form.setVerticalSpacing(8)
        self.roi_spins = {}
        for r, (key, text) in enumerate((("roi_cap", "캡"), ("roi_label", "라벨"))):
            form.addWidget(label(text), r, 0)
            self.roi_spins[key] = []
            for idx in range(4):
                s = spin(0, 5000, self.cfg[key][idx], 72)
                self.roi_spins[key].append(s)
                s.valueChanged.connect(lambda val, key=key, idx=idx: self.set_roi(key, idx, val))
                form.addWidget(s, r, idx + 1)
        roi.body.addLayout(form)
        side.addWidget(roi)

        corners = Card("접수 홀판 꼭짓점  x  y")
        form = QGridLayout()
        form.setVerticalSpacing(8)
        last_row, last_col = chr(ord("A") + self.cfg["in_rows"] - 1), self.cfg["in_cols"]
        self.corner_names = ("A1", f"A{last_col}", f"{last_row}{last_col}", f"{last_row}1")
        self.corner_spins = []
        for r, name in enumerate(self.corner_names):
            form.addWidget(label(f"{name} 칸 캡 중심"), r, 0)
            pair = []
            for idx in range(2):
                s = spin(0, 4000, self.cfg["rack_corners"][r][idx], 72)
                s.valueChanged.connect(lambda val, r=r, idx=idx: self.set_corner(r, idx, val))
                form.addWidget(s, r, idx + 1)
                pair.append(s)
            self.corner_spins.append(pair)
        corners.body.addLayout(form)
        self.corner_clicks = []
        self.corner_hint = corners.add(label("", "muted", wrap=True))
        corners.add(button("화면 클릭으로 맞추기", "primary", self.start_corner_pick))
        side.addWidget(corners)

        cam = Card("카메라 밝기  (0 = 자동)")
        form = QGridLayout()
        form.setVerticalSpacing(8)
        for r, (key, text, hi) in enumerate((("booth_exposure", "부스 노출 (0.1ms)", 5000), ("booth_wb", "부스 화이트밸런스 (K)", 6500),
                                              ("reception_exposure", "접수대 노출 (0.1ms)", 5000), ("reception_wb", "접수대 화이트밸런스 (K)", 6500))):
            form.addWidget(label(text), r, 0)
            s = spin(0, hi, self.cfg.get(key, 0), 90)
            s.setSingleStep(10 if "exposure" in key else 100)
            s.valueChanged.connect(lambda val, key=key: self.set_cfg(key, val))
            form.addWidget(s, r, 1)
        cam.body.addLayout(form)
        cam.add(label("노출을 낮추면 어두워지고 움직임 번짐이 줄어듭니다. 색 학습은 밝기를 정한 뒤에 하세요.", "muted", wrap=True))
        side.addWidget(cam)

        learn = Card("기준 저장")
        r = QHBoxLayout()
        for t in TUBE_TYPES:
            r.addWidget(button(f"{COLOR_NAME[t]} 학습", None, lambda _, t=t: self.learn_color(t)))
        learn.body.addLayout(r)
        learn.add(label("검수 부스 화면: 부스에서 든 튜브로 학습 / 접수대 화면: A1 칸에 꽂은 튜브로 학습", "muted", wrap=True))
        side.addWidget(learn)
        side.addStretch()
        row.addLayout(side, 2)
        return w

    # 신호 처리
    def add_log(self, text, kind="info"):
        stamp = datetime.now().strftime("%H:%M:%S")
        for lst in (self.log_list, self.teach_log):
            item = QListWidgetItem(f"{stamp}   {text}")
            item.setForeground(QColor(LOG_COLOR.get(kind, TEXT)))
            lst.insertItem(0, item)
            while lst.count() > 200:
                lst.takeItem(lst.count() - 1)

    def on_robot_event(self, kind, text):
        self.add_log(text, "ok" if kind == "connected" else "warn" if kind == "disconnected" else "info")
        if kind == "disconnected" and self.controller.auto:
            self.controller.stop_auto()

    def on_frame(self, role, image):
        if role == "reception_raw":       # 비전 보정 탭에는 원본 카메라 화면 (꼭짓점 맞추기용)
            role, show_main = "reception", False
        else:
            show_main = True
            self.camera_errors.pop(role, None)
            self.view[role].show_image(image)
        in_vision_tab = self.pages.currentIndex() == 3 and self.setup_pages.currentIndex() == 2
        if role == self.vision_role and in_vision_tab and (role == "booth" or not show_main):
            self.vision_view.show_image(image)

    def on_camera_error(self, role, text):
        name = "접수대" if role == "reception" else "검수 부스"
        self.view[role].setText(f"{name} 카메라 없음")
        if self.camera_errors.get(role) != text:   # 같은 오류는 한 번만 기록
            self.camera_errors[role] = text
            self.add_log(f"{name} 카메라: {text}", "warn")

    def on_state(self, state):
        color = {"운전 중": PRIMARY_DARK, "손 감지 대기": DANGER, "오류": DANGER}.get(state, MUTED)
        self.state_label.setText(state)
        self.state_label.setStyleSheet(f"font-size:12px; font-weight:700; color:{color};")
        running = self.controller.auto
        self.btn_start.setText("정지" if running else "자동 운전 시작")
        self.btn_start.setObjectName("danger" if running else "primary")
        self.btn_start.setStyle(self.btn_start.style())

    def on_result(self, row):
        reject = row["result"] == "REJECT"
        name = TYPE_LABEL.get(row["result"], "")
        if reject:
            title = f"확인 요청  {row['reason']}"
        elif row.get("place") == "stat":
            title = "응급 전달 칸"
        else:
            title = f"{name} 줄로 분류"
        self.verdict_title.setText(title)
        self.verdict_title.setStyleSheet(f"font-size:18px; font-weight:800; color:{DANGER if reject else PRIMARY_DARK};")
        self.verdict_detail.setText(row["detail"] + ("  (응급)" if row["stat"] == "1" else ""))
        cap = COLOR_NAME.get(row["cap_type"], row["cap_type"])
        values = {"오더": f"#{row['order_id']}", "환자": row["patient"], "검사": row["test"],
                  "캡 색": cap, "캡 높이": row["cap_z"], "처리 시간": f"{row['tat_sec']}초"}
        for key, text in values.items():
            self.verdict_values[key].setText(text)
        if reject:
            self.toast.show_message(f"확인 대기  {row['patient']} ({row['ward']})  {row['reason']}", "warn")
        elif row.get("place") == "stat":
            self.toast.show_message(f"응급 검체 전달  {row['patient']} ({row['ward']})", "error")
        self.refresh_history()
        self.refresh_orders()

    def on_stats(self, s):
        self.kpi_total.value.setText(str(s["total"]))
        self.kpi_pass.value.setText(str(s["pass"]))
        self.kpi_reject.value.setText(str(s["reject"]))
        self.kpi_stat.value.setText(str(s["stat"]))
        self.kpi_tat.value.setText(f"{s['tat']:.0f}초" if s["tat"] is not None else "-")
        self.kpi_total.hint.setText("   ".join(f"{COLOR_NAME[t]} {n}" for t, n in s["by_type"].items()))
        rate = s["reject"] / s["total"] * 100 if s["total"] else 0
        self.kpi_reject.hint.setText(f"{rate:.0f}%")
        self.rack_view.set_state(s["rack"], s["rack_cols"])
        self.reason_chart.set_values(s["reasons"])

    def refresh(self):
        """0.4초마다: 연결 상태, 대기열, 손 감지"""
        st = self.station
        if self.link.connected:
            self.pill_robot.set("로봇 연결", "ok")
            self.conn_robot.setText("연결됨")
            self.conn_robot.setStyleSheet(f"font-size:15px; font-weight:700; color:{PRIMARY_DARK};")
        else:
            self.pill_robot.set("로봇 대기", "idle")
            self.conn_robot.setText("접속 대기")
            self.conn_robot.setStyleSheet(f"font-size:15px; font-weight:700; color:{MUTED};")
        with st.lock:
            blocked, hands = st.blocked(), st.hands
            waiting = {i: dict(s) for i, s in enumerate(st.slots) if s["occupied"] and not s["done"]}
            poses = {i: st.slot_pose(i) for i in waiting}
        if not self.cfg["hand_check"]:
            self.pill_hand.set("손 감지 꺼짐", "idle")
        elif blocked:
            self.pill_hand.set(f"손 감지 {', '.join(slot_name(self.cfg, i) for i in sorted(blocked))}", "bad")
        else:
            self.pill_hand.set("손 없음", "ok")
        self.queue_list.clear()
        pending = {i: s for i, s in waiting.items() if pickable(self.cfg, i)}
        order = []
        while pending:
            i = next_slot(pending)
            order.append(i)
            pending.pop(i)
        if not order:
            self.queue_list.addItem(QListWidgetItem("비어 있음"))
        order += sorted(i for i in waiting if i not in order)      # 집기 불가 칸은 맨 뒤에 표시만
        for rank, i in enumerate(order, start=1):
            s = waiting[i]
            pose = poses[i]
            where = f"({pose[0]:.0f}, {pose[1]:.0f}, {pose[2]:.0f})" if pose else "(티칭 전)"
            num = rank if pickable(self.cfg, i) else "-"
            text = (f"{num}   {slot_name(self.cfg, i)}  {COLOR_NAME.get(s['cap'], '색 미확인')}  {where}   "
                    + (f"#{s['code']}" if s["code"] else "라벨 읽는 중"))
            if not pickable(self.cfg, i):
                text += "   집기 불가 칸"
            if s["stat"]:
                text += "   응급"
            if s["busy"]:
                text += "   처리 중"
            elif i in blocked:
                text += "   손 감지"
            item = QListWidgetItem(text)
            if s["stat"]:
                item.setForeground(QColor(DANGER))
            self.queue_list.addItem(item)
        if self.pages.currentIndex() == 3:
            self.refresh_points()
            b = dict(st.booth)
            text = (f"라벨 {b.get('code') or '-'}     캡 {COLOR_NAME.get(b.get('cap_type'), '-')}     손 {hands}")
            frame = st.frames.get("reception")
            if self.vision_role == "reception" and frame is not None:
                # 접수대: 색이 조금이라도 보이는 칸과 비율 (기준 이상이면 그 색으로 인정)
                need = self.cfg.get("rack_min_pct", 50)
                seen = [f"{slot_name(self.cfg, i)} {COLOR_NAME[t]} {p}%{'' if p >= need else '(미달)'}"
                        for i, (t, p) in enumerate(vision.rack_ratios(frame, self.cfg)) if p >= 10]
                text = f"접수대 색 (기준 {need}%):  " + ("   ".join(seen) or "없음")
            self.vision_readout.setText(text)
            for key, spins in self.roi_spins.items():   # 해상도 변경으로 환산된 값 반영
                for s, v in zip(spins, self.cfg[key]):
                    if s.value() != v:
                        s.blockSignals(True)
                        s.setValue(v)
                        s.blockSignals(False)
            ref = self.cfg.get("cap_ref_z")
            self.cap_ref_label.setText(f"캡 기준 {ref:.1f} mm" if ref is not None else "캡 기준 없음")

    def check_modbus(self):
        if self.modbus.error:
            self.pill_modbus.set("Modbus 오류", "bad")
            self.add_log(self.modbus.error, "error")
        elif self.modbus.write():
            self.pill_modbus.set(f"Modbus {self.cfg['modbus_port']}", "ok")
        else:
            self.pill_modbus.set("Modbus 실패", "bad")

    # 동작
    def toggle_auto(self):
        if self.controller.auto:
            self.controller.stop_auto()
        else:
            self.controller.start_auto()
        self.on_state("운전 중" if self.controller.auto else "정지")

    def clear_rack(self):
        self.controller.clear_rack()
        self.add_log("분류 랙 비움", "info")

    def clear_history(self):
        answer = QMessageBox.question(
            self, "이력 초기화",
            "처리 이력과 사람 판단 기록을 모두 비우고 오늘 집계를 0으로 돌립니다.\n"
            "기존 기록은 backup 폴더로 옮겨 보관합니다. 계속할까요?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        moved = self.controller.clear_history()
        self.refresh_history()
        self.add_log("처리 이력 초기화" + (f" (backup/{', '.join(moved)})" if moved else ""), "info")
        self.toast.show_message("처리 이력 초기화", "ok", 3)

    def refresh_review(self):
        """사람 확인 대기 목록과 응급 전달 상태 표시"""
        with self.station.lock:
            items = list(self.station.review)
            stat_waiting = self.station.stat_waiting
        self.stat_box.setVisible(stat_waiting)
        self.review_list.clear()
        if not items:
            self.review_list.addItem("없음")
        for row in items:
            item = QListWidgetItem(f"#{row['order_id']}  {row['patient']}   {row['reason']}")
            item.setToolTip(row["detail"])
            item.setForeground(QColor(DANGER))
            self.review_list.addItem(item)
        if items:
            self.review_list.setCurrentRow(0)

    def decide(self, decision):
        with self.station.lock:
            count = len(self.station.review)
        row = self.review_list.currentRow()
        if not count or row < 0:
            self.toast.show_message("확인할 튜브를 선택하세요", "warn", 3)
            return
        target, status = self.controller.decide(row, decision)
        self.toast.show_message(f"#{target['order_id']} {target['patient']}  {status}", "ok", 4)
        self.refresh_history()
        self.refresh_orders()

    def set_cfg(self, key, value):
        self.cfg[key] = value
        save_config(self.cfg)

    def set_roi(self, key, idx, value):
        self.cfg[key][idx] = value
        save_config(self.cfg)

    def jog(self, dx, dy, dz):
        s = self.jog_step.currentData()
        self.controller.submit("미세 이동", lambda: self.controller.link.jog(dx * s, dy * s, dz * s))

    def move_to_point(self, name):
        c = self.controller
        if name not in self.station.points:
            self.toast.show_message("저장되지 않은 위치입니다", "warn", 3)
            return
        if name == "HOME":
            c.submit("대기 위치로", c.go_home)
        elif name == "BOOTH":
            c.submit("부스로", c.go_booth)
        else:
            c.submit(f"{name} 이동", lambda: c.go_point(self.station.points[name]["x"]))

    def enter_point(self, name, desc):
        """로봇 연결 없이 좌표 입력: 펜던트에 보이는 posx / posj를 그대로 적거나 붙여 넣기"""
        need_j = name in ("HOME", "BOOTH")       # 관절 이동(movej)을 쓰는 위치
        old = self.station.points.get(name, {})
        dlg = QDialog(self)
        dlg.setWindowTitle(f"{desc} 좌표 입력")
        form = QFormLayout(dlg)
        ex = QLineEdit(", ".join(f"{v:g}" for v in old.get("x", [])))
        ex.setPlaceholderText("x, y, z, rx, ry, rz   예: 350.2, -12.5, 180, 0, 180, 0")
        ej = QLineEdit(", ".join(f"{v:g}" for v in old.get("j") or []))
        ej.setPlaceholderText("J1, J2, J3, J4, J5, J6" + ("  (필수)" if need_j else "  (선택)"))
        for e in (ex, ej):
            e.setMinimumWidth(420)
        form.addRow("posx (mm, 도)", ex)
        form.addRow("posj (도)", ej)
        msg = label("", "muted", wrap=True)
        form.addRow(msg)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons)
        buttons.rejected.connect(dlg.reject)

        def accept():
            try:
                x = parse_pose(ex.text())
                j = parse_pose(ej.text()) if ej.text().strip() else None
                if need_j and j is None:
                    raise ValueError("이 위치는 posj(관절값)도 필요합니다")
            except ValueError as error:
                msg.setText(str(error))
                return
            self.station.points[name] = {"x": x, "j": j}
            save_points(self.station.points)
            self.refresh_points()
            self.add_log(f"{name} 입력: x={x[0]:.1f}, y={x[1]:.1f}, z={x[2]:.1f}", "ok")
            dlg.accept()

        buttons.accepted.connect(accept)
        dlg.exec()

    def refresh_points(self):
        for name, lab in self.point_labels.items():
            p = self.station.points.get(name)
            lab.setText(f"{p['x'][0]:.0f}, {p['x'][1]:.0f}, {p['x'][2]:.0f}" if p else "미저장")
            lab.setStyleSheet(f"color:{PRIMARY_DARK if p else MUTED}; font-weight:700;")

    def learn_color(self, tube_type):
        role = self.vision_role
        with self.station.lock:
            img = self.station.frames.get(role)
        if img is None:
            self.toast.show_message(f"{'접수대' if role == 'reception' else '부스'} 카메라 영상 없음", "warn", 3)
            return
        if role == "reception":
            hue, sat, val, pct = vision.learn_rack_cap(img, self.cfg, tube_type, 0)
            need = self.cfg.get("rack_min_pct", 50)
            text = f"{COLOR_NAME[tube_type]} 저장 (접수대 A1 칸) · 지금 A1 인식 {pct}% (기준 {need}%)"
            kind = "ok" if pct >= need else "warn"
            if pct < need:
                text += " → A1 칸에 튜브가 있는지, 격자가 캡에 맞는지 확인"
        else:
            hue, sat, val = vision.learn_cap(img, self.cfg, tube_type)
            text, kind = f"{COLOR_NAME[tube_type]} 저장 (검수 부스)", "ok"
        save_config(self.cfg)
        self.toast.show_message(text, kind, 5)
        self.add_log(f"{text}  [색상 {hue}, 채도 {sat}, 밝기 {val}]", kind)

    def start_corner_pick(self):
        """네 모서리 칸에 튜브를 꽂은 뒤, 접수대 화면에서 캡 중심을 차례로 클릭"""
        self.vision_role = "reception"
        for b in self.vision_seg:
            b.setChecked(b.property("role") == "reception")
        self.corner_clicks = []
        self.corner_hint.setText(f"네 모서리 칸에 튜브를 꽂고, 화면에서 {self.corner_names[0]} 칸 캡 중심을 클릭하세요")

    def on_vision_click(self, x, y):
        if self.vision_role != "reception" or not self.corner_hint.text():
            return
        self.corner_clicks.append([x, y])
        n = len(self.corner_clicks)
        if n < 4:
            self.corner_hint.setText(f"{', '.join(self.corner_names[:n])} 완료. 다음: {self.corner_names[n]} 칸 캡 중심 클릭")
            return
        for r, (cx, cy) in enumerate(self.corner_clicks):
            for idx, v in enumerate((cx, cy)):
                self.corner_spins[r][idx].blockSignals(True)
                self.corner_spins[r][idx].setValue(v)
                self.corner_spins[r][idx].blockSignals(False)
        self.cfg["rack_corners"] = self.corner_clicks
        save_config(self.cfg)
        self.corner_clicks = []
        self.corner_hint.setText("")
        self.toast.show_message("꼭짓점 저장. 격자가 캡에 맞는지 확인하세요", "ok", 4)

    def set_corner(self, r, idx, value):
        self.cfg["rack_corners"][r][idx] = value
        save_config(self.cfg)

    def start_camera(self, role):
        worker = CameraWorker(self.station, role)
        worker.frame.connect(self.on_frame)
        worker.error.connect(self.on_camera_error)
        worker.start()
        self.cameras[role] = worker

    def apply_cameras(self):
        for role in ("reception", "booth"):
            self.cfg[f"camera_{role}"] = self.cam_spin[role].value()
            old = self.cameras.pop(role, None)
            if old:
                old.running = False
                old.wait(3000)
        save_config(self.cfg)
        for role in ("reception", "booth"):
            self.start_camera(role)
        self.toast.show_message("카메라 다시 연결", "ok", 3)

    def swap_cameras(self):
        a, b = self.cam_spin["reception"].value(), self.cam_spin["booth"].value()
        self.cam_spin["reception"].setValue(b)
        self.cam_spin["booth"].setValue(a)
        self.apply_cameras()

    # 오더와 이력
    def refresh_orders(self):
        orders = list(lis.load_orders().values())[::-1]
        t = self.order_table
        t.setRowCount(len(orders))
        for r, o in enumerate(orders):
            need = lis.required_tube(o)
            stat = o["stat"] == "1"
            done = o["status"] == "접수 완료"
            status_color = PRIMARY_DARK if done else DANGER if o["status"] != "대기" else MUTED
            cells = [chip(f"#{o['order_id']}", TEXT), QTableWidgetItem(o["patient"]), QTableWidgetItem(o["ward"]),
                     QTableWidgetItem(o["test"]), chip(COLOR_NAME.get(need, "?"), TYPE_COLOR.get(need, MUTED)),
                     chip("응급" if stat else "", DANGER), chip(o["status"], status_color),
                     QTableWidgetItem(o["ordered_at"][5:16])]
            for col, item in enumerate(cells):
                t.setItem(r, col, item)

    def add_order(self):
        name = self.f_patient.text().strip()
        if not name:
            self.toast.show_message("환자 이름을 입력하세요", "warn", 3)
            return
        o = lis.add_order(name, self.f_ward.currentText(), self.f_test.currentData(), self.f_stat.isChecked())
        self.f_patient.clear()
        self.f_stat.setChecked(False)
        self.refresh_orders()
        self.toast.show_message(f"#{o['order_id']} 등록", "ok", 3)

    def make_labels(self, selected):
        orders = lis.load_orders()
        if selected:
            rows = {i.row() for i in self.order_table.selectedIndexes()}
            ids = [self.order_table.item(r, 0).text().lstrip("#") for r in rows]
            chosen = [orders[i] for i in ids if i in orders]
            if not chosen:
                self.toast.show_message("오더를 선택하세요", "warn", 3)
                return
        else:
            chosen = list(orders.values())
        style = self.f_style.currentData()
        paths = labels.make_sheet([labels.make_label(o, style) for o in chosen], ROOT / f"labels_{style}.png")
        os.startfile(paths[0])

    def make_demo_labels(self):
        _, pdf = labels.make_demo_sheet(ROOT / "labels_demo.png")
        os.startfile(pdf)

    def make_test_labels(self):
        paths = labels.make_test_sheet(ROOT / "labels_test.png")
        os.startfile(paths[0])

    def refresh_history(self):
        rows = []
        if HISTORY_FILE.exists():
            with HISTORY_FILE.open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))[::-1][:300]
        t = self.history_table
        t.setRowCount(len(rows))
        for r, row in enumerate(rows):
            reject = row["result"] == "REJECT"
            if reject:
                result = "확인 요청"
            elif row.get("place") == "stat":
                result = "응급 전달"
            else:
                result = COLOR_NAME.get(row["result"], row["result"])
            cells = [QTableWidgetItem(row["time"][11:]), chip(f"#{row['order_id']}", TEXT), QTableWidgetItem(row["patient"]),
                     QTableWidgetItem(row["test"]), QTableWidgetItem(COLOR_NAME.get(row["cap_type"], row["cap_type"])),
                     chip(result, DANGER if reject else PRIMARY_DARK),
                     QTableWidgetItem(row["reason"] or ""), QTableWidgetItem(row["tat_sec"])]
            for col, item in enumerate(cells):
                t.setItem(r, col, item)
        self.request_list.clear()
        decisions = []
        if DECISION_FILE.exists():
            with DECISION_FILE.open(encoding="utf-8-sig", newline="") as f:
                decisions = list(csv.DictReader(f))[::-1][:100]
        for d in decisions:
            self.request_list.addItem(f"{d['time'][11:16]}   #{d['order_id']} {d['patient']}   {d['decision']}")
        if not decisions:
            self.request_list.addItem("없음")

    def closeEvent(self, event):
        self.controller.auto = False
        self.controller.alive = False
        for worker in self.cameras.values():
            worker.running = False
        for worker in self.cameras.values():
            worker.wait(2000)
        self.controller.wait(2000)
        self.link.close()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    app.setFont(QFont("Malgun Gothic", 10))
    window = MainWindow()
    window.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
