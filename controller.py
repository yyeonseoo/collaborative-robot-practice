"""카메라 작업 스레드 + 자동 운전(스케줄링·로봇 시퀀스·기록)."""

import csv
import queue
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QImage

import lis
import vision
from config import (OPTIONAL_POINTS, POINTS, ROOT, TUBE_NAME, TUBE_TYPES, load_config, load_points, n_slots, offset,
                    out_pose, pickable, scan_angles, slot_name,
                    save_config, save_points, slot_pose)
from rules import REASON_CODE, judge, next_slot
from robot_link import RobotError

HISTORY_FILE = ROOT / "history.csv"
DECISION_FILE = ROOT / "decisions.csv"   # 확인 대기 튜브에 대한 사람의 최종 판단
HISTORY_FIELDS = ["time", "order_id", "patient", "ward", "test", "need", "cap_type", "cap_z",
                  "fill_pct", "result", "reason", "detail", "stat", "tat_sec", "place"]


class SlotSkipped(Exception):
    """칸에 손이 계속 있어서 이번에는 건너뜀"""
STEPS = ["대기", "캡 검사", "집기", "검수", "분류"]
RESULT_CODE = {"EDTA": 1, "SST": 2, "CIT": 3, "REJECT": 4}


def to_qimage(img):
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


def speak(text):
    """윈도우 기본 음성으로 안내 (인터넷 불필요). 실패해도 무시."""
    if not sys.platform.startswith("win"):
        return
    script = ("Add-Type -AssemblyName System.Speech; "
              f"(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{text}')")
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-Command", script],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        pass


class Station:
    """스레드끼리 공유하는 상태."""

    def __init__(self):
        self.cfg = load_config()
        self.points = load_points()
        self.lock = threading.Lock()
        self.frames = {}                 # "reception"/"booth" → 최신 원본 프레임
        self.booth = {}                  # 최신 부스 분석 결과
        self.slots = [self._blank_slot() for _ in range(n_slots(self.cfg))]
        self.hands = 0
        self.slot_hand_time = [0.0] * n_slots(self.cfg)   # 칸별로 손이 마지막으로 보인 시각
        self.review = []                 # 사람 확인 대기 (반려 판정 튜브)
        self.stat_waiting = False        # 응급 전달 칸에 튜브가 놓여 있음

    @staticmethod
    def _blank_slot():
        return {"occupied": False, "cap": None, "code": None, "stat": False, "since": None, "busy": False, "done": False}

    def blocked(self):
        """손이 있거나 방금까지 있었던 칸 번호들. 로봇은 이 칸만 피하고 다른 칸은 계속 작업."""
        if not self.cfg["hand_check"]:
            return set()
        now = time.time()
        return {i for i, t in enumerate(self.slot_hand_time) if now - t < self.cfg["hand_clear_sec"]}

    def slot_pose(self, i):
        """i번 칸 로봇 좌표. 티칭이 덜 됐으면 None."""
        try:
            return slot_pose(self.points, self.cfg, i)
        except KeyError:
            return None

    def missing_points(self):
        return [label for name, label in POINTS if name not in self.points and name not in OPTIONAL_POINTS]


# ── 카메라 ────────────────────────────────────────────

class CameraWorker(QThread):
    frame = pyqtSignal(str, QImage)
    error = pyqtSignal(str, str)

    def __init__(self, station, role):
        super().__init__()
        self.station, self.role = station, role
        self.running = True
        self.counts = [0] * n_slots(station.cfg)   # 점유 상태 디바운스
        self.hand_detector = None
        self.init_error = None
        self.applied = None                           # 카메라에 적용한 (노출, 화이트밸런스)
        if role == "reception":
            try:
                self.hand_detector = vision.HandDetector()
            except Exception as error:
                self.init_error = f"손 인식 비활성: {error}"

    def _open(self):
        source = self.station.cfg[f"camera_{self.role}"]
        if isinstance(source, str) and not source.isdigit():
            return None, source                       # 이미지 파일(테스트용)
        backend = cv2.CAP_DSHOW if sys.platform.startswith("win") else cv2.CAP_ANY
        cap = cv2.VideoCapture(int(source), backend)
        width, height = self.station.cfg.get(f"{self.role}_size", [1280, 720])
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))   # 고해상도는 MJPG로만 빠르게 나옴
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.applied = None
        return cap, None

    def _apply_exposure(self, cap):
        """설정의 노출·화이트밸런스가 바뀌었으면 카메라에 적용 (UI에서 바꾸면 바로 반영)"""
        cfg = self.station.cfg
        want = (cfg.get(f"{self.role}_exposure", 0), cfg.get(f"{self.role}_wb", 0))
        if want == self.applied:
            return
        exposure, wb = want
        win = sys.platform.startswith("win")
        if exposure:
            # 리눅스(V4L2): 1=수동, 단위 0.1ms / 윈도우(DirectShow): 0.25=수동, 2의 지수(초)
            cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.25 if win else 1)
            cap.set(cv2.CAP_PROP_EXPOSURE, round(np.log2(exposure * 1e-4)) if win else exposure)
        else:
            cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, 0.75 if win else 3)
        if wb:
            cap.set(cv2.CAP_PROP_AUTO_WB, 0)
            cap.set(cv2.CAP_PROP_WB_TEMPERATURE, wb)
        else:
            cap.set(cv2.CAP_PROP_AUTO_WB, 1)
        self.applied = want

    def run(self):
        if self.init_error:
            self.error.emit(self.role, self.init_error)
        cap, path = self._open()
        tick = 0
        while self.running:
            if path:
                img = vision.imread(path)
                time.sleep(0.1)
            else:
                if cap and cap.isOpened():
                    self._apply_exposure(cap)
                ok, img = cap.read() if cap and cap.isOpened() else (False, None)
                if not ok:
                    img = None
            if img is None:
                self.error.emit(self.role, "카메라 영상을 읽을 수 없습니다")
                time.sleep(2)
                if cap:
                    cap.release()
                cap, path = self._open()
                continue
            tick += 1
            with self.station.lock:
                self.station.frames[self.role] = img
            if self.role == "booth":
                self.frame.emit("booth", to_qimage(self._booth(img)))
            else:
                # 대시보드: 위에서 본 홀판(버드아이) / 비전 보정 탭: 원본 카메라 + 격자 (꼭짓점 맞출 때)
                top, raw = self._reception(img, tick)
                self.frame.emit("reception", to_qimage(top if self.station.cfg.get("rack_birdeye", True) else raw))
                self.frame.emit("reception_raw", to_qimage(raw))
        if cap:
            cap.release()

    def _booth(self, img):
        cfg = self.station.cfg
        if vision.fit_rois(cfg, img.shape):
            save_config(cfg)   # 해상도가 바뀌면 캡·라벨·액면 영역을 비율대로 환산해 저장
        result = vision.analyze_booth(img, cfg)
        result["ts"] = time.time()
        with self.station.lock:
            self.station.booth = result
        return vision.draw_booth(img, cfg, result)

    def _reception(self, img, tick):
        st, cfg = self.station, self.station.cfg
        caps = vision.rack_caps(img, cfg)
        occupied = [bool(c) for c in caps]   # 학습한 캡 색이 기준% 이상 보이는 칸만 집을 대상
        hands = self.hand_detector.detect(img) if (self.hand_detector and cfg["hand_check"]) else []
        orders = None
        now = time.time()
        with st.lock:
            st.hands = len(hands)
            # 손 랜드마크가 들어간 칸 + 둘레 8칸을 막음 (팔이 지나가는 길 확보)
            for j in vision.hand_cells(cfg, hands):
                st.slot_hand_time[j] = now
            for i, slot in enumerate(st.slots):
                # 5프레임 연속으로 같은 상태여야 바뀜 (깜빡임 방지)
                self.counts[i] = self.counts[i] + 1 if occupied[i] != slot["occupied"] else 0
                if self.counts[i] >= 5:
                    self.counts[i] = 0
                    st.slots[i] = Station._blank_slot()
                    if occupied[i]:
                        st.slots[i].update(occupied=True, since=time.time())
                slot = st.slots[i]
                if slot["occupied"] and caps[i] and not slot["busy"]:
                    slot["cap"] = caps[i]
                # 라벨 미리 읽기는 프레임마다 한 칸씩 번갈아 (손 감지가 느려지지 않게)
                if slot["occupied"] and not slot["code"] and tick % len(st.slots) == i and not hands:
                    code = vision.read_code(vision.crop(img, vision.cell_bbox(cfg, i)), thorough=False)
                    if code:
                        orders = orders or lis.load_orders()
                        slot["code"] = code
                        slot["stat"] = orders.get(code, {}).get("stat") == "1"
            slots = [dict(s) for s in st.slots]
            blocked = st.blocked()
        poses = [st.slot_pose(i) for i in range(len(slots))]
        return (vision.draw_birdeye(img, cfg, slots, blocked, poses),
                vision.draw_reception(img, cfg, slots, hands, blocked))


# ── 자동 운전 ─────────────────────────────────────────

class Controller(QThread):
    log = pyqtSignal(str, str)          # (메시지, 종류: info/ok/warn/error)
    step = pyqtSignal(int)              # STEPS 인덱스
    result = pyqtSignal(dict)           # 판정 1건
    stats = pyqtSignal(dict)
    state = pyqtSignal(str)             # 대기 / 운전 중 / 손 감지 대기 / 정지 / 오류
    alert = pyqtSignal(str)
    review = pyqtSignal()               # 사람 확인 대기 목록 / 응급 전달 상태가 바뀜

    def __init__(self, station, link, modbus):
        super().__init__()
        self.station, self.link, self.modbus = station, link, modbus
        self.alive = True
        self.auto = False
        self.jobs = queue.Queue()
        self.rack = {t: 0 for t in TUBE_TYPES}
        self.counts = Counter()
        self.reasons = Counter()
        self.tats = []
        self._load_today()

    # ── UI에서 호출 ──
    def submit(self, label, func):
        """수동 동작(티칭 테스트 등)을 작업 스레드에서 실행"""
        self.jobs.put((label, func))

    def start_auto(self):
        missing = self.station.missing_points()
        if missing:
            self.alert.emit("티칭되지 않은 위치가 있습니다: " + ", ".join(missing))
            return False
        if not self.link.connected:
            self.alert.emit("로봇이 연결되어 있지 않습니다")
            return False
        self.auto = True
        self.state.emit("운전 중")
        self.log.emit("자동 운전 시작", "ok")
        return True

    def stop_auto(self):
        self.auto = False
        self.state.emit("정지")
        self.log.emit("자동 운전 정지 (진행 중인 튜브는 끝까지 처리)", "warn")

    def clear_rack(self):
        self.rack = {t: 0 for t in TUBE_TYPES}
        self._emit_stats()

    def clear_history(self):
        """처리 이력·사람 판단 기록을 backup 폴더로 옮기고 오늘 집계를 0으로 (지우지 않고 보관)"""
        backup = ROOT / "backup"
        backup.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        moved = []
        for f in (HISTORY_FILE, DECISION_FILE):
            if f.exists():
                target = backup / f"{f.stem}_{stamp}{f.suffix}"
                f.replace(target)
                moved.append(target.name)
        self.counts = Counter()
        self.reasons = Counter()
        self.tats = []
        self._emit_stats()
        return moved

    # ── 스레드 루프 ──
    def run(self):
        last_state = None
        self._emit_stats()
        while self.alive:
            try:
                label, func = self.jobs.get(timeout=0.2)
            except queue.Empty:
                label = None
            if label:
                try:
                    self.log.emit(f"{label} 시작", "info")
                    func()
                    self.log.emit(f"{label} 완료", "ok")
                except (RobotError, KeyError, ValueError) as error:
                    self.log.emit(f"{label} 실패: {error}", "error")
                continue
            if not self.auto:
                continue
            st = self.station
            with st.lock:
                blocked = st.blocked()
                waiting = {i: s for i, s in enumerate(st.slots)
                           if s["occupied"] and not s["done"] and not s["busy"] and pickable(st.cfg, i)}
            # 손이 있는 칸만 빼고 나머지 칸은 계속 작업 (전부 막혔을 때만 대기)
            ready = {i: s for i, s in waiting.items() if i not in blocked}
            hold = bool(waiting) and not ready
            now_state = "손 감지 대기" if hold else "운전 중"
            if now_state != last_state:
                self.state.emit(now_state)
                if hold:
                    self.log.emit("모든 칸에 손 감지, 대기", "warn")
                last_state = now_state
            self.modbus.write(queue=len(waiting), robot_state=2 if hold else 0)
            if not ready:
                continue
            full = [t for t, n in self.rack.items() if n >= st.cfg["out_cols"]]
            if full:
                self.auto = False
                self.state.emit("정지")
                names = ", ".join(TUBE_NAME[t] for t in full)
                self.alert.emit(f"{names} 줄이 가득 찼습니다. 비운 뒤 '거치대 비움'을 누르세요")
                speak("분류 거치대가 가득 찼습니다")
                continue
            slot = next_slot(ready)
            try:
                self.modbus.write(robot_state=1)
                self.cycle(slot)
                self.modbus.write(robot_state=0)
            except SlotSkipped:
                with st.lock:
                    st.slots[slot]["busy"] = False
                self.link.movej(st.points["HOME"]["j"], st.cfg["vel"], st.cfg["acc"])
                self.step.emit(0)
            except RobotError as error:
                self.auto = False
                with st.lock:
                    st.slots[slot]["busy"] = False
                self.modbus.write(robot_state=3)
                self.state.emit("오류")
                self.step.emit(0)
                self.alert.emit(f"로봇 오류로 정지했습니다: {error}")
                self.log.emit(f"로봇 오류: {error}", "error")
            last_state = None

    # ── 튜브 1개 처리 ──
    def cycle(self, i):
        st, cfg, P = self.station, self.station.cfg, self.station.points
        with st.lock:
            st.slots[i]["busy"] = True
            info = dict(st.slots[i])
        tag = f"{slot_name(cfg, i)} 칸" + (" [응급]" if info["stat"] else "")
        self.log.emit(f"{tag} 처리 시작", "warn" if info["stat"] else "info")
        if info["stat"]:
            speak("응급 검체, 우선 처리합니다")

        grip_pose = slot_pose(P, cfg, i)
        above = offset(grip_pose, cfg["lift_mm"])
        v, a, av, aa = cfg["vel"], cfg["acc"], cfg["approach_vel"], cfg["approach_acc"]

        self.step.emit(1)
        self.link.movej(P["HOME"]["j"], v, a)
        self.link.movel(above, v, a)
        cap_z = None
        if cfg["cap_check"] and cfg.get("cap_ref_z") is not None:
            self.wait_clear(i)
            cap_z = self.measure_cap(grip_pose)
            self.log.emit(f"캡 높이 {cap_z:.1f}mm" if cap_z is not None else "캡에 닿지 않음", "info")

        self.step.emit(2)
        self.wait_clear(i)
        self.link.movel(grip_pose, av, aa)
        self.link.grip()
        self.link.movel(above, v, a)
        with st.lock:
            st.slots[i].update(busy=False, done=True)

        self.step.emit(3)
        self.link.movej(P["BOOTH"]["j"], v, a)
        obs = self.inspect_at_booth()
        obs["cap_z"] = cap_z
        orders = lis.load_orders()
        code = obs["code"] or info["code"]
        obs["code"] = code
        order = orders.get(code) if code else None
        dest, reason, detail = judge(obs, order, cfg)

        self.step.emit(4)
        stat = info["stat"] or (order or {}).get("stat") == "1"
        if dest == "REJECT":
            # 바구니 위 90mm(기존 60 + 3cm)로 와서 내려놓음. 로봇이 버리지 않고 사람 앞 '확인 대기 바구니'에 둠 → 최종 판단은 사람
            place = "review"
            target = P["REVIEW"]["x"]
            self.link.movel(offset(target, 90), v, a)
            self.link.movel(target, av, aa)
            self.link.release()
            self.link.movel(offset(target, 90), v, a)
        elif stat and "STAT" in P and not st.stat_waiting:
            # 응급 정상 검체는 거치대 대신 사람에게 바로 전달
            place = "stat"
            self.insert(P["STAT"]["x"])
            st.stat_waiting = True
        else:
            place = "rack"
            self.insert(out_pose(P, cfg, dest, self.rack[dest]))
            self.rack[dest] += 1
        self.link.movej(P["HOME"]["j"], v, a)
        self.step.emit(0)

        self.record(info, order, obs, dest, reason, detail, place)

    def insert(self, target):
        """위에서 내려와 구멍에 꽂고 놓기"""
        cfg = self.station.cfg
        self.link.movel(offset(target, cfg["lift_mm"]), cfg["vel"], cfg["acc"])
        self.link.movel(offset(target, cfg["insert_mm"]), cfg["approach_vel"], cfg["approach_acc"])
        self.link.movel(target, cfg["approach_vel"], cfg["approach_acc"])
        self.link.release()
        self.link.movel(offset(target, cfg["lift_mm"]), cfg["vel"], cfg["acc"])

    def wait_clear(self, i, timeout=10):
        """내려가기 직전에 그 칸에 손이 있으면 위에서 기다림. 계속 있으면 이 칸은 나중에."""
        deadline = time.time() + timeout
        warned = False
        while i in self.station.blocked():
            if not warned:
                self.log.emit(f"{slot_name(self.station.cfg, i)} 칸 손 감지, 위에서 대기", "warn")
                warned = True
            if time.time() > deadline:
                self.log.emit(f"{slot_name(self.station.cfg, i)} 칸은 나중에 처리하고 다른 칸부터", "warn")
                raise SlotSkipped()
            time.sleep(0.2)

    def measure_cap(self, grip_pose):
        cfg = self.station.cfg
        self.link.grip()                                   # 닫은 손가락 끝으로 캡 윗면을 누름
        self.link.movel(offset(grip_pose, cfg["probe_start_mm"]), cfg["approach_vel"], cfg["approach_acc"])
        z = self.link.probe(cfg["probe_depth_mm"])
        self.link.movel(offset(grip_pose, cfg["lift_mm"]), cfg["vel"], cfg["acc"])
        self.link.release()
        return z

    def inspect_at_booth(self):
        """부스에서 판독. 바코드가 안 보이면 손목을 돌려 가며 찾고, 찾은 각도에서 다시 판정.
        끝나면 손목을 원래 각도로 되돌림 (돌린 채로 직선 이동하면 자세가 꼬일 수 있어서)."""
        cfg = self.station.cfg
        obs = self.look()
        if obs["code"] or not cfg.get("scan_rotate"):
            return obs
        booth_j = self.station.points["BOOTH"]["j"]
        self.log.emit("라벨이 안 보여 튜브를 천천히 돌리며 찾습니다", "info")
        vel, acc = cfg["scan_vel"], cfg.get("scan_acc", 100)
        found = None
        for leg, angles in enumerate(scan_angles(cfg)):
            if leg:                                  # 왼쪽으로 가기 전 0°로 빠르게 복귀
                self.link.movej(booth_j, cfg["vel"], cfg["acc"])
            since, last = time.time(), 0
            for angle in angles:
                # 카메라 스레드는 회전 중에도 계속 판독 → 바코드가 한 번이라도 잡히면 다음 명령을 안 보내고 멈춤
                with self.station.lock:
                    r = dict(self.station.booth)
                if r.get("code") and r.get("ts", 0) > since:
                    found = (last, r["code"])           # 실제로 멈춘 각도 = 마지막으로 보낸 각도
                    break
                j = list(booth_j)
                j[5] = booth_j[5] + angle
                self.link.movej(j, vel, acc)
                last = angle
            else:
                time.sleep(0.3)                      # 끝 각도에서 마지막으로 한 번 더 확인
                with self.station.lock:
                    r = dict(self.station.booth)
                if r.get("code") and r.get("ts", 0) > since:
                    found = (angles[-1], r["code"])
            if found:
                break
        if found:
            angle, code = found
            full = self.look()                       # 멈춘 자리에서 캡 색·채혈량까지 다시 판정
            obs = full if full["code"] else dict(full, code=code)
            self.log.emit(f"손목 약 {angle:+d}°에서 라벨 인식", "ok")
        else:
            self.log.emit("좌우로 돌려도 라벨을 찾지 못함", "warn")
        self.link.movej(booth_j, cfg["vel"], cfg["acc"])
        return obs

    def look(self, frames=None, settle=0.6):
        """부스에서 흔들림이 멈춘 뒤 찍힌 새 프레임만 모아 다수결 (이전 튜브 영상 사용 방지)"""
        frames = frames or self.station.cfg["booth_frames"]
        time.sleep(settle)
        since, deadline = time.time(), time.time() + 5
        results, seen = [], set()
        while len(results) < frames and time.time() < deadline:
            time.sleep(0.05)
            with self.station.lock:
                r = dict(self.station.booth)
            if r.get("ts", 0) > since and r["ts"] not in seen:
                seen.add(r["ts"])
                results.append(r)
        if not results:
            self.log.emit("부스 카메라 영상 없음, 판독 불가", "error")
        return vision.vote(results)

    # ── 기록 ──
    def record(self, info, order, obs, dest, reason, detail, place="rack"):
        now = datetime.now()
        tat = time.time() - info["since"] if info["since"] else 0
        stat = info["stat"] or (order or {}).get("stat") == "1"
        row = {
            "time": now.strftime("%Y-%m-%d %H:%M:%S"),
            "order_id": obs.get("code") or "-",
            "patient": (order or {}).get("patient", "-"),
            "ward": (order or {}).get("ward", "-"),
            "test": (order or {}).get("test", "-"),
            "need": lis.required_tube(order) if order else "-",
            "cap_type": obs.get("cap_type") or "-",
            "cap_z": f"{obs['cap_z']:.1f}" if obs.get("cap_z") is not None else "-",
            "fill_pct": f"{obs['fill_pct']:.0f}" if obs.get("fill_pct") is not None else "-",
            "result": dest, "reason": reason or "", "detail": detail,
            "stat": "1" if stat else "0", "tat_sec": f"{tat:.0f}", "place": place,
        }
        new = not HISTORY_FILE.exists()
        with HISTORY_FILE.open("a", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=HISTORY_FIELDS)
            if new:
                writer.writeheader()
            writer.writerow(row)
        if order:
            lis.set_status(order["order_id"], "접수 완료" if dest != "REJECT" else "확인 대기")
        if place == "review":
            with self.station.lock:
                self.station.review.append(row)

        self._count(row)
        self.modbus.write(
            total=self.counts["total"], edta=self.counts["EDTA"], sst=self.counts["SST"],
            cit=self.counts["CIT"], reject=self.counts["REJECT"], stat=self.counts["stat"],
            last_result=RESULT_CODE[dest], last_reason=REASON_CODE.get(reason, 0),
            cap_z=(obs["cap_z"] * 10) if obs.get("cap_z") is not None else 0,
            fill=(obs["fill_pct"] * 10) if obs.get("fill_pct") is not None else 0,
            review=len(self.station.review), stat_waiting=int(self.station.stat_waiting))
        if place == "review":
            self.log.emit(f"확인 요청: {reason}", "error")
            speak(f"{reason.split('/')[0]}, 확인이 필요합니다")
        elif place == "stat":
            self.log.emit("응급 검체 전달 칸으로", "warn")
            speak("응급 검체를 전달합니다")
        else:
            self.log.emit(f"통과: {TUBE_NAME[dest]} 줄", "ok")
            speak("검수 통과")
        self.result.emit(row)
        self.review.emit()
        self._emit_stats()

    # ── 사람의 결정 (UI 버튼) ──
    def decide(self, index, decision):
        """확인 대기 튜브에 대한 사람의 최종 판단을 기록"""
        with self.station.lock:
            row = self.station.review.pop(index)
        status = {"recollect": "재채혈 요청", "resubmit": "재라벨 후 재투입", "approve": "사람 확인 정상"}[decision]
        new = not DECISION_FILE.exists()
        with DECISION_FILE.open("a", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            if new:
                writer.writerow(["time", "order_id", "patient", "reason", "decision"])
            writer.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), row["order_id"], row["patient"], row["reason"], status])
        if row["order_id"] != "-":
            lis.set_status(row["order_id"], status)
        self.log.emit(f"#{row['order_id']} {row['patient']}: {status}", "ok")
        self.modbus.write(review=len(self.station.review))
        self.review.emit()
        return row, status

    def stat_taken(self):
        self.station.stat_waiting = False
        self.log.emit("응급 검체를 사람이 가져감", "ok")
        self.modbus.write(stat_waiting=0)
        self.review.emit()

    def _count(self, row):
        self.counts["total"] += 1
        self.counts[row["result"]] += 1
        if row["stat"] == "1":
            self.counts["stat"] += 1
        if row["reason"]:
            self.reasons[row["reason"]] += 1
        if row["tat_sec"].isdigit():
            self.tats.append(int(row["tat_sec"]))

    def _load_today(self):
        if not HISTORY_FILE.exists():
            return
        today = datetime.now().strftime("%Y-%m-%d")
        with HISTORY_FILE.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                if row["time"].startswith(today):
                    self._count(row)

    def _emit_stats(self):
        self.stats.emit({
            "total": self.counts["total"], "pass": self.counts["total"] - self.counts["REJECT"],
            "reject": self.counts["REJECT"], "stat": self.counts["stat"],
            "by_type": {t: self.counts[t] for t in TUBE_TYPES},
            "reasons": dict(self.reasons), "rack": dict(self.rack), "rack_cols": self.station.cfg["out_cols"],
            "tat": (sum(self.tats) / len(self.tats)) if self.tats else None,
        })

    # ── 티칭·테스트용 동작 (submit으로 실행) ──
    def save_point(self, name):
        pos = self.link.position()
        self.station.points[name] = pos
        save_points(self.station.points)
        self.log.emit(f"{name} 저장: x={pos['x'][0]:.1f}, y={pos['x'][1]:.1f}, z={pos['x'][2]:.1f}", "ok")

    def go_point(self, pose, lift=True):
        cfg = self.station.cfg
        if lift:
            self.link.movel(offset(pose, cfg["lift_mm"]), cfg["vel"], cfg["acc"])
        self.link.movel(pose, cfg["approach_vel"], cfg["approach_acc"])

    def go_home(self):
        self.link.movej(self.station.points["HOME"]["j"], self.station.cfg["vel"], self.station.cfg["acc"])

    def go_booth(self):
        self.link.movej(self.station.points["BOOTH"]["j"], self.station.cfg["vel"], self.station.cfg["acc"])

    def lift_up(self):
        self.link.jog(0, 0, 50)

    def test_slot(self, i):
        pose = slot_pose(self.station.points, self.station.cfg, i)
        self.log.emit(f"{slot_name(self.station.cfg, i)} 칸 좌표: x={pose[0]:.1f}, y={pose[1]:.1f}, z={pose[2]:.1f}", "info")
        self.go_point(pose)

    def test_out(self, tube_type, col):
        self.go_point(out_pose(self.station.points, self.station.cfg, tube_type, col))

    def test_review(self):
        self.go_point(self.station.points["REVIEW"]["x"])

    def test_pick_show(self, i):
        """i번 칸 튜브를 집어 부스에서 판정만 하고 다시 제자리에 꽂기 (분류하지 않음)"""
        cfg, P = self.station.cfg, self.station.points
        grip_pose = slot_pose(P, cfg, i)
        above = offset(grip_pose, cfg["lift_mm"])
        self.link.movel(above, cfg["vel"], cfg["acc"])
        self.link.movel(grip_pose, cfg["approach_vel"], cfg["approach_acc"])
        self.link.grip()
        self.link.movel(above, cfg["vel"], cfg["acc"])
        self.go_booth()
        obs = self.inspect_at_booth()
        order = lis.load_orders().get(obs["code"]) if obs["code"] else None
        obs["cap_z"] = None
        dest, reason, detail = judge(obs, order, dict(cfg, cap_check=False))
        self.log.emit(f"테스트 판정: 라벨 {obs['code']}, 캡 {TUBE_NAME.get(obs['cap_type'], '-')}, 결과 {detail}", "info")
        self.link.movel(above, cfg["vel"], cfg["acc"])
        self.link.movel(grip_pose, cfg["approach_vel"], cfg["approach_acc"])
        self.link.release()
        self.link.movel(above, cfg["vel"], cfg["acc"])

    def calibrate_cap(self):
        """접수대 A1 칸의 정상 튜브로 캡 기준 높이 측정"""
        cfg = self.station.cfg
        grip_pose = slot_pose(self.station.points, cfg, 0)
        self.link.movel(offset(grip_pose, cfg["lift_mm"]), cfg["vel"], cfg["acc"])
        z = self.measure_cap(grip_pose)
        if z is None:
            raise ValueError("캡에 닿지 않았습니다. probe_start/깊이를 확인하세요")
        cfg["cap_ref_z"] = round(z, 2)
        save_config(cfg)
        self.log.emit(f"캡 기준 높이 저장: {z:.1f}mm", "ok")
