"""설정과 티칭 좌표를 JSON 파일로 저장/불러오기.

현장에서는 코드를 고치지 않고 UI(티칭·비전 보정 탭)에서 값을 바꾸면
config.json / points.json에 저장됩니다.
"""

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config.json"
POINTS_FILE = ROOT / "points.json"

TUBE_TYPES = ["EDTA", "SST", "CIT"]          # 분류 거치대 줄 순서 (내부 코드명)
# 화면·안내에는 색 이름만 씀 (초록=혈액 수치용, 노랑=생화학용, 파랑=응고검사용)
TUBE_NAME = {"EDTA": "초록 튜브", "SST": "노랑 튜브", "CIT": "파랑 튜브"}

DEFAULTS = {
    "socket_port": 20000,          # 로봇(DRL)이 접속하는 PC 포트
    "modbus_port": 502,
    "speech": True,                # 음성 안내 (윈도우 기본 음성)

    # 카메라: 숫자는 웹캠 번호, 문자열은 이미지 파일 경로(로봇 없이 테스트할 때)
    "camera_reception": 0,         # 접수대 정면 카메라 (칸 점유, 라벨 미리 읽기, 손 감지)
    "camera_booth": 1,             # 검수 부스 카메라 (캡 색, 라벨, 채혈량)
    # 카메라 해상도 [너비, 높이] (카메라가 지원하는 값이어야 함, 큰 해상도는 MJPG로 받음)
    "reception_size": [1280, 720], # C270 최대
    "booth_size": [1920, 1080],    # 바코드를 크게 보도록 높임 (카메라 최대 4208x3120, 클수록 느려짐)
    # 노출·화이트밸런스 고정 (0이면 자동). 노출 단위 0.1ms (80 = 8ms), 화이트밸런스 단위 K
    "booth_exposure": 80,
    "booth_wb": 4600,
    "reception_exposure": 0,
    "reception_wb": 0,

    # 로봇 속도
    "vel": 40, "acc": 40,
    "approach_vel": 20, "approach_acc": 20,

    # 접수대 / 분류 거치대
    # 접수대 홀판 격자 (칸 이름: 줄 A~D, 번호 1~6 → A1, B3 ...)
    "in_rows": 4,                  # 줄 수 (재시작)
    "in_cols": 6,                  # 한 줄 구멍 수 (재시작)
    "in_col_step": 2,              # 로봇이 집는 구멍 간격: 2면 1·3·5번만 (구멍 간격이 좁아 그리퍼가 못 들어감), 1이면 전부
    "in_row_step": 1,              # 줄 간격: 2면 A·C 줄만
    "out_cols": 4,                 # 튜브 종류 하나에 쓰는 칸 수
    "out_layout": "rows",          # rows: 줄마다 종류 하나(3줄) / line: 한 줄을 EDTA·SST·CIT 구간으로 나눔
    "lift_mm": 90,                 # 튜브를 거치대에서 뽑아 올리는 높이
    "insert_mm": 30,               # 분류 거치대에 꽂기 전 위에서 멈추는 높이

    # 캡 체결 검사 (순응제어)
    "cap_check": True,
    "probe_start_mm": 40,          # 잡는 위치보다 이만큼 위에서 탐색 시작
    "probe_depth_mm": 45,          # 최대 탐색 깊이
    "cap_ref_z": None,             # 정상 튜브 캡 윗면 Z (티칭 탭에서 측정)
    "cap_tol_mm": 5,               # 기준보다 이만큼 낮으면 캡 없음/덜 닫힘

    # 채혈량 검사 (파랑 튜브만) — 이번 시연에서는 사용 안 함
    "fill_check": False,
    "fill_min_pct": 90,

    # 검수 부스 ROI [x, y, w, h] (비전 보정 탭에서 조정)
    "roi_cap": [560, 120, 160, 90],
    "roi_label": [480, 230, 320, 330],
    "roi_liquid": [610, 230, 60, 380],
    "liquid_full_row": None,       # 가득 찬 튜브의 액면 위치 (ROI 안 y)
    "roi_size": [1280, 720],       # 위 ROI들이 기준으로 한 부스 영상 크기 (해상도를 바꾸면 자동 환산)
    "booth_frames": 5,             # 판정에 쓰는 프레임 수 (다수결)

    # 라벨이 카메라 반대편을 보고 있을 때: 손목(6번 관절)을 천천히 돌리며 바코드를 찾고, 보이면 멈춤
    # 작은 각도 명령을 쉬지 않고 이어 보내 거의 연속 회전 (로봇 프로그램 변경 없음)
    "scan_rotate": True,
    "scan_step_deg": 5,            # 명령 하나당 각도 = 바코드를 본 뒤 더 돌아갈 수 있는 최대 각도
    "scan_max_deg": 180,           # 좌우 최대 회전각: 0 → +max, (0으로 복귀) → -max
    "scan_vel": 20,                # 회전 속도 (deg/s)
    "scan_acc": 100,               # 회전 가속도 (deg/s²) 높을수록 명령 사이 끊김이 적음

    # 캡 색 HSV 범위 (OpenCV: H 0~179)
    "hsv": {
        "EDTA": [[40, 70, 50], [85, 255, 255]],      # 초록
        "SST": [[18, 80, 80], [35, 255, 255]],       # 노랑
        "CIT": [[95, 80, 50], [130, 255, 255]],      # 파랑
    },
    "cap_min_ratio": 0.15,         # 부스: 캡 영역 중 해당 색 비율이 이 이상이어야 인정 (영역에 배경도 들어가서 낮게)
    "rack_min_pct": 50,            # 접수대: 칸 가운데 중 해당 색이 이 % 이상이어야 그 색으로 인정
    "liquid_hsv": [[[0, 90, 40], [10, 255, 255]], [[165, 90, 40], [179, 255, 255]]],

    # 접수대 카메라: 네 모서리 칸(A1, A6, D6, D1)에 꽂은 튜브의 캡 중심 → 캡 높이 기준으로 원근 보정해 격자로 나눔
    "rack_corners": [[160, 200], [1120, 200], [1120, 600], [160, 600]],
    "rack_birdeye": True,          # 대시보드 접수대 화면을 위에서 본 홀판으로 표시
    "rack_hsv": None,              # 위에서 본 캡 색 HSV 범위 (None이면 "hsv" 사용, 비전 탭 접수대 화면에서 학습)
    "hand_check": True,
    "hand_clear_sec": 1.0,         # 손이 사라진 뒤 이 시간 지나야 로봇 출발
}

# 현장에서 티칭할 위치 (UI 티칭 탭 순서)
POINTS = [
    ("HOME", "대기 위치"),
    ("IN_1", "접수 A1 칸"),
    ("IN_ROW_END", "접수 A줄 끝 칸 (A6)"),
    ("IN_COL_END", "접수 마지막 줄 첫 칸 (D1)"),
    ("BOOTH", "검수 부스"),
    ("OUT_FIRST", "랙 초록 줄 첫 칸"),
    ("OUT_ROW_END", "랙 초록 줄 끝 칸"),
    ("OUT_COL_END", "랙 파랑 줄 첫 칸"),
    ("REVIEW", "확인 대기 바구니"),
    ("STAT", "응급 전달 칸 (선택)"),
]
OPTIONAL_POINTS = {"STAT"}   # 없으면 응급 검체도 일반 거치대로


def _load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_config():
    cfg = copy.deepcopy(DEFAULTS)
    cfg.update(_load(CONFIG_FILE, {}))
    return cfg


def save_config(cfg):
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def load_points():
    """{"HOME": {"x": [6], "j": [6]}, ...}"""
    return _load(POINTS_FILE, {})


def save_points(points):
    POINTS_FILE.write_text(json.dumps(points, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_pose(text):
    """"1, 2, 3, 4, 5, 6" 또는 "[1 2 3 4 5 6]" → 숫자 6개 (펜던트 표시값 붙여 넣기용)"""
    import re
    values = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", text)]
    if len(values) != 6:
        raise ValueError(f"숫자 6개가 필요합니다 (지금 {len(values)}개)")
    return values


def lerp(a, b, t):
    return [p + (q - p) * t for p, q in zip(a, b)]


def grid_pose(origin, row_end, col_end, rows, cols, row, col):
    """세 모서리(첫 칸, 첫 줄 끝 칸, 마지막 줄 첫 칸)로 격자 칸 자세를 계산.
    위치(x, y, z)만 보간하고 자세(rx, ry, rz)는 첫 칸과 같게 둠."""
    pose = list(origin)
    for axis in range(3):
        step_col = (row_end[axis] - origin[axis]) / (cols - 1) if cols > 1 else 0
        step_row = (col_end[axis] - origin[axis]) / (rows - 1) if rows > 1 else 0
        pose[axis] = origin[axis] + step_col * col + step_row * row
    return pose


def n_slots(cfg):
    return cfg["in_rows"] * cfg["in_cols"]


def slot_rc(cfg, index):
    """칸 번호(0부터, A1 → A2 … → D6 순서) → (줄, 번호)"""
    return divmod(index, cfg["in_cols"])


def slot_name(cfg, index):
    row, col = slot_rc(cfg, index)
    return f"{chr(ord('A') + row)}{col + 1}"


def slot_index(cfg, name):
    """"B3" → 칸 번호"""
    row, col = ord(name[0].upper()) - ord("A"), int(name[1:]) - 1
    if not (0 <= row < cfg["in_rows"] and 0 <= col < cfg["in_cols"]):
        raise ValueError(f"없는 칸: {name}")
    return row * cfg["in_cols"] + col


def pickable(cfg, index):
    """로봇이 집을 수 있는 칸인지 (그리퍼가 이웃 튜브와 부딪히지 않도록 건너뛰는 칸 제외)"""
    row, col = slot_rc(cfg, index)
    return row % cfg.get("in_row_step", 1) == 0 and col % cfg.get("in_col_step", 1) == 0


def neighbors(cfg, index):
    """그 칸과 둘레 8칸 (손이 있을 때 함께 피하는 칸)"""
    row, col = slot_rc(cfg, index)
    return {r * cfg["in_cols"] + c
            for r in range(row - 1, row + 2) for c in range(col - 1, col + 2)
            if 0 <= r < cfg["in_rows"] and 0 <= c < cfg["in_cols"]}


def slot_pose(points, cfg, index):
    """접수대 index번 칸의 잡는 자세: A1, A6, D1 세 곳 티칭으로 6×4 격자 계산."""
    row, col = slot_rc(cfg, index)
    return grid_pose(points["IN_1"]["x"], points["IN_ROW_END"]["x"], points["IN_COL_END"]["x"],
                     cfg["in_rows"], cfg["in_cols"], row, col)


def out_pose(points, cfg, tube_type, col):
    """분류 거치대에서 (튜브 종류, col번 칸)의 자세.

    rows: 세 모서리로 격자 계산 (줄 = 튜브 종류)
    line: 첫 칸~마지막 칸 한 줄을 종류별 구간으로 나눔 (EDTA 칸들 → SST 칸들 → CIT 칸들)
    """
    row = TUBE_TYPES.index(tube_type)
    origin = points["OUT_FIRST"]["x"]
    row_end = points["OUT_ROW_END"]["x"]
    if cfg.get("out_layout") == "line":
        total = len(TUBE_TYPES) * cfg["out_cols"]
        index = row * cfg["out_cols"] + col
        pose = lerp(origin, row_end, index / (total - 1) if total > 1 else 0)
        return pose[:3] + list(origin[3:])
    return grid_pose(origin, row_end, points["OUT_COL_END"]["x"], len(TUBE_TYPES), cfg["out_cols"], row, col)


def scan_angles(cfg):
    """라벨 찾기 회전: 오른쪽 [+step … +max], 왼쪽 [-step … -max] (사이에 0°로 빠르게 복귀)"""
    step, top = cfg["scan_step_deg"], cfg["scan_max_deg"]
    right = list(range(step, top, step)) + [top]   # 끝 각도는 꼭 포함 (최대각이 단위보다 작아도 한 번은 돎)
    return right, [-a for a in right]


def offset(pose, dz):
    return [pose[0], pose[1], pose[2] + dz, *pose[3:]]
