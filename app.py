"""검체 접수 자동 검수 스테이션 — 메인 UI

실행: FINAL 폴더에서  ..\.vevn\Scripts\python.exe app.py
"""

import csv
import os
import socket
import sys
import time
from datetime import datetime

import cv2
from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QPushButton, QSpinBox,
    QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

import labels
import lis
import vision
from config import POINTS, ROOT, TUBE_TYPES, save_config
from controller import DECISION_FILE, HISTORY_FILE, STEPS, CameraWorker, Controller, Station
from modbus_io import ModbusIO
from robot_link import RobotLink
from rules import REASON_CODE, next_slot
from ui_widgets import (
    BG, DANGER, DANGER_SOFT, MINT_SOFT, MUTED, PRIMARY, PRIMARY_DARK, STYLE, TYPE_COLOR, TYPE_LABEL,
    WARN, WARN_SOFT, BarChart, Card, KpiCard, Pill, RackView, StepBar, Toast, VideoView, label,
)

REASONS = [r for r in REASON_CODE if r]
LOG_COLOR = {"info": "#334155", "ok": PRIMARY_DARK, "warn": "#B45309", "error": DANGER}


class Bridge(QObject):
    """일반 스레드(로봇 소켓)에서 UI로 신호 전달"""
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
    t.verticalHeader().setDefaultSectionSize(40)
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


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("검체 접수 자동 검수 스테이션")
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
        self.add_log("프로그램 시작 — 로봇 접속 대기 중", "info")

    # ── 레이아웃 공통 ─────────────────────────────────
    @staticmethod
    def page(content):
        w = QWidget()
        w.setObjectName("page")
        v = QVBoxLayout(w)
        v.setContentsMargins(28, 24, 28, 24)
        v.setSpacing(18)
        v.addWidget(content)
        return w

    def header(self, title, subtitle, right=None):
        row = QHBoxLayout()
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(title, "pageTitle"))
        texts.addWidget(label(subtitle, "muted"))
        row.addLayout(texts)
        row.addStretch()
        for w in right or []:
            row.addWidget(w)
        return row

    def build_sidebar(self):
        bar = QWidget()
        bar.setObjectName("sidebar")
        bar.setFixedWidth(230)
        v = QVBoxLayout(bar)
        v.setContentsMargins(18, 26, 18, 22)
        v.setSpacing(6)
        logo = QHBoxLayout()
        mark = label("+", "logoMark")
        mark.setFixedSize(44, 44)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.addWidget(mark)
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label("PreLab QC", "logoText"))
        names.addWidget(label("검체 접수 자동 검수", "logoSub"))
        logo.addLayout(names)
        v.addLayout(logo)
        v.addSpacing(28)
        group = QButtonGroup(self)
        for i, text in enumerate(["▦   대시보드", "✚   오더 · 라벨", "☰   처리 이력", "⚙   현장 셋업"]):
            b = button(text, "nav")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _, i=i: self.pages.setCurrentIndex(i))
            group.addButton(b)
            v.addWidget(b)
        v.addStretch()
        info = Card()
        info.body.setContentsMargins(14, 14, 14, 14)
        info.add(label("노트북 IP", "muted"))
        self.side_ip = info.add(label(", ".join(laptop_ips()) or "-", wrap=True))
        self.side_ip.setStyleSheet(f"font-weight:800; color:{PRIMARY_DARK};")
        info.add(label(f"로봇 포트 {self.cfg['socket_port']}\nModbus 포트 {self.cfg['modbus_port']}", "muted", wrap=True))
        v.addWidget(info)
        return bar

    # ── 대시보드 ──────────────────────────────────────
    def build_dashboard(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(16)

        self.pill_robot, self.pill_modbus, self.pill_hand = Pill(), Pill(), Pill()
        self.btn_start = button("▶  자동 운전 시작", "primary", self.toggle_auto)
        self.btn_start.setMinimumHeight(42)
        today = datetime.now().strftime("%Y년 %m월 %d일")
        v.addLayout(self.header("검체 접수 대시보드", f"Pre-analytical QC Cobot Station · {today}",
                                [self.pill_robot, self.pill_modbus, self.pill_hand, self.btn_start]))
        self.toast = Toast()
        v.addWidget(self.toast)

        kpis = QHBoxLayout()
        kpis.setSpacing(16)
        self.kpi_total = KpiCard("∑", "오늘 처리", PRIMARY)
        self.kpi_pass = KpiCard("✓", "검수 통과", "#0EA5E9")
        self.kpi_reject = KpiCard("✕", "사람 확인 요청", DANGER)
        self.kpi_stat = KpiCard("!", "응급 우선 처리", WARN)
        self.kpi_tat = KpiCard("◷", "평균 처리 시간", "#8B5CF6")
        for k in (self.kpi_total, self.kpi_pass, self.kpi_reject, self.kpi_stat, self.kpi_tat):
            kpis.addWidget(k)
        v.addLayout(kpis)

        mid = QHBoxLayout()
        mid.setSpacing(16)
        self.view = {"reception": VideoView("접수대 카메라 연결 중…"), "booth": VideoView("검수 부스 카메라 연결 중…")}
        cam1 = Card("접수대", "칸 점유 · 라벨 사전 판독 · 손 감지")
        cam1.add(self.view["reception"], 1)
        cam2 = Card("검수 부스", "라벨 · 캡 색 · 채혈량 실시간 분석")
        cam2.add(self.view["booth"], 1)
        mid.addWidget(cam1, 3)
        mid.addWidget(cam2, 3)

        side = QVBoxLayout()
        side.setSpacing(16)
        self.state_label = label("대기", None)
        self.state_label.setStyleSheet(f"font-size:13px; font-weight:700; color:{MUTED};")
        work = Card("현재 작업", None, self.state_label)
        self.step_bar = StepBar(STEPS)
        work.add(self.step_bar)
        self.stat_box = QWidget()
        stat_row = QHBoxLayout(self.stat_box)
        stat_row.setContentsMargins(0, 0, 0, 0)
        stat_label = label("🚑  응급 검체가 전달 칸에 있습니다")
        stat_label.setStyleSheet(f"color:{DANGER}; font-weight:800;")
        stat_row.addWidget(stat_label, 1)
        stat_row.addWidget(button("가져감 ✓", "danger", self.controller.stat_taken))
        self.stat_box.setObjectName("statBox")
        self.stat_box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        stat_row.setContentsMargins(12, 6, 6, 6)
        self.stat_box.hide()
        work.add(self.stat_box)
        side.addWidget(work)

        verdict = Card("최근 판정")
        self.verdict_title = verdict.add(label("아직 처리한 튜브가 없습니다"))
        self.verdict_title.setStyleSheet(f"font-size:20px; font-weight:800; color:{MUTED};")
        self.verdict_detail = verdict.add(label("", "muted", wrap=True))
        self.verdict_grid = QGridLayout()
        self.verdict_grid.setHorizontalSpacing(18)
        self.verdict_values = {}
        for i, key in enumerate(["오더", "환자", "검사", "캡", "채혈량", "캡 높이"]):
            self.verdict_grid.addWidget(label(key, "muted"), i // 2, (i % 2) * 2)
            self.verdict_values[key] = label("-")
            self.verdict_values[key].setStyleSheet("font-weight:700;")
            self.verdict_grid.addWidget(self.verdict_values[key], i // 2, (i % 2) * 2 + 1)
        verdict.body.addLayout(self.verdict_grid)
        verdict.body.addStretch()
        side.addWidget(verdict, 1)
        mid.addLayout(side, 2)
        v.addLayout(mid, 5)

        bottom = QHBoxLayout()
        bottom.setSpacing(16)
        queue = Card("대기열", "응급(STAT) 우선 → 먼저 들어온 순")
        self.queue_list = queue.add(QListWidget(), 1)
        rack = Card("분류 거치대", "분석기 투입 대기", button("거치대 비움", None, self.clear_rack))
        self.rack_view = rack.add(RackView(TUBE_TYPES), 1)
        review = Card("사람 확인 대기", "로봇이 1차 반려 → 최종 판단은 사람")
        self.review_list = review.add(QListWidget(), 1)
        actions = QHBoxLayout()
        for text, decision, kind in (("재채혈 요청", "recollect", "danger"), ("재라벨·재투입", "resubmit", None),
                                     ("정상 처리", "approve", "primary")):
            actions.addWidget(button(text, kind, lambda _, d=decision: self.decide(d)))
        review.body.addLayout(actions)
        logs = Card("실시간 로그")
        self.log_list = logs.add(QListWidget(), 1)
        bottom.addWidget(queue, 2)
        bottom.addWidget(review, 3)
        bottom.addWidget(rack, 3)
        bottom.addWidget(logs, 3)
        v.addLayout(bottom, 3)
        return w

    # ── 오더 · 라벨 ───────────────────────────────────
    def build_orders(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(16)
        v.addLayout(self.header("오더 · 라벨", "가상 병원 전산(OCS/LIS) — 오더를 등록하고 튜브 라벨을 인쇄합니다"))
        row = QHBoxLayout()
        row.setSpacing(16)
        orders = Card("검사 오더", "라벨의 바코드/QR = 오더 번호", button("새로고침", None, self.refresh_orders))
        self.order_table = orders.add(table(["오더", "환자", "병동", "검사", "필요 튜브", "응급", "상태", "오더 시각"]), 1)
        row.addWidget(orders, 3)

        right = QVBoxLayout()
        right.setSpacing(16)
        form = Card("새 오더 등록", "의사 처방 화면 역할")
        self.f_patient = QLineEdit(placeholderText="환자 이름")
        self.f_ward = QComboBox()
        self.f_ward.addItems(["외래", "내과 병동", "외과 병동", "응급실", "중환자실"])
        self.f_test = QComboBox()
        for test, tube in lis.TESTS.items():
            self.f_test.addItem(f"{test}  →  {TYPE_LABEL[tube]}", test)
        self.f_stat = QCheckBox("응급(STAT) 오더")
        for title, widget in (("환자", self.f_patient), ("병동", self.f_ward), ("검사", self.f_test)):
            form.add(label(title, "muted"))
            form.add(widget)
        form.add(self.f_stat)
        form.add(button("오더 등록", "primary", self.add_order))
        right.addWidget(form)

        lab = Card("라벨 인쇄", "A4 라벨지에 '실제 크기(100%)'로 인쇄")
        self.f_style = QComboBox()
        self.f_style.addItem("세로 바코드 (권장 · 14mm 튜브에서 안정적)", "barcode")
        self.f_style.addItem("QR 코드 12mm (가는 튜브에선 불안정)", "qr")
        lab.add(self.f_style)
        lab.add(button("선택한 오더 라벨 만들기", None, lambda: self.make_labels(selected=True)))
        lab.add(button("전체 오더 라벨 만들기", None, lambda: self.make_labels(selected=False)))
        lab.add(button("인식 테스트 용지 만들기", None, self.make_test_labels))
        right.addWidget(lab)
        right.addStretch()
        row.addLayout(right, 1)
        v.addLayout(row, 1)
        return w

    # ── 이력 ──────────────────────────────────────────
    def build_history(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(16)
        v.addLayout(self.header("처리 이력", "모든 튜브의 판정 기록 (history.csv) — 추적성 확보",
                                [button("CSV 열기", None, lambda: os.startfile(HISTORY_FILE) if HISTORY_FILE.exists() else None)]))
        row = QHBoxLayout()
        row.setSpacing(16)
        hist = Card("판정 기록", "최근 순")
        self.history_table = hist.add(table(["시각", "오더", "환자", "검사", "캡", "채혈량", "결과", "사유", "처리(초)"]), 1)
        header = self.history_table.horizontalHeader()
        for col in (0, 1, 2, 4, 5, 6, 8):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        row.addWidget(hist, 3)
        right = QVBoxLayout()
        right.setSpacing(16)
        reasons = Card("1차 반려 사유", "오늘 누적")
        self.reason_chart = reasons.add(BarChart(REASONS), 1)
        right.addWidget(reasons, 2)
        req = Card("사람 판단 기록", "확인 대기 튜브에 대한 최종 결정 (decisions.csv)")
        self.request_list = req.add(QListWidget(), 1)
        right.addWidget(req, 3)
        row.addLayout(right, 2)
        v.addLayout(row, 1)
        return w

    # ── 현장 셋업 ──────────────────────────────────────
    def build_setup(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(16)
        seg = QHBoxLayout()
        self.setup_pages = QStackedWidget()
        group = QButtonGroup(self)
        for i, text in enumerate(["① 연결", "② 티칭", "③ 비전 보정"]):
            b = button(text, "seg")
            b.setCheckable(True)
            b.setChecked(i == 0)
            b.clicked.connect(lambda _, i=i: self.setup_pages.setCurrentIndex(i))
            group.addButton(b)
            seg.addWidget(b)
        seg_box = QWidget()
        seg_box.setLayout(seg)
        v.addLayout(self.header("현장 셋업", "현장에서는 이 화면만 사용합니다: 연결 → 티칭 → 비전 보정", [seg_box]))
        self.setup_pages.addWidget(self.build_connection())
        self.setup_pages.addWidget(self.build_teaching())
        self.setup_pages.addWidget(self.build_vision())
        v.addWidget(self.setup_pages, 1)
        return w

    def build_connection(self):
        w = QWidget()
        grid = QGridLayout(w)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(16)

        ip = Card("1. 노트북 IP를 로봇 프로그램에 입력", "robot.drl 맨 위  PC_IP = \"여기\"  에 아래 주소를 넣으세요")
        ips = laptop_ips()
        ip.add(label("\n".join(ips) or "네트워크 연결 없음", "bigIp"))
        ip.add(label("주소가 여러 개면 로봇과 같은 대역(앞 세 자리가 같은 것)을 쓰세요.\n"
                     f"포트는 {self.cfg['socket_port']} (robot.drl의 PORT와 같음)", "muted", wrap=True))
        self.conn_robot = ip.add(label("로봇: 접속 대기 중"))
        self.conn_robot.setStyleSheet("font-size:15px; font-weight:700;")
        ip.body.addStretch()
        grid.addWidget(ip, 0, 0, 2, 1)

        cams = Card("2. 카메라 배정", "영상이 바뀌어 나오면 '서로 바꾸기'")
        self.cam_spin = {}
        for role, text in (("reception", "접수대 카메라 번호"), ("booth", "검수 부스 카메라 번호")):
            r = QHBoxLayout()
            r.addWidget(label(text))
            spin = QSpinBox()
            spin.setRange(0, 9)
            spin.setValue(int(self.cfg[f"camera_{role}"]) if str(self.cfg[f"camera_{role}"]).isdigit() else 0)
            self.cam_spin[role] = spin
            r.addWidget(spin)
            cams.body.addLayout(r)
        r = QHBoxLayout()
        r.addWidget(button("적용", "primary", self.apply_cameras))
        r.addWidget(button("서로 바꾸기", None, self.swap_cameras))
        cams.body.addLayout(r)
        cams.body.addStretch()
        grid.addWidget(cams, 0, 1)

        opts = Card("3. 검사 옵션", "현장에서 불안정한 기능은 꺼도 시연이 계속됩니다")
        for key, text in (("hand_check", "손 감지 시 로봇 대기"), ("cap_check", "캡 체결 검사 (순응제어)"),
                          ("fill_check", "채혈량 검사 (하늘 튜브, 이번엔 사용 안 함)"), ("speech", "음성 안내")):
            box = QCheckBox(text)
            box.setChecked(bool(self.cfg[key]))
            box.toggled.connect(lambda on, key=key: self.set_cfg(key, on))
            opts.add(box)
        r = QHBoxLayout()
        r.addWidget(label("분류 거치대 배치"))
        layout_box = QComboBox()
        layout_box.addItem("줄마다 종류 하나 (3줄)", "rows")
        layout_box.addItem("한 줄을 종류별 구간으로 나눔", "line")
        layout_box.setCurrentIndex(1 if self.cfg.get("out_layout") == "line" else 0)
        layout_box.currentIndexChanged.connect(lambda _: self.set_cfg("out_layout", layout_box.currentData()))
        layout_box.setFixedWidth(220)
        r.addWidget(layout_box)
        opts.body.addLayout(r)
        for key, text, lo, hi in (("in_slots", "접수대 칸 수 (재시작 후 적용)", 2, 8),
                                  ("out_cols", "튜브 종류 하나당 칸 수", 1, 12), ("lift_mm", "들어 올리는 높이(mm)", 20, 200),
                                  ("insert_mm", "꽂기 전 멈춤 높이(mm)", 5, 100), ("vel", "이동 속도", 5, 100),
                                  ("approach_vel", "접근 속도", 5, 60), ("fill_min_pct", "채혈량 기준(%)", 50, 100),
                                  ("cap_tol_mm", "캡 높이 허용 오차(mm)", 1, 20),
                                  ("slot_diff_thr", "칸 감지 기준 (낮을수록 민감)", 3, 60)):
            r = QHBoxLayout()
            r.addWidget(label(text))
            spin = QSpinBox()
            spin.setRange(lo, hi)
            spin.setValue(int(self.cfg[key]))
            spin.valueChanged.connect(lambda val, key=key: self.set_cfg(key, val))
            spin.setFixedWidth(110)
            r.addWidget(spin)
            opts.body.addLayout(r)
        grid.addWidget(opts, 1, 1)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        return w

    def build_teaching(self):
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)

        pts = Card("티칭 위치", "로봇을 위치에 둔 뒤 '저장'. 그리퍼로 튜브를 잡는 높이 기준")
        grid = QGridLayout()
        grid.setVerticalSpacing(10)
        self.point_labels = {}
        c = self.controller
        for r, (name, desc) in enumerate(POINTS):
            grid.addWidget(label(f"{r + 1}. {desc}"), r, 0)
            self.point_labels[name] = label("", "muted")
            grid.addWidget(self.point_labels[name], r, 1)
            grid.addWidget(button("현재 위치 저장", "primary", lambda _, n=name: c.submit(f"{n} 저장", lambda: c.save_point(n))), r, 2)
            grid.addWidget(button("이동", None, lambda _, n=name: self.move_to_point(n)), r, 3)
        pts.body.addLayout(grid)
        pts.add(label("• 접수대·분류 거치대는 양 끝만 저장하면 사이 칸은 자동 계산됩니다.\n"
                      "• 분류 랙: 줄마다 캡 스티커 색 하나 (보라 → 노랑 → 하늘 순서). 칸 수는 ① 연결 탭에서 설정.\n"
                      "• 직접교시가 프로그램 실행 중 안 되면: 프로그램 정지 → 손으로 이동 → 다시 실행 → '저장'.",
                      "muted", wrap=True))
        pts.body.addStretch()
        self.refresh_points()
        row.addWidget(pts, 3)

        mid = QVBoxLayout()
        mid.setSpacing(16)
        jog = Card("미세 이동", "베이스 좌표 기준")
        self.jog_step = QComboBox()
        for s in (1, 5, 10, 30):
            self.jog_step.addItem(f"{s} mm", s)
        self.jog_step.setCurrentIndex(1)
        jog.add(self.jog_step)
        pad = QGridLayout()
        for text, d, r_, col in (("Y+", (0, 1, 0), 0, 1), ("X-", (-1, 0, 0), 1, 0), ("X+", (1, 0, 0), 1, 2),
                                 ("Y-", (0, -1, 0), 2, 1), ("Z+ ▲", (0, 0, 1), 0, 3), ("Z- ▼", (0, 0, -1), 2, 3)):
            b = button(text, None, lambda _, d=d: self.jog(*d))
            b.setMinimumHeight(40)
            pad.addWidget(b, r_, col)
        jog.body.addLayout(pad)
        grip = QHBoxLayout()
        grip.addWidget(button("그리퍼 잡기", None, lambda: c.submit("잡기", c.link.grip)))
        grip.addWidget(button("그리퍼 놓기", None, lambda: c.submit("놓기", c.link.release)))
        jog.body.addLayout(grip)
        mid.addWidget(jog)

        test = Card("단계 테스트", "좌표가 맞는지 하나씩 확인")
        self.t_slot = QSpinBox()
        self.t_slot.setRange(1, self.cfg["in_slots"])
        r = QHBoxLayout()
        r.addWidget(label("접수대 칸"))
        r.addWidget(self.t_slot)
        test.body.addLayout(r)
        test.add(button("그 칸 잡는 위치로", None, lambda: c.submit("접수대 칸 확인", lambda: c.test_slot(self.t_slot.value() - 1))))
        test.add(button("그 칸 튜브 집기 → 부스 판정 → 제자리", None,
                        lambda: c.submit("집기·판정 테스트", lambda: c.test_pick_show(self.t_slot.value() - 1))))
        self.t_type = QComboBox()
        for t in TUBE_TYPES:
            self.t_type.addItem(TYPE_LABEL[t], t)
        self.t_col = QSpinBox()
        self.t_col.setRange(1, 12)
        r = QHBoxLayout()
        r.addWidget(label("분류"))
        r.addWidget(self.t_type)
        r.addWidget(self.t_col)
        test.body.addLayout(r)
        test.add(button("그 분류 칸 위치로", None,
                        lambda: c.submit("분류 칸 확인", lambda: c.test_out(self.t_type.currentData(), self.t_col.value() - 1))))
        test.add(button("위로 50mm", None, lambda: c.submit("위로", c.lift_up)))
        test.add(button("캡 기준 높이 측정 (1번 칸 정상 튜브)", "primary", lambda: c.submit("캡 기준 측정", c.calibrate_cap)))
        self.cap_ref_label = test.add(label("", "muted"))
        test.body.addStretch()
        mid.addWidget(test, 1)
        row.addLayout(mid, 2)

        logs = Card("로그")
        self.teach_log = logs.add(QListWidget(), 1)
        row.addWidget(logs, 2)
        return w

    def build_vision(self):
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(16)
        self.vision_role = "booth"
        live = Card("실시간 화면", "ROI 숫자를 바꾸면 바로 반영되고 자동 저장됩니다")
        seg = QHBoxLayout()
        group = QButtonGroup(self)
        for role, text in (("booth", "검수 부스"), ("reception", "접수대")):
            b = button(text, "seg")
            b.setCheckable(True)
            b.setChecked(role == "booth")
            b.clicked.connect(lambda _, role=role: setattr(self, "vision_role", role))
            group.addButton(b)
            seg.addWidget(b)
        seg.addStretch()
        live.body.addLayout(seg)
        self.vision_view = live.add(VideoView("카메라 연결 중…"), 1)
        self.vision_readout = live.add(label("", "muted", wrap=True))
        row.addWidget(live, 3)

        side = QVBoxLayout()
        side.setSpacing(16)
        roi = Card("영역(ROI)  x · y · 너비 · 높이")
        for key, text in (("roi_cap", "캡 (부스)"), ("roi_label", "라벨 (부스)"), ("roi_liquid", "액체 띠 (부스)"),
                          ("roi_rack", "접수대 전체 (접수대 카메라)")):
            roi.add(label(text, "muted"))
            r = QHBoxLayout()
            for idx in range(4):
                spin = QSpinBox()
                spin.setRange(0, 4000)
                spin.setValue(int(self.cfg[key][idx]))
                spin.valueChanged.connect(lambda val, key=key, idx=idx: self.set_roi(key, idx, val))
                r.addWidget(spin)
            roi.body.addLayout(r)
        side.addWidget(roi)

        learn = Card("기준 저장", "부스에 튜브를 든 상태(또는 손으로 대고)에서 누르세요")
        r = QHBoxLayout()
        for t in TUBE_TYPES:
            b = button(f"{TYPE_LABEL[t].split()[0]} 스티커 학습", None, lambda _, t=t: self.learn_color(t))
            b.setStyleSheet(f"border:2px solid {TYPE_COLOR[t]};")
            r.addWidget(b)
        learn.body.addLayout(r)
        learn.add(button("가득 찬 튜브로 채혈량 100% 기준 저장", None, self.save_full_level))
        learn.add(button("빈 접수대 기준 영상 저장 (튜브 모두 치운 상태)", None, self.save_empty_rack))
        learn.body.addStretch()
        side.addWidget(learn, 1)
        row.addLayout(side, 2)
        return w

    # ── 신호 처리 ─────────────────────────────────────
    def add_log(self, text, kind="info"):
        stamp = datetime.now().strftime("%H:%M:%S")
        for lst in (self.log_list, self.teach_log):
            item = QListWidgetItem(f"{stamp}   {text}")
            item.setForeground(QColor(LOG_COLOR.get(kind, "#334155")))
            lst.insertItem(0, item)
            while lst.count() > 200:
                lst.takeItem(lst.count() - 1)

    def on_robot_event(self, kind, text):
        self.add_log(text, "ok" if kind == "connected" else "warn" if kind == "disconnected" else "info")
        if kind == "disconnected" and self.controller.auto:
            self.controller.stop_auto()

    def on_frame(self, role, image):
        self.camera_errors.pop(role, None)
        self.view[role].show_image(image)
        if role == self.vision_role and self.pages.currentIndex() == 3 and self.setup_pages.currentIndex() == 2:
            self.vision_view.show_image(image)

    def on_camera_error(self, role, text):
        name = "접수대" if role == "reception" else "검수 부스"
        self.view[role].setText(f"{name} 카메라: {text}")
        if self.camera_errors.get(role) != text:   # 같은 오류는 한 번만 기록
            self.camera_errors[role] = text
            self.add_log(f"{name} 카메라: {text}", "warn")

    def on_state(self, state):
        color = {"운전 중": PRIMARY_DARK, "손 감지 대기": "#B45309", "오류": DANGER}.get(state, MUTED)
        self.state_label.setText(state)
        self.state_label.setStyleSheet(f"font-size:13px; font-weight:700; color:{color};")
        running = self.controller.auto
        self.btn_start.setText("■  자동 운전 정지" if running else "▶  자동 운전 시작")
        self.btn_start.setObjectName("danger" if running else "primary")
        self.btn_start.setStyle(self.btn_start.style())

    def on_result(self, row):
        reject = row["result"] == "REJECT"
        color = DANGER if reject else TYPE_COLOR[row["result"]]
        if reject:
            title = f"사람 확인 요청 · {row['reason']}"
        elif row.get("place") == "stat":
            title = f"통과 → 응급 전달 칸 ({TYPE_LABEL[row['result']]})"
        else:
            title = f"통과 → {TYPE_LABEL[row['result']]} 거치대"
        self.verdict_title.setText(title)
        self.verdict_title.setStyleSheet(f"font-size:20px; font-weight:800; color:{color};")
        self.verdict_detail.setText(row["detail"] + ("   ·   응급" if row["stat"] == "1" else ""))
        values = {"오더": f"#{row['order_id']}", "환자": row["patient"], "검사": row["test"],
                  "캡": row["cap_type"], "채혈량": f"{row['fill_pct']}%" if row["fill_pct"] != "-" else "-",
                  "캡 높이": row["cap_z"]}
        for key, text in values.items():
            self.verdict_values[key].setText(text)
        if reject:
            self.toast.show_message(f"확인 대기 바구니 확인 — {row['patient']} ({row['ward']}) · {row['reason']}: {row['detail']}", "warn")
        elif row.get("place") == "stat":
            self.toast.show_message(f"🚑 응급 검체 전달 — {row['patient']} ({row['ward']}) · 바로 분석기로", "error")
        self.refresh_history()
        self.refresh_orders()

    def on_stats(self, s):
        self.kpi_total.value.setText(str(s["total"]))
        self.kpi_pass.value.setText(str(s["pass"]))
        self.kpi_reject.value.setText(str(s["reject"]))
        self.kpi_stat.value.setText(str(s["stat"]))
        self.kpi_tat.value.setText(f"{s['tat']:.0f}초" if s["tat"] is not None else "-")
        rate = s["reject"] / s["total"] * 100 if s["total"] else 0
        self.kpi_total.hint.setText("  ".join(f"{TYPE_LABEL[t].split()[0]} {n}" for t, n in s["by_type"].items()))
        self.kpi_reject.hint.setText(f"1차 반려율 {rate:.0f}% · 최종 판단은 사람")
        self.kpi_pass.hint.setText("종류별 거치대로 자동 분류")
        self.kpi_stat.hint.setText("대기열 맨 앞으로 끼워 처리")
        self.kpi_tat.hint.setText("접수대에 놓인 순간 → 분류 완료")
        self.rack_view.set_state(s["rack"], s["rack_cols"])
        self.reason_chart.set_values(s["reasons"])

    def refresh(self):
        """0.4초마다: 연결 상태, 대기열, 손 감지"""
        st = self.station
        if self.link.connected:
            self.pill_robot.set("로봇 연결", PRIMARY_DARK, MINT_SOFT)
            self.conn_robot.setText("로봇: 연결됨 ✓")
            self.conn_robot.setStyleSheet(f"font-size:15px; font-weight:700; color:{PRIMARY_DARK};")
        else:
            self.pill_robot.set("로봇 대기", MUTED, "#EEF2F1")
            self.conn_robot.setText("로봇: 접속 대기 중 (robot.drl 실행)")
            self.conn_robot.setStyleSheet(f"font-size:15px; font-weight:700; color:{MUTED};")
        with st.lock:
            blocked, hands = st.blocked(), st.hands
            waiting = {i: dict(s) for i, s in enumerate(st.slots) if s["occupied"] and not s["done"]}
        if not self.cfg["hand_check"]:
            self.pill_hand.set("손 감지 꺼짐", MUTED, "#EEF2F1")
        elif blocked:
            names = ", ".join(str(i + 1) for i in sorted(blocked))
            self.pill_hand.set(f"손 감지 · {names}번 칸 회피", "#B45309", WARN_SOFT)
        else:
            self.pill_hand.set("작업 영역 안전", PRIMARY_DARK, MINT_SOFT)
        self.queue_list.clear()
        order = []
        pending = dict(waiting)
        while pending:
            i = next_slot(pending)
            order.append(i)
            pending.pop(i)
        if not order:
            self.queue_list.addItem(QListWidgetItem("접수대가 비어 있습니다"))
        for rank, i in enumerate(order, start=1):
            s = waiting[i]
            text = f"{rank}.  접수대 {i + 1}번 칸   " + (f"#{s['code']}" if s["code"] else "라벨 확인 전")
            if s["busy"]:
                text += "   · 처리 중"
            elif i in blocked:
                text += "   · 손 감지, 잠시 건너뜀"
            item = QListWidgetItem(("🚑 응급   " if s["stat"] else "") + text)
            if s["stat"]:
                item.setBackground(QColor(DANGER_SOFT))
                item.setForeground(QColor(DANGER))
            self.queue_list.addItem(item)
        # 현장 셋업 화면 수치
        if self.pages.currentIndex() == 3:
            self.refresh_points()
            b = dict(st.booth)
            fill = b.get("fill_pct")
            self.vision_readout.setText(
                f"라벨: {b.get('code') or '-'}   ·   캡: {b.get('cap_type') or '-'}   ·   "
                f"채혈량: {f'{fill:.0f}%' if fill is not None else '-'} (액면 y={b.get('liquid_top')})   ·   "
                f"빈 접수대 기준: {'저장됨' if st.empty_ref is not None else '없음'}   ·   손 {hands}개")
            ref = self.cfg.get("cap_ref_z")
            self.cap_ref_label.setText(f"캡 기준 높이: {ref:.1f}mm" if ref is not None else "캡 기준 높이: 미측정 (측정 전엔 캡 검사 생략)")

    def check_modbus(self):
        if self.modbus.error:
            self.pill_modbus.set("Modbus 오류", DANGER, DANGER_SOFT)
            self.add_log(self.modbus.error, "error")
        elif self.modbus.write():
            self.pill_modbus.set(f"Modbus :{self.cfg['modbus_port']}", PRIMARY_DARK, MINT_SOFT)
        else:
            self.pill_modbus.set("Modbus 연결 실패", DANGER, DANGER_SOFT)

    # ── 동작 ──────────────────────────────────────────
    def toggle_auto(self):
        if self.controller.auto:
            self.controller.stop_auto()
        else:
            self.controller.start_auto()
        self.on_state("운전 중" if self.controller.auto else "정지")

    def clear_rack(self):
        self.controller.clear_rack()
        self.add_log("분류 거치대 비움", "info")

    def refresh_review(self):
        """사람 확인 대기 목록과 응급 전달 상태 표시"""
        with self.station.lock:
            items = list(self.station.review)
            stat_waiting = self.station.stat_waiting
        self.stat_box.setVisible(stat_waiting)
        self.review_list.clear()
        if not items:
            self.review_list.addItem("확인할 튜브가 없습니다")
        for row in items:
            item = QListWidgetItem(f"⚠  #{row['order_id']}  {row['patient']} · {row['ward']}\n"
                                   f"     {row['reason']} — {row['detail']}")
            item.setBackground(QColor(WARN_SOFT))
            self.review_list.addItem(item)
        if items:
            self.review_list.setCurrentRow(0)

    def decide(self, decision):
        with self.station.lock:
            count = len(self.station.review)
        row = self.review_list.currentRow()
        if not count or row < 0:
            self.toast.show_message("확인 대기 튜브를 먼저 선택하세요", "warn", 3)
            return
        target, status = self.controller.decide(row, decision)
        hint = {"재채혈 요청": "병동에 재채혈 요청을 보냈습니다",
                "재라벨 후 재투입": "라벨을 고쳐 접수대에 다시 올려 주세요",
                "사람 확인 정상": "사람이 정상으로 확인 — 분석기로 직접 옮겨 주세요"}[status]
        self.toast.show_message(f"#{target['order_id']} {target['patient']}: {hint}", "ok", 5)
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
            self.toast.show_message(f"{name}은(는) 아직 저장되지 않았습니다", "warn")
            return
        if name == "HOME":
            c.submit("HOME 이동", c.go_home)
        elif name == "BOOTH":
            c.submit("부스 이동", c.go_booth)
        else:
            c.submit(f"{name} 이동", lambda: c.go_point(self.station.points[name]["x"]))

    def refresh_points(self):
        for name, lab in self.point_labels.items():
            p = self.station.points.get(name)
            lab.setText(f"✓  {p['x'][0]:.0f}, {p['x'][1]:.0f}, {p['x'][2]:.0f}" if p else "미저장")
            lab.setStyleSheet(f"color:{PRIMARY_DARK if p else DANGER}; font-weight:700;")

    def learn_color(self, tube_type):
        with self.station.lock:
            img = self.station.frames.get("booth")
        if img is None:
            self.toast.show_message("부스 카메라 영상이 없습니다", "warn")
            return
        h, s, v = vision.learn_cap(img, self.cfg, tube_type)
        save_config(self.cfg)
        self.toast.show_message(f"{tube_type} 캡 색 저장 (H={h}, S={s}, V={v})", "ok", 4)

    def save_full_level(self):
        with self.station.lock:
            img = self.station.frames.get("booth")
        row = vision.liquid_row(img, self.cfg) if img is not None else None
        if row is None:
            self.toast.show_message("액체를 찾지 못했습니다. '액체 띠' ROI를 튜브의 액체 위치에 맞추세요", "warn")
            return
        self.set_cfg("liquid_full_row", row)
        self.toast.show_message(f"채혈량 100% 기준 저장 (y={row})", "ok", 4)

    def save_empty_rack(self):
        with self.station.lock:
            img = self.station.frames.get("reception")
        if img is None:
            self.toast.show_message("접수대 카메라 영상이 없습니다", "warn")
            return
        vision.imwrite(ROOT / "empty_rack.png", img)
        self.station.empty_ref = img.copy()
        self.toast.show_message("빈 접수대 기준 영상 저장", "ok", 4)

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

    # ── 오더·이력 ─────────────────────────────────────
    def refresh_orders(self):
        orders = list(lis.load_orders().values())[::-1]
        t = self.order_table
        t.setRowCount(len(orders))
        for r, o in enumerate(orders):
            need = lis.required_tube(o)
            stat = o["stat"] == "1"
            status_color = DANGER if o["status"].startswith("반려") else PRIMARY_DARK if o["status"] == "접수 완료" else MUTED
            cells = [chip(f"#{o['order_id']}", "#10261F"), QTableWidgetItem(o["patient"]), QTableWidgetItem(o["ward"]),
                     QTableWidgetItem(o["test"]), chip(TYPE_LABEL.get(need, "?"), TYPE_COLOR.get(need, MUTED)),
                     chip("응급" if stat else "-", DANGER if stat else MUTED), chip(o["status"], status_color),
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
        self.toast.show_message(f"오더 #{o['order_id']} 등록 — 라벨을 인쇄해 튜브에 붙이세요", "ok", 4)

    def make_labels(self, selected):
        orders = lis.load_orders()
        if selected:
            rows = {i.row() for i in self.order_table.selectedIndexes()}
            ids = [self.order_table.item(r, 0).text().lstrip("#") for r in rows]
            chosen = [orders[i] for i in ids if i in orders]
            if not chosen:
                self.toast.show_message("표에서 오더를 먼저 선택하세요", "warn", 3)
                return
        else:
            chosen = list(orders.values())
        style = self.f_style.currentData()
        paths = labels.make_sheet([labels.make_label(o, style) for o in chosen], ROOT / f"labels_{style}.png")
        os.startfile(paths[0])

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
            result = "확인 요청" if reject else ("응급 전달" if row.get("place") == "stat" else f"통과 · {row['result']}")
            cells = [QTableWidgetItem(row["time"][11:]), chip(f"#{row['order_id']}", "#10261F"), QTableWidgetItem(row["patient"]),
                     QTableWidgetItem(row["test"]), QTableWidgetItem(row["cap_type"]),
                     QTableWidgetItem(f"{row['fill_pct']}%" if row["fill_pct"] != "-" else "-"),
                     chip(result, DANGER if reject else TYPE_COLOR.get(row["result"], PRIMARY)),
                     QTableWidgetItem(row["reason"] or "-"), QTableWidgetItem(row["tat_sec"])]
            for col, item in enumerate(cells):
                t.setItem(r, col, item)
        # 사람의 최종 판단 기록
        self.request_list.clear()
        decisions = []
        if DECISION_FILE.exists():
            with DECISION_FILE.open(encoding="utf-8-sig", newline="") as f:
                decisions = list(csv.DictReader(f))[::-1][:100]
        for d in decisions:
            color = {"재채혈 요청": DANGER_SOFT, "재라벨 후 재투입": WARN_SOFT}.get(d["decision"], MINT_SOFT)
            item = QListWidgetItem(f"{d['time'][11:16]}   #{d['order_id']} {d['patient']}\n"
                                   f"     {d['reason']} → 사람 판단: {d['decision']}")
            item.setBackground(QColor(color))
            self.request_list.addItem(item)
        if not decisions:
            self.request_list.addItem("아직 사람 판단 기록이 없습니다")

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
