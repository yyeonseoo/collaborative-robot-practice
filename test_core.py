"""핵심 로직 자동 검사. 실행: ..\.vevn\Scripts\python.exe test_core.py"""

import cv2
import numpy as np

import labels
import vision
from config import DEFAULTS, neighbors, out_pose, parse_pose, pickable, scan_angles, slot_index, slot_name, slot_pose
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
    pts = {"IN_1": {"x": [0, 400, 100, 0, 180, 0]}, "IN_ROW_END": {"x": [100, 400, 100, 0, 180, 0]},
           "IN_COL_END": {"x": [0, 460, 100, 0, 180, 0]},
           "OUT_FIRST": {"x": [0, 600, 80, 0, 180, 0]}, "OUT_ROW_END": {"x": [90, 600, 80, 0, 180, 0]},
           "OUT_COL_END": {"x": [0, 660, 80, 0, 180, 0]}}
    c = dict(DEFAULTS, in_rows=4, in_cols=6, out_cols=4)
    # 6×4 홀판: A1 (0, 400), A6 (100, 400), D1 (0, 460) → 칸 간격 x 20mm, y 20mm
    assert slot_pose(pts, c, slot_index(c, "A1"))[:3] == [0, 400, 100]
    assert slot_pose(pts, c, slot_index(c, "A6"))[:2] == [100, 400]
    assert slot_pose(pts, c, slot_index(c, "D6"))[:2] == [100, 460]
    assert slot_pose(pts, c, slot_index(c, "B3"))[:2] == [40, 420]
    assert slot_name(c, 0) == "A1" and slot_name(c, 23) == "D6" and slot_name(c, 8) == "B3"
    assert [slot_name(c, i) for i in range(24) if pickable(dict(c, in_col_step=2), i)][:4] == ["A1", "A3", "A5", "B1"]
    assert {slot_name(c, i) for i in neighbors(c, slot_index(c, "A1"))} == {"A1", "A2", "B1", "B2"}
    assert len(neighbors(c, slot_index(c, "B3"))) == 9
    assert out_pose(pts, c, "EDTA", 3)[:2] == [90, 600]
    assert out_pose(pts, c, "SST", 0)[:2] == [0, 630]
    assert out_pose(pts, c, "CIT", 2)[:2] == [60, 660]
    # 한 줄 방식: 12칸(0~110mm)을 EDTA 0~3, SST 4~7, CIT 8~11로 나눔
    line = dict(c, out_layout="line")
    pts["OUT_ROW_END"]["x"][0] = 110
    assert out_pose(pts, line, "EDTA", 0)[:2] == [0, 600]
    assert out_pose(pts, line, "SST", 0)[0] == 40
    assert out_pose(pts, line, "CIT", 3)[0] == 110


def test_scan_angles():
    right, left = scan_angles(dict(DEFAULTS, scan_step_deg=30))
    assert right == [30, 60, 90, 120, 150, 180] and left == [-30, -60, -90, -120, -150, -180]
    right, left = scan_angles(DEFAULTS)              # 기본 5°: 36단계씩
    assert len(right) == 36 and right[-1] == 180 and left[0] == -5
    assert scan_angles(dict(DEFAULTS, scan_step_deg=7))[0][-2:] == [175, 180]   # 끝 각도는 꼭 포함
    assert scan_angles(dict(DEFAULTS, scan_max_deg=90, scan_step_deg=10)) == (list(range(10, 91, 10)), list(range(-10, -91, -10)))
    assert scan_angles(dict(DEFAULTS, scan_max_deg=12, scan_step_deg=30))[0] == [12]   # 최대각 < 단위


def test_fit_rois():
    c = dict(DEFAULTS, roi_cap=[560, 120, 160, 90], roi_label=[480, 230, 320, 330],
             roi_liquid=[610, 230, 60, 380], liquid_full_row=40, roi_size=[1280, 720])
    assert vision.fit_rois(c, (1080, 1920, 3))
    assert c["roi_cap"] == [840, 180, 240, 135] and c["liquid_full_row"] == 60 and c["roi_size"] == [1920, 1080]
    assert not vision.fit_rois(c, (1080, 1920, 3))


def test_parse_pose():
    assert parse_pose("350.2, -12.5, 180, 0, 180, 0") == [350.2, -12.5, 180, 0, 180, 0]
    assert parse_pose("[350.2 -12.5 180.0 0.0 180.0 -0.5]")[5] == -0.5
    try:
        parse_pose("1, 2, 3")
        assert False
    except ValueError:
        pass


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


def test_rack_vision():
    """비스듬히 찍힌 6×4 홀판에서 칸별 캡 색·손 위치"""
    c = dict(DEFAULTS, rack_corners=[[200, 150], [1050, 180], [1100, 600], [150, 560]])
    H = vision.rack_homography(c)
    center = lambda name: tuple(int(v) for v in vision._to_img(H, [divmod(slot_index(c, name), 6)[::-1]])[0])
    empty = np.full((720, 1280, 3), 60, np.uint8)
    img = empty.copy()
    for name, bgr in (("A1", (60, 200, 60)), ("B3", (40, 220, 240)), ("D6", (220, 120, 40))):
        cv2.circle(img, center(name), 70, bgr, -1)       # 위에서 본 캡 (구멍 간격 20mm, 캡 19mm라 칸을 거의 채움)
    caps = vision.rack_caps(img, c)
    assert [slot_name(c, i) for i, t in enumerate(caps) if t] == ["A1", "B3", "D6"]   # 색 있는 칸만
    half = img.copy()                                   # 칸의 일부만 색이면 기준(50%) 미만 → 색 없음
    p = center("C5")
    cv2.rectangle(half, (p[0] - 90, p[1] - 90), (p[0] - 10, p[1] + 90), (60, 200, 60), -1)
    assert vision.rack_caps(half, c)[slot_index(c, "C5")] is None
    assert vision.rack_caps(half, dict(c, rack_min_pct=30))[slot_index(c, "C5")] == "EDTA"
    assert (caps[slot_index(c, "A1")], caps[slot_index(c, "B3")], caps[slot_index(c, "D6")]) == ("EDTA", "SST", "CIT")
    hand = [center("C4")] * 3
    assert slot_index(c, "C4") in vision.hand_cells(c, [hand])
    assert slot_index(c, "A1") not in vision.hand_cells(c, [hand])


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
