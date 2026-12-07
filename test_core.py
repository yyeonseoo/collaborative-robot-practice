"""핵심 로직 자동 검사. 실행: ..\.vevn\Scripts\python.exe test_core.py"""

import cv2
import numpy as np

import labels
import vision
from config import DEFAULTS, out_pose, slot_pose
from rules import judge, next_slot

cfg = dict(DEFAULTS, cap_ref_z=150.0, fill_check=True)
order = lambda test, oid="1001": {"order_id": oid, "test": test, "stat": "0"}


def test_rules():
    ok = {"code": "1001", "cap_type": "EDTA", "cap_z": 150.0, "fill_pct": 100.0}
    assert judge(ok, order("CBC(혈액 수치)"), cfg)[0] == "EDTA"
    assert judge(dict(ok, code=None), order("CBC(혈액 수치)"), cfg)[1] == "라벨 누락/판독 불가"
    assert judge(ok, None, cfg)[1] == "오더 없음"
    assert judge(dict(ok, cap_z=None), order("CBC(혈액 수치)"), cfg)[1] == "캡 없음/체결 불량"
    assert judge(dict(ok, cap_z=140.0), order("CBC(혈액 수치)"), cfg)[1] == "캡 없음/체결 불량"
    assert judge(dict(ok, cap_z=147.0), order("CBC(혈액 수치)"), cfg)[0] == "EDTA"      # 허용 오차 안
    assert judge(ok, order("PT/aPTT(혈액응고)"), cfg)[1] == "튜브 오선택"
    cit = dict(ok, cap_type="CIT")
    assert judge(dict(cit, fill_pct=50.0), order("PT/aPTT(혈액응고)"), cfg)[1] == "채혈량 부족"
    assert judge(dict(cit, fill_pct=95.0), order("PT/aPTT(혈액응고)"), cfg)[0] == "CIT"
    assert judge(dict(ok, cap_type="SST", fill_pct=40.0), order("지질(콜레스테롤)"), cfg)[0] == "SST"  # 채혈량은 Citrate만
    assert judge(dict(ok, cap_type=None), order("CBC(혈액 수치)"), cfg)[1] == "튜브 종류 판별 불가"
    assert judge(dict(ok, cap_z=None), order("CBC(혈액 수치)"), dict(cfg, cap_check=False))[0] == "EDTA"


def test_schedule():
    assert next_slot({}) is None
    slots = {0: {"since": 1, "stat": False}, 1: {"since": 5, "stat": True}, 2: {"since": 0, "stat": False}}
    assert next_slot(slots) == 1                      # 응급 먼저
    slots[1]["stat"] = False
    assert next_slot(slots) == 2                      # 그다음 먼저 들어온 순


def test_grid():
    pts = {"IN_1": {"x": [0, 400, 100, 0, 180, 0]}, "IN_LAST": {"x": [180, 400, 100, 0, 180, 0]},
           "OUT_FIRST": {"x": [0, 600, 80, 0, 180, 0]}, "OUT_ROW_END": {"x": [90, 600, 80, 0, 180, 0]},
           "OUT_COL_END": {"x": [0, 660, 80, 0, 180, 0]}}
    c = dict(DEFAULTS, in_slots=4, out_cols=4)
    assert slot_pose(pts, c, 0)[0] == 0 and slot_pose(pts, c, 3)[0] == 180 and slot_pose(pts, c, 1)[0] == 60
    assert out_pose(pts, c, "EDTA", 3)[:2] == [90, 600]
    assert out_pose(pts, c, "SST", 0)[:2] == [0, 630]
    assert out_pose(pts, c, "CIT", 2)[:2] == [60, 660]
    # 한 줄 방식: 12칸(0~110mm)을 EDTA 0~3, SST 4~7, CIT 8~11로 나눔
    line = dict(c, out_layout="line")
    pts["OUT_ROW_END"]["x"][0] = 110
    assert out_pose(pts, line, "EDTA", 0)[:2] == [0, 600]
    assert out_pose(pts, line, "SST", 0)[0] == 40
    assert out_pose(pts, line, "CIT", 3)[0] == 110


def test_codes():
    assert labels.ean13("1001") == "2000000010014"
    assert labels.order_from_code("2000000010014") == "1001"
    assert labels.order_from_code("1005") == "1005"
    # 바코드를 카메라 해상도(약 4px/mm)로 줄여도 읽혀야 함
    img = np.array(labels.barcode_image("1005").convert("RGB"))
    img = cv2.resize(img, None, fx=0.35, fy=0.35, interpolation=cv2.INTER_AREA)
    img = cv2.copyMakeBorder(img, 60, 60, 60, 60, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    assert vision.read_code(img) == "1005"


def test_liquid():
    img = np.full((720, 1280, 3), 235, np.uint8)
    x, y, w, h = cfg["roi_liquid"]
    img[y + 40:y + h, x:x + w] = (30, 30, 200)       # 위 40px만 빈 튜브
    assert abs(vision.liquid_row(img, cfg) - 40) <= 3
    c = dict(cfg, liquid_full_row=40)
    assert vision.fill_pct(img, c)[0] > 98
    half = np.full((720, 1280, 3), 235, np.uint8)
    half[y + 40 + (h - 40) // 2:y + h, x:x + w] = (30, 30, 200)
    assert 45 < vision.fill_pct(half, c)[0] < 55


def test_hand_avoid():
    """손이 있는 칸만 막히고, 시간이 지나면 풀림"""
    import time
    from controller import Station
    st = Station()
    st.cfg.update(hand_check=True, hand_clear_sec=1.0)
    st.slot_hand_time = [0.0, time.time(), 0.0]
    assert st.blocked() == {1}
    st.slot_hand_time[1] = time.time() - 2
    assert st.blocked() == set()
    st.cfg["hand_check"] = False
    st.slot_hand_time = [time.time()] * 3
    assert st.blocked() == set()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("통과:", name)
    print("모든 검사 통과")
