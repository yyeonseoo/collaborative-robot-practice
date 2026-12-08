"""카메라 영상 분석 (OpenCV + MediaPipe).

검수 부스: 라벨(QR/바코드), 캡 색, 채혈량
접수대:    6×4 홀판 칸마다 튜브가 있는지, 위에서 본 캡 색, 라벨 미리 읽기(응급 확인), 손 감지
화면 오버레이 글자는 OpenCV 한글 문제 때문에 영어로 표시합니다.
"""

from collections import Counter

import cv2
import numpy as np

from config import ROOT, n_slots, neighbors, pickable, slot_name
from labels import order_from_code

HAND_MODEL = ROOT / "hand_landmarker.task"

MINT = (129, 185, 16)       # BGR
RED = (68, 68, 239)
AMBER = (11, 158, 245)
WHITE = (255, 255, 255)
TYPE_BGR = {"EDTA": (80, 190, 40), "SST": (40, 200, 240), "CIT": (230, 130, 60)}
TYPE_EN = {"EDTA": "GREEN", "SST": "YELLOW", "CIT": "BLUE"}

_qr = cv2.QRCodeDetector()
_bar = cv2.barcode.BarcodeDetector()


def imread(path):
    """한글 경로도 읽을 수 있는 cv2.imread"""
    try:
        data = np.fromfile(str(path), np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None


def imwrite(path, img):
    ok, buf = cv2.imencode(".png", img)
    if ok:
        buf.tofile(str(path))
    return ok


def crop(img, rect):
    x, y, w, h = (int(v) for v in rect)
    H, W = img.shape[:2]
    x, y = max(0, min(x, W - 1)), max(0, min(y, H - 1))
    return img[y:y + max(1, min(h, H - y)), x:x + max(1, min(w, W - x))]


def _variants(img):
    """가는 튜브 곡면·초점 차이에 대비해 크기·선명도를 바꿔 가며 시도"""
    yield img
    yield cv2.GaussianBlur(img, (0, 0), 1.0)
    for scale in (0.6, 1.5):
        yield cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)


def read_code(img, thorough=True):
    """1D 바코드와 QR을 여러 변형으로 시도. 반환: 오더 번호 또는 None.
    thorough=False면 원본만 시도 (접수대 카메라처럼 자주 호출하는 곳)"""
    for variant in (_variants(img) if thorough else [img]):
        for detector in (_bar, _qr):
            try:
                text, _, _ = detector.detectAndDecode(variant)
            except cv2.error:
                continue
            if text:
                return order_from_code(text)
    return None


# ── 캡 색 ─────────────────────────────────────────────

def color_of(region, ranges, min_ratio):
    """영역에서 가장 많이 보이는 캡 색. 반환: (종류 또는 None, 색별 비율)"""
    hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)
    ratios = {}
    for name, (lo, hi) in ranges.items():
        mask = cv2.inRange(hsv, np.array(lo), np.array(hi))
        ratios[name] = float(mask.mean() / 255)
    best = max(ratios, key=ratios.get)
    return (best if ratios[best] >= min_ratio else None), ratios


def cap_type(img, cfg):
    return color_of(crop(img, cfg["roi_cap"]), cfg["hsv"], cfg["cap_min_ratio"])


def _learn(region, ranges, name):
    h, w = region.shape[:2]
    center = region[h // 5:h - h // 5, w // 5:w - w // 5]
    hsv = cv2.cvtColor(center, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    hue, sat, val = (int(np.median(hsv[:, i])) for i in range(3))
    # 색상은 ±12, 채도·밝기는 넉넉히 (조명·그림자에 덜 민감하게)
    ranges[name] = [[max(0, hue - 12), max(40, int(sat * 0.45)), max(30, int(val * 0.4))],
                    [min(179, hue + 12), 255, 255]]
    return hue, sat, val


def learn_cap(img, cfg, name):
    """부스에 해당 색 캡 튜브를 들고 있는 상태에서 HSV 범위를 자동으로 잡습니다."""
    return _learn(crop(img, cfg["roi_cap"]), cfg["hsv"], name)


def learn_rack_cap(img, cfg, name, index=0):
    """접수대 index번 칸(기본 A1)에 해당 색 튜브를 꽂은 상태에서 위에서 본 캡 색을 학습합니다.
    반환: (색상, 채도, 밝기, 학습 직후 그 칸에서 그 색 비율 %)"""
    if not cfg.get("rack_hsv"):
        cfg["rack_hsv"] = {k: [list(lo), list(hi)] for k, (lo, hi) in cfg["hsv"].items()}
    cell = _cell(warp_rack(img, cfg), cfg, index)
    hue, sat, val = _learn(cell, cfg["rack_hsv"], name)
    _, ratios = color_of(cell, cfg["rack_hsv"], 0)
    return hue, sat, val, round(ratios[name] * 100)


def rack_ratios(img, cfg):
    """칸마다 가장 많은 색과 그 비율 % (화면 확인용)"""
    warped = warp_rack(img, cfg)
    ranges = cfg.get("rack_hsv") or cfg["hsv"]
    out = []
    for i in range(n_slots(cfg)):
        _, ratios = color_of(_cell(warped, cfg, i), ranges, 0)
        best = max(ratios, key=ratios.get)
        out.append((best, round(ratios[best] * 100)))
    return out


# ── 채혈량 ────────────────────────────────────────────

def liquid_row(img, cfg):
    """ROI 안에서 빨간 액체의 윗면 y 좌표. 액체가 없으면 None."""
    hsv = cv2.cvtColor(crop(img, cfg["roi_liquid"]), cv2.COLOR_BGR2HSV)
    mask = np.zeros(hsv.shape[:2], np.uint8)
    for lo, hi in cfg["liquid_hsv"]:
        mask |= cv2.inRange(hsv, np.array(lo), np.array(hi))
    rows = mask.mean(axis=1) / 255
    rows = np.convolve(rows, np.ones(5) / 5, mode="same")  # 글자·반사 노이즈 완화
    filled = np.where(rows > 0.4)[0]
    return int(filled.min()) if len(filled) else None


def fill_pct(img, cfg):
    top = liquid_row(img, cfg)
    full = cfg.get("liquid_full_row")
    if top is None:
        return 0.0, None
    if full is None:
        return None, top
    height = cfg["roi_liquid"][3]
    pct = (height - top) / max(1, height - full) * 100
    return float(np.clip(pct, 0, 150)), top


# ── 검수 부스 종합 ─────────────────────────────────────

def fit_rois(cfg, shape):
    """부스 해상도가 ROI를 잡은 때와 다르면 ROI를 비율대로 환산. 바뀌었으면 True."""
    h, w = shape[:2]
    bw, bh = cfg.get("roi_size") or (w, h)
    if (bw, bh) == (w, h):
        return False
    sx, sy = w / bw, h / bh
    for key in ("roi_cap", "roi_label", "roi_liquid"):
        x, y, rw, rh = cfg[key]
        cfg[key] = [round(x * sx), round(y * sy), round(rw * sx), round(rh * sy)]
    if cfg.get("liquid_full_row") is not None:
        cfg["liquid_full_row"] = round(cfg["liquid_full_row"] * sy)
    cfg["roi_size"] = [w, h]
    return True


def analyze_booth(img, cfg):
    # 라벨 영역은 여러 변형으로, 전체 화면은 원본만 (고해상도에서 느려지지 않게)
    code = read_code(crop(img, cfg["roi_label"])) or read_code(img, thorough=False)
    cap, _ = cap_type(img, cfg)
    fill, top = fill_pct(img, cfg)
    return {"code": code, "cap_type": cap, "fill_pct": fill, "liquid_top": top}


def vote(results):
    """여러 프레임 결과를 합칩니다: 라벨·캡은 최빈값, 채혈량은 중앙값."""
    def mode(key):
        values = [r[key] for r in results if r.get(key)]
        return Counter(values).most_common(1)[0][0] if values else None
    fills = [r["fill_pct"] for r in results if r.get("fill_pct") is not None]
    return {"code": mode("code"), "cap_type": mode("cap_type"),
            "fill_pct": float(np.median(fills)) if fills else None}


def draw_booth(img, cfg, result):
    out = img.copy()
    x, y, w, h = cfg["roi_cap"]
    cap = result.get("cap_type")
    color = TYPE_BGR.get(cap, RED)
    cv2.rectangle(out, (x, y), (x + w, y + h), color, 3)
    name = TYPE_EN.get(cap, "?")
    _tag(out, f"CAP {name}", (x, y - 8), color)

    x, y, w, h = cfg["roi_label"]
    code = result.get("code")
    cv2.rectangle(out, (x, y), (x + w, y + h), MINT if code else RED, 2)
    _tag(out, f"LABEL #{code}" if code else "LABEL ?", (x, y + h + 26), MINT if code else RED)

    if not cfg.get("fill_check"):
        return out
    x, y, w, h = cfg["roi_liquid"]
    cv2.rectangle(out, (x, y), (x + w, y + h), WHITE, 1)
    top, fill = result.get("liquid_top"), result.get("fill_pct")
    if top is not None:
        cv2.line(out, (x - 25, y + top), (x + w + 25, y + top), AMBER, 3)
        text = f"FILL {fill:.0f}%" if fill is not None else "FILL (no ref)"
        _tag(out, text, (x + w + 30, y + top + 8), AMBER)
    if cfg.get("liquid_full_row") is not None:
        fy = y + cfg["liquid_full_row"]
        cv2.line(out, (x - 10, fy), (x + w + 10, fy), MINT, 1)
    return out


# ── 접수대 (6×4 홀판) ─────────────────────────────────
# 네 모서리 칸(A1, A6, D6, D1)에 꽂은 튜브의 캡 중심을 찍으면 원근 보정으로 격자를 계산합니다.
# 캡은 홀판보다 약 10cm 위라서 구멍이 아니라 캡 높이 기준으로 잡아야 칸이 맞습니다.
# 격자 좌표: A1 구멍 중심 = (0, 0), 오른쪽으로 번호(열), 아래로 줄. 칸 하나 = 1 × 1.

CELL_PX = 64   # 원근 보정한 영상에서 칸 하나의 크기


def _grid_pts(cfg):
    c, r = cfg["in_cols"] - 1, cfg["in_rows"] - 1
    return np.float32([[0, 0], [c, 0], [c, r], [0, r]])


def rack_homography(cfg):
    """격자 좌표 → 영상 픽셀 변환 행렬"""
    return cv2.getPerspectiveTransform(_grid_pts(cfg), np.float32(cfg["rack_corners"]))


def _to_img(H, pts):
    return cv2.perspectiveTransform(np.float32(pts).reshape(-1, 1, 2), H).reshape(-1, 2)


def cell_quads(cfg):
    """칸마다 영상에서의 네 꼭짓점 (그리기·라벨 읽기용)"""
    H = rack_homography(cfg)
    quads = []
    for i in range(n_slots(cfg)):
        r, c = divmod(i, cfg["in_cols"])
        corners = [[c - .5, r - .5], [c + .5, r - .5], [c + .5, r + .5], [c - .5, r + .5]]
        quads.append(_to_img(H, corners).astype(np.int32))
    return quads


def cell_bbox(cfg, index, pad=0.3):
    """칸을 감싸는 사각형 [x, y, w, h] (pad: 칸 크기 대비 여유, 옆에서 본 라벨이 칸 밖으로 나오므로)"""
    q = cell_quads(cfg)[index]
    x, y, w, h = cv2.boundingRect(q)
    return [int(x - w * pad), int(y - h * pad), int(w * (1 + 2 * pad)), int(h * (1 + 2 * pad))]


def warp_rack(img, cfg, cell=CELL_PX):
    """홀판을 위에서 똑바로 본 것처럼 펴기(버드아이). 칸 하나가 cell × cell."""
    dst = (_grid_pts(cfg) + 0.5) * cell
    M = cv2.getPerspectiveTransform(np.float32(cfg["rack_corners"]), np.float32(dst))
    return cv2.warpPerspective(img, M, (cfg["in_cols"] * cell, cfg["in_rows"] * cell))


def _cell(warped, cfg, index, shrink=0.2):
    """보정 영상에서 칸 가운데 부분 (구멍 테두리·이웃 튜브 제외)"""
    r, c = divmod(index, cfg["in_cols"])
    m = int(CELL_PX * shrink)
    return warped[r * CELL_PX + m:(r + 1) * CELL_PX - m, c * CELL_PX + m:(c + 1) * CELL_PX - m]


def rack_caps(img, cfg):
    """칸마다 위에서 본 캡 색 (EDTA/SST/CIT 또는 None)"""
    warped = warp_rack(img, cfg)
    ranges = cfg.get("rack_hsv") or cfg["hsv"]
    need = cfg.get("rack_min_pct", 50) / 100
    return [color_of(_cell(warped, cfg, i), ranges, need)[0] for i in range(n_slots(cfg))]


def hand_cells(cfg, hands, margin=0.3):
    """손 랜드마크가 걸친 칸과 그 둘레 칸들 (팔이 지나가는 길 확보)"""
    if not hands:
        return set()
    Hinv = np.linalg.inv(rack_homography(cfg))
    rows, cols = cfg["in_rows"], cfg["in_cols"]
    cells = set()
    for hand in hands:
        for u, v in _to_img(Hinv, hand):
            if -0.5 - margin <= u <= cols - 0.5 + margin and -0.5 - margin <= v <= rows - 0.5 + margin:
                c = min(cols - 1, max(0, round(u)))
                r = min(rows - 1, max(0, round(v)))
                cells |= neighbors(cfg, r * cols + c)
    return cells


class HandDetector:
    def __init__(self):
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision as mp_vision
        import mediapipe as mp
        self._mp = mp
        options = mp_vision.HandLandmarkerOptions(
            # 한글 경로를 MediaPipe가 못 열어서 파일 내용을 직접 넘김
            base_options=mp_python.BaseOptions(model_asset_buffer=HAND_MODEL.read_bytes()),
            running_mode=mp_vision.RunningMode.IMAGE, num_hands=2,
            min_hand_detection_confidence=0.5, min_hand_presence_confidence=0.5)
        self._detector = mp_vision.HandLandmarker.create_from_options(options)

    def detect(self, img):
        """손 랜드마크 좌표 목록(픽셀). 손이 없으면 빈 리스트."""
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        result = self._detector.detect(self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb))
        h, w = img.shape[:2]
        return [[(int(p.x * w), int(p.y * h)) for p in hand] for hand in result.hand_landmarks]


def draw_reception(img, cfg, slots, hands, blocked):
    """slots: [{"occupied", "cap", "code", "stat", "busy"}], blocked: 손 때문에 피하는 칸 번호"""
    out = img.copy()
    for i, (quad, s) in enumerate(zip(cell_quads(cfg), slots)):
        name = slot_name(cfg, i)
        if i in blocked and s["occupied"]:
            color, text = RED, "HAND"
        elif s["busy"]:
            color, text = AMBER, "PICK"
        elif not s["occupied"]:
            cv2.polylines(out, [quad], True, (170, 170, 170), 1, cv2.LINE_AA)
            continue
        elif s["stat"]:
            color, text = RED, "STAT"
        else:
            color = TYPE_BGR.get(s.get("cap"), MINT)
            text = TYPE_EN.get(s.get("cap"), "TUBE")
        if not pickable(cfg, i):
            text += " (X)"            # 그리퍼가 못 들어가는 칸
        cv2.polylines(out, [quad], True, color, 3, cv2.LINE_AA)
        x, y = quad[0]
        _tag(out, f"{name} {text}", (int(x) + 4, int(y) + 18), color, scale=0.5, thick=1)
    for hand in hands:
        for p in hand:
            cv2.circle(out, p, 4, RED, -1)
        xs, ys = zip(*hand)
        cv2.rectangle(out, (min(xs) - 10, min(ys) - 10), (max(xs) + 10, max(ys) + 10), RED, 2)
    if blocked and hands:
        names = ", ".join(slot_name(cfg, i) for i in sorted(blocked))
        cv2.rectangle(out, (0, 0), (out.shape[1], 54), RED, -1)
        cv2.putText(out, f"HAND - AVOIDING {names}", (18, 38),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, WHITE, 2, cv2.LINE_AA)
    return out


def draw_birdeye(img, cfg, slots, blocked, poses=None, cell=140):
    """위에서 본 홀판(버드아이) + 칸 이름·캡 색·로봇 좌표.
    poses: 칸별 로봇 좌표 [x, y, z, ...] 또는 None (티칭 전)"""
    out = warp_rack(img, cfg, cell)
    out = cv2.addWeighted(out, 0.75, np.full_like(out, 255), 0.25, 0)   # 글자가 잘 보이게 살짝 밝게
    rows, cols = cfg["in_rows"], cfg["in_cols"]
    for i, s in enumerate(slots):
        r, c = divmod(i, cols)
        x0, y0 = c * cell, r * cell
        name = slot_name(cfg, i)
        if i in blocked and s["occupied"]:
            color, text = RED, "HAND"
        elif s["busy"]:
            color, text = AMBER, "PICK"
        elif not s["occupied"]:
            color, text = None, ""
        elif s["stat"]:
            color, text = RED, "STAT"
        else:
            color = TYPE_BGR.get(s.get("cap"), MINT)
            text = TYPE_EN.get(s.get("cap"), "TUBE")
        if color:
            cv2.rectangle(out, (x0 + 3, y0 + 3), (x0 + cell - 3, y0 + cell - 3), color, 4)
        if not pickable(cfg, i):
            cv2.line(out, (x0 + cell - 22, y0 + 8), (x0 + cell - 8, y0 + 22), (150, 150, 150), 2, cv2.LINE_AA)
            cv2.line(out, (x0 + cell - 8, y0 + 8), (x0 + cell - 22, y0 + 22), (150, 150, 150), 2, cv2.LINE_AA)
        cv2.putText(out, name, (x0 + 8, y0 + 24), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (40, 40, 40), 2, cv2.LINE_AA)
        if text:
            _tag(out, text, (x0 + 10, y0 + cell - 14), color, scale=0.5, thick=1)
        pose = poses[i] if poses else None
        if pose and s["occupied"]:
            cv2.putText(out, f"{pose[0]:.0f},{pose[1]:.0f}", (x0 + 8, y0 + 46),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (60, 60, 60), 1, cv2.LINE_AA)
    for k in range(1, cols):
        cv2.line(out, (k * cell, 0), (k * cell, rows * cell), (200, 200, 200), 1)
    for k in range(1, rows):
        cv2.line(out, (0, k * cell), (cols * cell, k * cell), (200, 200, 200), 1)
    if blocked and any(slots[i]["occupied"] for i in blocked):
        names = ", ".join(slot_name(cfg, i) for i in sorted(blocked))
        cv2.rectangle(out, (0, 0), (out.shape[1], 34), RED, -1)
        cv2.putText(out, f"HAND - AVOIDING {names}", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, WHITE, 2, cv2.LINE_AA)
    return out


def _tag(img, text, org, color, scale=None, thick=2):
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = scale or max(0.8, img.shape[1] / 1100)   # 대시보드에서 작게 보여도 읽히도록
    (tw, th), _ = cv2.getTextSize(text, font, scale, thick)
    x, y = max(0, org[0]), max(th + 6, org[1])
    cv2.rectangle(img, (x - 4, y - th - 6), (x + tw + 4, y + 6), color, -1)
    cv2.putText(img, text, (x, y), font, scale, WHITE, thick, cv2.LINE_AA)
