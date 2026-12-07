"""카메라 영상 분석 (OpenCV + MediaPipe).

검수 부스: 라벨(QR/바코드), 캡 색, 채혈량
접수대:    칸에 튜브가 있는지, 라벨 미리 읽기(응급 확인), 손 감지
화면 오버레이 글자는 OpenCV 한글 문제 때문에 영어로 표시합니다.
"""

from collections import Counter

import cv2
import numpy as np

from config import ROOT
from labels import order_from_code

HAND_MODEL = ROOT / "hand_landmarker.task"

MINT = (129, 185, 16)       # BGR
RED = (68, 68, 239)
AMBER = (11, 158, 245)
WHITE = (255, 255, 255)
TYPE_BGR = {"EDTA": (80, 190, 40), "SST": (40, 200, 240), "CIT": (230, 130, 60)}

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

def cap_type(img, cfg):
    hsv = cv2.cvtColor(crop(img, cfg["roi_cap"]), cv2.COLOR_BGR2HSV)
    ratios = {}
    for name, (lo, hi) in cfg["hsv"].items():
        mask = cv2.inRange(hsv, np.array(lo), np.array(hi))
        ratios[name] = float(mask.mean() / 255)
    best = max(ratios, key=ratios.get)
    return (best if ratios[best] >= cfg["cap_min_ratio"] else None), ratios


def learn_cap(img, cfg, name):
    """부스에 해당 색 캡 튜브를 들고 있는 상태에서 HSV 범위를 자동으로 잡습니다."""
    region = crop(img, cfg["roi_cap"])
    h, w = region.shape[:2]
    center = region[h // 5:h - h // 5, w // 5:w - w // 5]
    hsv = cv2.cvtColor(center, cv2.COLOR_BGR2HSV).reshape(-1, 3)
    hue, sat, val = (int(np.median(hsv[:, i])) for i in range(3))
    cfg["hsv"][name] = [[max(0, hue - 10), max(30, sat - 70), max(30, val - 80)],
                        [min(179, hue + 10), 255, 255]]
    return hue, sat, val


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

def analyze_booth(img, cfg):
    code = read_code(crop(img, cfg["roi_label"])) or read_code(img)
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
    name = {"EDTA": "GREEN", "SST": "YELLOW", "CIT": "BLUE"}.get(cap, "?")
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


# ── 접수대 ────────────────────────────────────────────

def slot_rects(cfg):
    x, y, w, h = cfg["roi_rack"]
    n = cfg["in_slots"]
    return [[x + w * i // n, y, w // n, h] for i in range(n)]


def occupancy(img, ref, cfg):
    if ref is None or ref.shape != img.shape:
        return [False] * cfg["in_slots"]
    gray, ref_gray = (cv2.cvtColor(i, cv2.COLOR_BGR2GRAY) for i in (img, ref))
    diff = cv2.GaussianBlur(cv2.absdiff(gray, ref_gray), (9, 9), 0)
    return [float(crop(diff, r).mean()) > cfg["slot_diff_thr"] for r in slot_rects(cfg)]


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
    """slots: [{"occupied", "code", "stat", "busy"}], blocked: 손 때문에 피하는 칸 번호"""
    out = img.copy()
    for i, (rect, s) in enumerate(zip(slot_rects(cfg), slots)):
        x, y, w, h = rect
        if i in blocked:
            color, text = RED, "HAND - AVOID"
        elif s["busy"]:
            color, text = AMBER, "PICKING"
        elif not s["occupied"]:
            color, text = (180, 180, 180), "EMPTY"
        elif s["stat"]:
            color, text = RED, f"STAT #{s['code']}"
        else:
            color, text = MINT, f"#{s['code']}" if s["code"] else "TUBE"
        cv2.rectangle(out, (x + 4, y), (x + w - 4, y + h), color, 3)
        _tag(out, f"{i + 1}  {text}", (x + 8, y - 8), color)
    for hand in hands:
        for p in hand:
            cv2.circle(out, p, 4, RED, -1)
        xs, ys = zip(*hand)
        cv2.rectangle(out, (min(xs) - 10, min(ys) - 10), (max(xs) + 10, max(ys) + 10), RED, 2)
    if blocked:
        names = ", ".join(str(i + 1) for i in sorted(blocked))
        cv2.rectangle(out, (0, 0), (out.shape[1], 54), RED, -1)
        cv2.putText(out, f"HAND DETECTED - AVOIDING SLOT {names}", (18, 38),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, WHITE, 2, cv2.LINE_AA)
    return out


def _tag(img, text, org, color):
    font, thick = cv2.FONT_HERSHEY_SIMPLEX, 2
    scale = max(0.8, img.shape[1] / 1100)   # 대시보드에서 작게 보여도 읽히도록
    (tw, th), _ = cv2.getTextSize(text, font, scale, thick)
    x, y = max(0, org[0]), max(th + 6, org[1])
    cv2.rectangle(img, (x - 4, y - th - 6), (x + tw + 4, y + 6), color, -1)
    cv2.putText(img, text, (x, y), font, scale, WHITE, thick, cv2.LINE_AA)
